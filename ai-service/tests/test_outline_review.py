"""Kiểm tra duyệt dàn ý: giữ vai trò slide khi người dùng sửa, giữ tiêu đề đã duyệt, dàn ý phải có bìa và slide kết."""

import asyncio
import json

import pytest

from services.deck.outline_first import OutlineReady, generate_outline_first_deck, merge_reviewed_outline
from services.deck.outline_review import approved_outline_for, finish_outline_task


def _plan():
    return {
        "deck_title": "Định luật Ôm",
        "requirement_spec": [
            {"id": "r1", "description": "Phát biểu định luật", "assigned_slide_indices": [3]},
            {"id": "r2", "description": "Bài tập vận dụng", "assigned_slide_indices": [4]},
            {"id": "r3", "description": "Ngôn ngữ tiếng Việt", "assigned_slide_indices": []},
        ],
        "outline": [
            {"index": 1, "title": "Định luật Ôm", "purpose": "Bìa", "pedagogical_role": "concept", "layout_hint": "intro"},
            {"index": 2, "title": "Mục tiêu", "purpose": "Mục tiêu", "pedagogical_role": "learning_objectives", "layout_hint": "text_only"},
            {"index": 3, "title": "Nội dung định luật", "purpose": "Phát biểu", "pedagogical_role": "concept",
             "layout_hint": "text_only", "required_components": ["I = U/R"]},
            {"index": 4, "title": "Bài tập", "purpose": "Vận dụng", "pedagogical_role": "practice", "layout_hint": "text_only"},
            {"index": 5, "title": "Tổng kết", "purpose": "Chốt ý", "pedagogical_role": "summary", "layout_hint": "thankyou"},
        ],
    }


def test_user_edits_keep_roles_drop_removed_requirements_and_renumber():
    reviewed = [
        {"source_index": 0, "title": "Định luật Ôm", "purpose": "Bìa"},
        {"source_index": 2, "title": "Nội dung định luật", "purpose": "Phát biểu"},
        {"source_index": None, "title": "Ứng dụng trong mạch đèn LED", "purpose": "Ví dụ thực tế"},
        {"source_index": 4, "title": "Tổng kết", "purpose": "Chốt ý"},
    ]
    merged = merge_reviewed_outline(_plan(), reviewed)
    outline = merged["outline"]
    assert [item["title"] for item in outline] == [
        "Định luật Ôm", "Nội dung định luật", "Ứng dụng trong mạch đèn LED", "Tổng kết",
    ]
    assert [item["index"] for item in outline] == [1, 2, 3, 4]
    assert outline[0]["layout_hint"] == "intro"
    assert outline[-1]["layout_hint"] == "thankyou" and outline[-1]["pedagogical_role"] == "summary"
    assert outline[1]["required_components"] == ["I = U/R"]  # unchanged slide keeps its components
    assert outline[2]["pedagogical_role"] == "concept"  # an added slide is ordinary content
    # The practice slide was removed: its requirement goes; the moved slide's index follows it.
    by_id = {item["id"]: item for item in merged["requirement_spec"]}
    assert set(by_id) == {"r1", "r3"}
    assert by_id["r1"]["assigned_slide_indices"] == [2]
    assert merged["_reviewed_by_user"] is True


def test_a_rewritten_slide_drops_components_of_the_old_wording():
    reviewed = [
        {"source_index": 0, "title": "Định luật Ôm", "purpose": "Bìa"},
        {"source_index": 2, "title": "Điện trở là gì", "purpose": "Khái niệm điện trở"},
        {"source_index": 4, "title": "Tổng kết", "purpose": "Chốt ý"},
    ]
    merged = merge_reviewed_outline(_plan(), reviewed)
    assert merged["outline"][1]["required_components"] == []
    # The requirement planned for the old wording ("Phát biểu định luật") must not be written under the new title.
    assert "r1" not in {item["id"] for item in merged["requirement_spec"]}


def test_approved_titles_survive_a_review_that_renamed_them():
    from services.deck.finalize import _restore_approved_titles
    deck = {
        "_outline_reviewed_by_user": True,
        "locked_outline": [{"title": "Bìa"}, {"title": "Điện trở phụ thuộc vào yếu tố nào"}],
        "slides": [{"title": "Bìa"}, {"title": "Khái niệm điện trở"}],
    }
    assert _restore_approved_titles(deck)["slides"][1]["title"] == "Điện trở phụ thuộc vào yếu tố nào"
    deck["_outline_reviewed_by_user"] = False
    deck["slides"][1]["title"] = "Khác"
    assert _restore_approved_titles(deck)["slides"][1]["title"] == "Khác"


def test_an_outline_needs_a_cover_and_a_closing_slide():
    with pytest.raises(ValueError):
        merge_reviewed_outline(_plan(), [{"source_index": 0, "title": "Chỉ bìa", "purpose": ""}])


class FakeQueue:
    def __init__(self):
        self.saved = {}
        self.status = {}

    async def save_outline_context(self, task_id, context):
        self.saved[task_id] = json.loads(json.dumps(context))

    async def load_outline_context(self, task_id):
        return self.saved.get(task_id)

    async def update_task_status(self, task_id, status, progress=0, result=None):
        self.status[task_id] = {"status": status, "progress": progress, "result": result}


def test_outline_task_is_saved_then_approved_with_edits():
    queue = FakeQueue()
    ready = OutlineReady(_plan(), {"source": "nguồn", "presentation_mode": "lecture", "language": "vi"})
    asyncio.run(finish_outline_task(queue, "t1", ready))
    result = queue.status["t1"]["result"]
    assert queue.status["t1"]["status"] == "completed"
    assert [item["title"] for item in result["outline"]][0] == "Định luật Ôm"
    assert result["outline"][3]["role"] == "practice"

    edited = json.dumps([result["outline"][i] for i in (0, 2, 4)])
    approved = asyncio.run(approved_outline_for(queue, "t1", edited, max_slides=10))
    assert approved["source"] == "nguồn" and approved["presentation_mode"] == "lecture"
    assert len(approved["plan"]["outline"]) == 3

    with pytest.raises(ValueError):
        asyncio.run(approved_outline_for(queue, "t1", None, max_slides=4))
    with pytest.raises(LookupError):
        asyncio.run(approved_outline_for(queue, "missing", None, max_slides=10))


class PlannerOnly:
    _is_document_mode = False
    _user_instruction = "Bài giảng định luật Ôm"

    def __init__(self):
        self._outline_only = True
        self.calls = 0

    async def _llm_completion_plain_text(self, *_args, **_kwargs):
        self.calls += 1
        return json.dumps(_plan())


def test_outline_only_stops_after_planning_without_writing_slides():
    extractor = PlannerOnly()
    with pytest.raises(OutlineReady) as stopped:
        asyncio.run(generate_outline_first_deck(
            extractor, source_text="Định luật Ôm: I = U/R.", user_instruction="Bài giảng định luật Ôm",
            target_slides=5, presentation_mode="lecture", language="vi",
        ))
    assert extractor.calls == 1  # the planner only, no author call
    assert len(stopped.value.plan["outline"]) == 5
    assert stopped.value.context["presentation_mode"] == "lecture"


def test_a_mid_deck_summary_moves_before_the_closing_slide():
    from services.deck.outline_first import _closing_summaries_last

    roles = ["concept", "learning_objectives", "concept", "summary", "concept", "concept", "summary"]
    plan = {
        "outline": [{"index": i + 1, "title": f"S{i + 1}", "pedagogical_role": role} for i, role in enumerate(roles)],
        "requirement_spec": [{"id": "apps", "assigned_slide_indices": [6]}, {"id": "recap", "assigned_slide_indices": [4]}],
    }
    fixed = _closing_summaries_last(plan)
    assert [item["title"] for item in fixed["outline"]] == ["S1", "S2", "S3", "S5", "S6", "S4", "S7"]
    assert [item["index"] for item in fixed["outline"]] == list(range(1, 8))
    assert fixed["requirement_spec"][0]["assigned_slide_indices"] == [5]
    assert fixed["requirement_spec"][1]["assigned_slide_indices"] == [6]
    # an outline whose summaries already sit at the end is left alone
    assert _closing_summaries_last(fixed) is fixed


def _outline(specs):
    return {"outline": [
        {"index": i + 1, "title": title, "purpose": "p", "pedagogical_role": role, "layout_hint": layout}
        for i, (title, role, layout) in enumerate(specs)
    ], "requirement_spec": []}


def test_outline_problems_name_each_structural_mistake():
    from services.deck.outline_first import _outline_problems

    plan = _outline([
        ("Cover", "concept", "intro"), ("A", "concept", "text_only"), ("Ex", "worked_example", "text_only"),
        ("Goals", "learning_objectives", "text_only"), ("Check", "knowledge_check", "text_only"),
        ("Recap", "summary", "text_only"), ("Outlook", "summary", "text_only"),
        ("Thanks", "summary", "thankyou"), (r"Bye $\Delta$", "summary", "thankyou"),
    ])
    problems = " | ".join(_outline_problems(plan, 9, "lecture"))
    assert "learning objectives are at item(s) [4]" in problems
    assert "items [8] are closings too" in problems
    assert "items [6, 7, 8] are all summaries" in problems
    assert "item 9 title contains markup" in problems
    good = _outline([
        ("Cover", "concept", "intro"), ("Goals", "learning_objectives", "text_only"), ("A", "concept", "text_only"),
        ("Ex", "worked_example", "text_only"), ("Check", "knowledge_check", "text_only"),
        ("Recap", "summary", "text_only"), ("Thanks", "summary", "thankyou"),
    ])
    assert _outline_problems(good, 7, "lecture") == []


def test_planner_is_told_the_problems_and_late_objectives_are_moved_up():
    from services.deck.outline_first import _plan_outline

    bad = _outline([
        ("Cover", "concept", "intro"), ("A", "concept", "text_only"), ("Ex", "worked_example", "text_only"),
        ("Check", "knowledge_check", "text_only"), ("Goals", "learning_objectives", "text_only"),
        ("Thanks", "summary", "thankyou"),
    ])

    class Planner:
        def __init__(self):
            self.messages = []

        async def _llm_completion_plain_text(self, messages, **kwargs):
            self.messages.append(messages)
            return json.dumps(bad)  # the repair repeats the same mistake

    planner = Planner()
    plan = asyncio.run(_plan_outline(planner, [{"role": "user", "content": "x"}], 6, "lecture"))
    assert "learning objectives are at item(s) [5]" in planner.messages[1][-1]["content"]
    assert [item["title"] for item in plan["outline"]] == ["Cover", "Goals", "A", "Ex", "Check", "Thanks"]


def test_titles_in_the_wrong_language_are_named_to_the_planner():
    from services.deck.outline_first import _off_language_slides, _outline_problems

    english = _outline([
        ("CPU scheduling in a multitasking system", "concept", "intro"),
        ("What you will learn from this lesson", "learning_objectives", "text_only"),
        ("The first come first served algorithm and its weakness", "concept", "text_only"),
        ("A worked example of the waiting time for each of the processes", "worked_example", "text_only"),
        ("Check what you have learned about the scheduling algorithms", "knowledge_check", "text_only"),
        ("Thank you for your attention and your questions", "summary", "thankyou"),
    ])
    assert any("must be written in Vietnamese" in problem for problem in _outline_problems(english, 6, "lecture", "vi"))
    assert not any("written in" in problem for problem in _outline_problems(english, 6, "lecture", "en"))
    slide = {"title": "Round Robin with a 4 ms quantum", "bullets": ["P2 runs first and finishes at the time of 4"],
             "notes": "Using the same data with a quantum of 4 ms, the process P1 runs for 4 ms and then it moves to the back of the queue."}
    assert _off_language_slides([slide], "vi") == [1]


def test_filler_items_are_named_to_the_planner_but_never_the_frame():
    from services.deck.outline_first import _filler_items, _filler_text

    async def _filler_problems(extractor, plan, request):
        return _filler_text(await _filler_items(extractor, plan, request))

    class Judge:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            return json.dumps({"filler": [1, 2, 5, 7]})

    plan = {"outline": [{"index": i, "title": f"S{i}", "purpose": "p"} for i in range(1, 8)]}
    problems = asyncio.run(_filler_problems(Judge(), plan, "Bài giảng về X"))
    assert problems and "items [5]" in problems[0]
    assert asyncio.run(_filler_problems(Judge(), plan, "")) == []


def test_cover_and_closing_labels_are_fixed_and_missing_objectives_are_added():
    from services.deck.outline_first import _normalize_structure, _outline_problems

    plan = _outline([
        ("Nhị thức", "learning_objectives", "intro"), ("Khái niệm", "concept", "text_only"),
        ("Công thức", "concept", "text_only"), ("Ví dụ", "worked_example", "text_only"),
        ("Mở rộng", "concept", "text_only"), ("Tổng kết", "summary", "text_only"),
        ("Kiểm tra", "knowledge_check", "thankyou"),
    ])
    plan["requirement_spec"] = [{"id": "r1", "assigned_slide_indices": [3]}, {"id": "r2", "assigned_slide_indices": [4]}]
    assert any("add a learning_objectives item" in p for p in _outline_problems(plan, 7, "lecture"))
    fixed = _normalize_structure(plan, "lecture")
    titles = [item["title"] for item in fixed["outline"]]
    roles = [item["pedagogical_role"] for item in fixed["outline"]]
    assert titles == ["Nhị thức", "Mục tiêu bài học", "Khái niệm", "Công thức", "Ví dụ", "Tổng kết", "Kiểm tra"]
    assert roles[0] == "concept" and roles[1] == "learning_objectives" and roles[-1] == "summary"
    # "Mở rộng" carried no requirement, so it made room; the requirements still point at the same slides.
    by_id = {r["id"]: r["assigned_slide_indices"] for r in fixed["requirement_spec"]}
    assert by_id == {"r1": [4], "r2": [5]}


def test_an_outline_with_extra_items_is_trimmed_instead_of_discarded():
    from services.deck.outline_first import _fit_count

    plan = _outline([
        ("Cover", "concept", "intro"), ("Goals", "learning_objectives", "text_only"), ("A", "concept", "text_only"),
        ("B", "concept", "text_only"), ("Ex", "worked_example", "text_only"), ("Tips", "concept", "text_only"),
        ("Thanks", "summary", "thankyou"),
    ])
    plan["requirement_spec"] = [{"id": "a", "assigned_slide_indices": [3]}, {"id": "b", "assigned_slide_indices": [4]}]
    fitted = _fit_count(plan, 6, filler=[6])
    assert [item["title"] for item in fitted["outline"]] == ["Cover", "Goals", "A", "B", "Ex", "Thanks"]
    assert _fit_count(plan, 8) is not None and len(_fit_count(plan, 8)["outline"]) == 7  # too few is left alone


def test_a_short_outline_is_padded_instead_of_discarded():
    from services.deck.outline_first import _plan_outline

    short = _outline([
        ("Cover", "concept", "intro"), ("Goals", "learning_objectives", "text_only"), ("A", "concept", "text_only"),
        ("Ex", "worked_example", "text_only"), ("Check", "knowledge_check", "text_only"), ("Thanks", "summary", "thankyou"),
    ])
    short["requirement_spec"] = [{"id": "ex", "assigned_slide_indices": [4]}]

    class Planner:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            if messages[0]["content"].startswith("An outline for a presentation has fewer items"):
                assert json.loads(messages[1]["content"])["new_items_needed"] == 1
                return json.dumps({"items": [{"after": 3, "title": "B", "purpose": "More on A",
                                              "pedagogical_role": "concept"}]})
            return json.dumps(short)  # the planner and its repair both stop one item short

    plan = asyncio.run(_plan_outline(Planner(), [{"role": "user", "content": "x"}], 7, "lecture"))
    assert [item["title"] for item in plan["outline"]] == ["Cover", "Goals", "A", "B", "Ex", "Check", "Thanks"]
    assert plan["requirement_spec"][0]["assigned_slide_indices"] == [5]


def test_an_extra_authored_slide_is_dropped_when_the_rest_match_the_outline():
    from services.deck.outline_first import _align_to_outline

    plan = _outline([("Cover", "concept", "intro"), ("Ý nghĩa", "concept", "text_only"), ("Tổng kết", "summary", "thankyou")])
    deck = {"slides": [{"title": "Cover"}, {"title": "Ý nghĩa nhan đề"}, {"title": "Bối cảnh"}, {"title": "Tổng kết"}]}
    assert [s["title"] for s in _align_to_outline(deck, plan)["slides"]] == ["Cover", "Ý nghĩa nhan đề", "Tổng kết"]
    unmatched = {"slides": [{"title": "X"}, {"title": "Y"}, {"title": "Z"}, {"title": "W"}]}
    assert _align_to_outline(unmatched, plan) is unmatched


def test_checks_and_practice_move_after_what_they_test():
    from services.deck.outline_first import _normalize_structure

    plan = _outline([
        ("Cover", "concept", "intro"), ("Goals", "learning_objectives", "text_only"), ("A", "concept", "text_only"),
        ("Quiz", "knowledge_check", "text_only"), ("B", "concept", "text_only"), ("Drill", "practice", "text_only"),
        ("Ex B", "worked_example", "text_only"), ("Recap", "summary", "text_only"), ("Thanks", "summary", "thankyou"),
    ])
    plan["requirement_spec"] = [{"id": "quiz", "assigned_slide_indices": [4]}, {"id": "ex", "assigned_slide_indices": [7]}]
    fixed = _normalize_structure(plan, "lecture")
    assert [item["title"] for item in fixed["outline"]] == [
        "Cover", "Goals", "A", "B", "Ex B", "Drill", "Quiz", "Recap", "Thanks"]
    by_id = {r["id"]: r["assigned_slide_indices"] for r in fixed["requirement_spec"]}
    assert by_id == {"quiz": [7], "ex": [5]}
    # presentations keep their own order
    assert [item["title"] for item in _normalize_structure(_outline([
        ("Cover", "concept", "intro"), ("Quiz", "knowledge_check", "text_only"), ("A", "concept", "text_only"),
        ("B", "concept", "text_only"), ("Thanks", "summary", "thankyou"),
    ]), "presentation")["outline"]] == ["Cover", "Quiz", "A", "B", "Thanks"]
