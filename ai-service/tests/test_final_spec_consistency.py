"""Kiểm tra bản spec cuối nhất quán: bảng ở slide kết thành câu hỏi và ghi chú."""

from services.deck.finalize import _boundary_visual_issues, _flatten_boundary_visuals


def test_closing_table_is_flattened_to_visible_questions_and_notes():
    deck = {"slides": [
        {"title": "Intro", "layout": "intro", "bullets": []},
        {
            "title": "Summary and check",
            "layout": "thankyou",
            "bullets": ["Summary"],
            "table": {
                "headers": ["Question", "Hint"],
                "rows": [["What is a function?", "Think about reuse."]],
            },
        },
    ]}
    assert _boundary_visual_issues(deck)[0]["index"] == 1
    cleaned = _flatten_boundary_visuals(deck)
    closing = cleaned["slides"][1]
    assert "table" not in closing
    assert closing["bullets"] == ["Summary", "What is a function?"]
    assert "Hint: Think about reuse." in closing["notes"]
