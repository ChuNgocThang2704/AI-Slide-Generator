"""Bước chung trước khi dựng bảng, biểu đồ, ảnh: đối chiếu nguồn, chốt bài, khoá cấu trúc.

Hai đường chạy (API chạy ngay ở nền, và worker qua Redis) đều gọi hàm này nên hai nơi luôn làm giống nhau.
Bước dựng bảng, biểu đồ, ảnh vẫn nằm riêng ở mỗi đường.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from services.deck.finalize import assert_deck_structure_locked, finalize_deck_for_visuals
from services.quality.source_grounding import improve_deck_source_grounding
from services.deck.design_plan import build_design_plan


async def ground_finalize_and_lock(
    content_extractor,
    structured: Dict[str, Any],
    *,
    raw_content: str,
    user_instruction: str,
    task_id: str,
    plan: str,
    target_slides: Optional[int],
) -> Tuple[Dict[str, Any], tuple[str, ...]]:
    """Trả về (bài đã chốt, chữ ký cấu trúc đã khoá).

    Bài của luồng chính (đã khoá dàn ý) bỏ qua bước viết lại cho sát nguồn, vì chữ đã được viết theo nguồn từ đầu.
    """
    deck = structured
    if not deck.get("_explicit_slide_mode") and not deck.get("_outline_locked"):
        deck = await improve_deck_source_grounding(
            content_extractor,
            deck,
            raw_content or "",
            task_id=task_id,
        )

    deck = await finalize_deck_for_visuals(
        content_extractor,
        deck,
        raw_content=raw_content or "",
        user_instruction=user_instruction or "",
        task_id=task_id,
        plan=plan,
        target_slides=target_slides,
    )
    signature = assert_deck_structure_locked(deck)
    # Observational extension boundary only: renderer and public deck stay unchanged.
    try:
        content_extractor._design_plan = build_design_plan(deck)
    except ValueError as error:
        # Design preparation must never break an otherwise valid content deck.
        content_extractor._design_plan = None
        print(f"[design_profile] planning skipped: {error}")
    return deck, signature
