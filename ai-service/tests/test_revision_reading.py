"""Kiểm tra lời nhắn sửa bài chỉ do AI đọc; khi AI lỗi thì không đoán từ từ khoá."""

from services.revision.intent import read_revision_request


def test_the_planner_reading_is_used_as_it_is_even_where_it_is_empty():
    # The keyword rules would read "slide 3" + "bảng" as a table and "giữ nguyên slide 2" as keep:
    # once the planner answered, only what it read counts.
    reading = read_revision_request(
        {"edit_slides": [4], "keep_slides": [], "visuals": [], "total_slides": None},
        planner_succeeded=True,
        slide_count=8,
    )
    assert reading.edit == [3]
    assert reading.keep == []
    assert reading.visuals == {}


def test_planner_fields_for_keep_this_slide_and_deck_size():
    reading = read_revision_request(
        {"edit_slides": [5, 2], "keep_slides": [2], "total_slides": 6},
        planner_succeeded=True, slide_count=10,
    )
    assert reading.keep == [1]
    assert reading.edit == [4]          # a kept slide is never also an edited one
    assert reading.total_slides == 6


def test_a_deck_size_is_ignored_when_slides_are_added_or_removed():
    reading = read_revision_request(
        {"add_slides": {"count": 2, "after_slide": 3}, "total_slides": 12},
        planner_succeeded=True, slide_count=10,
    )
    assert reading.add_count == 2 and reading.total_slides is None


def test_without_the_planner_nothing_is_guessed_from_keywords():
    # The AI failed: the words of the request are not read at all. Only the open slide can be the scope.
    nothing = read_revision_request(None, planner_succeeded=False, slide_count=8)
    assert nothing.edit == [] and nothing.keep == [] and nothing.delete == [] and nothing.total_slides is None
    open_slide = read_revision_request(None, planner_succeeded=False, slide_count=8, context_slide_number=5)
    assert open_slide.edit == [4]
