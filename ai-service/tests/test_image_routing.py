"""Kiểm tra chọn ảnh: bỏ ảnh trùng trong bài, mức nhạy cảm theo ngữ nghĩa, phong cách theo bối cảnh và vùng miền."""

from services.images.pipeline import (
    _allows_generated_factual_fallback,
    _remove_duplicate_deck_images,
    _requires_factual_visual_source,
)
from PIL import Image
from services.images.semantics import _classify_risk, _extract_semantic, _normalize_llm_semantic, _slide_type
from services.images.prompts import _simplify_prompt_for_retry
from services.visuals.visual_plan import _heuristic_visual, _is_dense_for_image


def _slide(title: str, *bullets: str) -> dict:
    return {"title": title, "bullets": list(bullets)}


def test_duplicate_deck_images_are_removed(tmp_path):
    first = tmp_path / "first.png"
    duplicate = tmp_path / "duplicate.png"
    distinct = tmp_path / "distinct.png"
    Image.new("RGB", (80, 60), "red").save(first)
    Image.new("RGB", (80, 60), "red").save(duplicate)
    Image.new("RGB", (80, 60), "blue").save(distinct)
    records = [
        {"slide_index": 1, "status": "saved", "image_path": str(first)},
        {"slide_index": 2, "status": "saved", "image_path": str(duplicate)},
        {"slide_index": 3, "status": "saved", "image_path": str(distinct)},
    ]

    result = _remove_duplicate_deck_images(
        {1: str(first), 2: str(duplicate), 3: str(distinct)},
        records,
    )

    assert set(result) == {1, 3}
    assert records[1]["status"] == "rejected_duplicate"
    assert records[1]["duplicate_of_slide"] == 1
    assert not duplicate.exists()


def test_risk_comes_from_the_semantics_not_the_words_on_the_slide():
    # "Giải phẫu" on a hospital-records slide or "thanh toán" on a payment slide used to trip keyword lists.
    assert _classify_risk({"sensitivity": "none", "content_type": "process"}) is None
    assert _classify_risk({"sensitivity": "medical_diagram", "content_type": "normal"}) == "medical_diagram"
    assert _classify_risk({"sensitivity": "person_protected", "content_type": "historical"}) == "person_protected"


def test_a_historical_slide_without_a_named_sensitivity_keeps_the_historical_style():
    assert _classify_risk({"sensitivity": "none", "content_type": "historical"}) == "historical"
    assert _classify_risk({"sensitivity": "made_up", "content_type": "normal"}) is None


def test_semantics_carry_region_setting_and_mood():
    semantic = _normalize_llm_semantic(
        {
            "confidence": 0.9,
            "content_type": "historical",
            "sensitivity": "Historical",
            "region": "Vietnam",
            "period_setting": "1950s northern Vietnam village, peasant clothing",
            "mood": "solemn",
        },
        _extract_semantic({"title": "Kháng chiến chống Pháp"}),
    )
    assert semantic["sensitivity"] == "historical"
    assert semantic["region"] == "Vietnam"
    assert "village" in semantic["period_setting"]
    assert semantic["mood"] == "solemn"
    assert _slide_type(semantic) == "default"
    assert _slide_type({"content_type": "outro"}) == "conclusion"


def test_generic_scene_prefers_generation():
    semantic = {
        "visual_source": "generated",
        "requires_exact_identity": False,
        "requires_exact_location": False,
        "requires_exact_event": False,
        "requires_scientific_accuracy": False,
    }
    assert not _requires_factual_visual_source(semantic, "process", None)
    assert _allows_generated_factual_fallback(semantic)


def test_exact_real_world_subject_prefers_verified_source():
    semantic = {
        "visual_source": "stock",
        "requires_exact_location": True,
    }
    assert _requires_factual_visual_source(semantic, "normal", None)
    assert not _allows_generated_factual_fallback(semantic)


def test_scientific_reference_must_not_fall_back_to_generation():
    semantic = {
        "visual_source": "scientific_reference",
        "requires_scientific_accuracy": True,
    }
    assert _requires_factual_visual_source(semantic, "medical_diagram", "medical_diagram")
    assert not _allows_generated_factual_fallback(semantic)


def test_semantic_retry_prompt_is_short_and_keeps_slide_subject():
    prompt = _simplify_prompt_for_retry(
        {"main_topic": "hệ thống tưới tiêu tự động"},
        {"title": "Hệ thống tưới tiêu tự động", "bullets": ["Cảm biến độ ẩm điều khiển tưới."]},
        "process",
    )
    assert "tưới" in prompt.lower()
    assert len(prompt.split()) <= 35


def test_dense_slide_does_not_receive_decorative_image():
    slide = _slide(
        "IELTS Speaking Part 2",
        *(f"Technique {index}: " + "Explain the speaking strategy with a concrete example. " * 2 for index in range(8)),
    )
    assert _is_dense_for_image(slide)
    assert _heuristic_visual(slide, want_images=True) == "none"


def test_readable_concept_slide_can_still_receive_image():
    slide = _slide(
        "Smart agriculture",
        "Sensors measure soil moisture in real time.",
        "AI recommends an appropriate irrigation schedule.",
        "Farmers monitor the field from a mobile application.",
    )
    assert not _is_dense_for_image(slide)
    assert _heuristic_visual(slide, want_images=True) == "image"
