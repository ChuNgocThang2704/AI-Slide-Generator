"""Kiểm tra hợp đồng của một bài: id slide ổn định, khoá cấu trúc, đóng gói spec và soát bản sửa bài."""

import unittest

from services.deck.spec_payload import (
    build_slide_spec_payload,
    complete_bullets_from_previous,
    structured_content_from_spec_payload,
)
from services.revision.revise_deck import review_revised_spec_payload
from services.deck.finalize import (
    LEGACY_FINALIZATION_POLICY,
    LOCKED_FINALIZATION_POLICY,
    _lock_final_deck,
    assert_deck_structure_locked,
    assign_stable_slide_ids,
    deck_structure_signature,
    paths_by_slide_id,
    specs_by_slide_id,
)


class DeckContractTests(unittest.TestCase):
    def _deck(self):
        return {
            "title": "Python Variables",
            "slides": [
                {"title": "Python Variables", "layout": "intro", "bullets": ["Overview."]},
                {
                    "title": "Operator Comparison",
                    "layout": "text_table",
                    "bullets": ["Compare arithmetic operators."],
                },
                {"title": "Summary and Q&A", "layout": "thankyou", "bullets": ["Review."]},
            ],
        }

    def test_assigns_unique_stable_slide_ids(self):
        deck = assign_stable_slide_ids(self._deck())
        first_signature = deck_structure_signature(deck)

        assign_stable_slide_ids(deck)

        self.assertEqual(deck_structure_signature(deck), first_signature)
        self.assertEqual(len(first_signature), len(set(first_signature)))

    def test_locked_signature_detects_reordering(self):
        deck = assign_stable_slide_ids(self._deck())
        signature = deck_structure_signature(deck)
        deck["_structure_signature"] = list(signature)

        deck["slides"][0], deck["slides"][1] = deck["slides"][1], deck["slides"][0]

        with self.assertRaises(RuntimeError):
            assert_deck_structure_locked(deck)

    def test_both_finalization_policies_use_the_same_identity_lock_contract(self):
        for policy in (LEGACY_FINALIZATION_POLICY, LOCKED_FINALIZATION_POLICY):
            deck = _lock_final_deck(self._deck(), desired_count=3, policy=policy)

            self.assertTrue(deck["_structure_locked"])
            self.assertEqual(len(deck["_structure_signature"]), 3)
            self.assertEqual(
                tuple(deck["_structure_signature"]),
                deck_structure_signature(deck),
            )

    def test_finalization_policies_keep_historical_review_limits_explicit(self):
        self.assertEqual(LEGACY_FINALIZATION_POLICY.coverage_max_passes, 2)
        self.assertFalse(LEGACY_FINALIZATION_POLICY.strict_pre_review_count)
        self.assertEqual(LOCKED_FINALIZATION_POLICY.coverage_max_passes, 1)
        self.assertTrue(LOCKED_FINALIZATION_POLICY.strict_pre_review_count)

    def test_visual_maps_are_converted_to_slide_ids(self):
        deck = assign_stable_slide_ids(self._deck())
        table = {"headers": ["Operator", "Meaning"], "rows": [["+", "Addition"]]}
        table_map = specs_by_slide_id(deck, {1: table})
        image_map = paths_by_slide_id(deck, {1: "outputs/operator.png"})
        target_id = deck["slides"][1]["slide_id"]

        self.assertEqual(table_map, {target_id: table})
        self.assertEqual(image_map, {target_id: "outputs/operator.png"})

    def test_payload_and_revision_round_trip_preserve_slide_ids(self):
        deck = assign_stable_slide_ids(self._deck())
        target_id = deck["slides"][1]["slide_id"]
        table = {"headers": ["Operator", "Meaning"], "rows": [["+", "Addition"]]}

        payload = build_slide_spec_payload(
            task_id="task-1",
            structured_content=deck,
            chart_specs={},
            table_specs={target_id: table},
            image_paths={target_id: "outputs/operator.png"},
        )
        restored = structured_content_from_spec_payload(payload)

        self.assertEqual(payload["deck"]["slides"][1]["slide_id"], target_id)
        self.assertEqual(payload["deck"]["slides"][1]["table"], table)
        self.assertEqual(restored["slides"][1]["slide_id"], target_id)

    def test_revise_review_preserves_all_slide_ids(self):
        deck = assign_stable_slide_ids(self._deck())
        original_ids = [slide["slide_id"] for slide in deck["slides"]]
        payload = build_slide_spec_payload(
            task_id="task-2",
            structured_content=deck,
            chart_specs={},
            table_specs={},
            image_paths={},
        )
        payload["deck"]["slides"][0].pop("slide_id")
        payload["deck"]["slides"][2]["title"] = "Unexpected change"

        reviewed = review_revised_spec_payload(
            payload,
            previous_structured_content=deck,
            revision_prompt="Only rename slide 2",
            plan_targets=[1],
            wants_deck_restructure=False,
            forced_table_targets=set(),
            fallback_table=None,
            chart_type_targets={},
            wants_image_revision=False,
            image_instruction_targets=[],
        )

        reviewed_ids = [
            slide["slide_id"] for slide in reviewed["deck"]["slides"]
        ]
        self.assertEqual(reviewed_ids, original_ids)
        self.assertEqual(
            reviewed["deck"]["slides"][2]["title"],
            deck["slides"][2]["title"],
        )

    def test_added_slide_leaves_existing_slides_and_their_table_alone(self):
        table = {"headers": ["Model", "Customer"], "rows": [["IaaS", "OS and apps"], ["SaaS", "Data"]]}
        old = assign_stable_slide_ids({
            "title": "Cloud",
            "slides": [
                {"title": "Cloud", "layout": "intro", "bullets": ["Overview."]},
                {"title": "Goals", "layout": "split_columns",
                 "bullets": ["Models — Compare IaaS, PaaS and SaaS", "Security — Shared responsibility"]},
                {"title": "Shared responsibility", "layout": "text_table", "bullets": ["Data stays yours."], "table": table},
                {"title": "Summary", "layout": "thankyou", "bullets": ["Review."]},
            ],
        })
        new_slide = {"title": "Comparison", "layout": "text_table", "bullets": ["Side by side."]}
        revised = {"title": "Cloud", "slides": [*old["slides"][:2], new_slide, *old["slides"][2:]]}
        payload = build_slide_spec_payload(
            task_id="task-add", structured_content=revised, chart_specs={},
            table_specs={2: {"headers": ["A", "B"], "rows": [["1", "2"]]}}, image_paths={},
        )
        # What the whole-deck passes did: a clipped bullet and a table de-duplicated away.
        payload["deck"]["slides"][1]["bullets"][0] = "Models — Compare IaaS."
        payload["deck"]["slides"][3]["table"] = None
        payload["deck"]["slides"][3]["layout"] = "text_only"

        reviewed = review_revised_spec_payload(
            payload, previous_structured_content=old, revision_prompt="Add a comparison table slide",
            plan_targets=[], wants_deck_restructure=True, forced_table_targets=set(), fallback_table=None,
            chart_type_targets={}, wants_image_revision=False, image_instruction_targets=[],
            untouched_slides={0: old["slides"][0], 1: old["slides"][1], 3: old["slides"][2], 4: old["slides"][3]},
        )

        slides = reviewed["deck"]["slides"]
        # (Saved text writes the column dash as a plain hyphen; the editor reads both.)
        self.assertEqual(slides[1]["bullets"], ["Models - Compare IaaS, PaaS and SaaS", "Security - Shared responsibility"])
        self.assertEqual(slides[1]["layout"], "split_columns")
        self.assertEqual(slides[3]["table"], table)
        self.assertEqual(slides[3]["layout"], "text_table")
        self.assertEqual(slides[2]["title"], "Comparison")
        self.assertEqual(slides[2]["table"]["headers"], ["A", "B"])

    def test_revise_review_enforces_exact_bullet_count_on_target_only(self):
        deck = assign_stable_slide_ids(self._deck())
        payload = build_slide_spec_payload(
            task_id="task-count",
            structured_content=deck,
            chart_specs={},
            table_specs={},
            image_paths={},
        )
        payload["deck"]["slides"][1]["bullets"] = [
            "One.", "Two.", "Three.", "Four.", "Five.", "Six."
        ]

        reviewed = review_revised_spec_payload(
            payload,
            previous_structured_content=deck,
            revision_prompt="Sửa slide 2 thành đúng 4 ý.",
            plan_targets=[1],
            wants_deck_restructure=False,
            forced_table_targets=set(),
            fallback_table=None,
            chart_type_targets={},
            wants_image_revision=False,
            image_instruction_targets=[],
            expected_bullet_count=4,  # as read from the request (services/revision/intent.py)
        )

        self.assertEqual(len(reviewed["deck"]["slides"][1]["bullets"]), 4)
        self.assertTrue(reviewed["post_review"]["ok"])

    def test_underproduced_rewrite_is_completed_from_distinct_previous_ideas(self):
        completed = complete_bullets_from_previous(
            [
                "Tỷ lệ sử dụng internet cao.",
                "Thanh toán số phát triển.",
                "Hành vi mua sắm trực tuyến tăng.",
            ],
            [
                "Tỷ lệ sử dụng internet và điện thoại thông minh cao.",
                "Thanh toán số đóng vai trò then chốt.",
                "Logistics bảo đảm vận chuyển hàng hóa hiệu quả.",
                "Chính sách hỗ trợ tạo môi trường phát triển thuận lợi.",
            ],
            5,
        )

        self.assertEqual(len(completed), 5)
        self.assertTrue(any("Logistics" in item for item in completed))
        self.assertTrue(any("Chính sách" in item for item in completed))


if __name__ == "__main__":
    unittest.main()
