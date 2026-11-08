"""Kiểm tra lượt tìm slide trùng lần cuối: cặp được AI xác nhận thì viết lại, cặp AI nói khác nhau thì giữ."""

import json
import unittest

from services.quality.final_duplicates import repair_final_duplicates


def _vectors(texts):
    # Slides whose title starts with "Sum" point the same way; everything else is orthogonal.
    return [[1.0, 0.0] if text.startswith("Sum") else [0.0, 1.0] for text in texts]


class Writer:
    def __init__(self, repeats):
        self.repeats = repeats
        self.asked = []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You compare two slides"):
            pair = json.loads(messages[1]["content"])
            self.asked.append((pair["earlier"]["title"], pair["later"]["title"]))
            return json.dumps({"repeats": self.repeats})
        target = json.loads(messages[1]["content"])["targets"][0]
        assert "repeats slide 2" in target["issue"]["instruction"]
        assert "nested loops" in target["issue"]["instruction"]
        return json.dumps({"slides": [{"index": target["index"], "title": "Nested loops",
                                       "bullets": ["for i in range(3):", "  for j in range(2): print(i, j)"],
                                       "notes": "Each outer pass runs the inner loop twice."}]})


def _deck():
    return {
        "presentation_mode": "lecture",
        "locked_outline": [{"purpose": "cover"}, {"purpose": "sum"}, {"purpose": "x"}, {"purpose": "nested loops"},
                           {"purpose": "close"}],
        "slides": [
            {"title": "Loops", "layout": "intro", "bullets": ["Python loops"]},
            {"title": "Sum of a list with a loop", "layout": "text_only", "pedagogical_role": "concept",
             "bullets": ["total = 0", "for n in numbers: total += n"]},
            {"title": "While loops and conditions", "layout": "text_only", "pedagogical_role": "concept",
             "bullets": ["while x > 0: x -= 1"]},
            {"title": "Sum again with for", "layout": "text_only", "pedagogical_role": "concept",
             "bullets": ["total = 0", "for n in numbers: total += n"]},
            {"title": "Close", "layout": "thankyou", "pedagogical_role": "summary", "bullets": ["Recap"]},
        ],
    }


class FinalDuplicatesTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_confirmed_repeat_is_rewritten_to_its_own_purpose(self):
        writer = Writer(repeats=True)
        out = await repair_final_duplicates(writer, _deck(), model_name="m", embedder=_vectors)
        self.assertEqual(writer.asked, [("Sum of a list with a loop", "Sum again with for")])
        self.assertEqual(out["slides"][3]["title"], "Nested loops")
        self.assertEqual(out["slides"][1]["title"], "Sum of a list with a loop")

    async def test_similar_slides_the_model_says_differ_are_left_alone(self):
        deck = _deck()
        out = await repair_final_duplicates(Writer(repeats=False), deck, model_name="m", embedder=_vectors)
        self.assertIs(out, deck)
