"""Kiểm tra lập dàn ý có một lần thử lại: lần đầu lỗi thì Gemini lập và viết lại, Gemini cũng lỗi thì báo lỗi."""

import asyncio

import pytest

import services.content.extractor as extractor_module
from services.content.extractor import ContentExtractor
from services.source.content_plan import content_plan_from_sections


def _plan():
    return content_plan_from_sections(
        deck_goal="Teach the source",
        target_slides=4,
        sections=[{"title": "Core", "bullets": ["Fact"], "chunk_index": 2}],
    )


def _extractor():
    extractor = ContentExtractor()
    extractor.gemini_available = True
    extractor._user_instruction = "Explain clearly"
    extractor._presentation_mode = "lecture"
    return extractor


def test_gemini_writes_the_deck_again_when_the_first_attempt_fails(monkeypatch):
    extractor = _extractor()
    seen = []

    async def planner(owner, **kwargs):
        seen.append(getattr(owner, "_gemini_only", False))
        if len(seen) == 1:
            raise ValueError("the reply is not a JSON object with a slides list")
        return {"title": "Deck", "slides": [{"title": "Body", "bullets": ["Fact"]}] * 4, "_outline_locked": True}

    monkeypatch.setattr(extractor_module, "generate_outline_first_deck", planner)
    result = asyncio.run(extractor._generate_from_content_plan({"title": "Source", "content": "## Core\n- Fact"}, 4, _plan()))

    assert seen == [False, True]                      # the retry skips the self-hosted host
    assert extractor._gemini_only is False            # and the flag is cleared afterwards
    assert len(result["slides"]) == 4
    assert result["_content_plan"]["sections"][0]["source_refs"][0]["chunk_index"] == 2


def test_a_second_failure_is_reported_instead_of_a_weaker_deck(monkeypatch):
    extractor = _extractor()

    async def planner(owner, **kwargs):
        raise TimeoutError("planner unavailable")

    monkeypatch.setattr(extractor_module, "generate_outline_first_deck", planner)
    with pytest.raises(RuntimeError, match="dàn ý"):
        asyncio.run(extractor._generate_from_content_plan({"title": "Source", "content": "x"}, 4, _plan()))
    assert extractor._gemini_only is False
