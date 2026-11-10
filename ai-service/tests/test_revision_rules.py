"""Kiểm tra các quy tắc dùng khi sửa bài: đọc trường slide từ form, đọc số liệu biểu đồ, không gộp hay mất slide."""

import unittest

from services.revision.rules import parse_revision_target_indices
from services.visuals.charts import _explicit_chart_requests


class RevisionRulesTest(unittest.TestCase):
    def test_resolves_the_slide_fields_the_form_sends(self):
        targets = parse_revision_target_indices(
            slide_count=5,
            slide_number=3,
            target_slide_numbers="[1, 5]",
        )
        self.assertEqual(targets, [0, 2, 4])
        self.assertEqual(parse_revision_target_indices(slide_count=5, slide_index=9), [])

    def test_extracts_year_range_and_separate_chart_values(self):
        specs = _explicit_chart_requests(
            "Chuyen slide 5 thanh bieu do cot giai doan 2021-2025 "
            "voi cac gia tri 13, 16, 20, 25 va 31 ty USD.",
            9,
        )
        self.assertEqual(specs[4]["labels"], ["2021", "2022", "2023", "2024", "2025"])
        self.assertEqual(specs[4]["values"], [13.0, 16.0, 20.0, 25.0, 31.0])

    def test_extracts_chart_from_numbered_outline_item(self):
        prompt = (
            "Tao 10 slide thuyet trinh.\n"
            "8. Xu huong phat trien.\n"
            "9. Trinh bay bieu do duong giai doan 2020-2027, voi du lieu "
            "lan luot la 1,5; 2,0; 2,7; 3,5; 4,2; 5,0; 5,5 va 6,0 ty USD.\n"
            "10. Ket luan.\n"
            "Khong chuyen du lieu o slide 9 thanh bang."
        )
        specs = _explicit_chart_requests(prompt, 10)
        self.assertIn(8, specs)
        self.assertEqual(specs[8]["chart_type"], "line")
        self.assertEqual(specs[8]["labels"], [str(year) for year in range(2020, 2028)])
        self.assertEqual(specs[8]["values"], [1.5, 2.0, 2.7, 3.5, 4.2, 5.0, 5.5, 6.0])


if __name__ == "__main__":
    unittest.main()


class RevisionKeepsDeckTests(unittest.TestCase):
    """A revision must hand back every slide it was given, however alike two of them read."""

    def _slides(self):
        words = "giấc ngủ sâu phục hồi trí nhớ học tập sức khỏe thể chất tinh thần"
        return [
            {"title": f"Slide {i}", "bullets": [f"{words} ý {i}", f"{words} điều {i}"], "notes": ""}
            for i in range(6)
        ]

    def test_revision_does_not_merge_or_drop_slides(self):
        from services.content.slide_normalizer import SlideNormalizerMixin
        from services.deck.generation_context import GenerationContext, GenerationMode, bind_legacy_extractor_state

        class Extractor(SlideNormalizerMixin):
            pass

        extractor = Extractor()
        bind_legacy_extractor_state(extractor, GenerationContext(task_id="t", mode=GenerationMode.REVISION))
        balanced = extractor._balance_deck(self._slides())
        self.assertEqual(len(balanced), 6)
        self.assertEqual([s["bullets"] for s in balanced], [s["bullets"] for s in self._slides()])


class SplitColumnsHeadingsTests(unittest.TestCase):
    def test_composing_an_already_split_slide_does_not_stack_headings(self):
        from services.visuals.visual_plan import _apply_planned_composition

        slide = {
            "layout": "split_columns",
            "bullets": ["Nên — a", "Nên — b", "Tránh — c", "Tránh — d"],
        }
        item = {
            "composition": "split_columns",
            "left_heading": "Nên", "right_heading": "Tránh",
            "left_indices": [0, 1], "right_indices": [2, 3],
        }
        _apply_planned_composition(slide, item, "none")
        self.assertEqual(slide["bullets"], ["Nên — a", "Nên — b", "Tránh — c", "Tránh — d"])

    def test_filler_headings_leave_the_bullets_plain(self):
        from services.visuals.visual_plan import _apply_planned_composition

        bullets = ["a", "b", "c", "d"]
        slide = {"layout": "text_only", "bullets": list(bullets)}
        item = {"composition": "split_columns", "left_heading": "Nội dung chính", "right_heading": "Góc nhìn bổ sung",
                "left_indices": [0, 1], "right_indices": [2, 3]}
        _apply_planned_composition(slide, item, "none")
        self.assertEqual(slide["bullets"], bullets)
        self.assertEqual(slide["layout"], "text_only")
