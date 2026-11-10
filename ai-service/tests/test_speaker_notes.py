"""Kiểm tra độ dài ghi chú: slide có đáp án được viết dài hơn để không cắt mất đáp án."""

from services.quality.text_review import _speaker_note_issues


def _slide(role: str, words: int) -> dict:
    return {
        "title": "Kiểm tra định luật Ôm",
        "bullets": ["Câu 1: điện trở tăng thì cường độ dòng điện thay đổi thế nào?"],
        "notes": " ".join(["điện trở cường độ"] * (words // 4)),  # four words per repeat
        "pedagogical_role": role,
    }


def test_answer_slide_notes_may_run_longer_so_answers_are_not_cut():
    # A knowledge check carries every answer in its notes: 200 words is not "too long" there.
    assert "speaker_notes_too_long" not in _speaker_note_issues(_slide("knowledge_check", 200), idx=5)


def test_ordinary_slide_notes_keep_the_normal_limit():
    assert "speaker_notes_too_long" in _speaker_note_issues(_slide("concept", 200), idx=5)
