"""Kiểm tra đo các lượt soát ghi được trường bị đổi mà không ghi nội dung, và lý do bỏ qua lượt."""

import asyncio

from services.quality.pass_telemetry import run_measured_deck_pass


class Owner:
    _llm_call_ledger = []


def test_measured_pass_records_changed_slide_fields_without_content():
    owner = Owner()
    owner._llm_call_ledger = []
    deck = {"title": "Deck", "slides": [{"title": "A", "bullets": ["Old"], "notes": ""}]}

    async def change_bullets(current):
        owner._llm_call_ledger.append({"purpose": "fake"})
        return {"title": "Deck", "slides": [{"title": "A", "bullets": ["New"], "notes": ""}]}

    result = asyncio.run(run_measured_deck_pass(owner, "test_pass", deck, change_bullets))
    event = owner._quality_pass_ledger[0]

    assert result["slides"][0]["bullets"] == ["New"]
    assert event["changed_slide_indices"] == [0]
    assert event["changed_fields"] == ["bullets"]
    assert event["llm_calls"] == 1
    assert "Old" not in str(event) and "New" not in str(event)


def test_safe_skip_does_not_execute_operation_and_records_reason():
    owner = Owner()
    owner._llm_call_ledger = []
    deck = {"slides": [{"title": "A", "bullets": ["Stable"]}]}
    called = []

    async def must_not_run(current):
        called.append(True)
        return current

    result = asyncio.run(run_measured_deck_pass(
        owner,
        "coverage",
        deck,
        must_not_run,
        skip_reason="no_user_instruction_to_audit",
    ))

    assert result is deck
    assert called == []
    assert owner._quality_pass_ledger[0]["skipped"] is True
    assert owner._quality_pass_ledger[0]["skip_reason"] == "no_user_instruction_to_audit"
