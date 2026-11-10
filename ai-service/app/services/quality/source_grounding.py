"""Một lượt AI viết lại chữ trên slide cho sát tài liệu nguồn hơn, giữ nguyên bố cục và lượng chữ của từng slide."""
from __future__ import annotations

import json
from typing import Any, Dict

from services.quality.grounding_policy import policy_for_extractor


def _valid_deck(candidate: Any, expected_slides: int) -> bool:
    """Kết quả AI trả về hợp lệ khi là một bài đủ số slide mong đợi."""
    if not isinstance(candidate, dict):
        return False
    slides = candidate.get("slides")
    if not isinstance(slides, list) or len(slides) != expected_slides:
        return False
    for slide in slides:
        if not isinstance(slide, dict):
            return False
        title = str(slide.get("title") or "").strip()
        bullets = slide.get("bullets")
        if not title or not isinstance(bullets, list) or not any(str(b).strip() for b in bullets):
            return False
    return True


def _preserve_lecture_density(
    reviewed: Dict[str, Any],
    original: Dict[str, Any],
) -> Dict[str, Any]:
    """Bài giảng không được bị lượt soát rút slide giảng dạy thành những slide sơ sài."""
    if str(original.get("presentation_mode") or "").strip().lower() != "lecture":
        return reviewed
    reviewed_slides = reviewed.get("slides") or []
    original_slides = original.get("slides") or []
    if len(reviewed_slides) != len(original_slides):
        return reviewed
    compact_roles = {"knowledge_check", "practice", "summary"}
    for new_slide, old_slide in zip(reviewed_slides, original_slides):
        if not isinstance(new_slide, dict) or not isinstance(old_slide, dict):
            continue
        role = str(old_slide.get("pedagogical_role") or "").strip().lower()
        minimum = 3 if role in compact_roles else 4
        new_bullets = [str(x).strip() for x in (new_slide.get("bullets") or []) if str(x).strip()]
        old_bullets = [str(x).strip() for x in (old_slide.get("bullets") or []) if str(x).strip()]
        if len(new_bullets) < minimum and len(old_bullets) >= minimum:
            new_slide["bullets"] = old_bullets
        if old_slide.get("pedagogical_role") and not new_slide.get("pedagogical_role"):
            new_slide["pedagogical_role"] = old_slide["pedagogical_role"]
        if old_slide.get("source_pages") and not new_slide.get("source_pages"):
            new_slide["source_pages"] = old_slide["source_pages"]
    reviewed["presentation_mode"] = "lecture"
    return reviewed


def _preserve_slide_layouts(reviewed: Dict[str, Any], original: Dict[str, Any]) -> Dict[str, Any]:
    """Giữ bố cục của slide khi lượt soát chữ không trả lại thông tin bố cục."""
    reviewed_slides = reviewed.get("slides") or []
    original_slides = original.get("slides") or []
    if len(reviewed_slides) != len(original_slides):
        return reviewed
    for new_slide, old_slide in zip(reviewed_slides, original_slides):
        if not isinstance(new_slide, dict) or not isinstance(old_slide, dict):
            continue
        if old_slide.get("layout") and not new_slide.get("layout"):
            new_slide["layout"] = old_slide["layout"]
    return reviewed


async def improve_deck_source_grounding(
    content_extractor,
    structured: Dict[str, Any],
    raw_content: str,
    *,
    task_id: str = "",
) -> Dict[str, Any]:
    """Đối chiếu bài cuối với văn bản nguồn và sửa chữ cho sát nguồn, không đổi dạng dữ liệu trả về."""
    if not isinstance(structured, dict) or structured.get("_explicit_slide_mode"):
        return structured
    slides = structured.get("slides") or []
    if not isinstance(slides, list) or not slides:
        return structured
    source = str(raw_content or "").strip()
    if len(source) < 160:
        return structured
    if not hasattr(content_extractor, "_request_json_dict"):
        return structured

    expected = len(slides)
    deck_excerpt = {
        "title": structured.get("title") or "Presentation",
        "slides": [
            {
                "title": str(s.get("title") or ""),
                "bullets": [str(b) for b in (s.get("bullets") or [])[:5]],
                "notes": str(s.get("notes") or ""),
            }
            for s in slides
            if isinstance(s, dict)
        ],
    }
    user_instruction = str(getattr(content_extractor, "_user_instruction", "") or "").strip()
    focused_source = str(
        getattr(content_extractor, "_focused_source_content", "") or ""
    )
    source_excerpt = (focused_source or source)[:12000]
    grounding_policy = policy_for_extractor(content_extractor, focused_source or source)
    messages = [
        {
            "role": "system",
            "content": (
                "You are a strict source-grounded presentation editor.\n"
                "Revise the slide deck only to improve fidelity to the source and professional slide quality.\n"
                f"{grounding_policy.instruction_block()}\n"
                "Rules:\n"
                f"- Keep EXACTLY {expected} slides and keep the same JSON schema.\n"
                "- Treat explicit user-requested topics, order, visual types, table columns/rows, and chart series as mandatory requirements.\n"
                "- Ensure every mandatory requested topic has a suitable slide. If one is missing, replace a redundant or lower-priority slide; never silently omit it.\n"
                "- Remove or rewrite every claim, number, percentage, name, or result that is not grounded in the source.\n"
                "- Add missing important source details to the most suitable slide while preserving the requested narrative order.\n"
                "- For lecture decks, retain 4-6 substantive bullets on concept, explanation, and worked-example slides; "
                "knowledge-check, practice, and summary slides may use 3-5. Never shorten a teaching slide into a stub.\n"
                "- Improve vague bullets by replacing them with concrete terms, numbers, names, or results from the source.\n"
                "- Keep related numeric series together on one suitable slide. For example Q1/Q2/Q3/Q4 values must not be split across unrelated slides.\n"
                "- Keep requested comparison/table content together on the same slide; do not mix one comparison row with chart series data.\n"
                "- A requested comparison table must remain recognizable in title/bullets as a comparison and include every requested column or row label.\n"
                "- Preserve all technical terms, proper nouns, numbers, and user intent.\n"
                "- The explicit user instruction is the authoritative scope. Do not replace a requested chapter, "
                "section, audience, or teaching goal with a different part of the source.\n"
                "- Never put internal messages such as 'not supported by the source', 'insufficient evidence', "
                "or comments about retrieval/grounding into slide titles, bullets, or notes.\n"
                "- If a mandatory requested topic has limited direct source support, keep the topic and add only "
                "stable foundational explanation, clearly illustrative examples, or a practice question. "
                "Never invent statistics, quotations, citations, named findings, or document-specific claims.\n"
                "- Do not add chart/table/image fields. Preserve each existing layout value, especially intro and thankyou.\n"
                "Return ONLY valid JSON."
            ),
        },
        {
            "role": "user",
            "content": (
                "EXPLICIT USER INSTRUCTION:\n"
                f"{user_instruction or '(none)'}\n\n"
                "SOURCE EXCERPT:\n"
                f"{source_excerpt}\n\n"
                "CURRENT DECK JSON:\n"
                f"{json.dumps(deck_excerpt, ensure_ascii=False)}"
            ),
        },
    ]
    try:
        reviewed = await content_extractor._request_json_dict(
            messages,
            target_slides=expected,
            fast_mode=False,
            compose_mode=True,
            structured_output="slide_deck",
        )
        if not _valid_deck(reviewed, expected):
            print(f"[slide_quality] source grounding skipped: invalid deck for task {task_id}")
            return structured
        reviewed = _preserve_slide_layouts(reviewed, structured)
        reviewed = _preserve_lecture_density(reviewed, structured)
        normalized = content_extractor._normalize_structured_content(reviewed)
        from services.quality.text_review import (
            improve_slide_titles_quality,
            improve_speaker_notes_quality,
        )
        normalized = await improve_slide_titles_quality(
            content_extractor,
            normalized,
            source_language=(getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"),
        )
        normalized = await improve_speaker_notes_quality(
            content_extractor,
            normalized,
            source_language=(getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"),
        )
        print(f"[slide_quality] source grounding applied for task {task_id}")
        return normalized
    except Exception as e:
        print(f"[slide_quality] source grounding failed for task {task_id}: {e}")
        return structured
