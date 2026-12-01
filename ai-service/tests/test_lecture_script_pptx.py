"""Kiểm tra ghi kịch bản giảng vào phần ghi chú của chính bộ slide gốc."""
import io

import pytest
from pptx import Presentation

from services.lecture_script.pptx_export import DeckMismatch, notes_by_slide, write_script_into_deck


def _deck(count: int, notes: dict | None = None) -> bytes:
    deck = Presentation()
    for number in range(1, count + 1):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = f"Slide {number}"
        if notes and number in notes:
            slide.notes_slide.notes_text_frame.text = notes[number]
    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


def _notes(data: bytes) -> list:
    return [slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else "" for slide in Presentation(io.BytesIO(data)).slides]


ROWS = [
    {"scene": "Lời mở đầu", "slide": 1, "script": "Chào các em.", "alt": "Hello everyone."},
    {"scene": "Slide 2", "slide": 2, "script": "Phần đầu.\nPhần sau.", "alt": "First part.\nSecond part."},
    {"scene": "Slide 3", "slide": 3, "script": "Nội dung slide ba.", "alt": ""},
    {"scene": "Lời kết", "slide": None, "script": "Hẹn gặp lại.", "alt": "See you."},
]


def test_each_slide_gets_its_lines_the_opening_the_cover_and_the_closing_the_last_slide():
    notes = _notes(write_script_into_deck(_deck(3), ROWS))
    assert notes[0] == "— Lời thoại —\n[Lời mở đầu]\nChào các em."
    assert notes[1] == "— Lời thoại —\nPhần đầu.\nPhần sau."
    assert notes[2] == "— Lời thoại —\nNội dung slide ba.\n[Lời kết]\nHẹn gặp lại."


def test_notes_the_deck_already_had_are_kept_above_the_script():
    notes = _notes(write_script_into_deck(_deck(3, {2: "Nhớ nhấn mạnh ví dụ."}), ROWS))
    assert notes[1].startswith("Nhớ nhấn mạnh ví dụ.\n\n— Lời thoại —\nPhần đầu.")


def test_exporting_an_exported_deck_again_replaces_the_script_instead_of_adding_it_twice():
    once = write_script_into_deck(_deck(3, {2: "Ghi chú riêng."}), ROWS)
    changed = [dict(row, script="Bản sửa.") if row["slide"] == 2 else row for row in ROWS]
    twice = _notes(write_script_into_deck(once, changed))
    assert twice[1] == "Ghi chú riêng.\n\n— Lời thoại —\nBản sửa."
    assert twice[0].count("— Lời thoại —") == 1


def test_subtitles_go_under_the_lines_when_asked():
    notes = _notes(write_script_into_deck(_deck(3), ROWS, with_subtitles=True))
    assert notes[1].endswith("Phần sau.\nBản dịch (English):\nFirst part.\nSecond part.")
    assert "Bản dịch" not in _notes(write_script_into_deck(_deck(3), ROWS))[1]


def test_an_english_deck_is_labelled_in_english():
    rows = [{"scene": "Slide 1", "slide": 1, "script": "Welcome.", "alt": "Chào mừng."}]
    notes = _notes(write_script_into_deck(_deck(1), rows, language="en", with_subtitles=True))
    assert notes[0] == "— Script —\nWelcome.\nTranslation (Tiếng Việt):\nChào mừng."


def test_a_row_the_user_added_joins_the_slide_before_it():
    rows = [*ROWS[:2], {"scene": "Chuyển cảnh", "slide": None, "script": "Bây giờ ta xem ví dụ.", "alt": ""}, *ROWS[2:]]
    plan = notes_by_slide(rows, 3)
    assert plan[2][-2:] == ["[Chuyển cảnh]", "Bây giờ ta xem ví dụ."]


def test_the_wrong_deck_is_refused_with_a_reason():
    with pytest.raises(DeckMismatch, match="có 2 slide"):
        write_script_into_deck(_deck(2), ROWS)


def test_the_slides_themselves_are_untouched():
    out = Presentation(io.BytesIO(write_script_into_deck(_deck(3), ROWS)))
    assert [slide.shapes.title.text for slide in out.slides] == ["Slide 1", "Slide 2", "Slide 3"]


def test_a_deck_whose_notes_master_is_empty_still_gets_a_placed_readable_notes_body():
    deck = Presentation(io.BytesIO(_deck(2)))
    master = deck.notes_master
    for shape in list(master.placeholders):          # what Canva / Google Slides exports look like
        shape._element.getparent().remove(shape._element)
    buffer = io.BytesIO()
    deck.save(buffer)
    out = Presentation(io.BytesIO(write_script_into_deck(buffer.getvalue(), ROWS[1:2] + [dict(ROWS[0], slide=1)])))
    body = out.slides[1].notes_slide.notes_placeholder
    assert body.width and body.height and body.top > 0
    sizes = {run.font.size.pt for paragraph in body.text_frame.paragraphs for run in paragraph.runs}
    assert sizes == {12.0}
