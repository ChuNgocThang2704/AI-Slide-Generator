"""Tin nhắn của AI gửi kèm dàn ý (khung "AI sửa dàn ý" ở bước duyệt): bài được dựng theo mạch nào, nguồn có giới hạn
gì, và vài yêu cầu sửa gợi ý mà người dùng bấm là gửi.

Phần giới hạn của nguồn chỉ dựa trên dấu hiệu đo được trong code (tài liệu bị thu hẹp, chữ công thức bị vỡ khi
trích, số slide phải giảm, không có tài liệu) hoặc điều thấy rõ trong chính đoạn nguồn gửi kèm; không có thì để
trống. Lỗi AI thì không có tin nhắn, bước duyệt dàn ý vẫn chạy bình thường.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from services.llm.json_utils import parse_json_response

_LANGUAGE_NAMES = {"vi": "Vietnamese", "en": "English"}
# Mảnh ngoặc dựng công thức (⎡⎤⎣⎦⎧⎨⎩...) và ký tự vùng riêng của font ký hiệu: dấu hiệu công thức bị vỡ khi trích chữ.
_BROKEN_MATH = re.compile(r"[⌈-⏿-]")
_SOURCE_EXCERPT_CHARS = 6000


def source_signals(
    source: str,
    *,
    raw_chars: Optional[int],
    reduced_from: Optional[int],
    slide_count: int,
    is_document: bool,
    language: str = "en",
) -> List[str]:
    """Các giới hạn của nguồn đo được trong code, viết sẵn bằng tiếng Việt hoặc tiếng Anh."""
    vi = language == "vi"
    signals: List[str] = []
    text = str(source or "")
    if not is_document:
        signals.append(
            "Không có tài liệu tải lên: nội dung dựa trên yêu cầu và kiến thức chung, nên kiểm tra lại số liệu "
            "trước khi giảng." if vi else
            "No document was uploaded: the content comes from the request and general knowledge, so facts and "
            "figures should be checked before teaching."
        )
    elif raw_chars and len(text) and raw_chars > len(text) * 1.3:
        share = max(1, round(100 * len(text) / raw_chars))
        signals.append(
            f"Chỉ phần tài liệu khớp với yêu cầu được dùng (khoảng {share}% nội dung), phần còn lại được bỏ qua có "
            "chủ ý." if vi else
            f"Only the part of the uploaded document that matches the request was used (about {share}% of its "
            "text); the rest was left out on purpose."
        )
    broken = len(_BROKEN_MATH.findall(text))
    if is_document and broken >= 20:
        signals.append(
            "Công thức trong file không trích ra được thành chữ (chỉ còn các mảnh ngoặc, ký hiệu rời), nên slide có "
            "thể không ghi lại đúng các công thức đó; file Word có công thức (Equation) giữ được chúng." if vi else
            "Formulas in the file did not come through as text (they arrive as loose bracket and symbol pieces), "
            "so slides may not reproduce those formulas exactly; a Word file with equations keeps them."
        )
    if reduced_from and reduced_from > slide_count:
        signals.append(
            f"Bạn yêu cầu {reduced_from} slide nhưng tài liệu chỉ đủ nội dung riêng cho {slide_count} slide mà không "
            "lặp ý hay bịa thêm." if vi else
            f"The request asked for {reduced_from} slides but the document only holds enough distinct material "
            f"for {slide_count} without repeating or inventing content."
        )
    return signals


async def outline_message(
    extractor: Any,
    plan: Dict[str, Any],
    context: Dict[str, Any],
    *,
    raw_chars: Optional[int] = None,
    reduced_from: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Một lời gọi AI viết tin nhắn kèm dàn ý: {"intro", "overview": [...], "source_notes": [...],
    "suggestions": [...]}. Trả None khi AI lỗi hoặc trả lời không đọc được."""
    if not hasattr(extractor, "_llm_completion_plain_text"):
        return None
    outline = [item for item in plan.get("outline") or [] if isinstance(item, dict)]
    if not outline:
        return None
    language = str(context.get("language") or "vi")
    language_name = _LANGUAGE_NAMES.get(language, "the language of the request")
    source = str(context.get("source") or "")
    is_document = bool(context.get("is_document_mode"))
    signals = source_signals(
        source, raw_chars=raw_chars, reduced_from=reduced_from, slide_count=len(outline) + 1, is_document=is_document,
        language=language,
    )
    payload = {
        "request": str(context.get("user_instruction") or ""),
        "deck_title": str(plan.get("deck_title") or ""),
        "presentation_mode": context.get("presentation_mode") or "presentation",
        "outline": [{"title": item.get("title"), "purpose": item.get("purpose")} for item in outline],
        "measured_source_limits": signals,
        "source_excerpt": source[:_SOURCE_EXCERPT_CHARS] if is_document else "",
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are the assistant beside a slide outline the user is about to review. Write a short message "
                f"to the user in {language_name}, friendly and plain, speaking as 'mình' to 'bạn' in Vietnamese. "
                "intro: one sentence saying what deck you drafted (its subject and how many slides). "
                "overview: 4-8 short lines that walk through the flow of the outline in order, grouping "
                "neighbouring slides that belong together; each line says what that part does, not a copy of a title. "
                "source_notes: limits of the source the user should know, 0-3 lines. Restate every item of "
                "measured_source_limits in plain words, and add only a problem you can see directly in "
                "source_excerpt (for example it mixes in other chapters, is only a table of contents, or contradicts "
                "itself); never guess, never mention the excerpt itself, and return an empty list when there is none. "
                "suggestions: 2-3 concrete revision requests the user could send to change this outline, written as "
                "short commands in the user's voice (at most 14 words), specific to this subject (a slide to add, "
                "merge or drop, a different slide count, more examples or exercises on a named topic). "
                "Return strict JSON only: "
                "{\"intro\":string,\"overview\":[string],\"source_notes\":[string],\"suggestions\":[string]}."
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    try:
        raw = await extractor._llm_completion_plain_text(messages, max_tokens=900, temperature=0.3, json_mode=True)
        parsed = parse_json_response(raw)
    except Exception as error:
        print(f"[outline_message] failed: {error!r}")
        return None
    if not isinstance(parsed, dict):
        return None

    def lines(key: str, limit: int) -> List[str]:
        """Danh sách chữ đã làm sạch của một trường."""
        values = parsed.get(key) if isinstance(parsed.get(key), list) else []
        return [re.sub(r"\s+", " ", str(v)).strip() for v in values if str(v or "").strip()][:limit]

    message = {
        "intro": re.sub(r"\s+", " ", str(parsed.get("intro") or "")).strip(),
        "overview": lines("overview", 8),
        "source_notes": lines("source_notes", 4),
        "suggestions": lines("suggestions", 3),
    }
    if not message["intro"] and not message["overview"]:
        return None
    # A measured limit must reach the user even when the model leaves it out.
    if signals and not message["source_notes"]:
        message["source_notes"] = signals
    return message
