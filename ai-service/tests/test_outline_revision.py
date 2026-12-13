"""Kiểm tra AI sửa dàn ý: dàn ý mới qua đúng các bước kiểm tra cấu trúc, được lưu lại cho bước viết bài, và dàn
ý cũ được giữ nguyên khi AI không trả được dàn ý hợp lệ."""

import asyncio
import json

import pytest

from services.deck.outline_revision import MAX_REVISIONS, OutlineTooLong, RevisionLimitReached, revise_outline_task


def _item(index, title, role="concept", layout="text_only"):
    return {"index": index, "title": title, "purpose": f"Nội dung: {title}", "pedagogical_role": role,
            "layout_hint": layout, "required_components": []}


def _plan():
    return {
        "deck_title": "Định luật Ôm",
        "requirement_spec": [{"id": "r1", "description": "Phát biểu định luật", "assigned_slide_indices": [2]}],
        "outline": [
            _item(1, "Định luật Ôm", layout="intro"),
            _item(2, "Nội dung định luật"),
            _item(3, "Ứng dụng"),
            _item(4, "Tổng kết", role="summary", layout="thankyou"),
        ],
    }


class _Queue:
    def __init__(self, context):
        self.saved = {"task-1": context} if context else {}

    async def load_outline_context(self, task_id):
        return self.saved.get(task_id)

    async def save_outline_context(self, task_id, context):
        self.saved[task_id] = context


class _Extractor:
    """Trả lần lượt các câu trả lời đã chuẩn bị, ghi lại các lời gọi."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        self.calls.append(messages)
        return self.replies.pop(0)


def _context():
    return {"plan": _plan(), "presentation_mode": "presentation", "language": "vi", "source": "",
            "user_instruction": "Bài thuyết trình về định luật Ôm"}


def _view(plan):
    return json.dumps([{"source_index": i, "title": item["title"], "purpose": item["purpose"]}
                       for i, item in enumerate(plan["outline"])], ensure_ascii=False)


def _run(queue, extractor, instruction="Thêm một slide ví dụ mạch đèn LED trước phần tổng kết", max_slides=20):
    return asyncio.run(revise_outline_task(queue, extractor, "task-1", _view(_plan()), instruction, max_slides=max_slides))


def test_the_revised_outline_is_returned_and_saved_for_writing():
    revised = _plan()
    revised["outline"].insert(3, _item(4, "Ví dụ: mạch đèn LED", role="worked_example"))
    queue, extractor = _Queue(_context()), _Extractor(json.dumps(revised, ensure_ascii=False))
    result = _run(queue, extractor)
    assert [item["title"] for item in result["outline"]] == [
        "Định luật Ôm", "Nội dung định luật", "Ứng dụng", "Ví dụ: mạch đèn LED", "Tổng kết",
    ]
    assert [item["source_index"] for item in result["outline"]] == [0, 1, 2, 3, 4]
    saved = queue.saved["task-1"]["plan"]["outline"]
    assert [item["index"] for item in saved] == [1, 2, 3, 4, 5]
    assert saved[0]["layout_hint"] == "intro" and saved[-1]["pedagogical_role"] == "summary"
    # The request and the outline the user is looking at both reach the model.
    payload = json.loads(extractor.calls[0][1]["content"])
    assert payload["change_request"].startswith("Thêm một slide")
    assert len(payload["current_outline"]["outline"]) == 4


def test_a_broken_reply_is_sent_back_once_with_its_problems():
    broken = _plan()
    broken["outline"][-1] = _item(4, "Câu hỏi thêm", role="concept")  # no closing slide
    queue, extractor = _Queue(_context()), _Extractor(json.dumps(broken, ensure_ascii=False),
                                                      json.dumps(_plan(), ensure_ascii=False))
    result = _run(queue, extractor)
    assert len(extractor.calls) == 2
    assert "problems" in extractor.calls[1][-1]["content"]
    assert result["outline"][-1]["title"] == "Tổng kết"


def test_the_saved_outline_stays_when_the_model_cannot_return_a_valid_one():
    queue, extractor = _Queue(_context()), _Extractor("không phải JSON", "vẫn không phải JSON")
    with pytest.raises(ValueError):
        _run(queue, extractor)
    assert queue.saved["task-1"]["plan"] == _plan()


def test_an_expired_outline_cannot_be_revised():
    with pytest.raises(LookupError):
        _run(_Queue(None), _Extractor())


def _long_plan():
    long_plan = _plan()
    long_plan["outline"][2:3] = [_item(3 + k, f"Mục {k}") for k in range(6)]
    return long_plan


def test_an_outline_over_the_plan_limit_is_sent_back_not_cut():
    # No slide is dropped by the system: the model is told the limit and makes the change within it.
    queue, extractor = _Queue(_context()), _Extractor(json.dumps(_long_plan(), ensure_ascii=False),
                                                      json.dumps(_plan(), ensure_ascii=False))
    result = _run(queue, extractor, "Chia phần ứng dụng thành nhiều slide", max_slides=6)
    assert len(extractor.calls) == 2
    assert "at most 6" in extractor.calls[1][-1]["content"]
    assert len(result["outline"]) == 4


def test_an_outline_still_over_the_limit_is_refused_and_the_old_one_kept():
    reply = json.dumps(_long_plan(), ensure_ascii=False)
    queue, extractor = _Queue(_context()), _Extractor(reply, reply)
    with pytest.raises(OutlineTooLong) as error:
        _run(queue, extractor, "Chia phần ứng dụng thành nhiều slide", max_slides=6)
    assert error.value.max_slides == 6
    assert queue.saved["task-1"]["plan"] == _plan()


def test_an_outline_can_be_revised_only_a_limited_number_of_times():
    queue = _Queue(_context())
    reply = json.dumps(_plan(), ensure_ascii=False)
    for left in range(MAX_REVISIONS - 1, -1, -1):
        assert _run(queue, _Extractor(reply))["revisions_left"] == left
    extractor = _Extractor(reply)
    with pytest.raises(RevisionLimitReached):
        _run(queue, extractor)
    assert extractor.calls == []  # the model is not called once the limit is reached


def test_a_failed_revision_still_counts():
    queue = _Queue(_context())
    with pytest.raises(ValueError):
        _run(queue, _Extractor("không phải JSON", "vẫn không phải JSON"))
    assert queue.saved["task-1"]["revisions"] == 1


def test_a_revision_does_not_add_or_drop_slides_the_request_does_not_concern():
    # A lecture the user approved without an objectives slide: adding one exercise must not bring the objectives
    # slide back, and must not drop another slide to make room for it (seen on the live system).
    lecture = _plan()
    lecture["outline"][2] = _item(3, "Bài tập thực hành tại lớp", role="practice")
    context = {**_context(), "plan": lecture, "presentation_mode": "lecture"}
    revised = json.loads(json.dumps(lecture))
    revised["outline"].insert(3, _item(4, "Bài tập: mạch nối tiếp", role="practice"))
    queue, extractor = _Queue(context), _Extractor(json.dumps(revised, ensure_ascii=False))
    shown = json.dumps([{"source_index": i, "title": item["title"], "purpose": item["purpose"]}
                        for i, item in enumerate(lecture["outline"])], ensure_ascii=False)
    result = asyncio.run(revise_outline_task(queue, extractor, "task-1", shown, "Thêm một bài tập về mạch nối tiếp",
                                             max_slides=20))
    assert len(extractor.calls) == 1  # no repair round for teaching-composition rules
    assert [item["title"] for item in result["outline"]] == [
        "Định luật Ôm", "Nội dung định luật", "Bài tập thực hành tại lớp", "Bài tập: mạch nối tiếp", "Tổng kết",
    ]


def test_slide_added_after_the_closing_slide_is_moved_before_it():
    """"Add a quiz at the end": the model puts it after the closing slide; the closing slide goes back to the end."""
    plan = _plan()
    quiz = _item(5, "Câu hỏi kiểm tra", role="practice")
    plan["outline"].append(quiz)
    plan["requirement_spec"].append({"id": "r2", "description": "Câu hỏi", "assigned_slide_indices": [5]})
    queue = _Queue(_context())
    result = asyncio.run(revise_outline_task(queue, _Extractor(json.dumps(plan, ensure_ascii=False)), "task-1",
                                             _view(_plan()), "Thêm slide câu hỏi kiểm tra ở cuối", max_slides=10))
    titles = [item["title"] for item in queue.saved["task-1"]["plan"]["outline"]]
    assert titles == ["Định luật Ôm", "Nội dung định luật", "Ứng dụng", "Câu hỏi kiểm tra", "Tổng kết"]
    assert queue.saved["task-1"]["plan"]["requirement_spec"][1]["assigned_slide_indices"] == [4]
    assert result["outline"]
