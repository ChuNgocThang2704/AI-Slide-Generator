"""Lớp gọi mô hình ngôn ngữ dùng chung cho mọi bước: thử Qwen3.5-9B tự host (vLLM) trước, lỗi thì sang Gemini.

Chỉ lỗi kết nối mới làm máy tự host bị tạm bỏ qua (thời gian chờ tăng dần, tối đa 30 phút); trả lời chậm hay lỗi
HTTP chỉ làm riêng lời gọi đó chuyển sang Gemini. Tin nhắn có ảnh (image_url dạng data URL) được gửi cho cả hai
nơi dưới dạng ảnh thật.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List

# pyrefly: ignore [missing-import]
import httpx
from services.llm.health import host_is_unreachable
from services.llm.telemetry import infer_call_purpose, monotonic_start, record_llm_call

from core.config import (
    GCP_PROJECT_ID, GCP_REGION, GCP_VERTEX_AI_ENABLE, GEMINI_TIMEOUT_SEC, LLM_PRIMARY_COOLDOWN_SEC,
    LLM_PRIMARY_TIMEOUT_SEC,
    llm_primary_api_key, llm_primary_base_url, llm_primary_model,
)


_PRIMARY_HOST_DOWN_UNTIL = [0.0]  # monotonic deadline: the self-hosted LLM host is unreachable, go straight to Gemini
_PRIMARY_HOST_FAILURES = [0]  # unreachable in a row, for the growing cooldown


def primary_host_model() -> str:
    """Tên model trên máy AI tự host (LLM_PRIMARY_MODEL)."""
    return llm_primary_model()


def primary_host_ready() -> bool:
    """Đã cấu hình máy AI tự host và máy không đang bị tạm bỏ qua vì không nối được."""
    return bool(llm_primary_base_url()) and time.monotonic() >= _PRIMARY_HOST_DOWN_UNTIL[0]


async def _primary_host_completion(
    payload: Dict[str, Any],
    *,
    owner: Any = None,
    purpose: str = "unspecified",
    timeout_sec: float | None = None,
) -> str | None:
    """Gọi máy AI tự host (LLM_PRIMARY_BASE_URL) một lần; lỗi thì trả None để lời gọi này chuyển sang nơi khác.

    Máy tự host là nơi được ưu tiên cho mọi lời gọi. Chỉ khi không nối được tới máy (máy chưa thuê, đã tắt) thì cả
    máy mới bị tạm bỏ qua một thời gian; trả lời chậm hay lỗi HTTP chỉ làm hỏng riêng lời gọi đó.

    timeout_sec mặc định là LLM_PRIMARY_TIMEOUT_SEC trong core/config.py. Trước đây mặc định là 120 giây cứng nên
    giá trị cấu hình chỉ có tác dụng ở một chỗ gọi; trên GPU 16 GB một lời gọi lập dàn ý dài vượt 120 giây và bị cắt.
    """
    if timeout_sec is None:
        timeout_sec = float(LLM_PRIMARY_TIMEOUT_SEC)
    base = llm_primary_base_url()
    if not base or not primary_host_ready():
        return None
    body = dict(payload)
    body.pop("extra_body", None)
    body["model"] = primary_host_model() or body.get("model")
    if "qwen3" in str(body["model"]).lower():
        # Qwen3.x có chế độ suy nghĩ; các lời gọi ở đây cần trả lời ngắn, đúng khuôn, nên tắt đi.
        body["chat_template_kwargs"] = {"enable_thinking": False}
    key = llm_primary_api_key()
    started = monotonic_start()
    status, error = "error", None
    finish, used = "", 0
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_sec, connect=15.0)) as client:
            async def _post(data: Dict[str, Any]) -> httpx.Response:
                """Gửi một lời gọi chat tới máy AI tự host (API kiểu OpenAI), kèm khoá nếu có.

                Không nối được thì thử lại một lần: một lần kết nối chậm lúc nhiều bài chạy cùng lúc không phải là máy
                chết, mà nếu coi là chết thì mọi lời gọi (cả của các bài khác) bị chuyển sang Gemini ba phút."""
                for attempt in (1, 2):
                    try:
                        return await client.post(
                            f"{base}/v1/chat/completions",
                            json=data,
                            headers={"Authorization": f"Bearer {key}"} if key else {},
                        )
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        if attempt == 2:
                            raise
                        await asyncio.sleep(1.0)

            resp = await _post(body)
            fmt = body.get("response_format") or {}
            if resp.status_code in (400, 422) and fmt.get("type") == "json_schema":
                body["response_format"] = {"type": "json_object"}
                resp = await _post(body)
            resp.raise_for_status()
            data = resp.json()
            choice = (data.get("choices") or [{}])[0]
            # "length" means the reply was cut at max_tokens; it is logged (finish_reason) to measure, not retried:
            # asking again with twice the budget made a deck take minutes longer with no measured gain (12/12).
            text = (choice.get("message") or {}).get("content") or ""
            finish = str(choice.get("finish_reason") or "")
            used = int(((data.get("usage") or {}).get("completion_tokens")) or 0)
        _PRIMARY_HOST_FAILURES[0] = 0
        if text.strip():
            status = "success"
            return text.strip()
    except Exception as exc:
        error = exc
        if host_is_unreachable(exc):
            # The host is only rented for demos: each unreachable attempt in a row doubles the wait (3 min up to
            # 30), so an absent host costs one short connect attempt every half hour instead of every call.
            _PRIMARY_HOST_FAILURES[0] += 1
            cooldown = min(1800.0, LLM_PRIMARY_COOLDOWN_SEC * (2 ** (_PRIMARY_HOST_FAILURES[0] - 1)))
            _PRIMARY_HOST_DOWN_UNTIL[0] = time.monotonic() + cooldown
            print(f"[LLMClient] primary LLM host unreachable ({type(exc).__name__}); using Gemini for the "
                  f"next {int(cooldown)}s")
        else:
            print(f"[LLMClient] primary LLM call failed ({type(exc).__name__}); this call uses Gemini")
    finally:
        if owner is not None:
            record_llm_call(
                owner, purpose=purpose, provider="primary", model=str(body.get("model") or ""),
                started_at=started, status=status, max_tokens=int(body.get("max_tokens") or 0),
                json_mode=bool(body.get("response_format")), error=error,
                finish_reason=finish, completion_tokens=used,
            )
    return None


class LLMClientMixin:
    """Các lệnh gọi nhà cung cấp LLM dùng chung cho pipeline trích xuất.

    Lớp sở hữu (owning class) phải định nghĩa:
    - model_name
    - gemini_available
    - gemini_model
    - gemini_api_key
    """

    async def _llm_completion_plain_text(self, messages: List[Dict[str, str]], **kwargs: Any) -> str:
        """Một lượt gọi AI (xem `_llm_completion_plain_text_call`); xong thì báo hook `_on_llm_call` nếu task có gắn.

        Hook dùng để tiến độ của task tăng dần theo từng lời gọi; lỗi của hook không bao giờ làm hỏng lời gọi.
        """
        text = await self._llm_completion_plain_text_call(messages, **kwargs)
        hook = getattr(self, "_on_llm_call", None)
        if callable(hook):
            try:
                await hook()
            except Exception as error:
                print(f"[LLMClient] progress hook failed: {error}")
        return text

    async def _llm_completion_plain_text_call(
        self,
        messages: List[Dict[str, Any]],
        *,
        max_tokens: int = 200,
        temperature: float = 0.55,
        json_mode: bool = False,
        provider: str = "auto",
        call_purpose: str | None = None,
        json_schema: Dict[str, Any] | None = None,
    ) -> str:
        """Một lời gọi AI, trả về chữ.

        provider: "auto" và "vllm" thử máy tự host rồi Gemini; "vllm_only" chỉ máy tự host (lỗi thì báo lỗi);
        "gemini" chỉ Gemini (dùng khi cần ý kiến của mô hình mạnh hơn). Khi cờ `_gemini_only` bật (Gemini đang viết
        lại một bài mà máy tự host làm hỏng), mọi lời gọi đi thẳng tới Gemini.
        """
        provider = (provider or "auto").strip().lower()
        purpose = call_purpose or infer_call_purpose()
        if provider == "vllm_only" and getattr(self, "_gemini_only", False):
            raise RuntimeError("The self-hosted model is skipped while Gemini rewrites this deck.")
        if provider != "gemini" and not getattr(self, "_gemini_only", False):
            payload: Dict[str, Any] = {
                "model": self.model_name,
                "messages": list(messages),
                "temperature": float(temperature),
                "top_p": 0.92,
                "max_tokens": int(max_tokens),
                "stream": False,
            }
            if json_mode:
                # A schema makes the self-hosted server generate only valid shapes (exact slide count, bullet limits);
                # a host that rejects it is asked again as plain JSON, and Gemini never receives it.
                payload["response_format"] = (
                    {"type": "json_schema", "json_schema": {"name": "result", "schema": json_schema}}
                    if json_schema else {"type": "json_object"}
                )
            primary_text = await _primary_host_completion(payload, owner=self, purpose=purpose)
            if primary_text is not None:
                return primary_text
            if provider == "vllm_only":
                raise RuntimeError("The self-hosted model is not available for this call.")
        if self.gemini_available or (GCP_VERTEX_AI_ENABLE and GCP_PROJECT_ID):
            return await self._gemini_completion_plain_text(
                messages,
                max_tokens=max_tokens,
                temperature=temperature,
                json_mode=json_mode,
                call_purpose=purpose,
                fallback_from=None if provider == "gemini" else "primary",
            )
        if provider in {"vllm", "gemini"}:
            raise RuntimeError("No model is available for this call (no self-hosted host, no Gemini key).")
        return ""

    @staticmethod
    def _messages_to_gemini_parts(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Tin nhắn dạng OpenAI thành các phần của một lời gọi Gemini; ảnh data URL thành ảnh thật (inline_data)."""
        if all(isinstance(msg.get("content"), str) or msg.get("content") is None for msg in messages or []):
            text = LLMClientMixin._messages_to_gemini_text(messages)
            return [{"text": text}] if text else []
        parts: List[Dict[str, Any]] = []
        for msg in messages or []:
            role = str(msg.get("role") or "user").strip().upper()
            content = msg.get("content")
            items = content if isinstance(content, list) else [{"type": "text", "text": str(content or "")}]
            parts.append({"text": f"{role}:"})
            for item in items:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "image_url":
                    url = str((item.get("image_url") or {}).get("url") or "")
                    header, _, data = url.partition(",")
                    if header.startswith("data:") and ";base64" in header and data:
                        mime = header[5:].split(";")[0] or "image/jpeg"
                        parts.append({"inline_data": {"mime_type": mime, "data": data}})
                elif str(item.get("text") or "").strip():
                    parts.append({"text": str(item["text"]).strip()})
        return parts

    @staticmethod
    def _messages_to_gemini_text(messages: List[Dict[str, str]]) -> str:
        """Gộp các tin nhắn (hệ thống, người dùng) thành một đoạn chữ cho Gemini."""
        parts: List[str] = []
        for msg in messages or []:
            role = str(msg.get("role") or "user").strip().upper()
            content = str(msg.get("content") or "").strip()
            if content:
                parts.append(f"{role}:\n{content}")
        return "\n\n".join(parts).strip()

    async def _gemini_completion_plain_text(
        self,
        messages: List[Dict[str, str]],
        *,
        max_tokens: int,
        temperature: float,
        json_mode: bool = False,
        call_purpose: str | None = None,
        fallback_from: str | None = None,
    ) -> str:
        """Gọi Gemini (trực tiếp hoặc qua Vertex AI) và trả về chữ; chưa cấu hình thì báo lỗi."""
        use_vertex = GCP_VERTEX_AI_ENABLE and GCP_PROJECT_ID
        if not use_vertex and not self.gemini_available:
            raise RuntimeError("Gemini fallback is not configured.")
        prompt_parts = self._messages_to_gemini_parts(messages)
        if not prompt_parts:
            return ""
        
        headers: Dict[str, str] = {}
        if use_vertex:
            from services.llm.vertex_auth import get_vertex_access_token
            token = get_vertex_access_token()
            if not token:
                raise RuntimeError("Vertex AI enabled but failed to obtain access token.")
            headers["Authorization"] = f"Bearer {token}"
            url = (
                f"https://{GCP_REGION}-aiplatform.googleapis.com/v1/"
                f"projects/{GCP_PROJECT_ID}/locations/{GCP_REGION}/publishers/google/models/{self.gemini_model}:generateContent"
            )
        else:
            headers["x-goog-api-key"] = self.gemini_api_key
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.gemini_model}:generateContent"
            )
        timeout_cfg = httpx.Timeout(float(GEMINI_TIMEOUT_SEC), connect=25.0)
        
        # Tăng giới hạn token cho dự phòng Gemini để ngăn chặn việc bị cắt cụt văn bản
        max_output_tokens = max(2048, int(max_tokens * 1.5))
        if json_mode:
            max_output_tokens = max(4096, max_output_tokens)

        payload: Dict[str, Any] = {
            "contents": [{
                "role": "user",
                "parts": prompt_parts
            }],
            "generationConfig": {
                "temperature": float(temperature),
                "topP": 0.92,
                "maxOutputTokens": max_output_tokens,
            },
        }
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"

        if use_vertex:
            payload["generationConfig"]["thinkingConfig"] = {
                "thinkingBudget": 0
            }
        purpose = call_purpose or infer_call_purpose()
        attempt_started = monotonic_start()
        try:
            async with httpx.AsyncClient(timeout=timeout_cfg) as client:
                resp = await client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            record_llm_call(
                self, purpose=purpose, provider="vertex" if use_vertex else "gemini",
                model=self.gemini_model, started_at=attempt_started, status="success",
                max_tokens=max_tokens, json_mode=json_mode, fallback_from=fallback_from,
            )
        except Exception as error:
            record_llm_call(
                self, purpose=purpose, provider="vertex" if use_vertex else "gemini",
                model=self.gemini_model, started_at=attempt_started, status="error",
                max_tokens=max_tokens, json_mode=json_mode, error=error,
                fallback_from=fallback_from,
            )
            raise
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        content = (candidates[0] or {}).get("content") or {}
        text_chunks: List[str] = []
        for part in content.get("parts") or []:
            text = (part or {}).get("text")
            if text:
                text_chunks.append(str(text))
        return "\n".join(text_chunks).strip()
