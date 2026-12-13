"""Kiểm tra slide đúng vai trò: ví dụ thiếu kết quả và bài tập thiếu dữ kiện được sửa, đáp án ghi vào ghi chú."""

import json
import unittest

from services.quality.deck_coherence import enforce_role_contracts
from services.quality.math_text import plain_math, plain_math_in_deck


class Replies:
    def __init__(self, replies):
        self.replies = list(replies)
        self.messages = []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        self.messages.append(messages)
        return json.dumps(self.replies.pop(0), ensure_ascii=False)


def _deck():
    return {
        "title": "Scheduling",
        "presentation_mode": "lecture",
        "slides": [
            {"title": "Scheduling", "layout": "intro", "bullets": ["Lesson."], "pedagogical_role": "concept"},
            {"title": "SJF example", "layout": "text_only", "pedagogical_role": "worked_example",
             "bullets": ["Data: P1(8), P2(4)", "SJF: compute the waiting time"], "notes": "We will compute it."},
            {"title": "Exercise", "layout": "text_only", "pedagogical_role": "practice",
             "bullets": ["Compute the average waiting time for 5 processes"], "notes": "Students work it out."},
            {"title": "Close", "layout": "thankyou", "bullets": ["Recap."], "pedagogical_role": "summary"},
        ],
    }


class Routed:
    """Answers each narrow question by what it asks, so parallel calls can run in any order."""

    def __init__(self, *, example=None, tasks=None, recheck_tasks=None, refined=None, answers=None):
        self.example = example
        self.tasks = tasks
        self.recheck_tasks = recheck_tasks
        self.refined = refined or {}
        self.answers = answers
        self.messages = []
        self.checks = 0

    async def _llm_completion_plain_text(self, messages, **kwargs):
        self.messages.append(messages)
        system = messages[0]["content"]
        if system.startswith("You check one slide from"):
            return json.dumps({"works_a_case": False, "leaves_result_out": False, "contradictions": []})
        if system.startswith("You check one worked-example"):
            return json.dumps(self.example)
        if system.startswith("You check one practice"):
            self.checks += 1
            return json.dumps(self.tasks if self.checks == 1 or self.recheck_tasks is None else self.recheck_tasks)
        if system.startswith("You are the teacher preparing the answer key"):
            return "Work.\n```json\n" + json.dumps({"answers": self.answers or []}) + "\n```"
        target = json.loads(messages[1]["content"])["targets"][0]["index"]
        return json.dumps({"slides": [self.refined[target]]})


class RoleContractTest(unittest.IsolatedAsyncioTestCase):
    async def test_incomplete_example_and_dataless_exercise_are_repaired_one_slide_at_a_time(self):
        extractor = Routed(
            example={"has_concrete_inputs": True, "shows_steps": False, "states_result": False, "raw_code_or_markup": False},
            tasks={"tasks": [{"task": "average waiting time for 5 processes", "has_needed_data": False,
                              "taught": True, "answered_in_notes": False}]},
            recheck_tasks={"tasks": [{"task": "t", "has_needed_data": True, "taught": True, "answered_in_notes": True}]},
            refined={
                1: {"index": 1, "title": "SJF example", "bullets": ["Order: P2 then P1", "Waits: P2 0, P1 4"],
                    "notes": "P2 runs first, so P1 waits 4; the average is 2."},
                2: {"index": 2, "title": "Exercise", "bullets": ["P1(6), P2(2), P3(4): average wait under SJF?"],
                    "notes": "Order P2, P3, P1: waits 0, 2, 6, average 8/3."},
            },
        )

        result = await enforce_role_contracts(extractor, _deck())

        self.assertIn("average is 2", result["slides"][1]["notes"])
        self.assertEqual(result["slides"][2]["bullets"], ["P1(6), P2(2), P3(4): average wait under SJF?"])
        repairs = [json.loads(m[1]["content"]) for m in extractor.messages if m[0]["content"].startswith("You refine")]
        self.assertEqual(sorted(len(r["targets"]) for r in repairs), [1, 1])
        by_index = {r["targets"][0]["index"]: r["targets"][0]["issue"] for r in repairs}
        self.assertIn("each with its intermediate value", by_index[1]["instruction"])
        self.assertEqual(by_index[2]["target_fields"], ["bullets", "notes"])
        practice_check = next(json.loads(m[1]["content"]) for m in extractor.messages
                              if m[0]["content"].startswith("You check one practice"))
        self.assertEqual([item["title"] for item in practice_check["taught_before"]], ["Scheduling", "SJF example"])

    async def test_answers_still_missing_after_repair_are_written_into_the_notes(self):
        extractor = Routed(
            example={"has_concrete_inputs": True, "shows_steps": True, "states_result": True, "raw_code_or_markup": False},
            tasks={"tasks": [{"task": "average wait", "has_needed_data": True, "taught": True, "answered_in_notes": False}]},
            recheck_tasks={"tasks": [{"task": "average wait", "has_needed_data": True, "taught": True,
                                      "answered_in_notes": False}]},
            refined={2: {"index": 2, "title": "Exercise", "bullets": ["Compute the average waiting time for 5 processes"],
                         "notes": "Students work it out together."}},
            answers=[{"task": "average wait", "answer": "SJF order gives an average wait of 8/3."}],
        )

        result = await enforce_role_contracts(extractor, _deck())

        self.assertTrue(result["slides"][2]["notes"].endswith("Answers: 1) SJF order gives an average wait of 8/3."))

    async def test_complete_slides_are_left_alone(self):
        extractor = Routed(
            example={"has_concrete_inputs": True, "shows_steps": True, "states_result": True, "raw_code_or_markup": False},
            tasks={"tasks": [{"task": "t", "has_needed_data": True, "taught": True, "answered_in_notes": True}]},
        )
        deck = _deck()
        self.assertIs(await enforce_role_contracts(extractor, deck), deck)
        checks = [m for m in extractor.messages if not m[0]["content"].startswith("You check one slide from")]
        self.assertEqual(len(checks), 2)


class PlainMathTest(unittest.TestCase):
    def test_latex_becomes_plain_symbols(self):
        self.assertEqual(plain_math(r"Xét $x^2 - 5x + 6 = 0$ có $\Delta = 1$"), "Xét x² - 5x + 6 = 0 có Δ = 1")
        self.assertEqual(plain_math(r"$x = \frac{-b \pm \sqrt{\Delta}}{2a}$"), "x = (-b ± √Δ)/2a")
        self.assertEqual(plain_math(r"vô nghiệm trong $\mathbb{R}$"), "vô nghiệm trong ℝ")
        self.assertEqual(plain_math(r"$x_1 \neq x_2$"), "x₁ ≠ x₂")

    def test_commands_eaten_by_json_escapes_are_restored(self):
        # "\text" and "\rightarrow" written unescaped inside JSON arrive as a tab and a carriage return
        self.assertEqual(plain_math("biệt thức $\text{Δ} = b^2 - 4ac$"), "biệt thức Δ = b² - 4ac")
        self.assertEqual(plain_math("2Mg + O₂ \rightarrow 2MgO"), "2Mg + O₂ → 2MgO")
        self.assertEqual(plain_math("với $a, b, c$ và $MgO$"), "với a, b, c và MgO")
        self.assertEqual(plain_math("cột 1\tbình thường"), "cột 1\tbình thường")
        deck = plain_math_in_deck({"slides": [{"notes": "**Tính Delta:** x ** 2"}]})
        self.assertEqual(deck["slides"][0]["notes"], "Tính Delta: x ** 2")

    def test_dollars_that_are_not_math_stay(self):
        for text in ("Giá $5 và $10", "echo $HOME", "const s = `${name}`", "a\\nb\nc"):
            self.assertEqual(plain_math(text), text)

    def test_bare_command_outside_dollars_in_a_bullet_is_still_plain(self):
        deck = plain_math_in_deck({"slides": [{"bullets": [r"Nếu \Delta > 0 thì $x_1 \ne x_2$"]}]})
        self.assertEqual(deck["slides"][0]["bullets"], [r"Nếu Δ > 0 thì $x_1 \ne x_2$"])

    def test_deck_fields_and_tables_are_cleaned(self):
        deck = {"slides": [{"title": r"Trường hợp $\Delta < 0$", "bullets": [r"$a \neq 0$"],
                            "table": {"title": "", "headers": [r"$\Delta$"], "rows": [[r"$\Delta > 0$"]]}}]}
        slide = plain_math_in_deck(deck)["slides"][0]
        self.assertEqual(slide["title"], "Trường hợp Δ < 0")
        # Bullets and table cells keep the LaTeX: the slide draws it with KaTeX.
        self.assertEqual(slide["bullets"], [r"$a \neq 0$"])
        self.assertEqual(slide["table"]["rows"], [[r"$\Delta > 0$"]])
        self.assertNotIn("notes", slide)


class CoverSubtitleTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_listing_cover_gets_one_written_subtitle(self):
        from services.deck.cover_quality import write_cover_subtitle

        class Writer:
            async def _llm_completion_plain_text(self, messages, **kwargs):
                return json.dumps({"subtitle": "Bài học về định luật Ôm cho học sinh lớp 9"})

        deck = {"slides": [
            {"title": "Định luật Ôm", "layout": "intro", "bullets": ["Công thức I = U/R - Đơn vị · Đồ thị I - U - Tuyến tính"]},
            {"title": "Công thức I = U/R"}, {"title": "Đồ thị I - U"}, {"title": "Tổng kết", "layout": "thankyou"},
        ]}
        out = await write_cover_subtitle(Writer(), deck, "Bài giảng định luật Ôm lớp 9")
        self.assertEqual(out["slides"][0]["bullets"], ["Bài học về định luật Ôm cho học sinh lớp 9"])
        self.assertIn("Công thức I = U/R", out["slides"][0]["notes"])

    async def test_a_subtitle_that_lists_slides_is_refused(self):
        from services.deck.cover_quality import write_cover_subtitle

        class Writer:
            async def _llm_completion_plain_text(self, messages, **kwargs):
                return json.dumps({"subtitle": "Công thức I = U/R và Đồ thị I - U"})

        deck = {"slides": [
            {"title": "Định luật Ôm", "layout": "intro", "bullets": ["a: b", "c"]},
            {"title": "Công thức I = U/R"}, {"title": "Đồ thị I - U"}, {"title": "Tổng kết"},
        ]}
        out = await write_cover_subtitle(Writer(), deck, "")
        self.assertEqual(out["slides"][0]["bullets"], ["a: b", "c"])


class FrameGuardTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_repair_never_turns_the_closing_slide_into_a_quiz(self):
        from services.quality.deck_coherence import _refine

        class Writer:
            async def _llm_completion_plain_text(self, messages, **kwargs):
                return json.dumps({"slides": [{"index": 3, "title": "Quiz", "bullets": ["Q1?", "Q2?"],
                                               "notes": "n", "pedagogical_role": "knowledge_check"}]})

        deck = _deck()
        issue = {"index": 3, "type": "role_mismatch", "severity": "high", "instruction": "make it a quiz",
                 "target_fields": ["title", "bullets", "notes", "pedagogical_role"]}
        improved, changed = await _refine(Writer(), deck, [issue])
        self.assertEqual(changed, [])
        self.assertEqual(improved["slides"][3]["title"], "Close")


class DeferredResultTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_concept_slide_that_promises_a_result_is_sent_for_repair(self):
        from services.quality.deck_coherence import _audit_role_contracts

        class Checker:
            async def _llm_completion_plain_text(self, messages, **kwargs):
                assert messages[0]["content"].startswith("You check one slide from")
                slide = json.loads(messages[1]["content"])
                return json.dumps({"works_a_case": True, "leaves_result_out": slide["title"] == "Equilibrium"})

        deck = {"presentation_mode": "lecture", "slides": [
            {"title": "Cover", "layout": "intro", "pedagogical_role": "concept"},
            {"title": "Equilibrium", "pedagogical_role": "concept", "bullets": ["Qd = 100 - 2P, Qs = 20 + 2P"],
             "notes": "The equilibrium price will be shown next."},
            {"title": "Demand", "pedagogical_role": "concept", "bullets": ["Law of demand"]},
            {"title": "Close", "layout": "thankyou", "pedagogical_role": "summary"},
        ]}
        issues = await _audit_role_contracts(Checker(), deck, None)
        self.assertEqual([issue["index"] for issue in issues], [1])
        self.assertIn("state the concrete result", issues[0]["instruction"])
        deck["presentation_mode"] = "presentation"
        self.assertEqual(await _audit_role_contracts(Checker(), deck, None), [])

    async def test_notes_that_contradict_the_slide_are_named(self):
        from services.quality.deck_coherence import _audit_role_contracts

        class Checker:
            async def _llm_completion_plain_text(self, messages, **kwargs):
                return json.dumps({"works_a_case": False, "leaves_result_out": False, "contradictions": [
                    {"slide_says": "Oracle V1 (1978)", "notes_say": "Oracle năm 1979"}]})

        deck = {"presentation_mode": "presentation", "slides": [
            {"title": "Cover", "layout": "intro"},
            {"title": "History", "bullets": ["Oracle V1 (1978)"], "notes": "Oracle năm 1979."},
            {"title": "Close", "layout": "thankyou"},
        ]}
        issues = await _audit_role_contracts(Checker(), deck, None)
        self.assertEqual(issues[0]["type"], "contradiction")
        self.assertIn("Oracle V1 (1978)", issues[0]["instruction"])
