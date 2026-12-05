"""Kiểm tra lượt bám nguồn: sửa khẳng định không có trong tài liệu, tối đa hai vòng, sửa riêng slide bị sót."""

import asyncio
import json

from services.quality.source_faithfulness import enforce_source_faithfulness


class FakeExtractor:
    _is_document_mode = True
    _user_instruction = "Make slides from the source"

    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = 0

    async def _llm_completion_plain_text(self, *_args, **_kwargs):
        self.calls += 1
        return json.dumps(next(self.responses))


def deck():
    return {"slides": [
        {"title": "Revenue", "layout": "intro", "bullets": ["Revenue 2024"]},
        {"title": "Quarter 1", "layout": "text_only", "bullets": ["Marketing drove 2.1 billion"], "notes": "Campaign success"},
        {"title": "Summary", "layout": "thankyou", "bullets": ["Revenue grew"]},
    ]}


def test_repair_and_reaudit_document_claims():
    extractor = FakeExtractor([
        {"unsupported": [{"index": 1, "reason": "marketing not in source"}]},
        {"slides": [{"index": 1, "title": "Quarter 1", "bullets": ["Revenue: 2.1 billion"], "notes": "Source reports 2.1 billion."}]},
        {"unsupported": []},
    ])
    result = asyncio.run(enforce_source_faithfulness(extractor, deck(), "Quarter 1 revenue was 2.1 billion."))
    assert result["slides"][1]["bullets"] == ["Revenue: 2.1 billion"]
    assert extractor.calls == 3


def test_claim_still_flagged_after_two_repairs_keeps_the_repaired_slide():
    # The slide is never wiped and replaced by an unrelated source sentence, and the deck does not fail.
    extractor = FakeExtractor([
        {"unsupported": [{"index": 1, "reason": "not supported"}]},
        {"slides": [{"index": 1, "title": "Quarter 1", "bullets": ["Marketing drove growth"], "notes": ""}]},
        {"unsupported": [{"index": 1, "reason": "still unsupported"}]},
        {"slides": [{"index": 1, "title": "Quarter 1", "bullets": ["Campaigns drove growth"], "notes": ""}]},
        {"unsupported": [{"index": 1, "reason": "still unsupported"}]},
    ])
    result = asyncio.run(enforce_source_faithfulness(extractor, deck(), "Quarter 1 revenue was 2.1 billion."))
    assert result["slides"][1]["title"] == "Quarter 1"
    assert result["slides"][1]["bullets"] == ["Campaigns drove growth"]
    assert extractor.calls == 5


def test_second_bounded_repair_can_resolve_remaining_claim():
    extractor = FakeExtractor([
        {"unsupported": [{"index": 1, "reason": "marketing not in source"}]},
        {"slides": [{"index": 1, "title": "Quarter 1", "bullets": ["Campaigns raised revenue"], "notes": ""}]},
        {"unsupported": [{"index": 1, "reason": "campaigns not in source"}]},
        {"slides": [{"index": 1, "title": "Quarter 1", "bullets": ["Revenue was 2.1 billion"], "notes": ""}]},
        {"unsupported": []},
    ])
    result = asyncio.run(enforce_source_faithfulness(extractor, deck(), "Quarter 1 revenue was 2.1 billion."))
    assert result["slides"][1]["bullets"] == ["Revenue was 2.1 billion"]
    assert extractor.calls == 5


def test_missing_batch_slide_is_repaired_individually():
    extractor = FakeExtractor([
        {"unsupported": [{"index": 1, "reason": "marketing not in source"}]},
        {"slides": []},
        {"index": 1, "title": "Quarter 1", "bullets": ["Revenue was 2.1 billion"], "notes": ""},
        {"unsupported": []},
    ])
    result = asyncio.run(enforce_source_faithfulness(extractor, deck(), "Quarter 1 revenue was 2.1 billion."))
    assert result["slides"][1]["bullets"] == ["Revenue was 2.1 billion"]
    assert extractor.calls == 4


def test_single_slide_repair_accepts_one_item_wrapper_without_integer_index():
    extractor = FakeExtractor([
        {"unsupported": [{"index": 1, "reason": "marketing not in source"}]},
        {"slides": []},
        {"slides": [{"index": "1", "title": "Quarter 1", "bullets": ["Revenue was 2.1 billion"], "notes": ""}]},
        {"unsupported": []},
    ])
    result = asyncio.run(enforce_source_faithfulness(extractor, deck(), "Quarter 1 revenue was 2.1 billion."))
    assert result["slides"][1]["bullets"] == ["Revenue was 2.1 billion"]


def test_prompt_mode_does_not_call_auditor():
    extractor = FakeExtractor([])
    extractor._is_document_mode = False
    result = asyncio.run(enforce_source_faithfulness(extractor, deck(), "Topic"))
    assert result == deck()
    assert extractor.calls == 0


def test_an_unreadable_audit_is_asked_again():
    extractor = FakeExtractor([
        {"oops": True},
        {"unsupported": []},
    ])
    result = asyncio.run(enforce_source_faithfulness(extractor, deck(), "Quarter 1 revenue was 2.1 billion."))
    assert result == deck()
    assert extractor.calls == 2


def test_an_audit_that_stays_unreadable_keeps_the_deck_instead_of_failing_it():
    extractor = FakeExtractor([
        {"unsupported": [{"index": 1, "reason": "marketing not in source"}]},
        {"slides": [{"index": 1, "title": "Quarter 1", "bullets": ["Revenue: 2.1 billion"], "notes": ""}]},
        {"oops": True},
        {"still": "broken"},
    ])
    result = asyncio.run(enforce_source_faithfulness(extractor, deck(), "Quarter 1 revenue was 2.1 billion."))
    assert result["slides"][1]["bullets"] == ["Revenue: 2.1 billion"]


class RecordingExtractor(FakeExtractor):
    def __init__(self, responses):
        super().__init__(responses)
        self.prompts = []

    async def _llm_completion_plain_text(self, messages, *_args, **_kwargs):
        self.prompts.append(messages[0]["content"])
        return await super()._llm_completion_plain_text()


def test_repairs_keep_the_slide_language_when_the_source_is_in_another_one():
    # An English document for a Vietnamese lesson: a repair must restate the facts, not paste the English sentences.
    extractor = RecordingExtractor([
        {"unsupported": [{"index": 1, "reason": "marketing not in source"}]},
        {"slides": []},
        {"index": 1, "title": "Quý 1", "bullets": ["Doanh thu quý 1 là 2,1 tỷ"], "notes": ""},
        {"unsupported": []},
    ])
    asyncio.run(enforce_source_faithfulness(extractor, deck(), "Quarter 1 revenue was 2.1 billion."))
    repairs = [prompt for prompt in extractor.prompts if prompt.startswith("Repair")]
    assert len(repairs) == 2
    assert all("in the language the slide is written in" in prompt for prompt in repairs)
