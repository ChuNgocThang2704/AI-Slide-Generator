"""Kiểm tra quy trình lập dàn ý trước rồi viết: khoá đúng số slide, truyền kế hoạch nội dung, sửa số liệu bịa."""

import asyncio
import json

import pytest

from services.deck.outline_first import generate_outline_first_deck


@pytest.fixture(autouse=True)
def _no_separate_closing_check(monkeypatch):
    """Các test này đếm hoặc xếp sẵn từng lời gọi AI của bước lập dàn ý; câu hỏi riêng về slide kết có test riêng."""
    async def _never(*_args, **_kwargs):
        return False
    monkeypatch.setattr("services.deck.outline_first._closing_own_topic", _never)



class FakeExtractor:
    def __init__(self, responses):
        self.responses = list(responses)
        self.messages = []

    async def _llm_completion_plain_text(self, messages, **_kwargs):
        if messages[0]["content"].startswith("You check the frame"):
            # The outline frame check answers "the cover is fine, keep the roles" unless a test says otherwise.
            return json.dumps({"cover_title": "", "teaching_requested": True})
        self.messages.append(messages)
        return json.dumps(self.responses.pop(0), ensure_ascii=False)


def test_outline_first_locks_exact_count_and_requirements():
    outline = [
        {"index": index, "title": f"Slide {index + 1}", "purpose": "Teach one idea", "required_components": [], "pedagogical_role": "concept", "layout_hint": "text_only"}
        for index in range(5)
    ]
    outline[0]["layout_hint"] = "intro"
    outline[-1]["layout_hint"] = "thankyou"
    outline[-1]["pedagogical_role"] = "summary"
    authored_slides = [
        {"title": f"Slide {index + 1}", "bullets": ["Complete content."], "notes": "Notes.", "layout": "text_only", "pedagogical_role": "concept"}
        for index in range(5)
    ]
    authored_slides[-1]["pedagogical_role"] = "summary"
    extractor = FakeExtractor([
        {
            "deck_title": "Python Functions",
            "requirement_spec": [{"id": "r1", "description": "Show return", "required_components": ["return"], "assigned_slide_indices": [3]}],
            "outline": outline,
        },
        {
            "title": "Python Functions",
            "presentation_mode": "lecture",
            "learning_objectives": ["Explain return values."],
            "slides": authored_slides,
        },
    ])
    deck = asyncio.run(generate_outline_first_deck(
        extractor,
        source_text="Functions may return values.",
        user_instruction="Create five lecture slides with a return example.",
        target_slides=5,
        presentation_mode="lecture",
        language="en",
    ))
    assert len(deck["slides"]) == 5
    assert deck["slides"][0]["layout"] == "intro"
    assert deck["slides"][-1]["layout"] == "thankyou"
    assert deck["requirement_spec"][0]["required_components"] == ["return"]
    assert deck["_outline_locked"] is True
    assert len(extractor.messages) == 2


def test_outline_first_passes_content_plan_to_planner_and_author():
    outline = [
        {"index": index + 1, "title": f"Slide {index + 1}", "purpose": "One purpose", "required_components": [], "pedagogical_role": "concept", "layout_hint": "text_only"}
        for index in range(4)
    ]
    outline[0]["layout_hint"] = "intro"
    outline[-1].update({"layout_hint": "thankyou", "pedagogical_role": "summary"})
    slides = [
        {"title": item["title"], "bullets": ["Complete content."], "notes": "Notes.", "layout": item["layout_hint"], "pedagogical_role": item["pedagogical_role"]}
        for item in outline
    ]
    plan = {
        "deck_goal": "Explain two topics",
        "sections": [
            {"id": "a", "topic": "Core", "importance": 1.0, "complexity": 0.8, "source_refs": [{"chunk_index": 0}], "recommended_slides": 2}
        ],
    }
    extractor = FakeExtractor([
        {"deck_title": "Deck", "requirement_spec": [], "outline": outline},
        {"title": "Deck", "presentation_mode": "presentation", "learning_objectives": [], "slides": slides},
    ])

    asyncio.run(generate_outline_first_deck(
        extractor, source_text="Source", user_instruction="Request", target_slides=4,
        presentation_mode="presentation", language="en", content_plan=plan,
    ))

    planner_payload = json.loads(extractor.messages[0][1]["content"])
    author_payload = json.loads(extractor.messages[1][1]["content"])
    assert planner_payload["content_plan"] == plan
    assert author_payload["content_plan"] == plan
    assert planner_payload["grounding_policy"]["mode"] == "prompt"
    assert author_payload["grounding_policy"] == planner_payload["grounding_policy"]


def test_document_author_repairs_numeric_claim_absent_from_source():
    outline = [
        {"index": 1, "title": "Results", "purpose": "Report result", "required_components": [], "pedagogical_role": "concept", "layout_hint": "intro"},
        {"index": 2, "title": "Summary", "purpose": "Summarize", "required_components": [], "pedagogical_role": "summary", "layout_hint": "thankyou"},
    ]
    unsupported = [
        {"title": "Results", "bullets": ["Accuracy reached 99%."], "notes": "", "pedagogical_role": "concept"},
        {"title": "Summary", "bullets": ["The result was 99%."], "notes": "", "pedagogical_role": "summary"},
    ]
    grounded = [
        {"title": "Results", "bullets": ["Accuracy reached 91%."], "notes": "", "pedagogical_role": "concept"},
        {"title": "Summary", "bullets": ["The documented result was 91%."], "notes": "", "pedagogical_role": "summary"},
    ]
    extractor = FakeExtractor([
        {"deck_title": "Results", "requirement_spec": [], "outline": outline},
        {"title": "Results", "slides": unsupported},
        {"title": "Results", "slides": grounded},
    ])
    extractor._is_document_mode = True

    deck = asyncio.run(generate_outline_first_deck(
        extractor, source_text="The measured accuracy was 91%.", user_instruction="Summarize the result.",
        target_slides=2, presentation_mode="presentation", language="en",
    ))

    assert len(extractor.messages) == 3
    assert deck["slides"][0]["bullets"] == ["Accuracy reached 91%."]
    assert "99%" in extractor.messages[2][-1]["content"]
    assert "_grounding_warnings" not in deck


def test_outline_first_rejects_wrong_outline_count():
    invalid_plan = {
        "deck_title": "Bad",
        "requirement_spec": [],
        "outline": [{"index": 0, "title": "Only one", "purpose": "Too short"}],
    }
    extractor = FakeExtractor([invalid_plan, invalid_plan])
    with pytest.raises(ValueError, match="exact-count structure contract"):
        asyncio.run(generate_outline_first_deck(
            extractor,
            source_text="Source",
            user_instruction="Create five slides",
            target_slides=5,
            presentation_mode="presentation",
            language="en",
        ))


def test_repaired_lecture_outline_keeps_exact_structure_when_role_labels_are_weak(monkeypatch):
    # This test is about the outline structure; the role fields (result, answers) have their own tests.
    from services.deck import outline_first
    monkeypatch.setattr(outline_first, "ROLE_FIELDS_ENABLE", False)
    invalid_plan = {
        "deck_title": "Functions",
        "requirement_spec": [],
        "outline": [{"index": 1, "title": "Only one", "purpose": "Invalid"}],
    }
    repaired_outline = [
        {
            "index": index + 1,
            "title": f"Slide {index + 1}",
            "purpose": "Teach one coherent part",
            "required_components": [],
            "pedagogical_role": "body",
            "layout_hint": "text_only",
        }
        for index in range(6)
    ]
    repaired_outline[0]["layout_hint"] = "intro"
    repaired_outline[-1]["layout_hint"] = "thankyou"
    repaired_outline[-1]["pedagogical_role"] = "summary"
    authored = [
        {
            "title": item["title"],
            "bullets": ["Substantive content."],
            "notes": "Speaker notes.",
            "layout": item["layout_hint"],
            "pedagogical_role": item["pedagogical_role"],
        }
        for item in repaired_outline
    ]
    extractor = FakeExtractor([
        invalid_plan,
        {"deck_title": "Functions", "requirement_spec": [], "outline": repaired_outline},
        {
            "title": "Functions",
            "presentation_mode": "lecture",
            "learning_objectives": [],
            "slides": authored,
        },
    ])

    deck = asyncio.run(generate_outline_first_deck(
        extractor,
        source_text="Functions group reusable behavior.",
        user_instruction="Create six lecture slides about functions.",
        target_slides=6,
        presentation_mode="lecture",
        language="en",
    ))

    assert len(deck["slides"]) == 6
    assert deck["_outline_locked"] is True
    assert len(extractor.messages) == 3


def test_outline_with_roles_outside_the_set_is_sent_back_and_a_late_stray_role_becomes_concept():
    outline = [
        {"index": index + 1, "title": f"Slide {index + 1}", "purpose": "Teach one idea", "required_components": [], "pedagogical_role": "concept", "layout_hint": "text_only"}
        for index in range(5)
    ]
    outline[0]["layout_hint"] = "intro"
    outline[2]["pedagogical_role"] = "deepening"
    outline[-1]["layout_hint"] = "thankyou"
    outline[-1]["pedagogical_role"] = "summary"
    authored = [
        {"title": item["title"], "bullets": ["Complete content."], "notes": "Notes.", "layout": item["layout_hint"], "pedagogical_role": "concept"}
        for item in outline
    ]
    authored[-1]["pedagogical_role"] = "summary"
    extractor = FakeExtractor([
        {"deck_title": "Functions", "requirement_spec": [], "outline": outline},
        {"deck_title": "Functions", "requirement_spec": [], "outline": outline},
        {"title": "Functions", "presentation_mode": "presentation", "slides": authored},
    ])

    asyncio.run(generate_outline_first_deck(
        extractor,
        source_text="Functions group reusable behavior.",
        user_instruction="Create five slides about functions.",
        target_slides=5,
        presentation_mode="presentation",
        language="en",
    ))

    assert len(extractor.messages) == 3
    author_payload = json.loads(extractor.messages[2][-1]["content"])
    assert author_payload["locked_outline"][2]["pedagogical_role"] == "concept"


def _three_slide_outline():
    return [
        {"index": 1, "title": "Cover", "purpose": "Open", "pedagogical_role": "concept", "layout_hint": "intro"},
        {"index": 2, "title": "Idea", "purpose": "Teach", "pedagogical_role": "concept", "layout_hint": "text_only"},
        {"index": 3, "title": "Close", "purpose": "Recap", "pedagogical_role": "summary", "layout_hint": "thankyou"},
    ]


def test_a_relabelled_closing_slide_takes_its_role_from_the_locked_outline():
    slides = [{"title": t, "bullets": ["Point."], "notes": "", "pedagogical_role": "concept"} for t in ("Cover", "Idea", "Close")]
    extractor = FakeExtractor([
        {"deck_title": "T", "requirement_spec": [], "outline": _three_slide_outline()},
        {"title": "T", "slides": slides},
    ])
    deck = asyncio.run(generate_outline_first_deck(
        extractor, source_text="Source.", user_instruction="Three slides.", target_slides=3,
        presentation_mode="presentation", language="en",
    ))
    assert deck["slides"][-1]["pedagogical_role"] == "summary"
    assert len(extractor.messages) == 2  # no repair round for a label


def test_the_author_repair_names_the_missing_slides():
    short = [{"title": t, "bullets": ["Point."], "notes": "", "pedagogical_role": "concept"} for t in ("Cover", "Idea")]
    full = [*short, {"title": "Close", "bullets": ["Recap."], "notes": "", "pedagogical_role": "summary"}]
    extractor = FakeExtractor([
        {"deck_title": "T", "requirement_spec": [], "outline": _three_slide_outline()},
        {"title": "T", "slides": short},
        {"title": "T", "slides": full},
    ])
    deck = asyncio.run(generate_outline_first_deck(
        extractor, source_text="Source.", user_instruction="Three slides.", target_slides=3,
        presentation_mode="presentation", language="en",
    ))
    assert len(deck["slides"]) == 3
    assert "the deck has 2 slides but locked_outline has 3" in extractor.messages[2][-1]["content"]


def test_a_broken_author_repair_keeps_the_usable_first_draft():
    dense = [{"title": t, "bullets": [f"Point {i}." for i in range(9)], "notes": "", "pedagogical_role": "concept"}
             for t in ("Cover", "Idea", "Close")]
    extractor = FakeExtractor([
        {"deck_title": "T", "requirement_spec": [], "outline": _three_slide_outline()},
        {"title": "T", "slides": dense},
        "not json",
    ])
    deck = asyncio.run(generate_outline_first_deck(
        extractor, source_text="Source.", user_instruction="Three slides.", target_slides=3,
        presentation_mode="presentation", language="en",
    ))
    assert [slide["title"] for slide in deck["slides"]] == ["Cover", "Idea", "Close"]
