"""Kết quả tính toán trên slide được kiểm bằng chương trình chạy thật, không bằng lời giải của mô hình."""

import asyncio
import json

from services.quality.deck_review import review_deck

WAITS = "```python\nwaits = [0, 24, 27]\nprint('FCFS average wait =', sum(waits) / len(waits))\n```"


class Model:
    """Plays every role in the review; the program it writes is real Python that the sandbox runs."""

    def __init__(self, program=WAITS, edits=None):
        self.program = program
        self.edits = edits or []
        self.applied_payloads = []
        self.solved = 0

    async def _llm_completion_plain_text(self, messages, **_):
        system = messages[0]["content"]
        if system.startswith("Find every result"):
            return json.dumps({"items": [{"index": 1, "problem": "P1, P2, P3 đến lúc 0, chạy 24, 3, 3 ms theo FCFS. "
                                                                  "Tính thời gian chờ trung bình."}]})
        if system.startswith("Write a short Python 3 program"):
            return self.program
        if system.startswith("Each problem below comes with its result worked out by running a program"):
            self.applied_payloads.append(json.loads(messages[1]["content"]))
            return "So sánh.\n```json\n" + json.dumps({"edits": self.edits}) + "\n```"
        if system.startswith("Solve the problem"):
            self.solved += 1
            return "RESULT: 17"
        if system.startswith("Each problem below was solved once"):
            return json.dumps({"differs": []})
        return "Không có lỗi.\n```json\n{\"edits\": []}\n```"


def _deck(result_bullet):
    return {"slides": [
        {"title": "Lập lịch CPU", "layout": "intro", "bullets": ["Hệ điều hành"], "notes": ""},
        {"title": "Ví dụ FCFS", "layout": "text_only", "pedagogical_role": "worked_example",
         "bullets": ["P1=24 ms, P2=3 ms, P3=3 ms, cùng đến lúc 0", result_bullet], "notes": "Tính lần lượt."},
    ]}


def test_a_wrong_result_is_corrected_with_the_result_the_program_printed():
    model = Model(edits=[{"index": 1, "field": "bullets", "quote": "10 ms", "replacement": "17 ms",
                          "reason": "computed average is 17"}])
    result = asyncio.run(review_deck(model, _deck("Thời gian chờ trung bình FCFS: 10 ms")))
    assert model.applied_payloads[0]["problems"][0]["computed_result"] == "FCFS average wait = 17.0"
    assert result["slides"][1]["bullets"][1] == "Thời gian chờ trung bình FCFS: 17 ms"
    assert model.solved == 0      # the program settled it; the model was not asked to solve


def test_a_result_the_slide_leaves_out_is_added():
    model = Model(edits=[{"index": 1, "field": "bullets", "quote": "Tính thời gian chờ trung bình FCFS",
                          "replacement": "Thời gian chờ trung bình FCFS = (0 + 24 + 27)/3 = 17 ms", "reason": "missing"}])
    result = asyncio.run(review_deck(model, _deck("Tính thời gian chờ trung bình FCFS")))
    assert "17 ms" in result["slides"][1]["bullets"][1]


def test_a_problem_no_python_program_can_run_falls_back_to_solving_it_twice():
    java = "```java\nclass A { public static void main(String[] a) { System.out.println(17); } }\n```"
    model = Model(program=java)
    asyncio.run(review_deck(model, _deck("Thời gian chờ trung bình FCFS: 17 ms")))
    assert model.applied_payloads == []
    assert model.solved == 1
