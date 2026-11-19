"""Lượt kiểm vai trò cuối chỉ hỏi lại câu "hứa kết quả, ghi chú mâu thuẫn" cho slide đã đổi, vẫn kiểm mọi slide bài tập."""

import asyncio
import json

from services.deck.finalize import _changed_slides
from services.quality import deck_coherence


class Asker:
    def __init__(self):
        self.asked = []

    async def _llm_completion_plain_text(self, messages, **_):
        payload = json.loads(messages[-1]["content"])
        self.asked.append((messages[0]["content"][:40], payload.get("title") or (payload.get("slide") or {}).get("title")))
        return json.dumps({"leaves_result_out": False, "contradictions": [], "missing": [], "unanswered": []})


def _deck():
    return {"presentation_mode": "lecture", "slides": [
        {"title": "Bìa", "pedagogical_role": "concept", "bullets": [], "notes": ""},
        {"title": "Khái niệm A", "pedagogical_role": "concept", "bullets": ["a"], "notes": "n"},
        {"title": "Khái niệm B", "pedagogical_role": "concept", "bullets": ["b"], "notes": "n"},
        {"title": "Bài tập", "pedagogical_role": "practice", "bullets": ["Tính 2 + 3"], "notes": "Đáp án: 5"},
        {"title": "Tổng kết", "pedagogical_role": "summary", "bullets": ["x"], "notes": "n"},
    ]}


def test_only_changed_slides_are_asked_the_deferral_question_again():
    asker = Asker()
    asyncio.run(deck_coherence._audit_role_contracts(asker, _deck(), None, body_indices={2}))
    titles = [title for _, title in asker.asked]
    assert "Khái niệm A" not in titles          # unchanged since the coherence pass
    assert "Khái niệm B" in titles              # changed by the notes pass
    assert "Bài tập" in titles                  # practice slides keep their answer check


def test_without_a_change_set_every_body_slide_is_asked():
    asker = Asker()
    asyncio.run(deck_coherence._audit_role_contracts(asker, _deck(), None))
    titles = [title for _, title in asker.asked]
    assert {"Khái niệm A", "Khái niệm B", "Bài tập"} <= set(titles)


def test_changed_slides_compares_text_fields():
    before = _deck()
    after = _deck()
    after["slides"][2]["notes"] = "ghi chú mới"
    assert _changed_slides(before, after) == {2}
