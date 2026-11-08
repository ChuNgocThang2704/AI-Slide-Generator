"""Bản xem trước của bài đang sinh: dàn ý rồi bản nháp, để giao diện hiện mờ trong lúc chờ bản cuối.

Chỉ là dữ liệu hiển thị: không bước nào đọc lại nó, và lỗi khi gửi không bao giờ làm hỏng việc sinh bài.
"""

from __future__ import annotations

from typing import Any, Dict, List


def preview_slides(slides: Any, *, from_outline: bool = False) -> List[Dict[str, Any]]:
    """Rút mỗi slide còn tiêu đề, vài ý ngắn và bố cục; từ dàn ý thì chỉ lấy tiêu đề."""
    result = []
    for slide in slides if isinstance(slides, list) else []:
        if not isinstance(slide, dict):
            continue
        if from_outline:
            # Only titles: the planner often writes an item's purpose in English, whatever the deck's language.
            bullets = []
            layout = str(slide.get("layout_hint") or "")
        else:
            bullets = [str(value).strip() for value in (slide.get("bullets") or []) if str(value).strip()]
            layout = str(slide.get("layout") or "")
        result.append({
            "title": str(slide.get("title") or "").strip()[:160],
            "bullets": [value[:160] for value in bullets if value][:5],
            "layout": layout,
        })
    return result


async def report_preview(extractor: Any, slides: Any, stage: str, *, from_outline: bool = False) -> None:
    """Gửi bản xem trước qua hook `_report_preview` của task (nếu có); im lặng khi không có hoặc lỗi."""
    hook = getattr(extractor, "_report_preview", None)
    if not callable(hook):
        return
    items = preview_slides(slides, from_outline=from_outline)
    if not items:
        return
    try:
        await hook({"stage": stage, "slides": items})
    except Exception as error:
        print(f"[preview] could not publish the {stage} preview: {error}")
