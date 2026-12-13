"""Đọc tài liệu dài cho cả bài: lượng tài liệu mô hình được đọc, mục lục của cả tài liệu, và tóm tắt từng phần.

Trước đây tài liệu dài nào cũng bị cắt về 30.000 ký tự trước khi làm bài, và với một yêu cầu dùng cả tài liệu, AI chỉ
được xem mục lục của 8 trang đã tìm trước nên chọn đúng 8 trang đó: bài 30 slide từ giáo trình 57 trang chỉ đọc
12.666 ký tự và phải độn 10 slide bài tập (13/12). Ở đây:

- `source_budget`: lượng tài liệu tăng theo số slide (máy hiện tại nhận 32.000 token mỗi lời gọi, nên 50.000 ký tự
  tài liệu vẫn để đủ chỗ cho chỉ dẫn và bài viết ra);
- `document_overview`: mục lục rải đều cả tài liệu, để AI quyết định yêu cầu dùng cả tài liệu hay một phần;
- `condense_document`: tài liệu dài hơn lượng được đọc thì mỗi phần được tóm tắt riêng (song song), giữ dấu trang.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, List, Tuple

from services.deck.lecture_mode import SOURCE_PAGE_MARKER, _split_source_pages, excerpt_across_document

SOURCE_BUDGET_MIN = 30_000
SOURCE_BUDGET_MAX = 50_000
_CHARS_PER_SLIDE = 1_500
# Phần tài liệu mỗi lời tóm tắt đọc (khoảng 5.500 token tiếng Việt), và số lời gọi chạy cùng lúc.
_PART_CHARS = 20_000
_PARALLEL_PARTS = 8
_PAGE_MARK = re.compile(r"\[\[SOURCE_PAGE:\s*\d+\s*\]\]")
# Ký tự trên một token khi đặt trần cho bản tóm tắt. Văn xuôi tiếng Việt khoảng 3,6 (30.000 ký tự = 8.223 token),
# nhưng bản tóm tắt đầy công thức và ký hiệu tốn hơn: với 3,6 cả 38 lời tóm tắt đầu tiên đều bị cắt cụt (13/12).
_CHARS_PER_TOKEN = 2.5


def source_budget(target_slides: Any) -> int:
    """Số ký tự tài liệu mô hình được đọc cho bài `target_slides` slide."""
    try:
        slides = int(target_slides or 0)
    except (TypeError, ValueError):
        slides = 0
    return max(SOURCE_BUDGET_MIN, min(SOURCE_BUDGET_MAX, slides * _CHARS_PER_SLIDE))


def document_overview(source_text: str, *, max_chars: int = 12_000) -> str:
    """Mục lục của cả tài liệu: dòng đầu của mỗi trang, rải đều khi tài liệu quá nhiều trang.

    Mục lục cũ lấy đoạn đầu dài của từng trang rồi dừng khi hết chỗ, nên sách 406 trang chỉ hiện khoảng 145 trang đầu."""
    pages = _split_source_pages(source_text)
    if not pages:
        return ""
    preview = max(60, min(240, max_chars // len(pages) - 12))
    entries = []
    for number, text in pages:
        compact = re.sub(r"\s+", " ", text).strip()
        entries.append(f"PAGE {number}: {compact[:preview]}")
    room = max(1, max_chars // (preview + 12))
    if len(entries) > room:
        step = len(entries) / room
        entries = [entries[int(position * step)] for position in range(room)]
    return "\n".join(entries)


def _parts(source_text: str) -> List[Tuple[List[int], str]]:
    """Các phần liên tiếp, mỗi phần gồm trọn vài trang và dài tối đa khoảng `_PART_CHARS`."""
    parts: List[Tuple[List[int], str]] = []
    pages: List[int] = []
    chunks: List[str] = []
    size = 0
    for number, text in _split_source_pages(source_text):
        block = f"{SOURCE_PAGE_MARKER.format(page=number)}\n{text.strip()}"
        if chunks and size + len(block) > _PART_CHARS:
            parts.append((pages, "\n\n".join(chunks)))
            pages, chunks, size = [], [], 0
        pages.append(number)
        chunks.append(block[:_PART_CHARS])
        size += len(chunks[-1])
    if chunks:
        parts.append((pages, "\n\n".join(chunks)))
    return parts


_CONDENSE_SYSTEM = (
    "You condense one part of a long document so that a lecture can later be written from the whole document. "
    "Write in the language of the document. Keep, in the order they appear: headings, definitions, theorems, laws "
    "and formulas exactly as written, every number with its unit, named examples with the result they reach, and "
    "the statements of exercises. Drop repetition, long proofs (keep their result), and connecting prose. Before "
    "what you keep from a page, write that page's marker exactly as it appears, for example [[SOURCE_PAGE:12]]. "
    "Never add anything the part does not say. Return plain text only, no more than {limit} characters."
)


async def condense_document(content_extractor, source_text: str, *, max_chars: int) -> str:
    """Tóm tắt cả tài liệu về khoảng `max_chars` ký tự: mỗi phần một lời gọi, phần dài được nhiều chỗ hơn.

    Một phần lỗi thì phần đó lấy đoạn đầu mỗi trang thay vì tóm tắt (`excerpt_across_document`), để bài vẫn ra."""
    parts = _parts(source_text)
    if not parts:
        return excerpt_across_document(source_text, max_chars=max_chars)
    total = sum(len(text) for _, text in parts) or 1
    limiter = asyncio.Semaphore(_PARALLEL_PARTS)

    async def condense(pages: List[int], text: str) -> str:
        limit = max(800, int(max_chars * len(text) / total))
        if len(text) <= limit:
            return text
        async with limiter:
            try:
                reply = await content_extractor._llm_completion_plain_text(
                    [{"role": "system", "content": _CONDENSE_SYSTEM.replace("{limit}", str(limit))},
                     {"role": "user", "content": text}],
                    max_tokens=int(limit / _CHARS_PER_TOKEN) + 300,
                    temperature=0.0,
                )
            except Exception as error:  # one failed part must not cancel the deck
                print(f"[condense] part failed, using page openings: {error}")
                reply = ""
        reply = str(reply or "").strip()
        if len(reply) < 200:
            return excerpt_across_document(text, max_chars=limit)
        reply = reply[: int(limit * 1.15)]
        # A reply cut at the token cap ends mid-sentence: keep it up to its last complete line.
        if "\n" in reply[len(reply) // 2:]:
            reply = reply[: reply.rfind("\n")].rstrip()
        if not _PAGE_MARK.search(reply):
            # The model dropped the page markers, so later steps numbered the summary's sections 1, 2, 3 and slides
            # cited pages 1-50 of a 406-page book (13/12): cite the part's first page instead.
            reply = f"{SOURCE_PAGE_MARKER.format(page=pages[0])}\n{reply}"
        return reply

    pieces = await asyncio.gather(*(condense(pages, text) for pages, text in parts))
    condensed = "\n\n".join(piece for piece in pieces if piece)
    print(f"[condense] {len(source_text)} chars in {len(parts)} parts -> {len(condensed)} chars")
    return condensed
