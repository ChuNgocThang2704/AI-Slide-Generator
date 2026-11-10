"""Kiểm tra thứ tự gọi AI: máy tự host trước, không trả lời thì Gemini; ảnh trong tin nhắn đến Gemini dưới dạng ảnh thật."""

import asyncio

import pytest

import services.llm.client as client_module
from services.llm.client import LLMClientMixin


class _Client(LLMClientMixin):
    model_name = "Qwen3.5-9B"
    gemini_available = True
    gemini_model = "gemini-test"
    gemini_api_key = "test"

    async def _gemini_completion_plain_text(self, *args, **kwargs):
        return "gemini-answer"


def _primary(answer):
    async def call(payload, **_kwargs):
        return answer
    return call


@pytest.mark.parametrize("provider", ["auto", "vllm"])
def test_gemini_answers_when_the_self_hosted_host_does_not(monkeypatch, provider):
    monkeypatch.setattr(client_module, "_primary_host_completion", _primary(None))
    result = asyncio.run(_Client()._llm_completion_plain_text([{"role": "user", "content": "x"}], provider=provider))
    assert result == "gemini-answer"


def test_the_self_hosted_answer_is_used_when_there_is_one(monkeypatch):
    monkeypatch.setattr(client_module, "_primary_host_completion", _primary("qwen-answer"))
    assert asyncio.run(_Client()._llm_completion_plain_text([{"role": "user", "content": "x"}])) == "qwen-answer"


def test_self_hosted_only_calls_never_fall_back(monkeypatch):
    monkeypatch.setattr(client_module, "_primary_host_completion", _primary(None))
    with pytest.raises(RuntimeError):
        asyncio.run(_Client()._llm_completion_plain_text([{"role": "user", "content": "x"}], provider="vllm_only"))


def test_pictures_reach_gemini_as_images_not_as_text():
    url = "data:image/jpeg;base64,QUJD"
    parts = LLMClientMixin._messages_to_gemini_parts([{"role": "user", "content": [
        {"type": "text", "text": "Mô tả hình"},
        {"type": "image_url", "image_url": {"url": url}},
    ]}])
    assert {"inline_data": {"mime_type": "image/jpeg", "data": "QUJD"}} in parts
    assert not any("base64" in str(part.get("text", "")) for part in parts)


def test_plain_text_messages_stay_one_text_part():
    parts = LLMClientMixin._messages_to_gemini_parts([{"role": "system", "content": "A"}, {"role": "user", "content": "B"}])
    assert parts == [{"text": "SYSTEM:\nA\n\nUSER:\nB"}]
