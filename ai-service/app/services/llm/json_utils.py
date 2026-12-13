"""Các hàm hỗ trợ phân tích và sửa lỗi JSON từ phản hồi của LLM."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, Optional

MAX_JSON_REPAIR_CHARS = 120_000


def try_fix_json(json_str: str) -> Optional[str]:
    """Cố gắng tối đa sửa các lỗi JSON phổ biến bị cắt cụt hoặc bị lỗi định dạng."""
    try:
        json_str = (json_str or "").strip()
        if not json_str:
            return None
        if len(json_str) > MAX_JSON_REPAIR_CHARS:
            print(
                f"Skip JSON repair: response too large ({len(json_str)} chars > {MAX_JSON_REPAIR_CHARS})"
            )
            return None

        # Sửa lỗi chia tách mảng bullet: "bullets": ["a"], ["b"] -> "bullets": ["a", "b"]
        json_str = re.sub(r"\]\s*,\s*\[", ", ", json_str)

        open_braces = json_str.count("{")
        close_braces = json_str.count("}")
        if open_braces > close_braces:
            missing = open_braces - close_braces
            if json_str.rstrip().endswith(","):
                json_str = json_str.rstrip().rstrip(",")
            if ('"bullets":' in json_str or '"content":' in json_str) and not json_str.rstrip().endswith("]"):
                json_str += "]"
            json_str += "}" * missing

        json.loads(json_str)
        return json_str
    except Exception as exc:
        print(f"Failed to fix JSON: {exc}")
        return None


def strip_json_fence(text: str) -> str:
    """Bỏ rào code Markdown mà AI bọc quanh JSON."""
    value = (text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*", "", value, flags=re.IGNORECASE)
        value = re.sub(r"\s*```$", "", value)
    return value.strip()


# A model writing LaTeX inside a JSON string often forgets to escape the backslash. "\text", "\frac",
# "\rightarrow", "\beta" or "\neq" then parse as a tab, form feed, carriage return, backspace or newline plus the
# rest of the word, and the command is lost before any cleanup can see it. Only names of math commands, whose
# remainder never follows such a control character in real text, are protected.
# A LaTeX command not in the list (\textperthousand, \textstyle) is still caught: a tab or form feed followed by a
# word of six or more letters is a command, not a control character.
_UNESCAPED_LATEX = re.compile(
    r"(?<!\\)\\(?=(?:text|textbf|textit|frac|dfrac|tfrac|times|theta|tau|tan|tanh|to|top|tilde|triangle|"
    r"therefore|rightarrow|right|rho|rangle|rceil|rfloor|rm|beta|begin|big|bigl|bigr|bigg|boldsymbol|bot|bullet|"
    r"binom|boxed|bar|bmod|forall|flat|nabla|neq|notin|ne|nu|neg|ni|not|newline)(?![A-Za-z])|[tfbr][A-Za-z]{5,})"
)
# A backslash pair is a complete escape; a lone backslash before anything JSON does not define is doubled.
_INVALID_ESCAPE = re.compile(r'(?<!\\)((?:\\\\)*)\\(?=[^"\\/bfnrtu]|u(?![0-9a-fA-F]{4}))')


def parse_json_response(
    result_text: str,
    *,
    clean_result_text: Callable[[str], str] = strip_json_fence,
) -> Optional[Dict[str, Any]]:
    """Trích xuất và phân tích cú pháp đối tượng JSON đầu tiên được trả về từ mô hình."""
    result_text = clean_result_text(result_text)
    if not result_text:
        return None
    if "\\" in result_text:
        result_text = _UNESCAPED_LATEX.sub(r"\\\\", result_text)
        # "\Delta", "\sqrt" or "\underline" are not JSON escapes at all and make the whole reply unparseable.
        result_text = _INVALID_ESCAPE.sub(lambda m: m.group(1) + "\\\\", result_text)

    decoder = json.JSONDecoder()
    first_json_error: Optional[str] = None
    for i, ch in enumerate(result_text):
        if ch != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(result_text, i)
            if isinstance(obj, dict):
                return obj
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                return obj[0]
        except json.JSONDecodeError as exc:
            if first_json_error is None:
                first_json_error = str(exc)
            continue

    json_start = result_text.find("{")
    if json_start >= 0:
        if first_json_error:
            print(f"JSON raw decode failed: {first_json_error}")
        fixed = try_fix_json(result_text[json_start:])
        if fixed:
            try:
                parsed = json.loads(fixed)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError as exc:
                print(f"JSON decode after try_fix_json: {exc}")

    return None


_LLM_YES = {"true", "yes", "1", "có", "co"}
_LLM_NO = {"false", "no", "0", "không", "khong"}


def llm_flag(value: Any) -> Optional[bool]:
    """Ô có/không trong JSON mô hình trả: mô hình có khi viết true, có khi "true", "yes", "có".

    Trả True/False khi đọc ra được, None khi bỏ trống hoặc không rõ.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value or "").strip().lower()
    if text in _LLM_YES:
        return True
    if text in _LLM_NO:
        return False
    return None
