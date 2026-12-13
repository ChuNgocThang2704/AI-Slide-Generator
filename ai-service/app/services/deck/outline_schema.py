"""Lược đồ JSON ép cấu trúc bài ngay lúc model sinh chữ.

Lời dặn "viết đúng N slide" trong prompt chỉ là lời dặn: model 9B vẫn đôi khi viết thừa, thiếu hoặc đổi vai trò slide,
và code phải vá sau (đếm, gửi lại, ghép theo tên, ghép theo nội dung). Với lược đồ, máy chủ vLLM chỉ cho phép sinh
những chuỗi hợp lệ: mảng slide có đúng N phần tử, mỗi slide có tối đa số ý của vai trò nó. Đã thử trên máy thật: xin
10 slide mà lược đồ cho 4 thì ra 4, mỗi slide trong đúng giới hạn riêng.

Lược đồ chỉ giới hạn hình dạng, không dạy nội dung; các bước kiểm sau đó vẫn giữ làm lưới an toàn (Gemini không nhận
lược đồ này nên bài do Gemini viết vẫn cần chúng).
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List

# Số ý tối đa mỗi slide theo vai trò, theo đúng độ dày prompt đã yêu cầu (bìa 1-3 ý, slide thường 4-6, slide kết gọn
# nhưng có thể mang cả tóm tắt lẫn câu hỏi khi không còn chỗ cho slide riêng, ví dụ và câu hỏi 3-8 dòng).
COVER_MAX_BULLETS = 3
BODY_MAX_BULLETS = 6
CLOSING_MAX_BULLETS = 8
PRACTICE_MAX_BULLETS = 8

_PRACTICE_ROLES = {"worked_example", "demonstration", "practice", "knowledge_check"}


# Chữ của slide không có trần độ dài: với "maxLength", máy chủ ép ngữ pháp (xgrammar) không cho model sinh ký tự thoát
# "\\" nên mọi lệnh LaTeX mất dấu ("$Delta$", "sqrt(Delta)"; đo 13/12: có trần 0/6 lần giữ "\\Delta", bỏ trần 6/6),
# và bài 50 slide có trần còn hỏng nhóm 41-50 tới mức bỏ cả bài (trước khi thêm trần bài đó đủ 50/50).
_TEXT: Dict[str, Any] = {"type": "string"}


def _text(limit: int) -> Dict[str, Any]:
    """Chuỗi có trần, chỉ dùng cho dàn ý: chữ dàn ý không lên slide, còn dàn ý 50 mục không trần thì bị cắt."""
    return {"type": "string", "maxLength": limit}


def _table() -> Dict[str, Any]:
    return {
        "anyOf": [
            {"type": "null"},
            {
                "type": "object",
                "properties": {
                    "title": _TEXT,
                    "headers": {"type": "array", "items": _TEXT},
                    "rows": {"type": "array", "items": {"type": "array", "items": _TEXT}},
                },
            },
        ]
    }


def _slide(max_bullets: int) -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "title": _TEXT,
            "bullets": {"type": "array", "items": _TEXT, "maxItems": max_bullets},
            "notes": _TEXT,
            "code": _TEXT,
            "layout": _TEXT,
            "pedagogical_role": _TEXT,
            "source_pages": {"type": "array", "items": {"type": "number"}, "maxItems": 3},
            "table": _table(),
            "result": _TEXT,
            "answers": {"type": "array", "items": _TEXT, "maxItems": 8},
        },
        "required": ["title", "bullets", "notes"],
    }


def max_bullets(position: int, total: int, role: str) -> int:
    """Số ý tối đa của slide ở vị trí `position` (từ 0) trong bài `total` slide."""
    if position == 0:
        return COVER_MAX_BULLETS
    if position == total - 1:
        return CLOSING_MAX_BULLETS
    return PRACTICE_MAX_BULLETS if role in _PRACTICE_ROLES else BODY_MAX_BULLETS


def author_schema(
    outline: Iterable[Any], *, offset: int = 0, deck_total: int | None = None, slack: int = 0
) -> Dict[str, Any]:
    """Bài viết ra: `slides` có đúng một phần tử cho mỗi mục dàn ý, mỗi phần tử có giới hạn ý theo vai trò.

    Bài dài được viết từng nhóm: `outline` là các mục của nhóm, `offset` là vị trí mục đầu của nhóm trong cả bài và
    `deck_total` là số slide cả bài, để bìa và slide kết vẫn nhận đúng giới hạn của chúng. Chỉ nhóm đầu mang tiêu đề bài.

    `slack` cho phép viết thừa vài slide: bị ép đúng số lượng, một nhóm lỡ thêm slide mở đầu đã phải bỏ hai mục cuối
    của mình (bài 30 slide 13/12); thừa thì code ghép slide với mục theo nội dung và bỏ slide thừa."""
    items = [item for item in outline if isinstance(item, dict)]
    total = len(items)
    whole = deck_total or offset + total
    prefix: List[Dict[str, Any]] = [
        _slide(max_bullets(offset + position, whole, str(item.get("pedagogical_role") or "").strip().lower()))
        for position, item in enumerate(items)
    ]
    return {
        "type": "object",
        "properties": {
            "title": _TEXT,
            "presentation_mode": {"type": "string"},
            "learning_objectives": {"type": "array", "items": _TEXT, "maxItems": 8},
            "slides": {
                "type": "array",
                "minItems": total,
                "maxItems": total + slack,
                "prefixItems": prefix,
                "items": _slide(BODY_MAX_BULLETS) if slack else False,
            },
        },
        "required": ["title", "slides"] if offset == 0 else ["slides"],
    }


# Độ dài tối đa của các phần trong dàn ý. Dàn ý 50 mục đọc từ tài liệu dài đã dùng hết 9.000 token và bị cắt cả hai
# lần (13/12); giới hạn này giữ nó trong khoảng 120 token mỗi mục.
_TITLE_CHARS = 100
_PURPOSE_CHARS = 200
_COMPONENTS = 4
_COMPONENT_CHARS = 80
_REQUIREMENTS = 15


def plan_schema(body_items: int, roles: Iterable[str]) -> Dict[str, Any]:
    """Dàn ý (không gồm bìa, do code dựng): đúng `body_items` mục, vai trò thuộc tập cho phép, mỗi phần có độ dài tối đa."""
    return {
        "type": "object",
        "properties": {
            "deck_title": {"type": "string"},
            "requirement_spec": {
                "type": "array",
                "maxItems": _REQUIREMENTS,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": _text(12),
                        "description": _text(_PURPOSE_CHARS),
                        "required_components": {"type": "array", "items": _text(_COMPONENT_CHARS),
                                                "maxItems": _COMPONENTS},
                        "assigned_slide_indices": {"type": "array", "items": {"type": "number"}},
                        "priority": {"type": "string"},
                    },
                    "required": ["id", "description"],
                },
            },
            "outline": {
                "type": "array",
                "minItems": body_items,
                "maxItems": body_items,
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "number"},
                        "title": _text(_TITLE_CHARS),
                        "purpose": _text(_PURPOSE_CHARS),
                        "required_components": {"type": "array", "items": _text(_COMPONENT_CHARS),
                                                "maxItems": _COMPONENTS},
                        "pedagogical_role": {"type": "string", "enum": sorted(set(roles))},
                        "layout_hint": {"type": "string"},
                    },
                    "required": ["title", "purpose", "pedagogical_role"],
                },
            },
        },
        "required": ["deck_title", "outline"],
    }
