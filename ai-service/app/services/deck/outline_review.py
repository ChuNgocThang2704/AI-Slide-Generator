"""Duyệt dàn ý trước khi viết bài.

Luồng hai bước:
  1. Lập dàn ý (`outline_only`): chạy như tạo bài bình thường (đọc, thu hẹp hoặc tóm tắt nguồn, đoán chế độ) tới
     khi AI lập xong dàn ý thì dừng (`OutlineReady`). Dàn ý được trả cho người dùng xem; dàn ý và nguồn đã chuẩn bị
     được lưu theo id của task này.
  2. Viết bài (`outline_task_id` + dàn ý đã sửa): lấy lại phần đã lưu, ghép chỗ người dùng sửa
     (`merge_reviewed_outline`) rồi viết bài theo đúng dàn ý đó, không đọc lại tài liệu hay lập lại dàn ý.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from core.errors import InvalidOutline, OutlineExpired
from services.deck.outline_first import OutlineReady, merge_reviewed_outline


def outline_view(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Dàn ý rút gọn để người dùng xem và sửa: mỗi slide có vị trí gốc, tiêu đề, nội dung chính, vai trò."""
    view: List[Dict[str, Any]] = []
    for position, item in enumerate(plan.get("outline") or []):
        if not isinstance(item, dict):
            continue
        view.append({
            "source_index": position,
            "title": str(item.get("title") or ""),
            "purpose": str(item.get("purpose") or ""),
            "role": str(item.get("pedagogical_role") or ""),
            "layout": str(item.get("layout_hint") or ""),
        })
    return view


async def finish_outline_task(
    queue: Any,
    task_id: str,
    ready: OutlineReady,
    *,
    reduced_from: Optional[int] = None,
    extractor: Any = None,
    raw_chars: Optional[int] = None,
) -> None:
    """Lưu dàn ý và nguồn đã chuẩn bị theo id task, rồi đánh dấu task xong với dàn ý để người dùng duyệt.

    `reduced_from` là số slide người dùng xin khi tài liệu chỉ đủ dữ kiện cho ít slide hơn: trả kèm để giao diện báo
    ngay lúc duyệt dàn ý, thay vì để người dùng thấy dàn ý ngắn hơn mà không biết vì sao."""
    await queue.save_outline_context(task_id, {**ready.context, "plan": ready.plan})
    # Tin nhắn của AI kèm dàn ý (mạch bài, giới hạn của nguồn, gợi ý sửa); lỗi thì không có tin nhắn.
    message = None
    if extractor is not None:
        from services.deck.outline_message import outline_message

        message = await outline_message(extractor, ready.plan, ready.context, raw_chars=raw_chars,
                                        reduced_from=reduced_from)
    await queue.update_task_status(task_id, "completed", progress=100, result={
        "assistant_message": message,
        "outline": outline_view(ready.plan),
        "deck_title": str(ready.plan.get("deck_title") or ""),
        "presentation_mode": ready.context.get("presentation_mode") or "presentation",
        "reduced_from_slides": int(reduced_from) if reduced_from else None,
    })
    print(f"[outline_review] outline ready for review: task={task_id} slides={len(ready.plan.get('outline') or [])}")


async def approved_outline_for(
    queue: Any,
    outline_task_id: str,
    reviewed_json: Optional[str],
    *,
    max_slides: int,
) -> Dict[str, Any]:
    """Dàn ý người dùng đã duyệt, kèm nguồn đã chuẩn bị, để giao cho bước viết bài.

    Báo `OutlineExpired` khi dàn ý không còn (quá hạn lưu), `InvalidOutline` khi dàn ý người dùng gửi không hợp lệ hoặc
    vượt số slide của gói. Không gửi dàn ý sửa (`reviewed_json` rỗng) nghĩa là giữ nguyên dàn ý AI lập.
    """
    context = await queue.load_outline_context(outline_task_id)
    if not isinstance(context, dict) or not isinstance(context.get("plan"), dict):
        raise OutlineExpired()
    plan = context["plan"]
    if reviewed_json:
        try:
            reviewed = json.loads(reviewed_json)
        except (TypeError, ValueError) as error:
            raise InvalidOutline(message="Dàn ý đã duyệt không đọc được (JSON không hợp lệ).") from error
        if not isinstance(reviewed, list):
            raise InvalidOutline(message="Dàn ý đã duyệt phải là danh sách các slide.")
        plan = merge_reviewed_outline(plan, reviewed)
    if len(plan.get("outline") or []) > max_slides:
        raise InvalidOutline(
            message=f"Dàn ý có nhiều slide hơn mức gói cho phép ({max_slides} slide).", data={"max_slides": max_slides},
        )
    return {**context, "plan": plan}
