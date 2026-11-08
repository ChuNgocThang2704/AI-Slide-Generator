"""Sửa một bài đã hoàn thành theo lời nhắn của người dùng.

build_revised_slide_spec_payload làm trọn một lần sửa: AI đọc lời nhắn (revision/intent.py), viết lại các slide
được nhắc tới hoặc cả bài, giữ nguyên phần còn lại, đổi số slide hay dịch bài khi được yêu cầu, dựng lại bảng,
biểu đồ, ảnh của các slide đã đổi, rồi đóng gói thành slide spec (deck/spec_payload.py).
review_revised_spec_payload soát bản sửa: slide nào lời nhắn không đụng tới thì phải giữ nguyên.
Hàm này được gọi từ job sửa bài (services/tasks/revision_job.py), không gọi trực tiếp từ route.
"""
from typing import Any, Dict, List, Optional
import json
import re

from services.content.extractor import ContentExtractor, TaskCancelledError
from services.visuals.charts import build_chart_specs_for_slides
from services.visuals.tables import build_table_specs_for_slides
from services.images import build_image_paths_for_slides
from services.visuals.visual_plan import build_visual_plan
from services.deck.finalize import assert_deck_structure_locked
from services.deck.generation_context import GenerationContext, GenerationMode, bind_legacy_extractor_state
from services.source.plan_limits import plan_slide_maximum
from services.revision.rules import (
    apply_explicit_chart_type_targets as _apply_explicit_chart_type_targets,
    explicit_slide_instruction_from_prompt as _explicit_slide_instruction_from_prompt,
    fold_revision_text as _fold_revision_text,
    internal_slide_to_spec_row as _internal_slide_to_spec_row,
)

from services.content.factory import new_task_extractor
from services.deck.spec_payload import (
    build_slide_spec_payload,
    complete_bullets_from_previous,
)


def review_revised_spec_payload(
    spec_payload: Dict[str, Any],
    *,
    previous_structured_content: Dict[str, Any],
    revision_prompt: str,
    plan_targets: List[int],
    wants_deck_restructure: bool,
    forced_table_targets: set[int],
    fallback_table: Optional[Dict[str, Any]],
    chart_type_targets: Dict[int, str],
    wants_image_revision: bool,
    image_instruction_targets: List[int],
    untouched_slides: Optional[Dict[int, Dict[str, Any]]] = None,
    expected_bullet_count: Optional[int] = None,
) -> Dict[str, Any]:
    """Cổng kiểm tra cuối (không dùng AI) cho kết quả sửa bài trước khi trả về: so với bản trước đó để phát hiện chỗ bị mất hoặc đổi ngoài ý muốn.

    `expected_bullet_count` là số ý người dùng yêu cầu, theo cách lời nhắn đã được đọc (services/revision/intent.py)."""
    deck = spec_payload.get("deck") if isinstance(spec_payload, dict) else None
    slides = deck.get("slides") if isinstance(deck, dict) else None
    if not isinstance(slides, list):
        return spec_payload

    old_slides = [
        s for s in (previous_structured_content.get("slides") or [])
        if isinstance(s, dict)
    ]
    issues: List[Dict[str, Any]] = []
    fixes: List[Dict[str, Any]] = []
    target_set = set(plan_targets or [])

    if not wants_deck_restructure and old_slides:
        if len(slides) != len(old_slides):
            issues.append({
                "type": "slide_count_changed",
                "expected": len(old_slides),
                "actual": len(slides),
            })
            normalized: List[Dict[str, Any]] = []
            for idx, old_slide in enumerate(old_slides):
                if idx < len(slides) and idx in target_set and isinstance(slides[idx], dict):
                    normalized.append(slides[idx])
                else:
                    normalized.append(_internal_slide_to_spec_row(idx, old_slide))
            slides[:] = normalized
            fixes.append({"type": "restored_slide_count", "count": len(slides)})

        for idx, old_slide in enumerate(old_slides):
            if idx in target_set or idx >= len(slides):
                continue
            if not isinstance(slides[idx], dict):
                slides[idx] = _internal_slide_to_spec_row(idx, old_slide)
                fixes.append({"type": "restored_non_target_slide", "slide": idx + 1})
                continue
            old_row = _internal_slide_to_spec_row(idx, old_slide)
            comparable_keys = ("title", "bullets", "notes", "layout", "table", "chart", "image")
            if any(slides[idx].get(k) != old_row.get(k) for k in comparable_keys):
                slides[idx] = old_row
                fixes.append({"type": "restored_non_target_slide", "slide": idx + 1})

    # The table, chart and wording passes run over the whole deck; on an add/delete they reworded
    # untouched slides and de-duplicated an existing table away against the new one.
    for idx, old_slide in (untouched_slides or {}).items():
        if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
            continue
        old_row = _internal_slide_to_spec_row(idx, old_slide)
        if any(slides[idx].get(k) != old_row.get(k) for k in ("title", "bullets", "notes", "layout", "table", "chart")):
            slides[idx] = {**slides[idx], **old_row, "slide_id": slides[idx].get("slide_id") or old_row["slide_id"]}
            fixes.append({"type": "restored_untouched_slide", "slide": idx + 1})

    for idx in sorted(forced_table_targets or set()):
        if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
            continue
        table = slides[idx].get("table")
        folded_prompt = _fold_revision_text(revision_prompt)
        has_explicit_table_shape = bool(
            re.search(r"\b(?:cot|column|header)s?\b", folded_prompt)
            and re.search(r"\b(?:hang|row)s?\b", folded_prompt)
        )
        if fallback_table and has_explicit_table_shape and isinstance(table, dict):
            expected_headers = {
                _fold_revision_text(value).strip()
                for value in (fallback_table.get("headers") or [])
                if str(value or "").strip()
            }
            actual_headers = {
                _fold_revision_text(value).strip()
                for value in (table.get("headers") or [])
                if str(value or "").strip()
            }
            expected_rows = {
                _fold_revision_text(row[0]).strip()
                for row in (fallback_table.get("rows") or [])
                if isinstance(row, list) and row and str(row[0] or "").strip()
            }
            actual_rows = {
                _fold_revision_text(row[0]).strip()
                for row in (table.get("rows") or [])
                if isinstance(row, list) and row and str(row[0] or "").strip()
            }
            if not expected_headers.issubset(actual_headers) or not expected_rows.issubset(actual_rows):
                slides[idx]["table"] = fallback_table
                table = fallback_table
                fixes.append({"type": "enforced_explicit_table_shape", "slide": idx + 1})
        if fallback_table and not (
            isinstance(table, dict) and table.get("headers") and table.get("rows")
        ):
            slides[idx]["table"] = fallback_table
            table = fallback_table
            fixes.append({"type": "enforced_table_from_prompt", "slide": idx + 1})
        if (
            not isinstance(table, dict)
            or not table.get("headers")
            or not table.get("rows")
            or any(
                not isinstance(row, list)
                or len(row) != len(table.get("headers") or [])
                or any(not str(cell or "").strip() for cell in row)
                for row in (table.get("rows") or [])
            )
        ):
            issues.append({"type": "missing_or_invalid_table", "slide": idx + 1})
        slides[idx].pop("chart", None)
        slides[idx].pop("image", None)
        slides[idx]["layout"] = "text_table"
        slides[idx]["primary_visual"] = "table"

    for idx, chart_type in (chart_type_targets or {}).items():
        if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
            continue
        chart = slides[idx].get("chart")
        if isinstance(chart, dict):
            chart["chart_type"] = chart_type
            chart["type"] = chart_type
            slides[idx]["layout"] = "text_chart"
            slides[idx]["primary_visual"] = "chart"
            fixes.append({"type": "enforced_chart_type", "slide": idx + 1, "chart_type": chart_type})
        else:
            issues.append({"type": "missing_chart_for_requested_chart_type", "slide": idx + 1})

    if wants_image_revision:
        for idx in image_instruction_targets or []:
            if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
                continue
            slides[idx].pop("table", None)
            slides[idx].pop("chart", None)
            slides[idx]["layout"] = "text_image"
            slides[idx]["primary_visual"] = "image"
            if not isinstance(slides[idx].get("image"), dict):
                issues.append({"type": "missing_image_after_image_revision", "slide": idx + 1})

    if expected_bullet_count is not None:
        for idx in sorted(target_set):
            if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
                continue
            bullets = [
                str(item).strip()
                for item in (slides[idx].get("bullets") or [])
                if str(item).strip()
            ]
            if len(bullets) > expected_bullet_count:
                slides[idx]["bullets"] = bullets[:expected_bullet_count]
                fixes.append({
                    "type": "enforced_exact_bullet_count",
                    "slide": idx + 1,
                    "count": expected_bullet_count,
                })
            elif len(bullets) < expected_bullet_count:
                issues.append({
                    "type": "bullet_count_mismatch",
                    "slide": idx + 1,
                    "expected": expected_bullet_count,
                    "actual": len(bullets),
                })

    for idx, slide in enumerate(slides):
        if not isinstance(slide, dict):
            continue
        if not str(slide.get("slide_id") or "").strip():
            old_slide_id = (
                old_slides[idx].get("slide_id")
                if idx < len(old_slides) and isinstance(old_slides[idx], dict)
                else None
            )
            slide["slide_id"] = str(old_slide_id or f"slide-{idx + 1:03d}")
        slide["index"] = idx
        if slide.get("table"):
            slide["layout"] = "text_table"
            slide["primary_visual"] = "table"
        elif slide.get("chart"):
            slide["layout"] = "text_chart"
            slide["primary_visual"] = "chart"
        elif slide.get("image"):
            slide["layout"] = "text_image"
            slide["primary_visual"] = "image"
        else:
            slide["primary_visual"] = None

    spec_payload["post_review"] = {
        "kind": "revise_contract_qa",
        "prompt_excerpt": str(revision_prompt or "")[:300],
        "issues": issues,
        "fixes": fixes,
        "ok": not issues,
    }
    return spec_payload


async def build_revised_slide_spec_payload(
    *,
    task_id: str,
    previous_structured_content: Dict[str, Any],
    revision_prompt: str,
    slide_theme: Optional[str],
    want_images: bool,
    image_limit: int,
    plan: str,
    should_stop,
    target_slide_indices: Optional[List[int]] = None,
    context_slide_number: Optional[int] = None,
    content_extractor_instance: Optional[ContentExtractor] = None,
    user_authored: bool = False,
) -> Dict[str, Any]:
    """Làm trọn một lần sửa bài: hiểu lời nhắn, AI viết lại các slide được nhắc tới, giữ nguyên phần còn lại, dựng lại bảng, biểu đồ, ảnh khi cần rồi đóng gói kết quả."""
    from services.deck.presentation_mode import lock_presentation_mode

    # Keep the optional fallback for internal callers while request paths pass an
    # isolated instance. The local binding prevents accidental use of shared state.
    content_extractor = content_extractor_instance or new_task_extractor(task_id)

    existing_mode = str(
        previous_structured_content.get("presentation_mode") or "presentation"
    ).strip().lower()
    if existing_mode not in {"lecture", "presentation"}:
        existing_mode = "presentation"
    existing_decision = previous_structured_content.get("mode_decision")
    if not isinstance(existing_decision, dict):
        existing_decision = {
            "mode": existing_mode,
            "confidence": 1.0,
            "provider": "existing_deck",
            "reason": "Preserved from the deck being revised.",
        }
    old_slides = previous_structured_content.get("slides") or []
    bind_legacy_extractor_state(
        content_extractor,
        GenerationContext(
            task_id=task_id,
            mode=GenerationMode.REVISION,
            user_instruction=revision_prompt,
            target_slides=max(2, len(old_slides)),
            output_language=str(getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"),
            presentation_mode=existing_mode,
        ).evolve(mode_decision=existing_decision),
    )
    revision_plan = await content_extractor.plan_slide_revision(
        previous_structured_content,
        revision_prompt,
        context_slide_number=context_slide_number,
    )
    planner_succeeded = bool(revision_plan.get("planner_succeeded"))
    # The request is read once (services/revision/intent.py): the planner's reading when it answered,
    # the keyword rules only when it failed. Every step below uses this reading.
    from services.revision.intent import added_indices as _intent_added_indices, read_revision_request
    intent = read_revision_request(
        revision_plan.get("intent_raw"),
        planner_succeeded=planner_succeeded,
        slide_count=len(old_slides),
        context_slide_number=context_slide_number,
    )
    if not planner_succeeded and not target_slide_indices and not intent.edit:
        # The AI could not read the request, and no slide was chosen: guessing from keywords would edit
        # the wrong slides without telling anyone, so the deck is left as it is.
        raise RuntimeError(
            "Hệ thống chưa đọc được yêu cầu chỉnh sửa lúc này (AI tạm thời không phản hồi). "
            "Bài được giữ nguyên, bạn vui lòng thử lại sau ít phút."
        )
    # "Shorten the deck to 8 slides": the deck is brought to that size first, then revised as a whole.
    if intent.total_slides and not target_slide_indices and old_slides:
        maximum = plan_slide_maximum(plan)
        resized = await content_extractor._force_slide_count_exact(
            previous_structured_content, min(intent.total_slides, maximum),
        )
        previous_structured_content = {**previous_structured_content, **resized}
        old_slides = previous_structured_content.get("slides") or []
        # Slide numbers the request gave refer to the deck before resizing: they no longer apply.
        intent.titles, intent.visuals, intent.chart_types, intent.keep_text = {}, {}, {}, {}
        intent.edit, intent.keep = [], []
        revision_plan = {**revision_plan, "scope": "deck", "target_slide_numbers": []}
    explicit_add_count = intent.add_count
    explicit_delete_targets = list(intent.delete)
    explicit_title_overrides = dict(intent.titles)
    explicit_visual_targets = dict(intent.visuals)
    content_extractor._revision_target_language = intent.language
    if revision_plan.get("unclear") and not target_slide_indices:
        # Rewriting the deck for a request nobody can read only damages it.
        raise RuntimeError(
            "Chưa hiểu yêu cầu chỉnh sửa. Hãy mô tả rõ hơn, ví dụ: \"Rút gọn slide 3\" hoặc \"Thêm 1 slide về ...\"."
        )
    plan_targets = [
        int(n) - 1
        for n in (revision_plan.get("target_slide_numbers") or [])
        if isinstance(n, int) or str(n).isdigit()
    ]
    plan_targets = [
        idx
        for idx in plan_targets
        if 0 <= idx < len(previous_structured_content.get("slides") or [])
    ]
    # Slides the request itself names ("slide 3", "this slide" with the open slide) are the edit scope;
    # the planner's scope is used when the request names none. Slides the user said to keep stay out.
    if intent.edit:
        plan_targets = list(intent.edit)
        revision_plan = {**revision_plan, "target_slide_numbers": [index + 1 for index in plan_targets]}
    if not plan_targets and target_slide_indices:
        plan_targets = list(target_slide_indices)
    if not plan_targets and explicit_title_overrides:
        plan_targets = sorted(explicit_title_overrides.keys())
    plan_targets = [index for index in plan_targets if index not in set(intent.keep)]

    op_types = {
        str(op.get("type") or "").strip().lower()
        for op in (revision_plan.get("operations") or [])
        if isinstance(op, dict)
    }
    if explicit_add_count or explicit_delete_targets:
        op_types.add("restructure_deck")
    if explicit_title_overrides:
        op_types.add("rewrite_text")
    text_ops = {"rewrite_text", "change_layout", "restructure_deck"}
    wants_text_revision = bool(op_types & text_ops)
    wants_image_revision = "regenerate_image" in op_types
    wants_deck_restructure = "restructure_deck" in op_types or (
        revision_plan.get("scope") == "deck" and not plan_targets
    )
    changed_fields: List[str] = []

    # A request that only asks for a translation is not handed to the deck rewriter (which
    # reorders and reinvents slides while it "translates"): every string is translated in place.
    pure_translation_target = intent.language
    translation_is_whole_request = bool(pure_translation_target) and not (
        explicit_add_count or explicit_delete_targets or explicit_title_overrides
        or intent.visuals or intent.bullet_count
    ) and (
        intent.translate_only if intent.translate_only is not None
        # The planner named a language but not whether that is all: a short request is.
        else len(str(revision_prompt or "").split()) <= 14
    )
    translated_in_place = None
    if translation_is_whole_request:
        from services.visuals.translate import translate_deck_text
        # Only slides the user named or selected narrow a translation; the planner's own target
        # list is a guess (it tends to leave the closing slide out of "the whole deck").
        translation_targets = list(target_slide_indices or []) or list(intent.edit)
        translated_in_place = await translate_deck_text(
            content_extractor, previous_structured_content, pure_translation_target, translation_targets or None,
        )

    if translated_in_place is not None:
        revised = translated_in_place
        # Later steps put back every slide outside plan_targets: they must cover what was translated.
        plan_targets = list(translation_targets) or list(range(len(old_slides)))
        changed_fields.append("text" if plan_targets else "deck")
    elif wants_deck_restructure:
        revised = await content_extractor.revise_slide_deck(
            previous_structured_content,
            revision_prompt,
        )
        changed_fields.append("deck")
    elif wants_text_revision and plan_targets:
        revised = await content_extractor.revise_selected_slides(
            previous_structured_content,
            revision_prompt,
            plan_targets,
        )
        changed_fields.append("text")
    elif wants_text_revision:
        revised = await content_extractor.revise_slide_deck(
            previous_structured_content,
            revision_prompt,
        )
        changed_fields.append("text")
    else:
        revised = {
            "title": previous_structured_content.get("title") or "Bài thuyết trình",
            "slides": [dict(s) for s in (previous_structured_content.get("slides") or []) if isinstance(s, dict)],
        }

    revised = lock_presentation_mode(revised, existing_decision)

    if wants_deck_restructure and old_slides:
        revised_slides = [
            slide for slide in (revised.get("slides") or []) if isinstance(slide, dict)
        ]
        if explicit_delete_targets:
            revised_slides = [
                dict(slide)
                for idx, slide in enumerate(old_slides)
                if idx not in set(explicit_delete_targets) and isinstance(slide, dict)
            ]
        if explicit_add_count:
            expected_count = len(old_slides) + explicit_add_count
            # Keep the model's requested insertion position when the returned
            # deck already has the exact count. Recompose only on mismatch.
            if len(revised_slides) != expected_count:
                revised_with_count = await content_extractor._force_slide_count_exact(
                    {**revised, "slides": revised_slides},
                    expected_count,
                )
                revised_slides = [
                    dict(slide)
                    for slide in (revised_with_count.get("slides") or [])
                    if isinstance(slide, dict)
                ]
        revised["slides"] = revised_slides

    new_slide_count = len(revised.get("slides") or [])
    added_slide_indices = _intent_added_indices(intent, len(old_slides), new_slide_count) or []
    if not added_slide_indices and explicit_add_count and new_slide_count > len(old_slides):
        # The request gave no position: the new slides go at the end (in front of a closing slide, below).
        added = min(explicit_add_count, new_slide_count - len(old_slides))
        added_slide_indices = list(range(new_slide_count - added, new_slide_count))
    if added_slide_indices:
        model_slides = [
            slide for slide in (revised.get("slides") or []) if isinstance(slide, dict)
        ]
        additions = [
            dict(model_slides[idx])
            for idx in added_slide_indices
            if 0 <= idx < len(model_slides)
        ]
        # Existing slides are immutable during an add operation. Rebuild from
        # the saved originals and insert only the newly generated candidates.
        rebuilt = [dict(slide) for slide in old_slides if isinstance(slide, dict)]
        # A deck that ends on a closing slide gets its new content in front of it, not after it.
        last_old = old_slides[-1] if old_slides and isinstance(old_slides[-1], dict) else {}
        if (
            str(last_old.get("layout") or "").strip().lower() in {"thankyou", "thank_you", "closing"}
            and min(added_slide_indices) >= len(rebuilt)
            and len(rebuilt) >= 2
        ):
            added_slide_indices = [idx - 1 for idx in added_slide_indices]
        for offset, target_idx in enumerate(added_slide_indices):
            if offset >= len(additions):
                break
            rebuilt.insert(max(0, min(target_idx, len(rebuilt))), additions[offset])
        revised["slides"] = rebuilt
        addition_prompt = (
            "Rewrite only the newly added slide(s) so they satisfy the user's request exactly. "
            "Keep them distinct from existing slides, preserve the requested topic, intent, language, "
            "bullet count, visual requirement, and insertion purpose. Do not replace the request with "
            "a merely related example or opportunity.\n\nOriginal user request:\n"
            f"{revision_prompt}"
        )
        revised = await content_extractor.revise_selected_slides(
            revised,
            addition_prompt,
            added_slide_indices,
        )
        from services.quality.title_case import sentence_case_deck_titles
        title_of_deck = revised.get("title")
        sentence_case_deck_titles(revised, added_slide_indices)
        revised["title"] = title_of_deck

    # A deck-level wording/layout revision must not silently add or remove slides.
    # Slide count changes are allowed only when the request explicitly asks for them.
    if old_slides and not explicit_add_count and not explicit_delete_targets:
        revised_slides = [
            slide for slide in (revised.get("slides") or []) if isinstance(slide, dict)
        ]
        if len(revised_slides) != len(old_slides):
            revised = await content_extractor._force_slide_count_exact(
                revised,
                len(old_slides),
            )

    # A translation must carry every point across. The model tends to summarise while it translates
    # (on the one-call deck rewrite and on single slides alike), so a slide that came back with fewer
    # bullets is translated again by itself, bullet by bullet.
    if (
        intent.language
        and old_slides and not explicit_add_count and not explicit_delete_targets
        and len(revised.get("slides") or []) == len(old_slides)
    ):
        def _count(slide: Any) -> int:
            """Đếm số gạch đầu dòng không rỗng của một slide."""
            return len([b for b in ((slide or {}).get("bullets") or []) if str(b).strip()]) if isinstance(slide, dict) else 0
        shortened = [
            idx for idx, (new_slide, old_slide) in enumerate(zip(revised["slides"], old_slides))
            if _count(new_slide) < _count(old_slide)
        ]
        if shortened:
            print(f"[revise-spec] translation dropped bullets on slides {shortened}; translating them one by one")
            try:
                for idx in shortened:
                    wanted = _count(old_slides[idx])
                    retry_base = {**revised, "slides": [
                        dict(old_slides[i]) if i == idx else slide
                        for i, slide in enumerate(revised["slides"])
                    ]}
                    retried = await content_extractor.revise_selected_slides(
                        retry_base,
                        f"{revision_prompt} MANDATORY: translate this slide bullet by bullet. Return exactly "
                        f"{wanted} bullets, in the same order, one for each original bullet; do not merge, drop or "
                        "summarise any of them.",
                        [idx],
                    )
                    retried_slides = retried.get("slides") or []
                    if idx < len(retried_slides) and _count(retried_slides[idx]) > _count(revised["slides"][idx]):
                        revised["slides"][idx] = retried_slides[idx]
            except Exception as translation_retry_error:
                print(f"[revise-spec] per-slide translation retry failed: {translation_retry_error!r}")

    # A deck-wide rewrite (fix wording, translate, change tone) returns text only: each slide keeps
    # the table, chart, picture and layout it had, and the cover stays a cover.
    if (
        wants_deck_restructure and old_slides and not explicit_add_count and not explicit_delete_targets
        and len(revised.get("slides") or []) == len(old_slides)
    ):
        for idx, (new_slide, old_slide) in enumerate(zip(revised["slides"], old_slides)):
            if not isinstance(new_slide, dict) or not isinstance(old_slide, dict) or idx in explicit_visual_targets:
                continue
            for key in ("table", "chart"):
                if isinstance(old_slide.get(key), dict) and not isinstance(new_slide.get(key), dict):
                    new_slide[key] = old_slide[key]
            if old_slide.get("image_url") and not new_slide.get("image_url"):
                new_slide["image_url"] = old_slide["image_url"]
            if old_slide.get("layout"):
                new_slide["layout"] = old_slide["layout"]
            if old_slide.get("slide_id") and not new_slide.get("slide_id"):
                new_slide["slide_id"] = old_slide["slide_id"]
            old_bullets = [b for b in (old_slide.get("bullets") or []) if str(b).strip()]
            if idx == 0 and str(old_slide.get("layout") or "").lower() in {"intro", "title"}:
                new_slide["bullets"] = (new_slide.get("bullets") or [])[: max(1, len(old_bullets))]

    if plan_targets and old_slides and not wants_deck_restructure:
        revised_slides = [
            slide for slide in (revised.get("slides") or []) if isinstance(slide, dict)
        ]
        selected_slide_map: Dict[int, Dict[str, Any]] = {}
        if len(revised_slides) == len(plan_targets) and len(revised_slides) != len(old_slides):
            selected_slide_map = {
                target_idx: revised_slides[pos]
                for pos, target_idx in enumerate(plan_targets)
                if pos < len(revised_slides)
            }

        normalized_slides: List[Dict[str, Any]] = []
        for idx, old_slide in enumerate(old_slides):
            if not isinstance(old_slide, dict):
                continue
            candidate = selected_slide_map.get(idx)
            if candidate is None and idx < len(revised_slides):
                candidate = revised_slides[idx]
            normalized_slides.append(
                dict(candidate) if idx in plan_targets and isinstance(candidate, dict) else dict(old_slide)
            )
        revised["slides"] = normalized_slides

    # "Giữ nguyên slide 2" on a deck-wide edit: those slides come back exactly as they were.
    if intent.keep and old_slides and not explicit_add_count and not explicit_delete_targets:
        kept_slides = revised.get("slides") or []
        if len(kept_slides) == len(old_slides):
            for idx in intent.keep:
                if 0 <= idx < len(old_slides) and isinstance(old_slides[idx], dict):
                    kept_slides[idx] = dict(old_slides[idx])

    if explicit_title_overrides:
        for idx, title in explicit_title_overrides.items():
            slides = revised.get("slides") or []
            if 0 <= idx < len(slides) and isinstance(slides[idx], dict):
                if idx < len(old_slides) and isinstance(old_slides[idx], dict):
                    slides[idx] = dict(old_slides[idx])
                slides[idx]["title"] = title

    for idx, slide in enumerate(revised.get("slides") or []):
        if not isinstance(slide, dict):
            continue
        if not wants_deck_restructure and idx < len(old_slides) and isinstance(old_slides[idx], dict):
            old_slide = old_slides[idx]
            if plan_targets and idx not in plan_targets:
                revised["slides"][idx] = dict(old_slide)
                continue
            if not slide.get("image_url") and old_slide.get("image_url"):
                slide["image_url"] = old_slide.get("image_url")
            if old_slide.get("slide_id") and not slide.get("slide_id"):
                slide["slide_id"] = old_slide.get("slide_id")
            if idx in plan_targets and idx not in explicit_visual_targets:
                # Text edits must not silently convert image/table/chart slides.
                for key in ("table", "chart"):
                    if isinstance(old_slide.get(key), dict):
                        slide[key] = old_slide.get(key)
                    else:
                        slide.pop(key, None)
                if old_slide.get("image_url"):
                    slide["image_url"] = old_slide.get("image_url")
                else:
                    slide.pop("image_url", None)
                slide["layout"] = old_slide.get("layout") or slide.get("layout")
                # A cover stays a cover: a rewrite must not turn its one-line subtitle into body bullets.
                if idx == 0 and str(old_slide.get("layout") or "").lower() in {"intro", "title"}:
                    kept = max(1, len([b for b in (old_slide.get("bullets") or []) if str(b).strip()]))
                    slide["bullets"] = (slide.get("bullets") or [])[:kept]
            if idx not in plan_targets:
                if "table" not in slide and isinstance(old_slide.get("table"), dict):
                    slide["table"] = old_slide.get("table")
                if "chart" not in slide and isinstance(old_slide.get("chart"), dict):
                    slide["chart"] = old_slide.get("chart")

    expected_bullet_count = intent.bullet_count
    count_contract_targets = sorted(set(plan_targets) | set(added_slide_indices))
    if expected_bullet_count is not None and count_contract_targets and wants_text_revision:
        revised_slides = revised.get("slides") or []
        mismatch_targets = [
            idx for idx in count_contract_targets
            if 0 <= idx < len(revised_slides)
            and isinstance(revised_slides[idx], dict)
            and len([b for b in (revised_slides[idx].get("bullets") or []) if str(b).strip()])
            != expected_bullet_count
        ]
        if mismatch_targets:
            retry_prompt = (
                f"{revision_prompt}\n\nMANDATORY OUTPUT CONTRACT: Each targeted slide must contain EXACTLY "
                f"{expected_bullet_count} bullet points, neither fewer nor more. Return complete slide content."
            )
            try:
                retry_result = await content_extractor.revise_selected_slides(
                    revised,
                    retry_prompt,
                    mismatch_targets,
                )
                retry_slides = [
                    slide for slide in (retry_result.get("slides") or [])
                    if isinstance(slide, dict)
                ] if isinstance(retry_result, dict) else []
                for pos, idx in enumerate(mismatch_targets):
                    candidate = None
                    if len(retry_slides) == len(mismatch_targets):
                        candidate = retry_slides[pos]
                    elif idx < len(retry_slides):
                        candidate = retry_slides[idx]
                    if not isinstance(candidate, dict):
                        continue
                    candidate_bullets = [
                        str(item).strip()
                        for item in (candidate.get("bullets") or [])
                        if str(item).strip()
                    ]
                    if len(candidate_bullets) >= expected_bullet_count:
                        candidate["bullets"] = candidate_bullets[:expected_bullet_count]
                        if idx < len(old_slides) and isinstance(old_slides[idx], dict):
                            if not candidate.get("image_url") and old_slides[idx].get("image_url"):
                                candidate["image_url"] = old_slides[idx].get("image_url")
                            if old_slides[idx].get("slide_id") and not candidate.get("slide_id"):
                                candidate["slide_id"] = old_slides[idx].get("slide_id")
                        revised_slides[idx] = candidate
            except Exception as count_retry_error:
                print(f"[revise-spec] exact bullet-count retry failed: {count_retry_error!r}")

        # Never let a verbose model response exceed an explicit exact count.
        for idx in count_contract_targets:
            if not (0 <= idx < len(revised_slides)) or not isinstance(revised_slides[idx], dict):
                continue
            bullets = [
                str(item).strip()
                for item in (revised_slides[idx].get("bullets") or [])
                if str(item).strip()
            ]
            if len(bullets) > expected_bullet_count:
                revised_slides[idx]["bullets"] = bullets[:expected_bullet_count]
            elif len(bullets) < expected_bullet_count:
                folded_prompt = _fold_revision_text(revision_prompt)
                removes_content = bool(re.search(
                    r"\b(?:xoa|bo|loai\s+bo|remove|delete|omit|exclude)\b",
                    folded_prompt,
                ))
                if not removes_content and idx < len(old_slides) and isinstance(old_slides[idx], dict):
                    revised_slides[idx]["bullets"] = complete_bullets_from_previous(
                        bullets,
                        old_slides[idx].get("bullets") or [],
                        expected_bullet_count,
                    )

    if wants_image_revision:
        image_instruction_targets = plan_targets or list(range(len(revised.get("slides") or [])))
        for idx in image_instruction_targets:
            slides = revised.get("slides") or []
            if 0 <= idx < len(slides) and isinstance(slides[idx], dict):
                # Trích đoạn instruction riêng cho từng slide thay vì dùng toàn bộ revision_prompt.
                # Tránh LLM thấy lệnh không liên quan (vd. sửa bảng slide khác) khi generate ảnh.
                slide_instruction = _explicit_slide_instruction_from_prompt(revision_prompt, idx)
                slides[idx]["_image_revision_instruction"] = slide_instruction or revision_prompt

    if await should_stop():
        raise TaskCancelledError()

    from services.quality.text_review import improve_slide_titles_quality, improve_speaker_notes_quality
    # (An in-place translation is already faithful: polishing its titles or notes would rewrite them.)
    if not wants_deck_restructure and translated_in_place is None:
        revised = await improve_slide_titles_quality(
            content_extractor,
            revised,
            source_language=(getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"),
        )
        revised = await improve_speaker_notes_quality(
            content_extractor,
            revised,
            source_language=(getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"),
        )
    if wants_text_revision and not wants_deck_restructure:
        from services.quality.deck_coherence import improve_deck_coherence
        from services.quality.technical import validate_technical_content
        revised, technical_issues = validate_technical_content(revised)
        # The coherence pass re-narrates a slide to fit the deck's story. That is a fair polish for
        # a deck the AI wrote, but on a deck the user brought (an opened PPTX) it turned a chapter
        # list into a different slide altogether, after the rewrite that was actually asked for.
        # ... and a translation is faithful by definition: the coherence pass would drop the bullets it
        # judges redundant, which is an edit nobody asked for.
        if not user_authored and not intent.language:
            revised = await improve_deck_coherence(
                content_extractor,
                revised,
                task_id=task_id,
                allowed_indices=plan_targets or None,
                precomputed_issues=technical_issues,
            )

    # A translated deck gets its tables and charts translated too (they are carried over as they were).
    translation_target = intent.language
    if translation_target:
        from services.visuals.translate import restore_dropped_bullets, translate_visual_text
        await translate_visual_text(content_extractor, revised, translation_target)
        # Whatever the passes above did, no slide leaves a translation with fewer points than it had.
        if not explicit_add_count and not explicit_delete_targets:
            await restore_dropped_bullets(content_extractor, revised, old_slides, translation_target)

    # What this revision wrote gets the same independent review as a generated deck. Not a deck the user
    # brought or a translation (neither is ours to correct), and not a deck built from a document: the
    # document is not available here, and a figure from it must not be "corrected" from memory.
    from_document = any(isinstance(s, dict) and s.get("source_pages") for s in old_slides)
    if not user_authored and not translation_target and not from_document:
        from services.quality.deck_review import review_deck

        # What was written is known; comparing text would also pick up slides the clean-up passes
        # merely tidied, which the user did not ask to touch.
        if explicit_add_count or explicit_delete_targets:
            written = list(added_slide_indices)
        elif plan_targets:
            written = list(plan_targets)
        else:
            written = list(range(len(revised.get("slides") or [])))
        revised = await review_deck(content_extractor, revised, request=revision_prompt or "", only_indices=written)

    # The title the user typed is final: the title-quality and coherence passes above may reword
    # any title, and "Vận động đúng cách" is what they asked for, not a better one.
    for idx, title in explicit_title_overrides.items():
        slides = revised.get("slides") or []
        if 0 <= idx < len(slides) and isinstance(slides[idx], dict):
            slides[idx]["title"] = title

    revised = lock_presentation_mode(revised, existing_decision)

    from services.deck.finalize import (
        assign_stable_slide_ids,
        deck_structure_signature,
    )
    # Revision must preserve the user's existing boundaries. Generation uses
    # _ensure_deck_boundaries, but applying it here can rewrite or re-add a
    # cover/closing slide after an explicit add/delete operation.
    revised = assign_stable_slide_ids(revised)
    locked_signature = deck_structure_signature(revised)
    revised["_structure_locked"] = True
    revised["_structure_signature"] = list(locked_signature)

    if translated_in_place is not None:
        # A translation changes no layout: each slide keeps the visual it had, and nobody
        # re-plans (or re-composes into columns) a deck that was only translated.
        visual_plan = {}
        for idx, slide in enumerate(revised.get("slides") or []):
            if not isinstance(slide, dict):
                continue
            if isinstance(slide.get("table"), dict):
                visual_plan[idx] = "table"
            elif isinstance(slide.get("chart"), dict):
                visual_plan[idx] = "chart"
            elif slide.get("image_url") or "image" in str(slide.get("layout") or "").lower():
                visual_plan[idx] = "image"
            else:
                visual_plan[idx] = "none"
    else:
        visual_plan = await build_visual_plan(
            content_extractor,
            revised,
            revision_prompt or "",
            want_images=want_images,
        )
    explicit_visual_targets = {
        idx: visual for idx, visual in intent.visuals.items() if idx < len(revised.get("slides") or [])
    }
    for idx in explicit_title_overrides:
        if idx in explicit_visual_targets or idx >= len(old_slides):
            continue
        old_slide = old_slides[idx] if isinstance(old_slides[idx], dict) else {}
        if isinstance(old_slide.get("table"), dict):
            visual_plan[idx] = "table"
        elif isinstance(old_slide.get("chart"), dict):
            visual_plan[idx] = "chart"
        elif old_slide.get("image_url") or "image" in str(old_slide.get("layout") or "").lower():
            visual_plan[idx] = "image"
        else:
            visual_plan[idx] = "none"
    # Adding or deleting slides leaves every other slide exactly as it was: new index -> saved slide.
    untouched_slides: Dict[int, Dict[str, Any]] = {}
    if wants_deck_restructure:
        surviving_old_slides = [
            slide for idx, slide in enumerate(old_slides)
            if idx not in set(explicit_delete_targets) and isinstance(slide, dict)
        ]
        old_cursor = 0
        for idx in range(len(revised.get("slides") or [])):
            if idx in set(added_slide_indices):
                continue
            if old_cursor >= len(surviving_old_slides):
                break
            old_slide = surviving_old_slides[old_cursor]
            old_cursor += 1
            if (explicit_add_count or explicit_delete_targets) and idx not in explicit_visual_targets:
                untouched_slides[idx] = old_slide
            if isinstance(old_slide.get("table"), dict):
                visual_plan[idx] = "table"
            elif isinstance(old_slide.get("chart"), dict):
                visual_plan[idx] = "chart"
            elif old_slide.get("image_url") or "image" in str(old_slide.get("layout") or "").lower():
                visual_plan[idx] = "image"
            else:
                visual_plan[idx] = "none"
    forced_table_targets: set[int] = set()
    for idx, visual in explicit_visual_targets.items():
        visual_plan[idx] = visual
        if visual == "table":
            forced_table_targets.add(idx)

    if wants_image_revision:
        for idx in image_instruction_targets:
            visual_plan[idx] = "image"
            slides = revised.get("slides") or []
            if 0 <= idx < len(slides) and isinstance(slides[idx], dict):
                slides[idx].pop("table", None)
                slides[idx].pop("chart", None)
                slides[idx]["layout"] = "text_image"

    table_specs = await build_table_specs_for_slides(
        content_extractor,
        revised,
        task_id=task_id,
        should_stop=should_stop,
        raw_content=revision_prompt or "",
        visual_plan=visual_plan,
    )
    if forced_table_targets:
        from services.visuals.tables import normalize_table_spec
        for idx in forced_table_targets:
            if not (0 <= idx < len(revised.get("slides") or [])):
                continue
            old_table = (
                old_slides[idx].get("table")
                if idx < len(old_slides) and isinstance(old_slides[idx], dict)
                else None
            )
            # Build context depending on whether a table already exists on this slide.
            # Previously we skipped slides with no prior table (old_table is None), which
            # caused the bug: user asked to create a new table on a bullets-only slide but
            # got the 2-column regex fallback instead of a proper LLM-generated table.
            if isinstance(old_table, dict):
                table_context = (
                    "Revise the existing table according to the user request. Preserve every existing header and row "
                    "unless the request explicitly changes or removes it. Return the complete final table, never only the delta.\n\n"
                    f"Existing table JSON:\n{json.dumps(old_table, ensure_ascii=False)}\n\n"
                    f"User request:\n{revision_prompt}"
                )
                repaired_raw = await content_extractor.extract_table_spec(
                    {"slide": revised["slides"][idx], "context": table_context}
                )
            else:
                # No existing table — create one from scratch based on the user prompt.
                # Use create_table_spec (TABLE_CREATE_SYSTEM) so the LLM knows to BUILD,
                # not EXTRACT — it will never return empty headers/rows for a user request
                # that explicitly lists column names and row criteria.
                table_context = (
                    "Create a new comparison table for this slide according to the user request. "
                    "Use the exact column headers and row criteria specified in the request. "
                    "Fill each cell with concise, factual content relevant to the slide topic. "
                    "Return the complete table JSON, never leave cells empty.\n\n"
                    f"User request:\n{revision_prompt}"
                )
                repaired_raw = await content_extractor.create_table_spec(
                    {"slide": revised["slides"][idx], "context": table_context}
                )
            repaired_spec = normalize_table_spec(repaired_raw)
            if repaired_spec and all(
                isinstance(row, list)
                and len(row) == len(repaired_spec.get("headers") or [])
                and all(str(cell or "").strip() for cell in row)
                for row in (repaired_spec.get("rows") or [])
            ):
                headers = repaired_spec.get("headers") or []
                for row in repaired_spec.get("rows") or []:
                    criterion = str(row[0] or "tiêu chí này").strip() if row else "tiêu chí này"
                    for col_idx, cell in enumerate(row):
                        if str(cell or "").strip():
                            continue
                        header = str(headers[col_idx] or "Nội dung").strip() if col_idx < len(headers) else "Nội dung"
                        row[col_idx] = (
                            f"So sánh hai phương án theo tiêu chí {criterion}."
                            if col_idx == len(row) - 1
                            else f"Chưa có thông tin cho {header} theo tiêu chí {criterion}."
                        )
                table_specs[idx] = repaired_spec
            else:
                table_specs.pop(idx, None)
    fallback_table = None
    chart_specs = await build_chart_specs_for_slides(
        content_extractor,
        revised,
        task_id=task_id,
        should_stop=should_stop,
        table_indices=set(table_specs.keys()),
        raw_content=revision_prompt or "",
        visual_plan=visual_plan,
    )
    explicit_chart_type_targets = dict(intent.chart_types)
    _apply_explicit_chart_type_targets(
        chart_specs,
        explicit_chart_type_targets,
    )

    # "Add a table/chart to slide N": the slide keeps the text it had and gains the visual, instead
    # of being rewritten into a slide about the visual.
    for idx, keep in intent.keep_text.items():
        slides_now = revised.get("slides") or []
        if not keep or not (0 <= idx < len(old_slides)) or idx >= len(slides_now):
            continue
        if idx not in table_specs and idx not in (chart_specs or {}):
            continue
        old_slide = old_slides[idx] if isinstance(old_slides[idx], dict) else {}
        if isinstance(old_slide.get("table"), dict) or isinstance(old_slide.get("chart"), dict):
            continue  # it already had a visual: this request replaces it
        kept_bullets = [b for b in (old_slide.get("bullets") or []) if str(b).strip()][:3]
        if old_slide.get("title") and kept_bullets:
            slides_now[idx]["title"] = old_slide["title"]
            slides_now[idx]["bullets"] = kept_bullets

    note_slides = revised.get("slides") or []
    for idx, spec in table_specs.items():
        if 0 <= idx < len(note_slides) and isinstance(note_slides[idx], dict):
            note_slides[idx]["table"] = spec
    for idx, spec in chart_specs.items():
        if 0 <= idx < len(note_slides) and isinstance(note_slides[idx], dict):
            note_slides[idx]["chart"] = spec
    assert_deck_structure_locked(revised, locked_signature)

    image_paths = None
    if want_images and wants_image_revision:
        try:
            image_paths = await build_image_paths_for_slides(
                content_extractor,
                revised,
                task_id,
                chart_specs=chart_specs,
                table_specs=table_specs,
                image_limit=image_limit,
                should_stop=should_stop,
                plan=plan,
                target_indices=plan_targets or None,
                force_target_indices=sorted(
                    idx
                    for idx, visual in explicit_visual_targets.items()
                    if str(visual or "").strip().lower() == "image"
                ),
                force_instructions={
                    idx: _explicit_slide_instruction_from_prompt(revision_prompt, idx)
                    for idx, visual in explicit_visual_targets.items()
                    if str(visual or "").strip().lower() == "image"
                },
                visual_plan=visual_plan,
            )
            if image_paths:
                changed_fields.append("image")
        except Exception as image_error:
            print(f"[revise-spec] image generation failed, continue without images: {image_error!r}")
            image_paths = None

        missing_image_targets = [
            idx for idx in image_instruction_targets if idx not in (image_paths or {})
        ]
        if missing_image_targets:
            slide_numbers = ", ".join(str(idx + 1) for idx in missing_image_targets)
            print(
                f"[revise-spec] WARNING: image generation failed for slide(s) {slide_numbers}; "
                "keeping original image_url from previous spec."
            )
            # Khôi phục image_url cũ cho các slide không generate được ảnh.
            # KHÔNG raise RuntimeError — giữ nguyên mọi thay đổi text/table/chart.
            revised_slides = revised.get("slides") or []
            for idx in missing_image_targets:
                if not (0 <= idx < len(revised_slides)) or not isinstance(revised_slides[idx], dict):
                    continue
                old_url = (
                    old_slides[idx].get("image_url")
                    if idx < len(old_slides) and isinstance(old_slides[idx], dict)
                    else None
                )
                if old_url:
                    revised_slides[idx]["image_url"] = old_url
                    if image_paths is None:
                        image_paths = {}
                    image_paths[idx] = old_url
            changed_fields.append("image_partial")

    assert_deck_structure_locked(revised, locked_signature)
    from services.deck.finalize import paths_by_slide_id, specs_by_slide_id
    spec_payload = build_slide_spec_payload(
        task_id=task_id,
        structured_content=revised,
        chart_specs=specs_by_slide_id(revised, chart_specs),
        table_specs=specs_by_slide_id(revised, table_specs),
        image_paths=paths_by_slide_id(revised, image_paths),
        slide_theme=slide_theme,
    )
    spec_payload = review_revised_spec_payload(
        spec_payload,
        previous_structured_content=previous_structured_content,
        revision_prompt=revision_prompt,
        plan_targets=count_contract_targets or plan_targets,
        wants_deck_restructure=wants_deck_restructure,
        forced_table_targets=forced_table_targets,
        fallback_table=fallback_table,
        chart_type_targets=explicit_chart_type_targets,
        wants_image_revision=wants_image_revision,
        image_instruction_targets=image_instruction_targets if wants_image_revision else [],
        untouched_slides=untouched_slides,
        expected_bullet_count=intent.bullet_count,
    )
    count_mismatches = [
        issue for issue in (spec_payload.get("post_review", {}).get("issues") or [])
        if isinstance(issue, dict) and issue.get("type") == "bullet_count_mismatch"
    ]
    if count_mismatches:
        mismatch = count_mismatches[0]
        raise RuntimeError(
            "AI could not satisfy the requested exact bullet count "
            f"for slide {mismatch.get('slide')}: expected {mismatch.get('expected')}, "
            f"got {mismatch.get('actual')}."
        )
    spec_payload["revision_plan"] = revision_plan
    spec_payload["revision_scope"] = "deck" if wants_deck_restructure else ("slide" if plan_targets else str(revision_plan.get("scope") or "deck"))
    spec_payload["target_slide_indices"] = plan_targets
    spec_payload["changed_fields"] = sorted(set(changed_fields))
    return spec_payload


