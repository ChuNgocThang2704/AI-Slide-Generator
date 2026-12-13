"""AI đọc yêu cầu: bài viết bằng ngôn ngữ nào, chữ gõ vào là lời nhờ hay tài liệu, xin mấy slide, cấm biểu đồ ở đâu.

Các câu này cần hiểu nghĩa ("đừng viết tiếng Anh", "để thầy Tây đọc được", đoạn ghi chú ngắn), nên không dò từ khoá.
Không mô hình nào trả lời thì: ngôn ngữ đoán theo dấu tiếng Việt, lời nhờ hay tài liệu theo độ dài, số slide để
tự động, biểu đồ giữ nguyên.
"""

from __future__ import annotations

import re
import json
from typing import Any, Dict, Optional, Set

from services.llm.json_utils import llm_flag, parse_json_response


_LANGUAGES = {"vi", "en"}
# Chỉ dùng khi AI không trả lời: chữ gõ vào ngắn hơn mức này được coi là lời nhờ.
_FALLBACK_REQUEST_MAX_CHARS = 800

_SYSTEM = (
    "You read a slide-generation request before anything is written. Answer by meaning, never by spotting one word.\n"
    "1. stated_language: the language the user explicitly asks the slides or the audience to have, \"vi\" or "
    "\"en\", including a negative wish (ruling one language out means the other); \"none\" when they do not say. A "
    "language that is only the subject of the deck is not such a wish.\n"
    "2. instruction_language: the language user_instruction itself is written in, \"vi\" or \"en\" (\"none\" when it "
    "is empty). Vietnamese typed without diacritics is Vietnamese, and English technical terms inside a Vietnamese "
    "sentence do not make it English. Judge only the instruction, never input_sample.\n"
    "3. input_is_request: true when input_sample asks for slides, names a topic, or only lists headings that still "
    "have to be written. false when it already is the material (explanations, notes, figures, a report), however "
    "short.\n"
    "Return strict JSON only: {\"stated_language\":\"vi|en|none\",\"instruction_language\":\"vi|en|none\","
    "\"input_is_request\":true|false}."
)


async def read_request(content_extractor, text: str, instruction: str, source_is_document: bool) -> Dict[str, Any]:
    """Trả về {"language": "vi" | "en" | "auto", "is_request": bool}. File tải lên không bao giờ là lời nhờ."""
    sample = str(text or "").strip()
    instruction = str(instruction or "").strip()
    answer: Dict[str, Any] = {}
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": json.dumps({
                    "user_instruction": instruction[:3000],
                    "input_sample": sample[:3000],
                    "input_is_uploaded_file": bool(source_is_document),
                }, ensure_ascii=False)},
            ],
            max_tokens=80,
            temperature=0.0,
            json_mode=True,
        )
        parsed = parse_json_response(raw, clean_result_text=lambda value: str(value or "").strip())
        answer = parsed if isinstance(parsed, dict) else {}
    except Exception as error:
        print(f"[request_reading] AI could not read the request: {type(error).__name__}")

    # The order is decided here, not by the model: a stated wish, then the language the instruction is written in,
    # then the input. Asked for the final language in one question, the 9B model let a long Vietnamese document
    # outweigh an English instruction ("Make a 7-slide presentation from this document" gave Vietnamese slides).
    language = _language(answer.get("stated_language"))
    if not language:
        typed = content_extractor._detect_output_language_hint(instruction)
        language = "vi" if typed == "vi" else _language(answer.get("instruction_language")) if instruction else ""
    if not language:
        language = content_extractor._detect_output_language_hint(instruction)
        if language not in _LANGUAGES:
            language = content_extractor._detect_output_language_hint(sample)

    is_request = llm_flag(answer.get("input_is_request"))
    if is_request is None:
        is_request = len(sample) < _FALLBACK_REQUEST_MAX_CHARS
    return {"language": language, "is_request": bool(sample) and not source_is_document and is_request}


def _language(value: Any) -> str:
    """"vi" hoặc "en" khi AI trả một trong hai; còn lại là chuỗi rỗng."""
    value = str(value or "").strip().lower()
    return value if value in _LANGUAGES else ""


async def _ask_json(content_extractor, system: str, payload: Dict[str, Any], what: str) -> Dict[str, Any]:
    """Hỏi AI một câu ngắn trả lời bằng JSON; lỗi hay trả sai dạng thì trả {}."""
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            max_tokens=120,
            temperature=0.0,
            json_mode=True,
        )
        parsed = parse_json_response(raw, clean_result_text=lambda value: str(value or "").strip())
        return parsed if isinstance(parsed, dict) else {}
    except Exception as error:
        print(f"[request_reading] AI could not read {what}: {type(error).__name__}")
        return {}


_SLIDE_WORD = re.compile(r"slide|trang|page", re.IGNORECASE)


async def read_requested_slide_count(content_extractor, instruction: str) -> Optional[int]:
    """Số slide người dùng xin trong lời dặn; không nói thì None (số slide tự động)."""
    text = str(instruction or "").strip()
    if not text:
        return None
    answer = await _ask_json(content_extractor, (
        "Read a request for a presentation. slide_count is how many slides the user asks the whole presentation to "
        "have, written as a number even when they spell it out; for a range take the larger end; when they reject one "
        "number and give another, take the one they want. It is null when they do not say. Pages of the source "
        "document, the number of a particular slide they talk about, and counts of other things are not it: the number "
        "counts only when it is a number of slides, never the number of steps, parts or ideas the content covers. "
        "quote is the exact words of the request that state the number of slides (\"8 slide\", \"tám trang\", "
        "\"10 slides\"), copied as written. "
        "Return strict JSON only: {\"slide_count\": number or null, \"quote\": string or null}."
    ), {"request": text[:4000]}, "the slide count")
    try:
        count = int(answer.get("slide_count"))
    except (TypeError, ValueError):
        return None
    if count <= 0:
        return None
    # The count must be stated as a number of slides: "chuỗi 3 cửa hàng" was read as a 3-slide deck and the
    # deck lost most of what the request asked for. The quote has to be in the request, name slides (or pages)
    # and, when it has digits, carry this number.
    quote = " ".join(str(answer.get("quote") or "").split())
    if not quote or quote.casefold() not in " ".join(text.split()).casefold() or not _SLIDE_WORD.search(quote):
        print(f"[request_reading] slide count {count} dropped: not stated as slides ({quote!r})")
        return None
    digits = re.findall(r"\d+", quote)
    if digits and str(count) not in digits:
        print(f"[request_reading] slide count {count} dropped: quote says {quote!r}")
        return None
    return count


async def read_slides_without_chart(content_extractor, instruction: str, slide_count: int) -> Set[int]:
    """Các slide (đếm từ 0) người dùng nói không muốn có biểu đồ; "không biểu đồ nào" là mọi slide."""
    answer = await _ask_json(content_extractor, (
        "Read a request for a presentation and find where the user rules out charts. no_chart_at_all is true only when "
        "they want no chart anywhere. no_chart_slides lists the slide numbers where they say not to draw one. Asking "
        "for a chart, or not mentioning charts, rules nothing out; asking for a table (or a comparison table) in place "
        "of a chart does rule charts out. Return strict JSON only: "
        "{\"no_chart_at_all\": false, \"no_chart_slides\": []}."
    ), {"request": str(instruction or "")[:4000]}, "the chart wishes")
    if llm_flag(answer.get("no_chart_at_all")) is True:
        return set(range(slide_count))
    numbers = answer.get("no_chart_slides")
    return {int(n) - 1 for n in numbers if str(n).strip().isdigit()} if isinstance(numbers, list) else set()


# A body slide that carries fewer than this many distinct points of the document reads as thin or gets padded.
_POINTS_PER_SLIDE = 2
# Only a document shorter than this many words per requested slide can be too thin; a longer one is not asked about.
_WORDS_PER_SLIDE_TO_CHECK = 80
_SUPPORT_SYSTEM = (
    "List the distinct points this document makes: each separate fact, figure, step, argument, finding or example "
    "that could fill part of a slide. Write each in a few words. Merge points that say the same thing, and skip the "
    "title, headings, author, team and date lines. Return strict JSON only: {\"points\":[string]}."
)


async def read_supported_slide_count(content_extractor, source_text: str, requested: int) -> int:
    """Số slide tài liệu đủ nội dung để làm mà không phải lặp ý hay bịa thêm, không vượt số người dùng xin.

    AI liệt kê các ý riêng biệt của tài liệu (hiểu nghĩa: gộp ý trùng, bỏ tiêu đề); code chỉ đếm: mỗi slide thân bài
    cần ít nhất `_POINTS_PER_SLIDE` ý, cộng bìa và slide kết. Tài liệu đủ dài so với số slide xin thì không hỏi.
    Không ai trả lời thì giữ số người dùng xin.
    """
    requested = int(requested or 0)
    source = str(source_text or "").strip()
    if requested <= 3 or not source or len(source.split()) >= requested * _WORDS_PER_SLIDE_TO_CHECK:
        return requested
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _SUPPORT_SYSTEM},
             {"role": "user", "content": json.dumps({"document": source[:12000]}, ensure_ascii=False)}],
            max_tokens=1500,
            temperature=0.0,
            json_mode=True,
        )
        parsed = parse_json_response(raw, clean_result_text=lambda value: str(value or "").strip())
    except Exception as error:
        print(f"[request_reading] AI could not list the document's points: {type(error).__name__}")
        return requested
    points = parsed.get("points") if isinstance(parsed, dict) else None
    points = [str(point).strip() for point in points or [] if str(point or "").strip()] if isinstance(points, list) else []
    if not points:
        return requested
    supported = -(-len(points) // _POINTS_PER_SLIDE) + 2
    print(f"[request_reading] document has {len(points)} distinct points; supports {supported} slides (asked {requested})")
    return max(3, min(requested, supported))
