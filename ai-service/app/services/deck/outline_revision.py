"""AI sửa dàn ý theo yêu cầu của người dùng, trong lúc người dùng đang duyệt dàn ý.

Người dùng có thể vừa sửa tay vừa nhờ AI sửa những thay đổi khó làm bằng tay ("thêm hai slide bài tập sau phần ví
dụ", "bỏ phần lịch sử"). AI sửa thay người dùng, nên dàn ý AI trả về chỉ phải theo đúng các quy tắc mà phần sửa tay
của người dùng phải theo: bìa ở đầu, slide kết ở cuối, slide nào cũng có tiêu đề và nội dung, đúng ngôn ngữ. Quy tắc
về thành phần bài giảng (có slide mục tiêu, ví dụ, kiểm tra) chỉ dùng khi AI tự lập dàn ý: người dùng đã duyệt hay
tự xoá các slide đó thì lần sửa không được tự thêm lại, càng không được bỏ slide khác để bù. Dàn ý mới thay dàn ý đã
lưu của task lập dàn ý, nên bước viết bài sau đó vẫn dùng lại nguồn đã chuẩn bị như bình thường.

Hệ thống không tự bỏ slide khi dàn ý vượt số slide tối đa của gói: slide bị bỏ có thể là slide người dùng không nhắc
tới. AI được chỉ ra lỗi và sửa lại một lần; vẫn vượt thì báo `OutlineTooLong` và dàn ý cũ được giữ nguyên. Mỗi dàn
ý chỉ được nhờ AI sửa `MAX_REVISIONS` lần (đếm cả lần thất bại, vì lần nào cũng gọi mô hình), lưu cùng dàn ý.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

from services.deck.outline_first import (
    _CLOSING_LAYOUTS,
    _INTRO_LAYOUTS,
    _ROLE_CONTRACT,
    _SLIDE_ROLES,
    _outline_problems,
    _valid_outline,
    merge_reviewed_outline,
)
from services.deck.outline_review import outline_view
from services.llm.json_utils import parse_json_response

_SOURCE_EXCERPT = 12000
MAX_REVISIONS = 10


class OutlineTooLong(ValueError):
    """Dàn ý AI trả về vẫn vượt số slide tối đa của gói sau lần sửa lại."""

    def __init__(self, max_slides: int):
        super().__init__(f"the revised outline has more than {max_slides} slides")
        self.max_slides = max_slides


class RevisionLimitReached(Exception):
    """Dàn ý này đã được AI sửa đủ `MAX_REVISIONS` lần."""

_SYSTEM = (
    "You are a senior presentation architect revising an existing outline at the user's request. Apply exactly the "
    "requested change and keep every slide the request does not concern unchanged: same title, purpose, "
    "pedagogical_role, layout_hint and order. Add, remove, split, merge or reorder slides only when the request asks "
    "for it or the change cannot be made otherwise; never add or drop a slide the request does not concern. The "
    "first item stays the cover (layout_hint=intro) and the last item stays the closing slide (layout_hint=thankyou, "
    "pedagogical_role=summary). "
    f"{_ROLE_CONTRACT}"
    "Write titles and purposes in output_language. When source is given, new or changed slides must stay within it. "
    "Keep requirement_spec, updating assigned_slide_indices when slides move, and add a requirement for anything new "
    "the change request asks for. Never return more than max_slides items. Return strict JSON only: "
    "{\"deck_title\":string,\"requirement_spec\":[{\"id\":string,\"description\":string,"
    "\"required_components\":[string],\"assigned_slide_indices\":[number],\"priority\":\"mandatory|supporting\"}],"
    "\"outline\":[{\"index\":number,\"title\":string,\"purpose\":string,\"required_components\":[string],"
    "\"pedagogical_role\":string,\"layout_hint\":string}]}."
)


def _length_of(plan: Any) -> int:
    outline = plan.get("outline") if isinstance(plan, dict) else None
    return len([item for item in outline if isinstance(item, dict)]) if isinstance(outline, list) else 0


def _structure_problems(plan: Any, max_slides: int, language: str) -> List[str]:
    """Lỗi cấu trúc mà phần sửa tay của người dùng cũng không được mắc: bìa, slide kết, tiêu đề, nội dung, ngôn ngữ,
    và không vượt số slide tối đa của gói.

    Dùng đúng phép kiểm tra của bước lập dàn ý nhưng ở chế độ thuyết trình, để bỏ qua các quy tắc thành phần bài
    giảng, và theo số slide của chính dàn ý vừa trả về.
    """
    length = _length_of(plan)
    problems = _outline_problems(plan, max(2, length), "presentation", language)
    if length > max_slides:
        problems.insert(0, (
            f"the outline has {length} slides but at most {max_slides} are allowed; make the requested change "
            f"within {max_slides} slides by shortening or merging only what the change request concerns"
        ))
    return problems


def _acceptable(plan: Any, max_slides: int) -> bool:
    length = _length_of(plan)
    return 2 <= length <= max_slides and _valid_outline(plan, length, "presentation", require_lecture_roles=False)


def _with_fixed_ends(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Bìa ở đầu, slide kết ở cuối, không có bìa hay slide kết giữa bài, vai trò lạ thành slide nội dung thường:
    đúng những gì phần sửa tay của người dùng được chuẩn hoá (xem merge_reviewed_outline)."""
    items = plan["outline"]
    items[0]["layout_hint"] = "intro"
    items[-1]["layout_hint"] = "thankyou"
    items[-1]["pedagogical_role"] = "summary"
    for item in items[:-1]:
        if str(item.get("pedagogical_role") or "").strip().lower() not in _SLIDE_ROLES:
            item["pedagogical_role"] = "concept"
    for item in items[1:-1]:
        if str(item.get("layout_hint") or "").strip().lower() in _INTRO_LAYOUTS | _CLOSING_LAYOUTS:
            item["layout_hint"] = "text_only"
    for number, item in enumerate(items, start=1):
        item["index"] = number
    return plan


async def revise_outline(
    content_extractor,
    context: Dict[str, Any],
    reviewed: List[Dict[str, Any]],
    instruction: str,
    *,
    max_slides: int,
) -> Dict[str, Any]:
    """Dàn ý mới sau khi AI sửa theo `instruction`.

    `reviewed` là dàn ý đang hiển thị (đã gồm những chỗ người dùng tự sửa), cùng dạng với bước duyệt dàn ý. Báo
    `ValueError` khi AI không trả được dàn ý hợp lệ sau một lần sửa lại; khi đó nơi gọi giữ nguyên dàn ý cũ.
    """
    plan = merge_reviewed_outline(context["plan"], reviewed) if reviewed else context["plan"]
    mode = str(context.get("presentation_mode") or "presentation")
    language = str(context.get("language") or "auto")
    payload = {
        "current_outline": {
            "deck_title": plan.get("deck_title"),
            "requirement_spec": plan.get("requirement_spec") or [],
            "outline": plan.get("outline") or [],
        },
        "change_request": instruction,
        "original_user_instruction": str(context.get("user_instruction") or ""),
        "presentation_mode": mode,
        "output_language": language,
        "max_slides": max_slides,
        "source": str(context.get("source") or "")[:_SOURCE_EXCERPT],
    }
    messages = [{"role": "system", "content": _SYSTEM},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    budget = min(9000, 1800 + max_slides * 300)
    raw = await content_extractor._llm_completion_plain_text(messages, max_tokens=budget, temperature=0.1, json_mode=True)
    revised = parse_json_response(raw)
    problems = _structure_problems(revised, max_slides, language)
    if problems:
        print(f"[outline_revision] revised outline problems: {problems}")
        repair = [
            *messages,
            {"role": "assistant", "content": str(raw or "")},
            {"role": "user", "content": (
                "Your revised outline has these problems:\n- " + "\n- ".join(problems) + "\n"
                "Return the whole corrected outline as strict JSON. Fix every listed problem, keep the requested "
                f"change and keep every other slide. {_ROLE_CONTRACT}Return JSON only."
            )},
        ]
        repaired = parse_json_response(
            await content_extractor._llm_completion_plain_text(repair, max_tokens=budget, temperature=0.0, json_mode=True)
        )
        remaining = _structure_problems(repaired, max_slides, language)
        candidates = [
            (len(found), order, candidate)
            for order, (candidate, found) in enumerate(((repaired, remaining), (revised, problems)))
            if _acceptable(candidate, max_slides)
        ]
        if not candidates:
            if _length_of(repaired) > max_slides:
                raise OutlineTooLong(max_slides)
            raise ValueError("the revised outline did not satisfy the outline structure contract")
        revised = min(candidates, key=lambda entry: entry[:2])[2]
    elif not _acceptable(revised, max_slides):
        raise ValueError("the revised outline did not satisfy the outline structure contract")

    revised = _with_fixed_ends(revised)
    if not str(revised.get("deck_title") or "").strip():
        revised["deck_title"] = plan.get("deck_title")
    return revised


async def revise_outline_task(queue: Any, extractor, outline_task_id: str, reviewed_json: str, instruction: str,
                              *, max_slides: int) -> Dict[str, Any]:
    """Sửa dàn ý đã lưu của task lập dàn ý và lưu lại dàn ý mới; trả về dàn ý rút gọn để giao diện hiển thị.

    Báo `LookupError` khi dàn ý đã hết hạn lưu, `RevisionLimitReached` khi đã sửa đủ số lần, `ValueError` khi dữ liệu gửi lên hoặc kết quả của AI không hợp lệ.
    """
    context = await queue.load_outline_context(outline_task_id)
    if not isinstance(context, dict) or not isinstance(context.get("plan"), dict):
        raise LookupError("The outline has expired; plan it again.")
    reviewed: List[Dict[str, Any]] = []
    if reviewed_json:
        try:
            reviewed = json.loads(reviewed_json)
        except (TypeError, ValueError) as error:
            raise ValueError("The current outline is not valid JSON.") from error
        if not isinstance(reviewed, list):
            raise ValueError("The current outline must be a list of slides.")
    used = int(context.get("revisions") or 0)
    if used >= MAX_REVISIONS:
        raise RevisionLimitReached()
    # Counted before the model is called: a failed attempt costs a call too.
    context = {**context, "revisions": used + 1}
    await queue.save_outline_context(outline_task_id, context)
    revised = await revise_outline(extractor, context, reviewed, instruction, max_slides=max_slides)
    await queue.save_outline_context(outline_task_id, {**context, "plan": revised})
    return {"outline": outline_view(revised), "deck_title": str(revised.get("deck_title") or ""),
            "revisions_left": MAX_REVISIONS - used - 1}
