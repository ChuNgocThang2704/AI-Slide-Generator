"""Chốt bài trước khi dựng bảng, biểu đồ và ảnh.

Có hai đường, chọn theo bài:
  - Bài do AI lập dàn ý trước (`_outline_locked`, đường chính): `_finalize_locked_outline_deck`. Chỉ soát mạch bài
    và sửa chữ, không được đổi số slide, thứ tự hay bố cục.
  - Bài từ luồng dự phòng cũ: phần còn lại của `finalize_deck_for_visuals`, được phép ép lại số slide và dựng lại
    bìa, slide kết.

Cả hai kết thúc ở `_lock_final_deck`: ghi "chữ ký" cấu trúc (id, thứ tự, bố cục). Các bước sau chỉ gắn bảng, biểu đồ,
ảnh theo id slide và kiểm tra lại chữ ký, nên không thể làm lệch slide.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional, Set

from services.quality.math_text import plain_math_in_deck
from services.quality.deck_coherence import (
    enforce_role_contracts,
    enforce_user_instruction_coverage,
    improve_deck_coherence,
    improve_locked_outline_deck,
)
from core.config import SOURCE_EMBEDDING_ENABLED, SOURCE_EMBEDDING_MODEL
from services.quality.duplicate_content import detect_duplicate_content
from services.deck.cover_quality import normalize_cover, write_cover_subtitle
from services.quality.final_duplicates import repair_final_duplicates
from services.quality.own_subject import enforce_request_only_outcomes
from services.quality.source_faithfulness import enforce_source_faithfulness
from services.deck.lecture_mode import (
    attach_source_page_provenance,
    enrich_lecture_deck,
    order_lecture_assessment_slides,
)
from services.source.plan_limits import enforce_plan_slide_limit
from services.quality.text_review import (
    deck_needs_speaker_notes_review,
    improve_final_slide_quality,
    improve_speaker_notes_quality,
)
from services.deck.presentation_mode import lock_presentation_mode
from services.quality.technical import repair_technical_content, validate_technical_content
from services.quality.deck_review import review_deck, top_up_thin_slides
from services.quality.grounding_policy import policy_for_extractor
from services.quality.pass_telemetry import run_measured_deck_pass
from services.quality.foreign_script import fix_foreign_script, foreign_script_slots


@dataclass(frozen=True)
class FinalizationPolicy:
    """Cách chốt một bài: tên chính sách, lượt soát mạch lạc, lượt soát độ phủ nội dung (và số lượt tối đa), và có đếm số slide nghiêm ngặt trước khi soát hay không."""
    name: str
    coherence_pass: str
    coverage_pass: str
    coverage_max_passes: int
    strict_pre_review_count: bool


LEGACY_FINALIZATION_POLICY = FinalizationPolicy(
    name="legacy",
    coherence_pass="coherence_review",
    coverage_pass="instruction_coverage",
    coverage_max_passes=2,
    strict_pre_review_count=False,
)

LOCKED_FINALIZATION_POLICY = FinalizationPolicy(
    name="locked_outline",
    coherence_pass="locked_coherence_review",
    coverage_pass="locked_instruction_coverage",
    coverage_max_passes=1,
    strict_pre_review_count=True,
)


def _stable_slide_id(slide: Dict[str, Any], index: int, seen: set[str]) -> str:
    """Lấy id sẵn có của slide, hoặc tạo id ổn định từ nội dung và vị trí, bảo đảm không trùng id khác."""
    existing = str(slide.get("slide_id") or slide.get("id") or "").strip()
    if existing and existing not in seen:
        return existing

    identity = json.dumps(
        {
            "title": str(slide.get("title") or "").strip(),
            "role": str(slide.get("pedagogical_role") or "").strip(),
            "layout": str(slide.get("layout") or "").strip(),
            "bullets": [str(item).strip() for item in (slide.get("bullets") or [])],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:12]
    candidate = f"slide-{index + 1:03d}-{digest}"
    suffix = 2
    while candidate in seen:
        candidate = f"slide-{index + 1:03d}-{digest}-{suffix}"
        suffix += 1
    return candidate


def assign_stable_slide_ids(structured: Dict[str, Any]) -> Dict[str, Any]:
    """Gán `slide_id` cho từng slide để các bước sau gắn bảng, biểu đồ, ảnh theo id thay vì theo vị trí."""
    slides = structured.get("slides") or []
    seen: set[str] = set()
    for index, slide in enumerate(slides):
        if not isinstance(slide, dict):
            continue
        slide_id = _stable_slide_id(slide, index, seen)
        slide["slide_id"] = slide_id
        seen.add(slide_id)
    return structured


def deck_structure_signature(structured: Dict[str, Any]) -> tuple[str, ...]:
    """Chữ ký cấu trúc của bài: danh sách id slide theo đúng thứ tự."""
    return tuple(
        str(slide.get("slide_id") or "")
        for slide in (structured.get("slides") or [])
        if isinstance(slide, dict)
    )


def assert_deck_structure_locked(
    structured: Dict[str, Any],
    expected_signature: Optional[tuple[str, ...]] = None,
) -> tuple[str, ...]:
    """Kiểm tra bài còn đúng chữ ký đã khoá (cùng slide, cùng thứ tự); lệch thì báo lỗi."""
    signature = deck_structure_signature(structured)
    expected = expected_signature or tuple(structured.get("_structure_signature") or ())
    if expected and signature != expected:
        raise RuntimeError(
            "Deck structure changed after visual generation was locked: "
            f"expected={expected}, actual={signature}"
        )
    return signature


def _boundary_visual_issues(deck: Dict[str, Any]) -> list[Dict[str, Any]]:
    """Báo lỗi khi bìa hoặc slide kết mang bảng hay biểu đồ (hai slide này không được có)."""
    slides = deck.get("slides") or []
    issues: list[Dict[str, Any]] = []
    for index in {0, len(slides) - 1}:
        if not (0 <= index < len(slides)) or not isinstance(slides[index], dict):
            continue
        slide = slides[index]
        if isinstance(slide.get("table"), dict) or isinstance(slide.get("chart"), dict):
            issues.append({
                "index": index,
                "type": "role_mismatch",
                "severity": "high",
                "target_fields": ["bullets", "notes"],
                "instruction": (
                    "Intro and closing slides cannot use table or chart objects because their boundary layout does "
                    "not render those objects. Rewrite every required item as complete, concise visible bullets. "
                    "For a knowledge check, preserve every requested question verbatim enough to stand alone."
                ),
            })
    return issues


def _flatten_boundary_visuals(deck: Dict[str, Any]) -> Dict[str, Any]:
    """Gỡ bảng, biểu đồ khỏi bìa và slide kết nhưng giữ nội dung của chúng dưới dạng chữ, để không mất ý."""
    slides = deck.get("slides") or []
    for index in {0, len(slides) - 1}:
        if not (0 <= index < len(slides)) or not isinstance(slides[index], dict):
            continue
        slide = slides[index]
        table = slide.pop("table", None)
        slide.pop("chart", None)
        if not isinstance(table, dict):
            continue
        headers = [str(value or "").strip() for value in (table.get("headers") or [])]
        visible = [str(value).strip() for value in (slide.get("bullets") or []) if str(value).strip()]
        for row in (table.get("rows") or [])[:4]:
            if not isinstance(row, list):
                continue
            cells = [str(value or "").strip() for value in row]
            if not any(cells):
                continue
            # The first column normally carries the question/key statement;
            # secondary hint/answer columns belong in speaker notes.
            statement = cells[0]
            if statement and statement not in visible:
                visible.append(statement)
            if len(cells) > 1 and cells[1]:
                label = headers[1] if len(headers) > 1 else "Gợi ý"
                note = f"{label}: {cells[1]}"
                current_notes = str(slide.get("notes") or "").strip()
                if note not in current_notes:
                    slide["notes"] = f"{current_notes}\n{note}".strip()
        slide["bullets"] = visible[:8]
    return deck


def _pages_source(content_extractor, raw_content: Optional[str]) -> str:
    """Văn bản để ghi trang nguồn cho slide: phần tài liệu AI thật sự đã đọc (đã thu hẹp theo yêu cầu), không phải cả
    tài liệu. Slide về một chương mà ghi trang 271 và 349 của cuốn sách vì chữ trùng nhau là trích dẫn sai."""
    read = str(getattr(content_extractor, "_focused_source_content", "") or "")
    return read if read and "[[SOURCE_PAGE:" in read else (raw_content or "")


async def _collect_precomputed_quality_issues(deck: Dict[str, Any]) -> tuple[Dict[str, Any], list[Dict[str, Any]]]:
    """Gom trước các lỗi phát hiện bằng quy tắc (code kỹ thuật, bìa hoặc kết có hình, số liệu không có trong nguồn, nội dung trùng) để đưa cho lượt AI soát cùng sửa.

    Tìm nội dung trùng chạy mô hình nhúng trên CPU, nên chạy ở luồng phụ: chạy trên vòng lặp chính thì mọi bài khác
    của worker đứng im cho tới khi nó xong (đo được: một bài đứng hơn 15 phút khi bài khác đang nhúng một giáo trình)."""
    normalized, issues = validate_technical_content(deck)
    issues.extend(_boundary_visual_issues(normalized))
    issues.extend(normalized.get("_grounding_warnings") or [])
    issues.extend(await asyncio.to_thread(
        detect_duplicate_content,
        normalized,
        model_name=SOURCE_EMBEDDING_MODEL,
        semantic_enabled=SOURCE_EMBEDDING_ENABLED,
    ))
    return normalized, issues


async def _post_review_cleanup(
    content_extractor,
    deck: Dict[str, Any],
    *,
    raw_content: str,
    mode_decision: Any,
    policy: FinalizationPolicy,
) -> Dict[str, Any]:
    """Dọn sau lượt AI soát: khoá lại chế độ, gắn lại trang nguồn, sửa code còn lỗi, gỡ bảng và biểu đồ ở bìa, kết."""
    deck = lock_presentation_mode(deck, mode_decision)
    deck = attach_source_page_provenance(deck, _pages_source(content_extractor, raw_content))
    deck, remaining = await repair_technical_content(
        content_extractor, deck, source_text=raw_content or ""
    )
    deck = _flatten_boundary_visuals(deck)
    if remaining:
        print(f"[finalize] unresolved {policy.name} technical issues={len(remaining)}")
    return deck


async def _review_finished_deck(
    content_extractor,
    deck: Dict[str, Any],
    raw_content: Optional[str],
    user_instruction: Optional[str],
) -> Dict[str, Any]:
    # The cover is settled first: normalized after the review, it would rebuild what the review corrected.
    """Chuẩn hoá bìa rồi chạy lượt AI soát từng slide (deck_review), có đo thời gian lượt đó."""
    deck = normalize_cover(deck)
    # Without a document, raw_content is only the prompt again: there is no source to hold the deck to.
    source = raw_content or ""
    authoritative = policy_for_extractor(content_extractor, source).source_is_authoritative
    return await run_measured_deck_pass(
        content_extractor,
        "deck_review",
        deck,
        lambda current: review_deck(
            content_extractor,
            current,
            request=user_instruction or "",
            source=source if authoritative else "",
            reference="" if authoritative else str(getattr(content_extractor, "_reference_text", "") or ""),
        ),
    )


def _restore_approved_titles(deck: Dict[str, Any]) -> Dict[str, Any]:
    """Bài viết từ dàn ý người dùng đã duyệt: tiêu đề từng slide là của người dùng. Lượt soát nào lỡ đổi (để khớp
    nội dung) thì đặt lại đúng tiêu đề trong dàn ý; nội dung mới là thứ phải theo tiêu đề."""
    if not deck.get("_outline_reviewed_by_user"):
        return deck
    outline = deck.get("locked_outline") or []
    slides = deck.get("slides") or []
    for slide, item in zip(slides, outline):
        title = str((item or {}).get("title") or "").strip() if isinstance(item, dict) else ""
        if isinstance(slide, dict) and title and str(slide.get("title") or "").strip() != title:
            slide["title"] = title
    return deck



# Dấu trang [[SOURCE_PAGE:n]] là siêu dữ liệu của pipeline; model hay chép lại thành trích dẫn kiểu
# "(Source Page 26)", "[Trang 12–13]". Không phần nào trong số đó được hiện trên slide.
_SOURCE_REF = re.compile(
    r"\s*\[\[\s*SOURCE_PAGE\s*:\s*\d+\s*\]\]"
    r"|\s*[(\[]\s*(?:(?:source|nguồn|tài liệu)\s*[:,-]?\s*)?(?:source\s+)?(?:pages?|trang|tr\.|p\.|pp\.)\s*"
    r"\d+(?:\s*[-–,]\s*\d+)*\s*[)\]]"
    r"|\s*\bsource[ _]page\s*:?\s*\d+\b",
    re.IGNORECASE,
)


def _without_source_refs(value: Any) -> Any:
    """Bỏ dấu trang và trích dẫn trang nguồn khỏi một chuỗi (giá trị khác trả lại nguyên)."""
    if not isinstance(value, str) or not re.search(r"(?i)page|trang|tr\.|p\.", value):
        return value
    return re.sub(r"\s+([.,;:!?])", r"\1", _SOURCE_REF.sub("", value)).strip().lstrip(":;,- ").strip()


def strip_source_refs(deck: Dict[str, Any]) -> Dict[str, Any]:
    """Gỡ trích dẫn trang nguồn khỏi mọi chữ hiện trên slide và ghi chú. Sửa tại chỗ, trả lại chính bài."""
    for slide in (deck or {}).get("slides") or []:
        if not isinstance(slide, dict):
            continue
        for key in ("title", "subtitle", "notes", "script"):
            if key in slide:
                slide[key] = _without_source_refs(slide[key])
        for key in ("bullets", "content"):
            if isinstance(slide.get(key), list):
                slide[key] = [_without_source_refs(item) for item in slide[key]]
        table = slide.get("table")
        if isinstance(table, dict):
            table["headers"] = [_without_source_refs(cell) for cell in table.get("headers") or []]
            table["rows"] = [[_without_source_refs(cell) for cell in row] if isinstance(row, list) else row
                             for row in table.get("rows") or []]
    return deck


def _without_repeated_bullets(deck: Dict[str, Any]) -> Dict[str, Any]:
    """Bỏ ý lặp y hệt trên cùng một slide (hai lượt soát cùng thêm một câu kết luận, 12/12)."""
    for slide in (deck or {}).get("slides") or []:
        if isinstance(slide, dict) and isinstance(slide.get("bullets"), list):
            seen = set()
            kept = []
            for bullet in slide["bullets"]:
                key = " ".join(str(bullet).split()).casefold() if isinstance(bullet, str) else None
                if key is not None and key in seen:
                    continue
                if key is not None:
                    seen.add(key)
                kept.append(bullet)
            slide["bullets"] = kept
    return deck


def _lock_final_deck(
    deck: Dict[str, Any],
    *,
    desired_count: int,
    policy: FinalizationPolicy,
) -> Dict[str, Any]:
    """Khoá cấu trúc bài: chuẩn hoá bìa, gán id slide, kiểm tra đúng số slide mong muốn rồi ghi chữ ký."""
    deck = normalize_cover(deck)
    # Công thức: gạch đầu dòng và ô bảng giữ LaTeX ($...$), tiêu đề và ghi chú thành chữ thuần.
    deck = plain_math_in_deck(deck)
    deck = strip_source_refs(deck)
    deck = _without_repeated_bullets(deck)
    deck = assign_stable_slide_ids(deck)
    signature = deck_structure_signature(deck)
    slides = deck.get("slides") or []
    if not signature:
        raise RuntimeError(f"{policy.name} finalizer cannot lock an empty deck")
    if len(signature) != desired_count:
        raise RuntimeError(
            f"{policy.name} finalizer count mismatch: expected={desired_count}, actual={len(signature)}"
        )
    if len(signature) != len(set(signature)):
        raise RuntimeError(f"{policy.name} finalizer produced duplicate slide IDs")
    first_layout = str((slides[0] or {}).get("layout") or "").strip().lower()
    last_layout = str((slides[-1] or {}).get("layout") or "").strip().lower()
    if first_layout not in {"intro", "title"}:
        raise RuntimeError(f"{policy.name} finalizer requires an intro slide")
    if last_layout not in {"thankyou", "thank_you"}:
        raise RuntimeError(f"{policy.name} finalizer requires a closing slide")
    deck["_structure_locked"] = True
    deck["_structure_signature"] = list(signature)
    return deck


def _changed_slides(before: Dict[str, Any], after: Dict[str, Any]) -> Set[int]:
    """Vị trí các slide có chữ khác nhau giữa hai bản của cùng một bài đã khoá cấu trúc (cùng số slide)."""
    old = before.get("slides") or [] if isinstance(before, dict) else []
    new = after.get("slides") or [] if isinstance(after, dict) else []
    fields = ("title", "bullets", "notes", "table")
    return {
        index for index, slide in enumerate(new)
        if not isinstance(slide, dict) or index >= len(old) or not isinstance(old[index], dict)
        or any(slide.get(key) != old[index].get(key) for key in fields)
    }


async def _fix_foreign_script(content_extractor, deck: Dict[str, Any], raw_content: str, user_instruction: str):
    """Lượt cuối, sau mọi lượt AI viết chữ: sửa chữ thuộc hệ chữ khác mà nguồn và lời dặn không có."""
    allowed = f"{raw_content or ''}{user_instruction or ''}"
    return await run_measured_deck_pass(
        content_extractor, "foreign_script", deck,
        lambda current: fix_foreign_script(
            content_extractor, current, allowed=allowed,
            language=getattr(content_extractor, "_slide_lang_hint", "auto") or "auto",
        ),
        skip_reason="" if foreign_script_slots(
            deck, allowed, getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"
        ) else "no_foreign_script",
    )


async def finalize_deck_for_visuals(
    content_extractor,
    structured: Dict[str, Any],
    *,
    raw_content: str,
    user_instruction: str,
    task_id: str,
    plan: str,
    target_slides: Optional[int],
) -> Dict[str, Any]:
    """Chạy các lượt soát và sửa cuối cùng, rồi khoá thứ tự và id của slide."""
    deck = copy.deepcopy(structured or {})
    policy = LEGACY_FINALIZATION_POLICY
    mode_decision = getattr(content_extractor, "_mode_decision", None)
    locked_mode = str(getattr(content_extractor, "_presentation_mode", "") or "")
    deck = lock_presentation_mode(deck, mode_decision)
    original_count = len(deck.get("slides") or [])

    # Đường chính: bài đã lập dàn ý trước. Soát xong là khoá, không đổi cấu trúc nữa.
    if deck.get("_outline_locked"):
        deck = await _finalize_locked_outline_deck(
            content_extractor,
            deck,
            raw_content=raw_content,
            user_instruction=user_instruction,
            task_id=task_id,
            plan=plan,
            target_slides=target_slides,
        )
        before_notes = deck
        deck = await run_measured_deck_pass(
            content_extractor,
            "locked_speaker_notes_quality",
            deck,
            lambda current: improve_speaker_notes_quality(
                content_extractor,
                current,
                source_language=(getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"),
            ),
            skip_reason=(
                "all_speaker_notes_pass_deterministic_checks"
                if not deck_needs_speaker_notes_review(deck)
                else ""
            ),
        )
        # Viết lại ghi chú có thể làm mất đáp án, lời giải; kiểm lại hợp đồng vai trò sau bước đó. Lượt soát mạch
        # lạc vừa hỏi mọi slide câu "hứa kết quả, ghi chú mâu thuẫn", nên chỉ hỏi lại slide bước ghi chú đã đổi.
        deck = await run_measured_deck_pass(
            content_extractor, "role_contracts", deck,
            lambda current: enforce_role_contracts(
                content_extractor, current, recheck_body=_changed_slides(before_notes, current)
            ),
        )
        deck = await _review_finished_deck(content_extractor, deck, raw_content, user_instruction)
        deck = await run_measured_deck_pass(
            content_extractor, "source_faithfulness", deck,
            lambda current: enforce_source_faithfulness(content_extractor, current, raw_content or ""),
        )
        if not policy_for_extractor(content_extractor, raw_content or "").source_is_authoritative:
            # No source document: the request is the only evidence about the requester's own project.
            deck = await run_measured_deck_pass(
                content_extractor, "request_only_outcomes", deck,
                lambda current: enforce_request_only_outcomes(
                    content_extractor, current, user_instruction or raw_content or ""
                ),
            )
        deck = await repair_final_duplicates(content_extractor, deck, model_name=SOURCE_EMBEDDING_MODEL)
        deck = _restore_approved_titles(deck)
        deck = await write_cover_subtitle(content_extractor, deck, user_instruction or "")
        deck = await _fix_foreign_script(content_extractor, deck, raw_content, user_instruction)
        # Last of the text passes: the review, the faithfulness checks and the duplicate repair all remove points,
        # and a slide topped up before them was cut back to one point (bài khảo sát 13/12: slides 2-4 one point each).
        authoritative = policy_for_extractor(content_extractor, raw_content or "").source_is_authoritative
        deck = await run_measured_deck_pass(
            content_extractor, "thin_slides", deck,
            lambda current: top_up_thin_slides(
                content_extractor, current, request=user_instruction or "",
                source=(raw_content or "") if authoritative
                else str(getattr(content_extractor, "_reference_text", "") or ""),
            ),
        )
        return _lock_final_deck(
            deck,
            desired_count=int(target_slides) if target_slides else len(deck.get("slides") or []),
            policy=LOCKED_FINALIZATION_POLICY,
        )

    # Từ đây là luồng dự phòng cũ: bài chưa có dàn ý khoá nên còn được sửa cấu trúc.
    deck = await run_measured_deck_pass(
        content_extractor,
        "final_slide_quality",
        deck,
        lambda current: improve_final_slide_quality(
            content_extractor,
            current,
            task_id=task_id,
            source_language=(getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"),
        ),
    )
    # Coherence review needs the reliable mode, roles, objectives and source
    # provenance supplied by lecture enrichment. Running it afterwards also
    # lets the judge repair a weak concept/example sequence selectively.
    deck = lock_presentation_mode(deck, mode_decision)
    deck = enrich_lecture_deck(deck, _pages_source(content_extractor, raw_content), locked_mode=locked_mode)
    deck = attach_source_page_provenance(deck, _pages_source(content_extractor, raw_content))
    deck = enforce_plan_slide_limit(deck, plan)
    deck, technical_issues = await _collect_precomputed_quality_issues(deck)
    deck = await run_measured_deck_pass(
        content_extractor,
        policy.coherence_pass,
        deck,
        lambda current: improve_deck_coherence(
            content_extractor,
            current,
            task_id=task_id,
            precomputed_issues=technical_issues,
        ),
    )
    # A review pass may accidentally remove a requested practice/activity role.
    # Re-apply the pedagogical contract before locking the structure.
    deck = lock_presentation_mode(deck, mode_decision)
    deck = enrich_lecture_deck(deck, _pages_source(content_extractor, raw_content), locked_mode=locked_mode)
    deck = attach_source_page_provenance(deck, _pages_source(content_extractor, raw_content))

    # Ép đúng số slide yêu cầu và dựng lại bìa, slide kết nếu thiếu.
    desired_count = int(target_slides) if target_slides else original_count
    desired_count = max(2, desired_count)
    if len(deck.get("slides") or []) != desired_count:
        deck = await content_extractor._force_slide_count_exact(deck, desired_count)
    deck = await content_extractor._ensure_deck_boundaries(deck, desired_count)
    if len(deck.get("slides") or []) != desired_count:
        deck = await content_extractor._force_slide_count_exact(deck, desired_count)
    deck = lock_presentation_mode(deck, mode_decision)
    deck = await run_measured_deck_pass(
        content_extractor,
        policy.coverage_pass,
        deck,
        lambda current: enforce_user_instruction_coverage(
            content_extractor, current, max_passes=policy.coverage_max_passes
        ),
        skip_reason=(
            "no_user_instruction_to_audit"
            if not str(user_instruction or "").strip()
            else ""
        ),
    )
    deck = order_lecture_assessment_slides(deck)
    # Count repair and boundary normalization may create replacement slides.
    # Reattach provenance only after the final slide set is stable.
    deck = await _post_review_cleanup(
        content_extractor,
        deck,
        raw_content=raw_content,
        mode_decision=mode_decision,
        policy=policy,
    )
    deck = await run_measured_deck_pass(
        content_extractor,
        "speaker_notes_quality",
        deck,
        lambda current: improve_speaker_notes_quality(
            content_extractor,
            current,
            source_language=(getattr(content_extractor, "_slide_lang_hint", "auto") or "auto"),
        ),
        skip_reason=(
            "all_speaker_notes_pass_deterministic_checks"
            if not deck_needs_speaker_notes_review(deck)
            else ""
        ),
    )
    deck = await enforce_role_contracts(content_extractor, deck)
    deck = await _review_finished_deck(content_extractor, deck, raw_content, user_instruction)
    deck = await enforce_source_faithfulness(content_extractor, deck, raw_content or "")
    if not policy_for_extractor(content_extractor, raw_content or "").source_is_authoritative:
        deck = await enforce_request_only_outcomes(content_extractor, deck, user_instruction or raw_content or "")
    deck = await repair_final_duplicates(content_extractor, deck, model_name=SOURCE_EMBEDDING_MODEL)
    deck = await write_cover_subtitle(content_extractor, deck, user_instruction or "")
    deck = await _fix_foreign_script(content_extractor, deck, raw_content, user_instruction)
    return _lock_final_deck(deck, desired_count=desired_count, policy=policy)


async def _finalize_locked_outline_deck(
    content_extractor,
    deck: Dict[str, Any],
    *,
    raw_content: str,
    user_instruction: str,
    task_id: str,
    plan: str,
    target_slides: Optional[int],
) -> Dict[str, Any]:
    """Chốt bài đã có dàn ý khoá: một lượt AI soát mạch bài, kiểm tra yêu cầu người dùng, rồi dọn lỗi nhỏ."""
    policy = LOCKED_FINALIZATION_POLICY
    mode_decision = getattr(content_extractor, "_mode_decision", None)
    deck = enforce_plan_slide_limit(copy.deepcopy(deck), plan)
    desired_count = int(target_slides) if target_slides else len(deck.get("slides") or [])
    if policy.strict_pre_review_count and len(deck.get("slides") or []) != desired_count:
        raise RuntimeError(
            f"Locked outline count changed before review: expected={desired_count}, "
            f"actual={len(deck.get('slides') or [])}"
        )
    slides = deck.get("slides") or []
    slides[0]["layout"] = "intro"
    slides[-1]["layout"] = "thankyou"
    deck = lock_presentation_mode(deck, mode_decision)
    deck = attach_source_page_provenance(deck, _pages_source(content_extractor, raw_content))
    deck, technical_issues = await _collect_precomputed_quality_issues(deck)
    deck = await run_measured_deck_pass(
        content_extractor,
        policy.coherence_pass,
        deck,
        # Lượt này kiểm tra luôn lời dặn của người dùng (chạy song song với chấm mạch bài), nên đường chính
        # không còn lượt kiểm tra lời dặn riêng.
        lambda current: improve_locked_outline_deck(
            content_extractor,
            current,
            task_id=task_id,
            precomputed_issues=technical_issues,
            # A user-approved outline already answers the request: auditing the original wording again would
            # re-add what the user took out.
            check_instruction=bool(str(user_instruction or "").strip()) and not deck.get("_outline_reviewed_by_user"),
        ),
    )
    # The single review may edit prose, but never count/order/layout.
    if len(deck.get("slides") or []) != desired_count:
        raise RuntimeError("Coherence review changed the locked outline structure")
    deck = await _post_review_cleanup(
        content_extractor,
        deck,
        raw_content=raw_content,
        mode_decision=mode_decision,
        policy=policy,
    )
    slides = deck.get("slides") or []
    slides[0]["layout"] = "intro"
    slides[-1]["layout"] = "thankyou"
    deck = _lock_final_deck(deck, desired_count=desired_count, policy=policy)
    print("[finalize] outline-first deck finalized with one contract-only review")
    return deck


def specs_by_slide_id(
    structured: Dict[str, Any],
    specs_by_index: Optional[Dict[int, Any]],
) -> Dict[str, Any]:
    """Đổi bảng hoặc biểu đồ đang gắn theo vị trí slide thành gắn theo id slide, để không lệch khi thứ tự thay đổi."""
    slides = structured.get("slides") or []
    result: Dict[str, Any] = {}
    for raw_index, spec in (specs_by_index or {}).items():
        try:
            index = int(raw_index)
        except (TypeError, ValueError):
            continue
        if not (0 <= index < len(slides)) or not isinstance(slides[index], dict):
            continue
        slide_id = str(slides[index].get("slide_id") or "").strip()
        if slide_id:
            result[slide_id] = spec
    return result


def paths_by_slide_id(
    structured: Dict[str, Any],
    paths_by_index: Optional[Dict[int, str]],
) -> Dict[str, str]:
    """Giống specs_by_slide_id nhưng cho đường dẫn ảnh."""
    return {
        slide_id: str(path)
        for slide_id, path in specs_by_slide_id(structured, paths_by_index).items()
    }
