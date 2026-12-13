"""Kiểm tra duyệt dàn ý: giữ vai trò slide khi người dùng sửa, giữ tiêu đề đã duyệt, dàn ý phải có bìa và slide kết."""

import asyncio
import json

import pytest

from services.deck.outline_first import _frame_check, _replace_repeated_items, OutlineReady, generate_outline_first_deck, merge_reviewed_outline
from services.deck.outline_first import _closing_own_topic as _real_closing_check
from services.deck.outline_review import approved_outline_for, finish_outline_task


@pytest.fixture(autouse=True)
def _no_separate_closing_check(monkeypatch):
    """Các test này đếm hoặc xếp sẵn từng lời gọi AI của bước lập dàn ý; câu hỏi riêng về slide kết có test riêng."""
    async def _never(*_args, **_kwargs):
        return False
    monkeypatch.setattr("services.deck.outline_first._closing_own_topic", _never)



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
    assert result["reduced_from_slides"] is None

    # A source too thin for the requested count: the outline result says how many slides were asked for.
    asyncio.run(finish_outline_task(queue, "t2", ready, reduced_from=8))
    assert queue.status["t2"]["result"]["reduced_from_slides"] == 8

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

    async def _llm_completion_plain_text(self, messages, **_kwargs):
        if messages[0]["content"].startswith("You check the frame"):
            return json.dumps({"cover_title": "", "teaching_requested": True})
        self.calls += 1
        return json.dumps(_plan())


def test_outline_only_stops_after_planning_without_writing_slides():
    extractor = PlannerOnly()
    with pytest.raises(OutlineReady) as stopped:
        asyncio.run(generate_outline_first_deck(
            extractor, source_text="Định luật Ôm: I = U/R.", user_instruction="Bài giảng định luật Ôm",
            target_slides=5, presentation_mode="lecture", language="vi",
        ))
    assert extractor.calls == 1  # the planner only (besides the frame check), no author call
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
    assert "items [6, 7, 8] are summaries" in problems
    assert "item 9 title contains markup" in problems
    good = _outline([
        ("Cover", "concept", "intro"), ("Goals", "learning_objectives", "text_only"), ("A", "concept", "text_only"),
        ("Ex", "worked_example", "text_only"), ("Check", "knowledge_check", "text_only"),
        ("B", "concept", "text_only"), ("Thanks", "summary", "thankyou"),
    ])
    assert _outline_problems(good, 7, "lecture") == []


def test_frame_mistakes_are_fixed_in_code_without_a_planner_rewrite():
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
            return json.dumps(bad)

    planner = Planner()
    plan = asyncio.run(_plan_outline(planner, [{"role": "user", "content": "x"}], 6, "lecture"))
    # A rewrite to fix the frame made the small model replace teaching items, so code moves the objectives instead.
    assert len(planner.messages) == 1
    assert [item["title"] for item in plan["outline"]] == ["Cover", "Goals", "A", "Ex", "Check", "Lesson summary"]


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
    # The quiz the planner put last became the closing summary, so the lecture had no check left: one is added
    # before the closing slide. "Mở rộng" and "Khái niệm" carried no requirement, so they made room for the
    # objectives and the check; the requirements still point at the same content.
    assert titles == ["Nhị thức", "Mục tiêu bài học", "Công thức", "Ví dụ", "Câu hỏi kiểm tra", "Tổng kết", "Kiểm tra"]
    assert roles[0] == "concept" and roles[1] == "learning_objectives" and roles[-1] == "summary"
    assert roles[4] == "knowledge_check"
    by_id = {r["id"]: r["assigned_slide_indices"] for r in fixed["requirement_spec"]}
    assert by_id == {"r1": [3], "r2": [4]}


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
    assert [item["title"] for item in plan["outline"]] == ["Cover", "Goals", "A", "B", "Ex", "Check", "Lesson summary"]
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


def test_when_every_slide_carries_a_requirement_two_concept_slides_are_merged():
    from services.deck.outline_first import _fit_count

    plan = _outline([
        ("Cover", "concept", "intro"), ("Goals", "learning_objectives", "text_only"), ("Regression", "concept", "text_only"),
        ("MSE", "concept", "text_only"), ("Gradient descent", "concept", "text_only"), ("Worked step", "worked_example", "text_only"),
        ("Quiz", "knowledge_check", "text_only"), ("Thanks", "summary", "thankyou"),
    ])
    plan["requirement_spec"] = [
        {"id": "reg", "assigned_slide_indices": [3]}, {"id": "mse", "assigned_slide_indices": [4]},
        {"id": "gd", "assigned_slide_indices": [5]}, {"id": "ex", "assigned_slide_indices": [6]},
        {"id": "quiz", "assigned_slide_indices": [7]},
    ]
    fitted = _fit_count(plan, 7)
    titles = [item["title"] for item in fitted["outline"]]
    assert len(titles) == 7
    assert titles[:3] == ["Cover", "Goals", "Regression"] and titles[-3:] == ["Worked step", "Quiz", "Thanks"]
    merged = fitted["outline"][3]
    assert merged["title"] == "MSE and gradient descent" and "Gradient descent" in merged["purpose"]
    by_id = {r["id"]: r["assigned_slide_indices"] for r in fitted["requirement_spec"]}
    assert by_id == {"reg": [3], "mse": [4], "gd": [4], "ex": [5], "quiz": [6]}


def test_a_presentation_is_not_given_a_check():
    from services.deck.outline_first import _normalize_structure

    plan = _outline([
        ("Pitch", "concept", "intro"), ("Problem", "concept", "text_only"), ("Solution", "concept", "text_only"),
        ("Market", "concept", "text_only"), ("Team", "concept", "text_only"), ("Thanks", "summary", "thankyou"),
    ])
    fixed = _normalize_structure(plan, "presentation")
    assert "knowledge_check" not in [item["pedagogical_role"] for item in fixed["outline"]]


def test_an_outline_with_loose_role_labels_still_meets_the_slide_count():
    from services.deck.outline_first import _fit_count, _fixed_ends, _valid_outline

    plan = _outline([
        ("Cover", "body", "text_only"), ("Goals", "learning_objectives", "text_only"), ("FCFS", "body", "text_only"),
        ("SJF", "", "text_only"), ("Example", "worked_example", "text_only"), ("Compare", "concept", "text_only"),
        ("Quiz", "knowledge_check", "text_only"), ("Wrap up", "concept", "text_only"),
    ])
    plan["requirement_spec"] = [{"id": "fcfs", "assigned_slide_indices": [3]}, {"id": "sjf", "assigned_slide_indices": [4]}]
    fitted = _fixed_ends(_fit_count(plan, 7))
    assert len(fitted["outline"]) == 7
    assert _valid_outline(fitted, 7, "lecture", require_lecture_roles=False)
    assert fitted["outline"][-1]["pedagogical_role"] == "summary" and fitted["outline"][0]["layout_hint"] == "intro"
    roles = [item["pedagogical_role"] for item in fitted["outline"]]
    assert "worked_example" in roles and "knowledge_check" in roles and "learning_objectives" in roles


def test_a_check_is_added_by_merging_two_examples_when_there_are_no_ordinary_slides_to_spare():
    """Bài RSA trên RTX 4090 (18/11): một slide khái niệm và ba slide ví dụ, nên không có hai slide thường để gộp và
    bài mất slide câu hỏi kiểm tra đề đã xin. Hai ví dụ liền nhau gộp thành một thì bài vẫn có ví dụ và có chỗ cho câu hỏi."""
    from services.deck.outline_first import _normalize_structure

    plan = _outline([
        ("RSA", "concept", "intro"), ("Mục tiêu", "learning_objectives", "text_only"),
        ("Nguyên lý", "concept", "text_only"), ("Chọn p, q", "worked_example", "text_only"),
        ("Cặp khóa", "worked_example", "text_only"), ("Mã hóa và giải mã m = 7", "demonstration", "text_only"),
        ("Tổng kết", "summary", "thankyou"),
    ])
    plan["requirement_spec"] = [
        {"id": "theory", "assigned_slide_indices": [3]}, {"id": "n_phi", "assigned_slide_indices": [4]},
        {"id": "keys", "assigned_slide_indices": [5]}, {"id": "encrypt", "assigned_slide_indices": [6]},
    ]
    fixed = _normalize_structure(plan, "lecture")
    roles = [item["pedagogical_role"] for item in fixed["outline"]]
    assert len(roles) == 7 and "knowledge_check" in roles
    assert "worked_example" in roles and "demonstration" in roles and "learning_objectives" in roles
    by_id = {r["id"]: r["assigned_slide_indices"] for r in fixed["requirement_spec"]}
    assert by_id["n_phi"] == by_id["keys"]            # the two examples now share one slide
    assert "Cặp khóa" in fixed["outline"][by_id["n_phi"][0] - 1]["purpose"]


def _framed_plan(roles):
    outline = [{"index": i, "title": t, "purpose": "p", "pedagogical_role": r, "layout_hint": "text_only"}
               for i, (t, r) in enumerate(roles, start=1)]
    outline[0]["layout_hint"] = "intro"
    outline[-1]["layout_hint"] = "thankyou"
    return {"deck_title": outline[0]["title"], "requirement_spec": [], "outline": outline}


class FramePlanner:
    """Planner trả về `plans` lần lượt; câu hỏi kiểm khung được trả lời bằng `frame`."""

    def __init__(self, plans, frame):
        self.plans, self.frame, self.messages = list(plans), frame, []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        if messages[0]["content"].startswith("You check the frame"):
            return json.dumps(self.frame, ensure_ascii=False)
        self.messages.append(messages)
        return json.dumps(self.plans.pop(0) if len(self.plans) > 1 else self.plans[0], ensure_ascii=False)


def test_the_cover_is_built_in_code_so_the_first_part_stays_a_body_slide():
    from services.deck.outline_first import _plan_outline

    body_only = _framed_plan([("Thực trạng rác thải nhựa", "concept"), ("Giải pháp", "concept"),
                              ("Kết luận", "summary")])
    body_only["deck_title"] = "Giảm rác nhựa"
    for item in body_only["outline"]:
        item["layout_hint"] = "text_only"
    planner = FramePlanner([body_only], {"cover_title": "Kế hoạch giảm rác thải nhựa tại căng tin",
                                         "teaching_requested": False})
    plan = asyncio.run(_plan_outline(planner, [{"role": "user", "content": "x"}], 4, "presentation",
                                     language="vi", request="Đề xuất giảm rác thải nhựa, nêu thực trạng"))
    assert len(planner.messages) == 1  # nothing to repair
    titles = [item["title"] for item in plan["outline"]]
    assert titles == ["Kế hoạch giảm rác thải nhựa tại căng tin", "Thực trạng rác thải nhựa", "Giải pháp", "Kết luận"]
    assert plan["deck_title"] == titles[0]
    assert plan["outline"][0]["layout_hint"] == "intro" and plan["outline"][0]["purpose"].startswith("Trang bìa")
    assert [item["index"] for item in plan["outline"]] == [1, 2, 3, 4]


def test_a_planner_that_still_plans_its_own_cover_keeps_it():
    from services.deck.outline_first import _with_cover

    plan = _framed_plan([("Giảm rác nhựa", "concept"), ("Thực trạng", "concept"), ("Kết luận", "summary")])
    assert _with_cover(plan, "vi") is plan


def test_unrequested_lesson_roles_become_content_only_in_a_presentation():
    from services.deck.outline_first import _plan_outline

    roles = [("Ứng dụng chi tiêu", "concept"), ("Vấn đề", "concept"), ("Cách hoạt động", "worked_example"),
             ("Demo", "demonstration"), ("Lợi ích", "concept"), ("Tổng kết", "summary")]
    frame = {"cover_title": "Ứng dụng chi tiêu", "teaching_requested": False}
    plan = asyncio.run(_plan_outline(FramePlanner([_framed_plan(roles)], frame), [{"role": "user", "content": "x"}],
                                     6, "presentation", language="vi", request="Giới thiệu ứng dụng"))
    assert [item["pedagogical_role"] for item in plan["outline"]] == ["concept"] * 5 + ["summary"]

    asked = dict(frame, teaching_requested=True)
    plan = asyncio.run(_plan_outline(FramePlanner([_framed_plan(roles)], asked), [{"role": "user", "content": "x"}],
                                     6, "presentation", language="vi", request="Giới thiệu ứng dụng, có demo"))
    assert plan["outline"][2]["pedagogical_role"] == "worked_example"


def test_an_unusable_cover_title_leaves_the_cover_alone():
    from services.deck.outline_first import _frame_check

    plan = _framed_plan([("A", "concept"), ("B", "concept"), ("C", "summary")])
    for title in ("", "**Kế hoạch** giảm rác", "x" * 200):
        planner = FramePlanner([None], {"cover_title": title, "teaching_requested": False})
        frame = asyncio.run(_frame_check(planner, plan, "Đề xuất giảm rác thải nhựa", "vi"))
        assert frame["cover_title"] == ""
        assert frame["teaching_requested"] is False
    # Without a request there is nothing to judge the frame against, so no call is made.
    assert asyncio.run(_frame_check(None, plan, "  ", "vi"))["teaching_requested"] is True


def test_a_typed_request_reaches_the_outline_checks_without_an_instruction():
    roles = [("Ứng dụng", "concept"), ("Vấn đề", "concept"), ("Demo", "demonstration"), ("Tổng kết", "summary")]
    planner = FramePlanner([_framed_plan(roles)], {"cover_title": "Ứng dụng",
                                                   "teaching_requested": False})
    planner._outline_only = True
    with pytest.raises(OutlineReady) as stopped:
        asyncio.run(generate_outline_first_deck(
            planner, source_text="Bản nháp do AI viết từ đề.", user_instruction="", request="Giới thiệu ứng dụng",
            target_slides=4, presentation_mode="presentation", language="vi",
        ))
    assert stopped.value.plan["outline"][2]["pedagogical_role"] == "concept"


def test_missing_and_misordered_parts_are_sent_back_only_for_a_presentation():
    from services.deck.outline_first import _frame_problems

    plan = _framed_plan([("Bìa", "concept"), ("Giải pháp", "concept"), ("Tổng kết", "summary")])
    frame = {"cover_title": "", "teaching_requested": False,
             "missing_parts": ["Thực trạng", "Các bước thực hiện"], "parts_out_of_order": True}
    problems = _frame_problems(plan, frame, "presentation")
    assert "Thực trạng; Các bước thực hiện" in problems[0]
    assert "order the request gives" in problems[1]
    assert _frame_problems(plan, frame, "lecture") == []


def test_the_planner_reads_the_typed_request_when_there_is_no_instruction():
    planner = FramePlanner([_framed_plan([("A", "concept"), ("B", "concept"), ("C", "summary")])],
                           {"cover_title": "A", "teaching_requested": False})
    planner._outline_only = True
    with pytest.raises(OutlineReady):
        asyncio.run(generate_outline_first_deck(
            planner, source_text="Bản nháp.", user_instruction="", request="Đề xuất X\n\nMục đích: đề xuất kế hoạch",
            target_slides=3, presentation_mode="presentation", language="vi",
        ))
    assert json.loads(planner.messages[0][1]["content"])["user_instruction"].endswith("Mục đích: đề xuất kế hoạch")


def test_filler_repair_suggests_lesson_material_only_for_a_lecture():
    from services.deck.outline_first import _filler_text

    assert "worked example" in _filler_text([4], "lecture")[0]
    presentation = _filler_text([4], "presentation")[0]
    assert "worked example" not in presentation and "practice" not in presentation


def test_a_closing_that_only_thanks_is_sent_back():
    from services.deck.outline_first import _frame_problems

    plan = _framed_plan([("Bìa", "concept"), ("Kết quả", "concept"), ("Kết luận", "summary"), ("Cảm ơn", "summary")])
    problems = _frame_problems(plan, {"empty_closing": True}, "lecture")
    assert problems and problems[0].startswith("item 4 only thanks the audience")


def test_a_closing_with_a_topic_of_its_own_is_sent_back_in_every_mode():
    """Vòng tuần hoàn nước 13/12: slide kết "Cách tiết kiệm nước và câu hỏi kiểm tra" dạy một chủ đề người dùng yêu
    cầu, nên bài không có phần kết và chủ đề đó không có slide riêng."""
    from services.deck.outline_first import _frame_problems

    plan = _framed_plan([("Bìa", "concept"), ("Bay hơi", "concept"), ("Ngưng tụ", "concept"),
                         ("Tiết kiệm nước và câu hỏi", "summary")])
    for mode in ("lecture", "presentation"):
        problems = _frame_problems(plan, {"closing_own_topic": True}, mode)
        assert problems and problems[0].startswith("item 4 presents a topic of its own")
    assert _frame_problems(plan, {"closing_own_topic": False}, "lecture") == []


def test_a_frame_item_never_takes_the_place_of_requested_content():
    """Bài lịch sử 8 slide (12/12): để có chỗ cho mục tiêu, ví dụ và câu hỏi do khung thêm, code đã gộp các slide dạy
    và một slide phải gánh bốn chủ đề người dùng yêu cầu. Thiếu chỗ thì mục khung không được thêm."""
    from services.deck.outline_first import _normalize_structure

    plan = _outline([
        ("CMT8", "concept", "intro"), ("Bối cảnh", "concept", "text_only"), ("Thời cơ", "concept", "text_only"),
        ("Hà Nội", "concept", "text_only"), ("Huế và Sài Gòn", "concept", "text_only"),
        ("Ý nghĩa", "concept", "text_only"), ("Tổng kết", "summary", "thankyou"),
    ])
    plan["requirement_spec"] = [{"id": t, "assigned_slide_indices": [i]} for i, t in enumerate("abcde", start=2)]
    fixed = _normalize_structure(plan, "lecture")
    assert [item["title"] for item in fixed["outline"]][:-1] == ["CMT8", "Bối cảnh", "Thời cơ", "Hà Nội",
                                                                 "Huế và Sài Gòn", "Ý nghĩa"]


def test_frame_items_take_slides_that_carry_no_requirement():
    from services.deck.outline_first import _normalize_structure

    plan = _outline([
        ("Lập lịch CPU", "concept", "intro"), ("Tổng quan", "concept", "text_only"), ("FCFS", "concept", "text_only"),
        ("SJF", "concept", "text_only"), ("Nói thêm", "concept", "text_only"), ("Tổng kết", "summary", "thankyou"),
    ])
    plan["requirement_spec"] = [{"id": "fcfs", "assigned_slide_indices": [3]}, {"id": "sjf", "assigned_slide_indices": [4]}]
    fixed = _normalize_structure(plan, "lecture")
    titles = [item["title"] for item in fixed["outline"]]
    assert len(titles) == 6 and titles[1] == "Mục tiêu bài học" and "FCFS" in titles and "SJF" in titles
    by_id = {r["id"]: r["assigned_slide_indices"] for r in fixed["requirement_spec"]}
    assert fixed["outline"][by_id["fcfs"][0] - 1]["title"] == "FCFS"
    assert fixed["outline"][by_id["sjf"][0] - 1]["title"] == "SJF"


def test_review_questions_planned_last_stay_a_check_when_the_closing_is_added():
    from services.deck.outline_first import _closing_in_code, _fixed_ends

    plan = _fixed_ends(_outline([
        ("CMT8", "concept", "intro"), ("Tổng quan", "concept", "text_only"), ("Bối cảnh", "concept", "text_only"),
        ("Diễn biến", "concept", "text_only"), ("Câu hỏi ôn tập", "knowledge_check", "text_only"),
    ]))
    plan["requirement_spec"] = [{"id": "a", "assigned_slide_indices": [3]}, {"id": "b", "assigned_slide_indices": [4]}]
    fixed = _closing_in_code(plan, "lecture")
    roles = {item["title"]: item["pedagogical_role"] for item in fixed["outline"]}
    assert roles.get("Câu hỏi ôn tập") == "knowledge_check" and fixed["outline"][-1]["pedagogical_role"] == "summary"


def test_a_planned_closing_that_is_the_only_slide_of_a_requirement_keeps_its_content():
    """Bài kinh tế (12/12): planner viết slide cuối "Tổng kết và Kiểm tra kiến thức" cho yêu cầu câu hỏi kiểm tra;
    đổi nó thành slide tổng kết chung chung làm mất câu hỏi người dùng đã xin."""
    from services.deck.outline_first import _closing_in_code

    plan = _outline([
        ("Cung cầu", "concept", "intro"), ("Luật cầu", "concept", "text_only"), ("Luật cung", "concept", "text_only"),
        ("Cân bằng", "worked_example", "text_only"), ("Tổng kết và Kiểm tra kiến thức", "summary", "thankyou"),
    ])
    plan["requirement_spec"] = [{"id": "quiz", "assigned_slide_indices": [5]}, {"id": "law", "assigned_slide_indices": [2]}]
    assert _closing_in_code(plan, "lecture")["outline"][-1]["title"] == "Tổng kết và Kiểm tra kiến thức"
    plan["requirement_spec"] = [{"id": "law", "assigned_slide_indices": [2]}]
    assert _closing_in_code(plan, "lecture")["outline"][-1]["title"] == "Tổng kết bài học"


def test_merged_titles_with_the_same_label_share_it():
    from services.deck.outline_first import _merged_title

    assert _merged_title("Worked example: Guessing game", "Worked example: Student grades") == \
        "Worked example: Guessing game and Student grades"
    assert _merged_title("Luật cầu", "Luật cung") == "Luật cầu và luật cung"


def test_a_request_that_lists_its_parts_gets_no_default_lesson_frame():
    """Đề đã kê đủ các phần của bài thì khung mặc định (mục tiêu, ví dụ, câu hỏi) không chèn thêm gì."""
    from services.deck.outline_first import _normalize_structure

    def plan():
        return _outline([
            ("CMT8", "concept", "intro"), ("Bối cảnh", "concept", "text_only"), ("Thời cơ", "concept", "text_only"),
            ("Hà Nội", "concept", "text_only"), ("Huế và Sài Gòn", "concept", "text_only"),
            ("Ý nghĩa", "concept", "text_only"), ("Tổng kết", "summary", "thankyou"),
        ])

    assert len(_normalize_structure(plan(), "lecture")["outline"]) == 7
    kept = _normalize_structure(plan(), "lecture", keep_request_structure=True)["outline"]
    # The closing keeps its role; code only names it. Nothing else is added or changed.
    assert [item["title"] for item in kept][:-1] == ["CMT8", "Bối cảnh", "Thời cơ", "Hà Nội", "Huế và Sài Gòn", "Ý nghĩa"]
    assert kept[-1]["pedagogical_role"] == "summary"
    assert not any(item["pedagogical_role"] in {"learning_objectives", "worked_example", "knowledge_check"} for item in kept)


def test_the_frame_check_reads_whether_the_request_lists_its_parts():
    import asyncio
    from services.deck.outline_first import _frame_check

    class Judge:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            return '{"cover_title": "", "teaching_requested": true, "parts_listed": true}'

    plan = {"deck_title": "X", "outline": [{"title": t, "purpose": "p"} for t in ("a", "b", "c", "d")]}
    assert asyncio.run(_frame_check(Judge(), plan, "bài về A, B, C", "vi"))["parts_listed"] is True


def test_merged_titles_that_already_hold_a_conjunction_use_a_comma():
    from services.deck.outline_first import _merged_title

    assert _merged_title("Công thức nghiệm và cách áp dụng", "Hệ thức Vi-ét và ý nghĩa") == \
        "Công thức nghiệm và cách áp dụng, hệ thức Vi-ét và ý nghĩa"


def test_an_extra_slide_is_dropped_even_when_the_model_retitled_the_slides():
    """Bài khí hậu 12/12: 11 slide cho dàn ý 10 mục, tiêu đề bị đổi nên không ghép theo tên được, cả bài bị huỷ."""
    from services.deck.outline_first import _align_to_outline

    outline = [
        {"title": "Biến đổi khí hậu", "purpose": "Bìa"},
        {"title": "Hiệu ứng nhà kính", "purpose": "Cơ chế giữ nhiệt của khí nhà kính"},
        {"title": "Nồng độ CO2 tăng", "purpose": "Số liệu CO2 từ Mauna Loa qua các năm"},
        {"title": "Tác động", "purpose": "Mực nước biển dâng và thời tiết cực đoan"},
        {"title": "Tổng kết", "purpose": "Tóm tắt các ý chính"},
    ]
    slides = [
        {"title": "Khí hậu đang thay đổi", "bullets": ["Bài học về biến đổi khí hậu"]},
        {"title": "Vì sao Trái Đất giữ được nhiệt", "bullets": ["Khí nhà kính giữ nhiệt, cơ chế hiệu ứng nhà kính"]},
        {"title": "Một ví dụ mở đầu", "bullets": ["Bạn đã bao giờ thấy trời nóng bất thường?"]},
        {"title": "CO2 trong khí quyển", "bullets": ["Số liệu CO2 ở Mauna Loa tăng qua các năm"]},
        {"title": "Hậu quả", "bullets": ["Mực nước biển dâng, thời tiết cực đoan hơn"]},
        {"title": "Những điều cần nhớ", "bullets": ["Tóm tắt các ý chính của bài"]},
    ]
    aligned = _align_to_outline({"slides": slides}, {"outline": outline})
    assert [s["title"] for s in aligned["slides"]] == [
        "Khí hậu đang thay đổi", "Vì sao Trái Đất giữ được nhiệt", "CO2 trong khí quyển", "Hậu quả", "Những điều cần nhớ"]


def test_extra_summary_items_left_after_repair_are_replaced_with_content_items():
    from services.deck.outline_first import _replace_extra_summaries

    def item(n, title, role, layout="text_only"):
        return {"index": n, "title": title, "purpose": title, "pedagogical_role": role, "layout_hint": layout}

    plan = {"requirement_spec": [{"id": "r1", "description": "Nhiệt động học", "assigned_slide_indices": [3]}],
            "outline": [item(1, "Vật lý 1", "concept", "intro"), item(2, "Mục tiêu", "learning_objectives"),
                        item(3, "Nguyên lý I", "concept"), item(4, "Nguyên lý II", "concept"),
                        item(5, "Tổng kết chương", "summary"), item(6, "Tổng kết định luật", "summary"),
                        item(7, "Tổng kết toàn bài", "summary"), item(8, "Kết thúc", "summary", "thankyou")]}

    class Extractor:
        async def _llm_completion_plain_text(self, messages, **_kwargs):
            asked = json.loads(messages[-1]["content"])["new_items_needed"]
            return json.dumps({"items": [{"after": 4, "title": f"Chu trình Carnot {n}", "purpose": "Hiệu suất",
                                          "pedagogical_role": "concept"} for n in range(asked)]})

    result = asyncio.run(_replace_extra_summaries(Extractor(), plan, 8, "Bài giảng Vật lý 1"))
    roles = [entry["pedagogical_role"] for entry in result["outline"]]
    assert len(result["outline"]) == 8
    assert roles.count("summary") == 1  # the closing is the only summary
    assert result["outline"][-1]["title"] == "Kết thúc"
    assert result["requirement_spec"][0]["assigned_slide_indices"] == [3]


def test_the_closing_check_asks_one_question_about_the_last_item_only():
    seen = []

    class Extractor:
        async def _llm_completion_plain_text(self, messages, **_kwargs):
            seen.append(json.loads(messages[-1]["content"]))
            return json.dumps({"closing_own_topic": True})

    items = [{"index": n, "title": f"Chủ đề {n}", "purpose": "p"} for n in range(1, 5)]
    items.append({"index": 5, "title": "Cơ sở và số chiều", "purpose": "p"})
    assert asyncio.run(_real_closing_check(Extractor(), items, "vi")) is True
    assert len(seen) == 1 and seen[0]["last_item"]["title"] == "Cơ sở và số chiều"
    assert [item["index"] for item in seen[0]["earlier_items"]] == [1, 2, 3, 4]
    # A deck too short to have a body gets no question.
    assert asyncio.run(_real_closing_check(Extractor(), items[:3], "vi")) is False


def test_reviewed_outline_of_the_top_plan_keeps_all_its_slides():
    """Dàn ý 50 mục (gói Ultra) duyệt trên web phải còn đủ 50 mục, không bị cắt về 40 như trước."""
    outline = [{"index": n, "title": f"Mục {n}", "purpose": f"Nội dung {n}", "pedagogical_role": "concept",
                "layout_hint": "text_only", "required_components": []} for n in range(1, 51)]
    reviewed = [{"source_index": n, "title": f"Mục {n + 1}", "purpose": f"Nội dung {n + 1}"} for n in range(50)]
    merged = merge_reviewed_outline({"outline": outline, "requirement_spec": []}, reviewed)
    assert len(merged["outline"]) == 50


def test_cover_title_copied_from_a_body_slide_is_not_used():
    """Model có lúc lấy tên mục đầu làm tên bìa, ra hai slide liền nhau cùng tên."""
    class _Model:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            return json.dumps({"cover_title": "Why it matters"})

    plan = {"deck_title": "Observability", "outline": [
        {"title": "Observability", "purpose": "cover"}, {"title": "Why it matters", "purpose": "a"},
        {"title": "Metrics", "purpose": "b"}]}
    answer = asyncio.run(_frame_check(_Model(), plan, "Introduce observability", "en"))
    assert answer["cover_title"] == ""


def test_repeated_outline_items_are_replaced_with_new_ones():
    """Bài dài: model chép lại mục cho đủ số slide; bản chép được thay bằng mục mới, mục đầu giữ nguyên."""
    class _Model:
        def __init__(self):
            self.calls = 0

        async def _llm_completion_plain_text(self, messages, **kwargs):
            self.calls += 1
            need = json.loads(messages[1]["content"])["new_items_needed"]
            return json.dumps({"items": [{"after": 3, "title": f"New {self.calls}-{n}", "purpose": "p",
                                          "pedagogical_role": "concept"} for n in range(need)]})

    titles = ["Cover", "Arrays", "Quiz", "Quiz", "Quiz", "Stacks", "Wrap up"]
    plan = {"outline": [{"index": n, "title": t, "purpose": "p", "pedagogical_role": "concept"}
                        for n, t in enumerate(titles, start=1)], "requirement_spec": []}
    out = asyncio.run(_replace_repeated_items(_Model(), plan, 7, "Teach data structures"))
    result = [item["title"] for item in out["outline"]]
    assert len(result) == 7 and len(set(result)) == 7
    assert result.count("Quiz") == 1 and result[0] == "Cover" and result[-1] == "Wrap up"


def test_a_long_deck_shares_its_slides_among_the_requests_topics():
    from services.deck.outline_first import _share_slides, _topic_budget

    assert _share_slides([1, 2, 3], 12) == [2, 4, 6]
    assert sum(_share_slides([3, 1, 1, 1, 2, 2, 1, 3, 3, 2, 2], 47)) == 47

    class Extractor:
        async def _llm_completion_plain_text(self, messages, **_kwargs):
            return json.dumps({"topics": [{"title": "Lớp", "weight": 2}, {"title": "Kế thừa", "weight": 3},
                                          {"title": "Đa luồng", "weight": 3}]})

    budget = asyncio.run(_topic_budget(Extractor(), "Bài giảng 20 slide về Java", "", 20, "lecture"))
    assert [b["items"] for b in budget] == ["3-6", "7-13", "14-19"]
    assert asyncio.run(_topic_budget(Extractor(), "Bài giảng 10 slide", "", 10, "lecture")) == []
