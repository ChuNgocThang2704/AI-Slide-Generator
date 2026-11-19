"""Kiểm tra bước chung trước khi dựng hình: chốt bài rồi khoá cấu trúc."""

import asyncio

import services.deck.ground_and_lock as workflow


class _Extractor:
    def __init__(self):
        self.force_calls = 0

    async def _force_slide_count_exact(self, deck, target):
        self.force_calls += 1
        return {**deck, "forced_to": target}


def test_a_locked_outline_is_finalized_and_locked(monkeypatch):
    calls = []

    async def finalize(_extractor, deck, **kwargs):
        calls.append("finalize")
        return {**deck, "_structure_locked": True, "_structure_signature": ["s1"]}

    monkeypatch.setattr(workflow, "finalize_deck_for_visuals", finalize)
    monkeypatch.setattr(workflow, "assert_deck_structure_locked", lambda deck: tuple(deck["_structure_signature"]))

    deck, signature = asyncio.run(workflow.ground_finalize_and_lock(
        _Extractor(), {"_outline_locked": True, "slides": [{}]}, raw_content="source",
        user_instruction="request", task_id="task", plan="pro", target_slides=1,
    ))

    assert calls == ["finalize"]
    assert signature == ("s1",)
    assert deck["_structure_locked"] is True
