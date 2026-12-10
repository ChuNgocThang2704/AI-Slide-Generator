"""AI đọc yêu cầu: bài viết bằng ngôn ngữ nào, chữ gõ vào là lời nhờ hay tài liệu, xin mấy slide, cấm biểu đồ ở đâu.

Các câu này cần hiểu nghĩa ("đừng viết tiếng Anh", "để thầy Tây đọc được", đoạn ghi chú ngắn), nên không dò từ khoá.
Không mô hình nào trả lời thì: ngôn ngữ đoán theo dấu tiếng Việt, lời nhờ hay tài liệu theo độ dài, số slide để
tự động, biểu đồ giữ nguyên.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional, Set

from services.llm.json_utils import llm_flag, parse_json_response


_LANGUAGES = {"vi", "en"}
# Chỉ dùng khi AI không trả lời: chữ gõ vào ngắn hơn mức này được coi là lời nhờ.
_FALLBACK_REQUEST_MAX_CHARS = 800

_SYSTEM = (
    "You read a slide-generation request before anything is written. Answer two questions by meaning, never by "
    "spotting one word.\n"
    "1. output_language: the language the slides must be written in, \"vi\" or \"en\". A wish the user states about "
    "the slides or the audience wins, including a negative one (ruling one language out means the other). A language "
    "that is only the subject of the deck is not such a wish. Without a wish, use the language the user wrote the "
    "instruction in; without an instruction, the language of the input. Vietnamese typed without diacritics is "
    "Vietnamese, and English technical terms inside a Vietnamese sentence do not make it English.\n"
    "2. input_is_request: true when input_sample asks for slides, names a topic, or only lists headings that still "
    "have to be written. false when it already is the material (explanations, notes, figures, a report), however "
    "short.\n"
    "Return strict JSON only: {\"output_language\":\"vi|en\",\"input_is_request\":true|false}."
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

    language = str(answer.get("output_language") or "").strip().lower()
    if language not in _LANGUAGES:
        language = content_extractor._detect_output_language_hint(instruction)
        if language not in _LANGUAGES:
            language = content_extractor._detect_output_language_hint(sample)

    is_request = llm_flag(answer.get("input_is_request"))
    if is_request is None:
        is_request = len(sample) < _FALLBACK_REQUEST_MAX_CHARS
    return {"language": language, "is_request": bool(sample) and not source_is_document and is_request}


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
        "Return strict JSON only: {\"slide_count\": number or null}."
    ), {"request": text[:4000]}, "the slide count")
    try:
        count = int(answer.get("slide_count"))
    except (TypeError, ValueError):
        return None
    return count if count > 0 else None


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
