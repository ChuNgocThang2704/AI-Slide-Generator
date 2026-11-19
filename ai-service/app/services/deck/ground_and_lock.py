"""Bước chung trước khi dựng bảng, biểu đồ, ảnh: chốt bài và khoá cấu trúc.

Hai đường chạy (API chạy ngay ở nền, và worker qua Redis) đều gọi hàm này nên hai nơi luôn làm giống nhau.
Bước dựng bảng, biểu đồ, ảnh vẫn nằm riêng ở mỗi đường.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from services.deck.finalize import assert_deck_structure_locked, finalize_deck_for_visuals
from services.deck.outline_first import restore_role_fields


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
    """Trả về (bài đã chốt, chữ ký cấu trúc đã khoá)."""
    deck = await finalize_deck_for_visuals(
        content_extractor,
        structured,
        raw_content=raw_content or "",
        user_instruction=user_instruction or "",
        task_id=task_id,
        plan=plan,
        target_slides=target_slides,
    )
    # What the author was required to give (worked-example results, answers) must survive every later pass.
    deck = restore_role_fields(deck)
    signature = assert_deck_structure_locked(deck)
    return deck, signature
