"""Giữ trang bìa đúng là trang bìa sau khi các lượt soát lỗi cuối đã sửa câu chữ: tiêu đề ngắn gọn, dòng phụ nêu
phạm vi bài thay vì một định nghĩa dài.
"""

from __future__ import annotations

import json
import re
from typing import Any


_DETAIL_PREFIX = re.compile(
    r"^(?:định nghĩa|khái niệm|definition|what is|là gì|tầm quan trọng|importance|"
    r"vai trò|role|mục tiêu|learning objectives?)\s*[:：-]",
    re.IGNORECASE,
)
# Slides that frame a deck rather than make up its scope; a title may go on after a colon
# ("Executive Summary: A Transformative Year").
_SKIP_TITLES = re.compile(
    r"^(?:mục tiêu(?: bài học| học tập)?|learning objectives?|objectives|agenda|nội dung|overview|tổng quan|"
    r"giới thiệu|introduction|executive summary|summary|kết luận)(?:\s*[:：–-].*)?$",
    re.IGNORECASE,
)


def _short_title(value: str, limit: int = 50) -> str:
    """Rút tiêu đề xuống độ dài tối đa, cắt ở ranh giới từ."""
    value = re.sub(r"\s+", " ", value).strip(" .:;,-–—")
    if len(value) <= limit:
        return value
    return value[:limit].rsplit(" ", 1)[0].strip(" .:;,-–—")


def _lists_slides(text: str, titles: list[str]) -> bool:
    """Dòng chữ là một danh sách mục: có dấu "·" hoặc chứa từ hai tiêu đề slide trở lên."""
    folded = text.casefold()
    return "·" in text or sum(1 for title in titles if len(title) > 6 and title.casefold() in folded) >= 2


def _cover_needs_subtitle(cover: dict[str, Any], titles: list[str]) -> bool:
    """Bìa cần viết lại phụ đề khi không phải đúng một dòng ngắn, hoặc dòng đó mang định nghĩa, nhãn có dấu hai chấm,
    hay là danh sách tên slide."""
    bullets = [str(item).strip() for item in (cover.get("bullets") or []) if str(item).strip()]
    return not (
        len(bullets) == 1
        and len(bullets[0]) <= 120
        and ":" not in bullets[0]
        and not _DETAIL_PREFIX.search(bullets[0])
        and not _lists_slides(bullets[0], titles)
    )


_SUBTITLE_SYSTEM = (
    "Write the subtitle line of a presentation cover: one short phrase of at most 14 words, in the language of "
    "the deck title, that says what the deck is about and for whom. It must not list section or slide titles, "
    "define terms, state facts, or use a colon or a list separator. Return strict JSON only: {\"subtitle\": string}"
)


async def write_cover_subtitle(extractor: Any, deck: dict[str, Any], request: str = "") -> dict[str, Any]:
    """Viết lại phụ đề bìa bằng một lời gọi AI hẹp khi bìa đang dài dòng, mang định nghĩa hoặc liệt kê mục.

    Trước đây phụ đề được ghép từ tiêu đề vài slide đầu ("A - … · B - …"), đọc như danh sách tên slide chứ không
    phải lời giới thiệu bài; phần ghép đó giờ chỉ còn là đường lui khi AI không trả lời được.
    """
    slides = deck.get("slides") or []
    if len(slides) < 2 or not isinstance(slides[0], dict) or not hasattr(extractor, "_llm_completion_plain_text"):
        return deck
    cover = slides[0]
    titles = [str(slide.get("title") or "") for slide in slides[1:] if isinstance(slide, dict)]
    if str(cover.get("layout") or "").lower() not in {"intro", "title"} or not _cover_needs_subtitle(cover, titles):
        return deck
    from services.llm.json_utils import parse_json_response

    payload = {"deck_title": str(cover.get("title") or deck.get("title") or ""), "request": request[:1500], "slide_titles": titles}
    try:
        raw = await extractor._llm_completion_plain_text(
            [{"role": "system", "content": _SUBTITLE_SYSTEM}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            max_tokens=200,
            temperature=0.2,
            json_mode=True,
        )
    except Exception as error:
        print(f"[cover] subtitle call failed: {error}")
        return deck
    parsed = parse_json_response(raw)
    subtitle = _short_title(str((parsed or {}).get("subtitle") or ""), 120) if isinstance(parsed, dict) else ""
    if not subtitle or ":" in subtitle or _lists_slides(subtitle, titles):
        return deck
    bullets = [str(item).strip() for item in (cover.get("bullets") or []) if str(item).strip()]
    old_notes = str(cover.get("notes") or "").strip()
    missing = [item for item in bullets if item not in old_notes]
    if missing:
        cover["notes"] = "\n".join(part for part in [old_notes, *missing] if part)
    cover["bullets"] = [subtitle]
    return deck


def normalize_cover(deck: dict[str, Any]) -> dict[str, Any]:
    """Đổi bìa dài dòng hoặc mang định nghĩa thành một dòng xem trước phạm vi bài, giữ nguyên tiêu đề."""
    slides = deck.get("slides") or []
    if len(slides) < 2 or not isinstance(slides[0], dict):
        return deck
    cover = slides[0]
    if str(cover.get("layout") or "").lower() not in {"intro", "title"}:
        return deck
    bullets = [str(item).strip() for item in (cover.get("bullets") or []) if str(item).strip()]
    if len(bullets) == 1 and len(bullets[0]) <= 120 and ":" not in bullets[0] and not _DETAIL_PREFIX.search(bullets[0]):
        return deck

    cover_title = str(cover.get("title") or "").strip().casefold()
    topics = []
    for slide in slides[1:-1]:
        if not isinstance(slide, dict):
            continue
        title = _short_title(str(slide.get("title") or ""), 400)
        if len(title) > 60:
            continue  # too long to preview whole, and never cut mid-phrase
        if title and title.casefold() != cover_title and not _SKIP_TITLES.match(title):
            # "Đặt vấn đề: Dị thường…" reads as a label in a subtitle; a dash keeps it one phrase.
            topics.append(re.sub(r"\s*[:：]\s*", " – ", title))
    if not topics:
        return deck  # No dependable scope to summarize without inventing content.
    vietnamese = bool(re.search(r"[À-ỹ]", str(cover.get("title") or "") + " ".join(topics)))
    # A plain preview of the deck's scope: its first few topics, not a "From X to Y" sentence built
    # from two slide titles (which reads as machine-made).
    if len(topics) > 1:
        # Whole titles only (a title cut mid-phrase reads worse than one topic fewer).
        picked = []
        for topic in topics:
            if len(picked) >= 3 or len(" · ".join([*picked, topic])) > 120:
                break
            picked.append(topic)
        subtitle = " · ".join(picked) if picked else topics[0]
    else:
        subtitle = f"Khám phá {topics[0]}" if vietnamese else f"Exploring {topics[0]}"
    subtitle = _short_title(subtitle, 120)
    if not subtitle:
        return deck
    old_notes = str(cover.get("notes") or "").strip()
    missing = [item for item in bullets if item not in old_notes]
    if missing:
        cover["notes"] = "\n".join(part for part in [old_notes, *missing] if part)
    cover["bullets"] = [subtitle]
    return deck
