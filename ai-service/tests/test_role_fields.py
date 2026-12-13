"""Slide ví dụ luôn có kết quả, slide câu hỏi luôn có đáp án: code kiểm các trường bắt buộc theo vai trò, hỏi bổ sung
riêng slide còn thiếu, rồi đưa kết quả lên slide và đáp án vào ghi chú."""

import asyncio
import json

from services.deck.outline_first import _fill_role_fields, _role_field_problems, _show_role_fields


def _deck():
    return {"slides": [
        {"title": "Lập lịch CPU", "pedagogical_role": "concept", "bullets": ["Hệ điều hành"], "notes": ""},
        {"title": "Ví dụ FCFS", "pedagogical_role": "worked_example",
         "bullets": ["P1=24, P2=3, P3=3 ms, cùng đến lúc 0", "Tính thời gian chờ trung bình"], "notes": "Xét lần lượt."},
        {"title": "Câu hỏi", "pedagogical_role": "knowledge_check",
         "bullets": ["Câu 1: SJF chạy tiến trình nào trước?", "Câu 2: Thời gian chờ trung bình của SJF?"],
         "notes": "Các em suy nghĩ."},
        {"title": "Tổng kết", "pedagogical_role": "summary", "bullets": ["FCFS và SJF"], "notes": "n"},
    ]}


class NoneShown:
    """The AI finds no result already stated in other words."""
    async def _llm_completion_plain_text(self, messages, **_):
        return json.dumps({"shown": []})


def show(deck, language, model=None):
    asyncio.run(_show_role_fields(model or NoneShown(), deck, language))


class Filler:
    def __init__(self):
        self.asked = []

    async def _llm_completion_plain_text(self, messages, **_):
        slide = json.loads(messages[1]["content"])
        self.asked.append(slide["title"])
        if slide["pedagogical_role"] == "worked_example":
            return json.dumps({"result": "thời gian chờ trung bình = (0 + 24 + 27)/3 = 17 ms"})
        return json.dumps({"answers": ["P2 (chạy 3 ms)", "3 ms"]})


def test_missing_fields_are_named_for_the_repair_round():
    problems = _role_field_problems(_deck())
    assert any(p.startswith("slide 2 is a worked example") for p in problems)
    assert any(p.startswith("slide 3 is a check") for p in problems)
    assert len(problems) == 2


def test_only_slides_still_missing_a_field_are_asked_and_the_fields_are_shown():
    deck = _deck()
    deck["slides"][2]["answers"] = ["P2", "3 ms"]          # the author already answered the check
    model = Filler()
    deck = asyncio.run(_fill_role_fields(model, deck, "vi"))
    assert model.asked == ["Ví dụ FCFS"]
    show(deck, "vi")
    assert deck["slides"][1]["bullets"][-1] == "Kết quả: thời gian chờ trung bình = (0 + 24 + 27)/3 = 17 ms"
    assert deck["slides"][2]["notes"].endswith("Đáp án: 1) P2 2) 3 ms")
    assert "result" not in deck["slides"][1] and "answers" not in deck["slides"][2]


def test_a_result_already_on_the_slide_is_not_repeated():
    deck = _deck()
    deck["slides"][1]["bullets"].append("Kết quả: 17 ms")
    deck["slides"][1]["result"] = "17 ms"
    deck["slides"][2]["answers"] = ["P2"]
    deck["slides"][2]["notes"] = "Câu 1: P2 chạy trước vì ngắn nhất."
    show(deck, "vi")
    assert deck["slides"][1]["bullets"].count("Kết quả: 17 ms") == 1
    assert deck["slides"][2]["notes"] == "Câu 1: P2 chạy trước vì ngắn nhất."


def test_english_decks_use_english_labels():
    deck = _deck()
    deck["slides"][1]["result"] = "17 ms"
    deck["slides"][2]["answers"] = ["P2", "3 ms"]
    show(deck, "en")
    assert deck["slides"][1]["bullets"][-1] == "Result: 17 ms"
    assert "Answers: 1) P2 2) 3 ms" in deck["slides"][2]["notes"]


def test_a_result_that_only_repeats_the_slide_or_has_no_number_counts_as_missing():
    from services.deck.outline_first import _missing_role_field

    slide = {"pedagogical_role": "worked_example", "title": "FCFS",
             "bullets": ["P1=24 ms, P2=3 ms, P3=3 ms", "Tính tổng thời gian chờ và trung bình"]}
    assert _missing_role_field(dict(slide, result="Tính tổng thời gian chờ và trung bình")) == "result"
    assert _missing_role_field(dict(slide, result="Thời gian chờ trung bình được xác định")) == "result"
    assert _missing_role_field(dict(slide, result="Thời gian chờ trung bình = 17 ms")) == ""
    # without numeric data a worded result is fine (for example, the output of a program)
    code = {"pedagogical_role": "demonstration", "title": "Đa hình", "bullets": ["animal.speak() với Dog và Cat"]}
    assert _missing_role_field(dict(code, result="In ra: Gâu gâu, rồi Meo meo")) == ""


def test_answers_that_only_repeat_the_questions_count_as_missing():
    from services.deck.outline_first import _missing_role_field

    slide = {"pedagogical_role": "knowledge_check", "title": "Kiểm tra",
             "bullets": ["Câu 1: Tính lại phi(n) nếu p=5 và q=11"]}
    assert _missing_role_field(dict(slide, answers=["Tính lại phi(n) nếu p=5 và q=11"])) == "answers"
    assert _missing_role_field(dict(slide, answers=["phi(n) = (5 − 1)(11 − 1) = 40"])) == ""


def test_a_result_a_later_pass_removed_is_put_back_and_a_reworded_one_is_left_alone():
    from services.deck.outline_first import restore_role_fields

    deck = _deck()
    deck["slides"][1]["result"] = "thời gian chờ trung bình = (0 + 24 + 27)/3 = 17 ms"
    deck["slides"][2]["answers"] = ["P2", "3 ms"]
    show(deck, "vi")
    assert deck["slides"][1]["bullets"][-1].startswith("Kết quả:")

    # a review pass drops "Kết quả: ..." as a repeated heading, and rewrites the notes without the answers
    deck["slides"][1]["bullets"] = deck["slides"][1]["bullets"][:-1]
    deck["slides"][2]["notes"] = "Các em suy nghĩ."
    restore_role_fields(deck)
    assert deck["slides"][1]["bullets"][-1] == "Kết quả: thời gian chờ trung bình = (0 + 24 + 27)/3 = 17 ms"
    assert "Đáp án: 1) P2 2) 3 ms" in deck["slides"][2]["notes"]

    # reworded but still carrying every number: nothing is added
    deck["slides"][1]["bullets"][-1] = "Trung bình FCFS: (0 + 24 + 27)/3 = 17 ms"
    restore_role_fields(deck)
    assert sum("17" in b for b in deck["slides"][1]["bullets"]) == 1


def test_an_old_result_is_not_put_back_on_an_example_rewritten_with_other_givens():
    from services.deck.outline_first import restore_role_fields

    deck = _deck()
    deck["slides"][1]["bullets"] = ["Danh sách điểm: 7, 8, 6"]
    deck["slides"][1]["result"] = "trung bình 7,0"
    show(deck, "vi")
    deck["slides"][1]["bullets"] = ["Danh sách điểm: 9, 5, 4", "Trung bình là 6"]
    restore_role_fields(deck)
    assert deck["slides"][1]["bullets"] == ["Danh sách điểm: 9, 5, 4", "Trung bình là 6"]


def test_a_result_reworded_or_corrected_under_its_label_is_not_added_again():
    from services.deck.outline_first import restore_role_fields

    deck = _deck()
    deck["slides"][1]["result"] = "giọt nước đi hết vòng: bốc hơi + ngưng tụ -> mưa"
    show(deck, "vi")
    # a later pass rewords the text result
    deck["slides"][1]["bullets"][-1] = "Kết quả: giọt nước đi hết vòng: bốc hơi -> ngưng tụ -> mưa"
    restore_role_fields(deck)
    assert sum(b.startswith("Kết quả:") for b in deck["slides"][1]["bullets"]) == 1

    deck = _deck()
    deck["slides"][1]["result"] = "thời gian chờ trung bình = (0 + 24 + 27)/3 = 18 ms"
    show(deck, "vi")
    # the recompute check corrects the value: the stored wrong one must not come back
    deck["slides"][1]["bullets"][-1] = "Kết quả: thời gian chờ trung bình = (0 + 24 + 27)/3 = 17 ms"
    restore_role_fields(deck)
    assert [b for b in deck["slides"][1]["bullets"] if b.startswith("Kết quả:")] == [
        "Kết quả: thời gian chờ trung bình = (0 + 24 + 27)/3 = 17 ms"]


def test_a_result_stated_in_other_words_is_not_added_again():
    """A Python example shows "Output:" and the printed lines; the stored result says the same in other words."""
    from services.deck.outline_first import restore_role_fields

    class Shown:
        def __init__(self):
            self.asked = []

        async def _llm_completion_plain_text(self, messages, **_):
            self.asked = json.loads(messages[1]["content"])
            return json.dumps({"shown": [item["index"] for item in self.asked]})

    deck = _deck()
    deck["slides"][1]["bullets"] = ['names = ["Alice", "Bob"]', "for name in names:\n    print(name)",
                                    "Output:\nAlice\nBob"]
    deck["slides"][1]["result"] = "Prints: Alice, Bob"
    model = Shown()
    show(deck, "en", model)
    assert [item["index"] for item in model.asked] == [1]
    assert not any(b.startswith("Result:") for b in deck["slides"][1]["bullets"])
    restore_role_fields(deck)          # the bullets the AI read are still there: nothing comes back
    assert not any(b.startswith("Result:") for b in deck["slides"][1]["bullets"])
