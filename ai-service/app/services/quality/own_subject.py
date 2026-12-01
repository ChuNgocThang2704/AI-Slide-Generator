"""Bài về chính dự án, sản phẩm, nhóm hay lớp của người viết yêu cầu: kết quả chỉ được lấy từ yêu cầu.

Bài làm từ tài liệu đã có bước kiểm tra bám nguồn (source_faithfulness.py). Bài chỉ có lời dặn thì không có nguồn để
đối chiếu, nhưng vẫn có một loại bịa dễ gặp: AI không biết dự án của người dùng đã đạt gì, nên tự viết "đã vượt qua
mọi kiểm thử", "thời gian phản hồi dưới 500 ms", "được người dùng đánh giá cao". Các bước soát chung nhiều loại lỗi
hay bỏ sót chỗ này (nhất là phần ghi chú), nên có một lượt soát riêng đúng loại lỗi đó.

Lượt soát tự quyết bài có thuộc loại này không (bài giảng kiến thức chung thì không báo gì). Slide bị báo được viết
lại thành cách làm, tiêu chí hoặc mục đích thiết kế, không viết kết quả, cũng không kể về bài trình bày. Còn bị báo sau hai lượt sửa thì giữ bản đã sửa.
"""
from __future__ import annotations

import copy
import json
from typing import Any

from services.llm.json_utils import parse_json_response

_MAX_REQUEST_CHARS = 6000

_AUDIT = (
    "You check a slide deck built from a short request, with no source document. First decide whether the request is "
    "about the requester's OWN project, product, thesis, team, organisation, class or event and what it achieved "
    "(for example a thesis defence, a project report, a company review). If it is a general topic (a lesson, a "
    "technology, a field, how something works), set own_subject to false and return no issues.\n"
    "For such a deck the only facts about that subject are the ones written in the request. Report every slide whose "
    "title, bullets OR speaker notes state an outcome of that subject that the request does not give: a result, a "
    "test or evaluation outcome, a measured figure or threshold, performance, user or customer feedback, an "
    "achievement, progress, a conclusion that it worked ('passed all tests', 'responds in under 500 ms', 'welcomed by "
    "readers', 'fully achieved the goals'). Vague claims count too (stable, smooth, effective, positive).\n"
    "Do NOT report: what will be reported or measured and how (methods, test scenarios, criteria, planned work); "
    "general knowledge about technologies or concepts; requirements, features or architecture the request states or "
    "that are a design choice; what a product, service or plan is meant to do for its users (its purpose, how a feature helps, "
    "the benefit it is designed for), unless it is stated as already achieved, measured or confirmed by users; "
    "limitations and future directions phrased as proposals.\n"
    "Return JSON only: {\"own_subject\":true,\"unsupported\":[{\"index\":0,\"reason\":\"one short sentence naming the invented outcome\"}]}."
)

_REPAIR = (
    "Rewrite ONLY the listed slides. The listed slides state outcomes about the requester's own subject that the "
    "request does not give. Remove every such outcome from the title, bullets and speaker notes. Keep what the slide "
    "is about and say what is known about it: for results, the method, scenarios, criteria or what is compared; for a "
    "product, service or plan, what it is designed to do and for whom. Write about the subject, not about "
    "the presentation, in the same language and tone. Never replace an invented outcome with "
    "another one, and never write a number, threshold or verdict the request does not contain. Keep each slide's "
    "index and role, the same number of bullets and the notes' length. Return JSON only: "
    "{\"slides\":[{\"index\":0,\"title\":\"...\",\"bullets\":[\"...\"],\"notes\":\"...\"}]}."
)


def _slide_text(deck: dict[str, Any]) -> list[dict[str, Any]]:
    """Rút từng slide thành dữ liệu (tiêu đề, ý, ghi chú) để AI kiểm tra."""
    return [
        {"index": index, "title": slide.get("title"), "bullets": slide.get("bullets"), "notes": slide.get("notes")}
        for index, slide in enumerate(deck.get("slides") or []) if isinstance(slide, dict)
    ]


async def _audit(extractor: Any, deck: dict[str, Any], request: str) -> list[dict[str, Any]]:
    """Nhờ AI chỉ ra các slide nêu kết quả của dự án mà yêu cầu không có. Lỗi AI thì coi như không có gì để báo."""
    payload = {"request": request[:_MAX_REQUEST_CHARS], "slides": _slide_text(deck)}
    try:
        raw = await extractor._llm_completion_plain_text(
            [{"role": "system", "content": _AUDIT}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            max_tokens=1500, temperature=0.0, json_mode=True,
        )
        parsed = parse_json_response(raw)
    except Exception as error:  # a failed check must never block the deck
        print(f"[own_subject] audit skipped: {type(error).__name__}: {error}")
        return []
    if isinstance(parsed, dict) and parsed.get("own_subject") is False:
        return []
    issues = []
    count = len(deck.get("slides") or [])
    for item in (parsed.get("unsupported") if isinstance(parsed, dict) else None) or []:
        try:
            index = int(item.get("index"))
        except (AttributeError, TypeError, ValueError):
            continue
        if 0 <= index < count:
            issues.append({"index": index, "reason": str(item.get("reason") or "invented outcome")[:300]})
    return issues


async def _repair(extractor: Any, deck: dict[str, Any], request: str, issues: list[dict[str, Any]]) -> dict[str, Any]:
    """Một lượt nhờ AI viết lại các slide bị báo thành 'sẽ báo cáo gì' thay vì kết quả; lỗi thì giữ bài như cũ."""
    targets = sorted({item["index"] for item in issues})
    texts = _slide_text(deck)
    payload = {
        "request": request[:_MAX_REQUEST_CHARS],
        "issues": issues,
        "slides": [texts[index] for index in targets if index < len(texts)],
    }
    try:
        raw = await extractor._llm_completion_plain_text(
            [{"role": "system", "content": _REPAIR}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            max_tokens=min(4000, 600 + len(targets) * 700), temperature=0.1, json_mode=True,
        )
        parsed = parse_json_response(raw)
    except Exception as error:
        print(f"[own_subject] repair skipped: {type(error).__name__}: {error}")
        return deck
    replacements = parsed.get("slides") if isinstance(parsed, dict) else None
    if not isinstance(replacements, list):
        return deck
    repaired = copy.deepcopy(deck)
    slides = repaired.get("slides") or []
    for item in replacements:
        try:
            index = int(item.get("index"))
        except (AttributeError, TypeError, ValueError):
            continue
        if index not in targets or not (0 <= index < len(slides)):
            continue
        title = str(item.get("title") or "").strip()
        bullets = [str(value).strip() for value in (item.get("bullets") or []) if str(value).strip()]
        notes = str(item.get("notes") or "").strip()
        if not title or not bullets:
            continue
        slides[index]["title"] = title
        slides[index]["bullets"] = bullets
        if notes:
            slides[index]["notes"] = notes
    return repaired


async def enforce_request_only_outcomes(extractor: Any, deck: dict[str, Any], request: str) -> dict[str, Any]:
    """Bài chỉ có lời dặn (không có tài liệu): xoá kết quả của dự án của người dùng mà lời dặn không đưa ra.

    Tối đa hai lượt sửa, mỗi lượt kiểm tra lại; còn bị báo thì giữ bản đã sửa và ghi log, không xoá trắng slide.
    """
    if not str(request or "").strip():
        return deck
    # A lecture teaches a subject, it does not report on the requester's own work: what its examples print is content.
    if str(deck.get("presentation_mode") or "").lower() == "lecture":
        return deck
    current = deck
    for _attempt in range(2):
        issues = await _audit(extractor, current, request)
        if not issues:
            return current
        print(f"[own_subject] invented outcomes on slides {[item['index'] for item in issues]}")
        current = await _repair(extractor, current, request, issues)
    remaining = await _audit(extractor, current, request)
    if remaining:
        print(f"[own_subject] still flagged after two repairs, kept as repaired: {remaining}")
    return current
