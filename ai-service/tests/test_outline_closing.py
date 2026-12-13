"""Slide kết của dàn ý: planner kết bằng một slide nội dung thì phải bị chỉ ra, và bài giảng luôn kết bằng tổng kết.

Hai dàn ý dưới đây lấy từ hai bài thật bị lỗi: bài vắc-xin kết bằng slide dạy tế bào T (bị đổi nhãn thành slide kết,
nên dạy nội dung mới sau câu hỏi kiểm tra và không có tổng kết), bài vòng tuần hoàn nước kết bằng "tổng kết, kiểm tra
kiến thức" (nên chép lại câu hỏi của slide kiểm tra ngay trước).
"""

from services.deck.outline_first import _fixed_ends, _normalize_structure


def _item(title, role, layout="content", purpose="p"):
    return {"title": title, "purpose": purpose, "pedagogical_role": role, "layout_hint": layout}


def _vaccine_plan():
    return {"deck_title": "How Vaccines Train the Immune System", "outline": [
        _item("How Vaccines Train the Immune System", "concept", "intro"),
        _item("Learning Objectives", "learning_objectives", "objectives"),
        _item("Introduction: Vaccines as Strategic Training", "concept"),
        _item("B-Cells and Antibodies", "concept"),
        _item("Worked example", "worked_example", "text_only"),
        _item("Knowledge check", "knowledge_check", "text_only"),
        _item("T-Cell Role and Memory Formation", "concept", purpose="Explain T-cell functions and memory cells."),
    ], "requirement_spec": []}


def test_body_content_still_last_after_repair_stays_in_the_body_before_the_check():
    plan = _normalize_structure(_fixed_ends(_vaccine_plan()), "lecture")
    titles = [item["title"] for item in plan["outline"]]
    roles = [item["pedagogical_role"] for item in plan["outline"]]
    assert len(titles) == 7
    assert "T-Cell Role and Memory Formation" in titles
    assert titles[-1] == "Lesson summary" and roles[-1] == "summary"
    # nothing is taught after the knowledge check
    assert roles.index("knowledge_check") == len(roles) - 2
    assert not any("_planned_as_body" in item for item in plan["outline"])


def test_a_lecture_closing_that_also_quizzes_becomes_a_plain_recap():
    plan = {"deck_title": "Vòng tuần hoàn của nước", "outline": [
        _item("Vòng tuần hoàn của nước", "concept", "intro"),
        _item("Mục tiêu bài học", "learning_objectives", "objectives"),
        _item("Sự bay hơi", "concept"),
        _item("Sự ngưng tụ", "concept"),
        _item("Dòng chảy và thấm", "worked_example"),
        _item("Câu hỏi kiểm tra", "knowledge_check", "text_only"),
        _item("Tổng kết, kiểm tra kiến thức và ý nghĩa", "summary", "thankyou",
              purpose="Review the cycle steps, assess understanding with specific questions."),
    ], "requirement_spec": []}
    closing = _normalize_structure(_fixed_ends(plan), "lecture")["outline"][-1]
    assert closing["title"] == "Tổng kết bài học"
    assert "câu hỏi mới" in closing["purpose"]


def test_a_presentation_keeps_the_closing_the_planner_wrote():
    plan = {"deck_title": "Khảo sát ký túc xá", "outline": [
        _item("Khảo sát ký túc xá", "concept", "intro"),
        _item("Bối cảnh", "concept"),
        _item("Kết quả", "concept"),
        _item("Kết luận và khuyến nghị", "summary", "thankyou", purpose="Kết luận và khuyến nghị ưu tiên"),
    ], "requirement_spec": []}
    closing = _normalize_structure(_fixed_ends(plan), "presentation")["outline"][-1]
    assert closing["title"] == "Kết luận và khuyến nghị"


def test_deck_wrapped_in_extra_slides_layer_is_unwrapped():
    from services.deck.outline_first import _unwrap_nested_deck
    inner = {"title": "Bài", "slides": [{"title": "A", "bullets": ["x"]}, {"title": "B", "bullets": ["y"]}]}
    assert _unwrap_nested_deck({"slides": [inner]}) == inner


def test_ordinary_one_slide_deck_is_left_alone():
    from services.deck.outline_first import _unwrap_nested_deck
    deck = {"slides": [{"title": "A", "bullets": ["x"]}]}
    assert _unwrap_nested_deck(deck) is deck
