"""Ghi nhật ký các lời gọi AI với chi phí thấp và không chứa nội dung.

Chỉ lưu thông tin mô tả (mục đích, nơi trả lời, thời gian, kết quả). Lời nhắn và câu trả lời có thể chứa tài liệu
riêng của người dùng nên không bao giờ được ghi vào nhật ký.
"""

from __future__ import annotations

import inspect
import json
import time
from typing import Any, Optional


_INTERNAL_CALLERS = {
    "_llm_completion_plain_text",
    "_llm_completion_plain_text_call",
    "_gemini_completion_plain_text",
    "_request_json_dict",
    "_vllm_chat_once",
}


def infer_call_purpose(default: str = "unspecified") -> str:
    """Đoán mục đích của lần gọi AI từ tên hàm gần nhất trong luồng xử lý, khỏi phải sửa từng nơi gọi."""
    frame = inspect.currentframe()
    try:
        cursor = frame.f_back if frame else None
        while cursor:
            name = cursor.f_code.co_name
            if name not in _INTERNAL_CALLERS and name not in {"infer_call_purpose", "record_llm_call"}:
                return name
            cursor = cursor.f_back
    finally:
        del frame
    return default


def monotonic_start() -> float:
    """Mốc thời gian để đo một lần gọi."""
    return time.perf_counter()


def record_llm_call(
    owner: Any,
    *,
    purpose: str,
    provider: str,
    model: str,
    started_at: float,
    status: str,
    max_tokens: int,
    json_mode: bool,
    error: Optional[BaseException] = None,
    fallback_from: Optional[str] = None,
    finish_reason: str = "",
    completion_tokens: int = 0,
) -> dict[str, Any]:
    """Ghi một lần gọi AI (mục đích, nơi gọi, model, thời gian, kết quả) vào sổ có giới hạn kích thước và in một dòng JSON dễ tìm trong log."""
    event = {
        "purpose": purpose or "unspecified",
        "provider": provider,
        "model": model,
        "status": status,
        "latency_ms": round((time.perf_counter() - started_at) * 1000, 1),
        "max_tokens": int(max_tokens),
        "json_mode": bool(json_mode),
    }
    task_id = str(getattr(owner, "_telemetry_task_id", "") or "").strip()
    if task_id:
        event["task_id"] = task_id
    if fallback_from:
        event["fallback_from"] = fallback_from
    if finish_reason:
        event["finish_reason"] = finish_reason
    if completion_tokens:
        event["completion_tokens"] = int(completion_tokens)
    if error is not None:
        event["error_type"] = type(error).__name__

    ledger = getattr(owner, "_llm_call_ledger", None)
    if not isinstance(ledger, list):
        ledger = []
        setattr(owner, "_llm_call_ledger", ledger)
    ledger.append(event)
    if len(ledger) > 500:
        del ledger[:-500]
    print("[llm_telemetry] " + json.dumps(event, ensure_ascii=False, sort_keys=True))
    return event
