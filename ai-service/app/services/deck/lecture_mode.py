"""Phần riêng của bài giảng: gợi ý lập dàn ý theo vai trò sư phạm, đánh dấu trang nguồn của từng slide, và chia
tài liệu không có số trang (DOCX, TXT) thành các phần để tìm kiếm và trích đều cả tài liệu.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple


SOURCE_PAGE_MARKER = "[[SOURCE_PAGE:{page}]]"
_PAGE_RE = re.compile(r"\[\[SOURCE_PAGE:\s*(\d+)\s*\]\]", re.IGNORECASE)

_STOPWORDS = {
    "the", "and", "for", "from", "that", "this", "with", "into", "are", "was",
    "were", "have", "has", "will", "can", "của", "và", "cho", "trong", "được",
    "với", "các", "những", "một", "này", "là", "khi", "để", "từ",
}

LECTURE_ROLES = {
    "learning_objectives",
    "concept",
    "worked_example",
    "demonstration",
    "practice",
    "knowledge_check",
    "summary",
}

def lecture_prompt_block() -> str:
    """Khối hướng dẫn thêm vào prompt khi làm bài giảng: sắp ý theo tiền đề, mỗi khái niệm có ví dụ, có mục tiêu bài học và phần kiểm tra."""
    return (
        "LECTURE MODE (pedagogical quality is mandatory):\n"
        "- Design a teachable sequence, not a generic business presentation.\n"
        "- Begin the content deck with concrete learning objectives appropriate to the source and audience.\n"
        "- Order ideas by prerequisite: prior knowledge -> core concept -> explanation -> example or demonstration "
        "-> guided practice or knowledge check -> synthesis.\n"
        "- Every abstract or technical concept must be made teachable with a concrete, source-grounded example "
        "on that slide or the immediately following slide. For programming, prefer valid code or an exact "
        "input/output trace; for mathematics, prefer a worked expression; for processes, prefer numbered steps.\n"
        "- Put source-grounded programming examples in separate bullet strings, one executable statement per "
        "string when practical. Code, formulas, commands, and exact input/output lines are exempt from prose "
        "minimum-word and sentence-ending rules; never rewrite them as explanatory prose.\n"
        "- Do not replace a useful technical example, code sample, formula, or diagram with a generic stock-photo idea.\n"
        "- Avoid unsupported absolutes such as 'always', 'never', 'unlimited', or 'only' unless the source states "
        "the precise rule. Preserve exceptions and scope conditions.\n"
        "- Use worked examples, code examples, formulas, diagrams, exercises, or checks only when supported by "
        "the source or explicitly requested; never invent technical facts or source examples.\n"
        "- Prefer one instructional purpose per slide and avoid repeating the same concept across slides.\n"
        "- Speaker notes must help an instructor teach: explain misconceptions, ask a useful question, or clarify "
        "the example. Do not merely restate bullets.\n"
        "- For each slide return pedagogical_role as one of: learning_objectives, concept, worked_example, "
        "demonstration, practice, knowledge_check, summary. Titles never name the role.\n"
        "- A knowledge check shows only its questions; put the answers in that slide's speaker notes.\n"
        "- When [[SOURCE_PAGE:n]] markers exist, return source_pages with the page numbers that substantively "
        "support that slide. Never invent page numbers.\n"
        "- Top-level JSON must include presentation_mode='lecture' and learning_objectives as 2-5 concise outcomes.\n\n"
    )


def enrich_lecture_deck(
    structured_content: Dict[str, Any],
    source_text: str,
    locked_mode: str = "",
) -> Dict[str, Any]:
    """Gắn thông tin bài giảng mà AI đã chọn (vai trò slide, mục tiêu, trang nguồn). Không viết thêm nội dung và không thêm slide."""
    if not isinstance(structured_content, dict):
        return structured_content
    locked = str(locked_mode or "").strip().lower()
    if locked == "presentation":
        deck = copy.deepcopy(structured_content)
        deck["presentation_mode"] = "presentation"
        deck.pop("learning_objectives", None)
        return deck
    if locked != "lecture" and str(structured_content.get("presentation_mode") or "").strip().lower() != "lecture":
        return structured_content

    deck = copy.deepcopy(structured_content)
    slides = deck.get("slides")
    if not isinstance(slides, list):
        return deck

    pages = _split_source_pages(source_text)
    objectives: List[str] = []
    for idx, slide in enumerate(slides):
        if not isinstance(slide, dict):
            continue
        role = str(slide.get("pedagogical_role") or "").strip().lower()
        if role not in LECTURE_ROLES:
            # The author names each slide's role; one it left out is ordinary teaching content.
            role = "summary" if idx == len(slides) - 1 else "concept"
        slide["pedagogical_role"] = role

        explicit_pages = _normalize_page_numbers(slide.get("source_pages"), valid_pages={p for p, _ in pages})
        slide["source_pages"] = explicit_pages or _match_source_pages(slide, pages)
        if role == "learning_objectives":
            objectives.extend(str(item).strip() for item in (slide.get("bullets") or []) if str(item).strip())

    raw_objectives = deck.get("learning_objectives")
    if isinstance(raw_objectives, list):
        objectives = [str(item).strip() for item in raw_objectives if str(item).strip()] + objectives
    objectives = _dedupe(objectives)[:5]

    objective_index = next(
        (
            idx
            for idx, slide in enumerate(slides)
            if isinstance(slide, dict) and slide.get("pedagogical_role") == "learning_objectives"
        ),
        None,
    )
    if objective_index is not None and len(objectives) >= 2:
        slides[objective_index]["bullets"] = objectives
    if objective_index is not None and objective_index > 1:
        objective_slide = slides.pop(objective_index)
        first_slide = slides[0] if slides and isinstance(slides[0], dict) else {}
        has_intro = str(first_slide.get("layout") or "").strip().lower() in {"intro", "title"}
        slides.insert(1 if has_intro else 0, objective_slide)

    deck["presentation_mode"] = "lecture"
    deck["learning_objectives"] = objectives
    _clean_fragmented_bullets(slides)
    return deck


def order_lecture_assessment_slides(structured_content: Dict[str, Any]) -> Dict[str, Any]:
    """Đưa slide kiểm tra, luyện tập xuống sau phần giảng, giữ nguyên thứ tự các slide còn lại."""
    if not isinstance(structured_content, dict):
        return structured_content
    if str(structured_content.get("presentation_mode") or "").strip().lower() != "lecture":
        return structured_content
    deck = copy.deepcopy(structured_content)
    slides = deck.get("slides") or []
    if len(slides) < 3:
        return deck
    first, body, last = slides[0], slides[1:-1], slides[-1]
    objectives = [
        slide for slide in body if isinstance(slide, dict)
        and str(slide.get("pedagogical_role") or "").strip().lower() == "learning_objectives"
    ]
    assessments = [
        slide for slide in body if isinstance(slide, dict)
        and str(slide.get("pedagogical_role") or "").strip().lower() in {"practice", "knowledge_check"}
    ]
    middle = [slide for slide in body if slide not in objectives and slide not in assessments]
    deck["slides"] = [first, *objectives, *middle, *assessments, last]
    return deck


def attach_source_page_provenance(
    structured_content: Dict[str, Any],
    source_text: str,
) -> Dict[str, Any]:
    """Ghi trang nguồn cho từng slide khi bài làm từ tài liệu có đánh số trang; không đổi nội dung."""
    if not isinstance(structured_content, dict):
        return structured_content
    pages = _split_source_pages(source_text or "")
    if not pages:
        return structured_content
    deck = copy.deepcopy(structured_content)
    slides = deck.get("slides")
    if not isinstance(slides, list):
        return deck
    valid_pages = {page for page, _text in pages}
    for slide in slides:
        if not isinstance(slide, dict):
            continue
        explicit = _normalize_page_numbers(slide.get("source_pages"), valid_pages=valid_pages)
        slide["source_pages"] = explicit or _match_source_pages(slide, pages)
    return deck


def select_relevant_source_excerpt(
    source_text: str,
    user_instruction: str = "",
    *,
    max_chars: int = 9000,
) -> str:
    """Chọn các trang nguồn khớp phạm vi người dùng yêu cầu (chương, mục, trang cụ thể)."""
    source = str(source_text or "")
    pages = _split_source_pages(source)
    folded_instruction = _fold(user_instruction)
    requested_chapter = re.search(
        r"\b(?:chapter|chuong)\s+(\d+)\b",
        folded_instruction,
    )
    if requested_chapter and pages:
        chapter_number = requested_chapter.group(1)
        active_chapter: Optional[str] = None
        chapter_pages: List[Tuple[int, str]] = []
        for page_number, page_text in pages:
            chapter_heading = re.search(
                r"\b(?:chapter|chuong)\s+(\d+)\b",
                _fold(page_text),
            )
            if chapter_heading:
                active_chapter = chapter_heading.group(1)
            if active_chapter == chapter_number:
                chapter_pages.append((page_number, page_text))
        if chapter_pages:
            parts: List[str] = []
            used = 0
            for page_number, page_text in chapter_pages:
                part = (
                    f"{SOURCE_PAGE_MARKER.format(page=page_number)}\n"
                    f"{page_text.strip()}"
                )
                if parts and used + len(part) > max_chars:
                    break
                if not parts and len(part) > max_chars:
                    part = part[:max_chars]
                parts.append(part)
                used += len(part)
            if parts:
                return "\n\n".join(parts)

    if len(source) <= max_chars:
        return source

    query_tokens = _tokens(user_instruction)
    if not pages or not query_tokens:
        return source[:max_chars]

    scope_anchors = set(
        re.findall(
            r"\b(?:chapter|chuong|section|unit|module|lesson|bai)\s+\d+(?:\.\d+)*\b",
            folded_instruction,
        )
    )
    scored: List[Tuple[float, int, str]] = []
    for page_number, page_text in pages:
        page_tokens = _tokens(page_text)
        overlap = query_tokens & page_tokens
        if not overlap:
            continue
        score = sum(2.0 if len(token) >= 6 else 1.0 for token in overlap)
        folded_page = _fold(page_text)
        score += 20.0 * sum(anchor in folded_page for anchor in scope_anchors)
        scored.append((score, page_number, page_text))

    if not scored:
        return source[:max_chars]

    scored.sort(key=lambda item: (-item[0], item[1]))
    best_score = scored[0][0]
    focused = [item for item in scored if item[0] >= max(2.0, best_score * 0.6)]
    primary_numbers = sorted(page for _, page, _ in focused[:8])
    selected_numbers = set(primary_numbers)
    page_map = {page: text for page, text in pages}
    for page in list(selected_numbers):
        if page - 1 in page_map:
            selected_numbers.add(page - 1)
        if page + 1 in page_map:
            selected_numbers.add(page + 1)

    parts: List[str] = []
    used = 0
    ordered_numbers = primary_numbers + [
        page for page in sorted(selected_numbers) if page not in primary_numbers
    ]
    for page in ordered_numbers:
        part = f"{SOURCE_PAGE_MARKER.format(page=page)}\n{page_map[page].strip()}"
        if parts and used + len(part) > max_chars:
            break
        if not parts and len(part) > max_chars:
            part = part[:max_chars]
        parts.append(part)
        used += len(part)
    return "\n\n".join(parts) or source[:max_chars]


def has_explicit_structural_scope(user_instruction: str) -> bool:
    """Cho biết lời dặn có nêu rõ một mốc trong tài liệu (chương 3, bài 2, trang 10...) hay không."""
    folded = _fold(user_instruction)
    return bool(
        re.search(
            r"\b(?:chapter|chuong|section|unit|module|lesson|bai|page|trang)"
            r"\s+\d+(?:\.\d+)*\b",
            folded,
        )
    )


def build_source_page_index(source_text: str, *, max_chars: int = 22000) -> str:
    """Dựng mục lục gọn từ các trang (trích đoạn đầu mỗi trang) để AI chọn ra trang liên quan."""
    pages = _split_source_pages(source_text)
    if not pages:
        return ""
    preview_budget = max(140, min(520, max_chars // max(1, len(pages))))
    entries: List[str] = []
    used = 0
    for page_number, page_text in pages:
        compact = re.sub(r"\s+", " ", str(page_text or "")).strip()
        entry = f"PAGE {page_number}: {compact[:preview_budget]}"
        if entries and used + len(entry) + 1 > max_chars:
            break
        entries.append(entry)
        used += len(entry) + 1
    return "\n".join(entries)


def excerpt_from_source_pages(
    source_text: str,
    selected_pages: Sequence[int],
    *,
    max_chars: int = 30000,
    include_neighbors: bool = True,
) -> str:
    """Ghép đoạn trích theo thứ tự từ các trang AI đã chọn, có thể kèm trang liền kề."""
    pages = _split_source_pages(source_text)
    page_map = {page: text for page, text in pages}
    wanted = {int(page) for page in selected_pages if int(page) in page_map}
    if include_neighbors:
        for page in list(wanted):
            if page - 1 in page_map:
                wanted.add(page - 1)
            if page + 1 in page_map:
                wanted.add(page + 1)
    parts: List[str] = []
    used = 0
    ordered_pages = sorted(wanted)
    for index, page in enumerate(ordered_pages):
        part = f"{SOURCE_PAGE_MARKER.format(page=page)}\n{page_map[page].strip()}"
        remaining_pages = len(ordered_pages) - index
        remaining_budget = max(0, max_chars - used)
        fair_budget = max(160, remaining_budget // max(1, remaining_pages))
        if len(part) > fair_budget:
            part = part[:fair_budget].rstrip()
        parts.append(part)
        used += len(part)
    return "\n\n".join(parts)


def _fold(text: str) -> str:
    """Bỏ dấu và viết thường để so sánh chữ."""
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()


def _tokens(text: str) -> set[str]:
    """Tách các từ có nghĩa (bỏ từ nối và số) để so độ khớp."""
    return {
        token
        for token in re.findall(r"[a-zA-ZÀ-ỹ_][\wÀ-ỹ.-]{2,}", _fold(text))
        if token not in _STOPWORDS and not token.isdigit()
    }


def has_source_pages(source_text: str) -> bool:
    """Văn bản có dấu trang [[SOURCE_PAGE:n]] không (chỉ PDF có sẵn dấu trang)."""
    return bool(_PAGE_RE.search(source_text or ""))


def with_section_markers(source_text: str, *, words_per_section: int = 400) -> str:
    """Chia văn bản không có trang (DOCX, TXT) thành các mục khoảng `words_per_section` từ, cắt ở ranh giới đoạn văn,
    và đánh dấu mỗi mục như một trang, để bước tìm phần liên quan (BM25, vector, AI chọn trang) chạy được như với PDF."""
    sections: List[str] = []
    current: List[str] = []
    count = 0
    for paragraph in (source_text or "").split("\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        words = len(paragraph.split())
        if current and count + words > words_per_section:
            sections.append("\n".join(current))
            current, count = [], 0
        current.append(paragraph)
        count += words
    if current:
        sections.append("\n".join(current))
    return "\n\n".join(f"{SOURCE_PAGE_MARKER.format(page=number)}\n{text}" for number, text in enumerate(sections, start=1))


def excerpt_across_document(source_text: str, *, max_chars: int = 30000) -> str:
    """Đoạn trích cho yêu cầu dùng cả tài liệu: giữ mọi trang theo thứ tự, mỗi trang lấy phần đầu theo một phần đều nhau
    của `max_chars` (phần trang ngắn không dùng hết được chia cho trang khác), cắt ở cuối câu. Không cắt cụt đuôi tài liệu."""
    pages = _split_source_pages(source_text)
    if not pages:
        return (source_text or "")[:max_chars]
    overhead = sum(len(SOURCE_PAGE_MARKER.format(page=page)) + 3 for page, _ in pages)
    budget = max(len(pages) * 200, max_chars - overhead)
    sizes = {page: len(text) for page, text in pages}
    shares: Dict[int, int] = {}
    remaining = dict(sizes)
    left = budget
    while remaining:
        share = left // len(remaining)
        small = {page: size for page, size in remaining.items() if size <= share}
        if not small:
            shares.update({page: share for page in remaining})
            break
        for page, size in small.items():
            shares[page] = size
            left -= size
            del remaining[page]
    parts = []
    for page, text in pages:
        text = text.strip()
        if len(text) > shares[page]:
            cut = text[:shares[page]]
            end = max(cut.rfind(". "), cut.rfind(".\n"), cut.rfind("\n"))
            text = cut[:end + 1] if end > shares[page] // 2 else cut
        parts.append(f"{SOURCE_PAGE_MARKER.format(page=page)}\n{text.strip()}")
    return "\n\n".join(parts)


def without_section_markers(text: str) -> str:
    """Bỏ các dấu mục đã thêm bằng with_section_markers."""
    return re.sub(r"\n{3,}", "\n\n", _PAGE_RE.sub("", text or "")).strip()


def _split_source_pages(source_text: str) -> List[Tuple[int, str]]:
    """Tách văn bản nguồn thành các trang theo dấu [[SOURCE_PAGE:n]]."""
    matches = list(_PAGE_RE.finditer(source_text or ""))
    if not matches:
        return []
    pages: List[Tuple[int, str]] = []
    for idx, match in enumerate(matches):
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(source_text)
        text = (source_text[start:end] or "").strip()
        if text:
            pages.append((int(match.group(1)), text))
    return pages


def _match_source_pages(slide: Dict[str, Any], pages: Sequence[Tuple[int, str]]) -> List[int]:
    """Tìm các trang nguồn có nhiều từ trùng nhất với tiêu đề và ý của slide."""
    if not pages:
        return []
    slide_text = " ".join(
        [str(slide.get("title") or "")]
        + [str(item) for item in (slide.get("bullets") or [])]
    )
    wanted = _tokens(slide_text)
    if not wanted:
        return []
    scored: List[Tuple[float, int]] = []
    for page_number, page_text in pages:
        page_tokens = _tokens(page_text)
        overlap = len(wanted & page_tokens)
        if overlap:
            scored.append((overlap / max(4, len(wanted)), page_number))
    if not scored:
        return []
    scored.sort(reverse=True)
    best = scored[0][0]
    if best < 0.16:
        return []
    return sorted(page for score, page in scored[:3] if score >= max(0.14, best * 0.65))


def _clean_fragmented_bullets(slides: Sequence[Any]) -> None:
    """Nối nhãn bị tách rời (dòng chỉ có nhãn) với phần giải thích ngay sau nó, không viết lại chữ."""
    for slide in slides:
        if not isinstance(slide, dict):
            continue
        raw = slide.get("bullets")
        if not isinstance(raw, list):
            continue
        bullets = [re.sub(r"\s+", " ", str(item or "")).strip() for item in raw]
        bullets = [item for item in bullets if item]
        cleaned: List[str] = []
        index = 0
        while index < len(bullets):
            current = bullets[index]
            words = re.findall(r"\w+", current, flags=re.UNICODE)
            dangling_label = current.endswith(":") and len(words) <= 7
            if dangling_label and index + 1 < len(bullets):
                cleaned.append(f"{current} {bullets[index + 1]}".strip())
                index += 2
                continue
            if dangling_label:
                index += 1
                continue
            cleaned.append(current)
            index += 1
        slide["bullets"] = cleaned


def _normalize_page_numbers(value: Any, valid_pages: set[int]) -> List[int]:
    """Lấy các số trang hợp lệ (số nguyên, có trong tài liệu) từ giá trị AI trả về."""
    if not isinstance(value, list):
        return []
    result: List[int] = []
    for item in value:
        try:
            page = int(item)
        except (TypeError, ValueError):
            continue
        if page > 0 and (not valid_pages or page in valid_pages) and page not in result:
            result.append(page)
    return sorted(result[:3])


def _dedupe(items: Sequence[str]) -> List[str]:
    """Bỏ các mục lặp, giữ mục xuất hiện đầu tiên."""
    seen: set[str] = set()
    result: List[str] = []
    for item in items:
        key = re.sub(r"\W+", " ", _fold(item)).strip()
        if key and key not in seen:
            seen.add(key)
            result.append(item)
    return result
