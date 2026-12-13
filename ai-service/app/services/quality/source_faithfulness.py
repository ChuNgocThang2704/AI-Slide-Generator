"""Kiểm tra sau khi viết xong rằng bài làm từ tài liệu không nói điều tài liệu không có, và sửa các khẳng định đó.

Đây là kiểm tra theo nghĩa bằng AI, không phải chứng minh chặt chẽ. Câu trả lời của AI không đọc được thì hỏi lại
một lần; vẫn hỏng thì giữ bài như đã sửa tới đó và ghi log. Trước đây một câu trả lời hỏng làm hỏng cả bài (người dùng
mất bài vì một lượt soát), trong khi mọi lượt soát khác đều không được chặn bài.
"""

from __future__ import annotations

from services.source.condense import SOURCE_BUDGET_MAX

import copy
import json
from typing import Any

from services.llm.json_utils import parse_json_response
from services.quality.repair_target import is_an_edit, targets_in_order
from services.quality.grounding_policy import policy_for_extractor
from services.quality.math_text import MATH_RULE

# The source may be in another language than the deck (an English document for a Vietnamese lesson): a repair that
# copies the source's sentences leaves foreign text on the slide.
_SAME_LANGUAGE = (
    "Write the bullets and notes in the language the slide is written in, even when the source is in another "
    "language: restate the source's facts in that language, keeping numbers, units, formulas and names exactly, and "
    "never copy a source sentence in another language. "
)


def _clean(value: str) -> str:
    """Bỏ rào ```json quanh câu trả lời."""
    return str(value or "").strip().removeprefix("```json").removesuffix("```").strip()


def _slide_text(deck: dict[str, Any]) -> list[dict[str, Any]]:
    """Rút từng slide thành dữ liệu (tiêu đề, ý, ghi chú, bảng, biểu đồ) để AI kiểm tra."""
    return [
        {"index": index, "title": slide.get("title"), "bullets": slide.get("bullets"),
         "notes": slide.get("notes"), "table": slide.get("table"), "chart": slide.get("chart")}
        for index, slide in enumerate(deck.get("slides") or []) if isinstance(slide, dict)
    ]


async def _audit(extractor: Any, deck: dict[str, Any], source: str) -> list[dict[str, Any]]:
    """Nhờ AI kiểm tra nghiêm: slide nào khẳng định điều tài liệu nguồn không nói thì báo lỗi."""
    payload = {"source": source[:SOURCE_BUDGET_MAX], "slides": _slide_text(deck)}
    messages = [{"role": "system", "content": (
        "You are a strict source-faithfulness auditor. The source is the ONLY factual authority. "
        "For each slide, inspect title, every bullet, notes, table cells and chart claims. "
        "Report a slide if it asserts any document-specific event, cause, effect, strategy, cost, "
        "customer segment, future plan, number or date not explicitly supported by source. "
        "Generic structural headings, questions, and transparent arithmetic from source numbers are allowed. "
        "Do not accept a plausible inference as sourced fact. Be especially strict with causal explanations "
        "and recommendations presented as if they came from the document. "
        "Return JSON only: {\"unsupported\":[{\"index\":0,\"reason\":\"...\"}]}."
    )}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    parsed = None
    for _attempt in range(2):
        raw = await extractor._llm_completion_plain_text(
            messages, max_tokens=1800, temperature=0.0, json_mode=True
        )
        parsed = parse_json_response(raw, clean_result_text=_clean)
        if isinstance(parsed, dict) and isinstance(parsed.get("unsupported"), list):
            break
    if not isinstance(parsed, dict) or not isinstance(parsed.get("unsupported"), list):
        raise RuntimeError("Source-faithfulness audit returned an invalid response")
    issues = []
    for item in parsed["unsupported"]:
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("index"))
        except (TypeError, ValueError):
            continue
        if 0 <= index < len(deck.get("slides") or []):
            issues.append({"index": index, "reason": str(item.get("reason") or "unsupported claim")[:300]})
    return issues


async def enforce_source_faithfulness(
    extractor: Any, deck: dict[str, Any], source: str
) -> dict[str, Any]:
    """Sửa tối đa hai lượt các slide nói điều không có trong nguồn. Chỉ áp dụng cho bài làm từ tài liệu.

    Còn bị báo sau hai lượt sửa thì giữ bản đã sửa và ghi log. Trước đây, khi đó code xoá trắng slide và thay bằng
    một câu lấy theo thứ tự trong nguồn (không liên quan tới slide), rồi làm hỏng cả bài nếu vẫn còn bị báo. Bộ soát
    này nghiêm và mỗi lượt có thể báo slide khác, nên cách cũ phá cả slide ví dụ, bài tập vốn đúng.
    """
    if not policy_for_extractor(extractor, source).source_is_authoritative:
        return deck
    if len(source) > SOURCE_BUDGET_MAX:
        # A truncated source cannot establish that a claim is unsupported.
        return deck
    current = deck
    try:
        for _attempt in range(2):
            issues = await _audit(extractor, current, source)
            if not issues:
                return current
            current = await _repair_once(extractor, current, source, issues)
        remaining = await _audit(extractor, current, source)
    except RuntimeError as error:
        print(f"[source_faithfulness] check stopped, deck kept as repaired so far: {error}")
        return current
    if remaining:
        print(f"[source_faithfulness] unresolved after two repairs, kept as repaired: {remaining}")
    return current


async def _repair_once(
    extractor: Any, deck: dict[str, Any], source: str, issues: list[dict[str, Any]]
) -> dict[str, Any]:
    """Một lượt nhờ AI sửa các slide bị báo lỗi, rồi kiểm tra bản sửa."""
    targets = {item["index"] for item in issues}
    payload = {
        "source": source,
        "issues": issues,
        "slides": [_slide_text(deck)[index] for index in sorted(targets)],
    }
    messages = [{"role": "system", "content": (
        "Repair ONLY the listed slides against the supplied source. Treat every issue reason as a concrete "
        "claim to remove. Remove unsupported causes, effects, strategies, stakeholder actions and future plans; "
        "never replace them with other invented claims. Change only the sentences the issues name: keep every "
        "other bullet and every other sentence of the notes word for word, and keep the slide's questions, "
        "exercises and answers as they are; never add a question or a bullet. Preserve each slide "
        f"index, role and the deck's count/order. {_SAME_LANGUAGE}{MATH_RULE} Return JSON only: "
        "{\"slides\":[{\"index\":0,\"bullets\":[\"...\"],\"notes\":\"...\"}]}"
    )}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    raw = await extractor._llm_completion_plain_text(
        messages, max_tokens=min(4000, 500 + len(targets) * 500), temperature=0.0, json_mode=True
    )
    parsed = parse_json_response(raw, clean_result_text=_clean)
    replacements = parsed.get("slides") if isinstance(parsed, dict) else None
    if not isinstance(replacements, list):
        raise RuntimeError("Source-faithfulness repair returned an invalid response")
    repaired = copy.deepcopy(deck)
    seen = set()
    originals = {index: repaired["slides"][index] for index in targets}
    for index, item in targets_in_order(replacements, originals).items():
        bullets = item.get("bullets")
        if not isinstance(bullets, list) or not any(str(b).strip() for b in bullets):
            continue
        _apply_repair(repaired["slides"][index], bullets, item.get("notes"))
        seen.add(index)
    missing = sorted(targets - seen)
    if len(missing) > 2:
        raise RuntimeError("Source-faithfulness repair omitted too many flagged slides")
    for index in missing:
        single = {
            "source": source,
            "issue": next(item for item in issues if item["index"] == index),
            "slide": _slide_text(repaired)[index],
        }
        single_messages = [{"role": "system", "content": (
            "Repair exactly this one slide using only facts explicitly present in the source. "
            "Remove every unsupported claim from the bullets and notes. Do not infer a cause, "
            "strategy or plan. Change only the sentences the issue names; keep every other sentence word for "
            "word, keep the slide's questions, exercises and answers, and never add a question or a bullet. "
            f"{_SAME_LANGUAGE}{MATH_RULE} Return JSON only: {{\"index\":0,\"bullets\":[\"...\"],\"notes\":\"...\"}}."
        )}, {"role": "user", "content": json.dumps(single, ensure_ascii=False)}]
        single_item = None
        for _repair_attempt in range(2):
            single_raw = await extractor._llm_completion_plain_text(
                single_messages, max_tokens=900, temperature=0.0, json_mode=True
            )
            candidate = parse_json_response(single_raw, clean_result_text=_clean)
            if isinstance(candidate, dict) and isinstance(candidate.get("slides"), list):
                items = [item for item in candidate["slides"] if isinstance(item, dict)]
                candidate = items[0] if len(items) == 1 else None
            elif isinstance(candidate, dict) and isinstance(candidate.get("slide"), dict):
                candidate = candidate["slide"]
            # The request contains exactly one target. Some models omit its index
            # or return it as a string; the final source audit still verifies the
            # replacement before the deck can be published.
            if (
                isinstance(candidate, dict)
                and isinstance(candidate.get("bullets"), list)
                and any(str(b).strip() for b in candidate["bullets"])
            ):
                single_item = candidate
                break
        if single_item is None:
            raise RuntimeError("Source-faithfulness repair omitted a flagged slide")
        bullets = single_item.get("bullets")
        _apply_repair(repaired["slides"][index], bullets, single_item.get("notes"))
    return repaired


def _apply_repair(slide: dict[str, Any], bullets: Any, notes: Any) -> None:
    """Đặt chữ đã sửa vào slide. Lượt này chỉ bỏ khẳng định không có trong nguồn: tiêu đề, bảng, biểu đồ và bố cục
    giữ nguyên. Trước đây slide bị báo được viết lại cả tiêu đề và mất bảng, biểu đồ (bài Hệ Mặt Trời 12/12 có
    8/8 slide bị viết lại, bảng so sánh thành các dòng chữ "Đặc điểm: ...")."""
    # The pass removes claims; it never adds. More bullets than before means the model filled the slide from the
    # source (a table-only slide got 13 bullets copied from the whole document, 12/12), so the bullets stay.
    new = [str(b).strip() for b in bullets if str(b).strip()] if isinstance(bullets, list) else []
    if not is_an_edit(slide, new):
        print("[source_faithfulness] repair replaced the slide instead of editing it; slide kept")
        return
    if new and len(new) <= len(slide.get("bullets") or []):
        slide["bullets"] = new
    if str(notes or "").strip():
        slide["notes"] = str(notes).strip()
