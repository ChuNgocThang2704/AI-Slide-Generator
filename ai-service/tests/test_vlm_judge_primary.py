"""Bước chấm ảnh phải gọi được máy tự host (Qwen). Trước đây lời gọi truyền sai tham số nên luôn lỗi TypeError,
ảnh chỉ được chấm khi Gemini còn chạy; Gemini lỗi thì ảnh không được chấm."""

import asyncio
import io
import json

from PIL import Image

import services.images.validation as validation


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), (120, 160, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_the_self_hosted_model_judges_the_image(monkeypatch):
    calls = []

    async def primary(payload, *, owner=None, purpose="unspecified", timeout_sec=None):
        calls.append(purpose)
        return json.dumps({"relevance_score": 0.9, "artifact_score": 0.1, "style_match_score": 0.9,
                           "reasons": ["matches the slide"], "pass": True})

    monkeypatch.setattr(validation, "_primary_host_completion", primary)
    monkeypatch.setattr(validation, "primary_host_ready", lambda: True)
    monkeypatch.setattr(validation, "GEMINI_API_KEY", "")
    monkeypatch.setattr(validation, "GCP_VERTEX_AI_ENABLE", False)

    async def judge():
        async with validation.httpx.AsyncClient() as client:
            return await validation._vlm_judge_image(
                client, image_bytes=_png(), prompt="a library login screen",
                slide={"title": "Đăng nhập", "bullets": ["Màn hình đăng nhập thư viện"]}, semantic={},
            )

    verdict = asyncio.run(judge())
    assert calls == ["vlm_judge"]
    assert verdict is not None and verdict.get("escalated_from") is None
    assert verdict["relevance_score"] == 0.9
