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


def _verdict(monkeypatch, reply, *, is_stock_photo=False, semantic=None):
    async def primary(payload, *, owner=None, purpose="unspecified", timeout_sec=None):
        return json.dumps(reply)

    monkeypatch.setattr(validation, "_primary_host_completion", primary)
    monkeypatch.setattr(validation, "primary_host_ready", lambda: True)
    monkeypatch.setattr(validation, "GEMINI_API_KEY", "")
    monkeypatch.setattr(validation, "GCP_VERTEX_AI_ENABLE", False)

    async def judge():
        async with validation.httpx.AsyncClient() as client:
            return await validation._vlm_judge_image(
                client, image_bytes=_png(), prompt="students in a lab", slide={"title": "Lab", "bullets": ["lab"]},
                semantic=semantic or {}, is_stock_photo=is_stock_photo,
            )

    return asyncio.run(judge())


GOOD = {"relevance_score": 0.9, "artifact_score": 0.1, "style_match_score": 0.9, "pass": True}


def test_a_reason_that_denies_a_failure_does_not_reject_the_image(monkeypatch):
    """Reasons are free text: "no watermark, not a cartoon" names failures only to deny them."""
    verdict = _verdict(monkeypatch, {**GOOD, "reasons": ["Clean photo, no watermark, not a cartoon, no visible text"],
                                     "problems": []})
    assert verdict["pass"] is True


def test_the_named_problems_decide_whatever_the_reasons_say(monkeypatch):
    verdict = _verdict(monkeypatch, {**GOOD, "reasons": ["Looks fine overall"], "problems": ["duplicated_people"]})
    assert verdict["pass"] is False and verdict["severe_failure"] is True
    styled = _verdict(monkeypatch, {**GOOD, "reasons": ["ok"], "problems": ["wrong_style"]},
                      semantic={"visual_style": "professional_photo"})
    assert styled["expected_style"] != "professional_photo" or styled["style_failure"] is True


def test_a_stock_photo_may_carry_text_but_not_a_wrong_subject(monkeypatch):
    assert _verdict(monkeypatch, {**GOOD, "reasons": [], "problems": ["text"]}, is_stock_photo=True)["pass"] is True
    wrong = _verdict(monkeypatch, {**GOOD, "reasons": [], "problems": ["unrelated_subject"]}, is_stock_photo=True)
    assert wrong["pass"] is False


def test_unknown_codes_are_ignored_and_problems_become_the_next_negative_prompt():
    assert validation.judge_problems({"problems": ["Text", "made_up", 3]}) == {"text"}
    negative = validation.negative_for_problems(["bad_hands", "text"])
    assert negative.startswith("text, writing") and "malformed fingers" in negative
