"""Chữ thuộc hệ chữ khác lọt vào giữa câu.

Model Qwen học nhiều tiếng Trung nên đôi khi chèn một từ Hán giữa câu tiếng Việt ("Dòng chảy là phần vật liệu để汇入
các biển", bài nước 13/12). Lượt kiểm ngôn ngữ cũ chỉ bắt cả slide lệch Anh/Việt, không bắt vài ký tự lạ. Đây là một
loại lỗi chung, không theo từ: ký tự Hán, Kana, Hàn, Kirin, Ả Rập, Do Thái hay Thái mà tài liệu nguồn và lời dặn
không có. Chỉ câu có ký tự lạ mới được gửi lại cho AI viết lại đúng chỗ đó; chữ Hy Lạp (α, Δ) là ký hiệu toán, không tính.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Callable, Dict, List, Tuple

from services.llm.json_utils import parse_json_response

_FOREIGN = re.compile(
    "[Ѐ-ӿ֐-׿؀-ۿ฀-๿぀-ヿ㐀-䶿一-鿿"
    "가-힯豈-﫿ｦ-ﾟ]+"
)
_LANGUAGE_NAMES = {"vi": "Vietnamese", "en": "English"}
_MAX_FIXES = 24

_SYSTEM = (
    "You fix one piece of slide text. It is written in {language} but contains words or sentences in another "
    "language or writing system: {runs}. Write only those parts in {language}, with the meaning they have in the "
    "sentence; keep names of programs, classes, variables, functions and keywords, and every other word, LaTeX "
    "formula, Markdown mark, number and line break exactly as it is. Every LaTeX backslash is escaped in "
    'JSON (\\\\frac). Return JSON only: {{"text": "<the fixed text>"}}.'
)


def foreign_runs(text: str, allowed: str = "") -> List[str]:
    """Các cụm ký tự hệ chữ lạ trong `text` mà `allowed` (nguồn và lời dặn) không có."""
    return [run for run in _FOREIGN.findall(text or "") if not all(ch in allowed for ch in run)]


def _text_slots(deck: Dict[str, Any]) -> List[Tuple[str, Callable[[str], None]]]:
    """Mọi chuỗi chữ của bài cùng hàm ghi lại chỗ đó."""
    slots: List[Tuple[str, Callable[[str], None]]] = []

    def add(holder: Any, key: Any) -> None:
        value = holder[key]
        if isinstance(value, str) and value.strip():
            slots.append((value, lambda new, h=holder, k=key: h.__setitem__(k, new)))

    if isinstance(deck.get("title"), str):
        add(deck, "title")
    for slide in deck.get("slides") or []:
        if not isinstance(slide, dict):
            continue
        for key in ("title", "subtitle", "notes", "script", "result"):
            if key in slide:
                add(slide, key)
        for key in ("bullets", "answers"):
            items = slide.get(key)
            if isinstance(items, list):
                for index in range(len(items)):
                    add(items, index)
        table = slide.get("table")
        if isinstance(table, dict):
            headers = table.get("headers")
            if isinstance(headers, list):
                for index in range(len(headers)):
                    add(headers, index)
            for row in table.get("rows") or []:
                if isinstance(row, list):
                    for index in range(len(row)):
                        add(row, index)
    return slots


# Whole sentences in the other language (bài Java 50 slide 13/12: "Class SinhVien definition with private fields…",
# "Step 1: Execute … inside try block" giữa bài tiếng Việt). Judged by the letters, not by words: a Vietnamese sentence
# of five words or more without a single Vietnamese letter does not occur, and an English one never has one.
_VIETNAMESE_LETTERS = re.compile("[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.IGNORECASE)
_MATH = re.compile(r"\$[^$]*\$")
_CODE_MARKS = re.compile(r"[{};]|\s=\s|//|::|->")
_CALL = re.compile(r"[\w.]+\([^()]*\)")
_WORD = re.compile(r"[^\W\d_]{2,}")
_SENTENCE_WORDS = 5


def _sentences(text: str) -> List[str]:
    return [part for part in re.split(r"(?<=[.!?])\s+|\n+", text or "") if part.strip()]


def off_language_sentences(text: str, language: str) -> List[str]:
    """Các câu của `text` viết bằng ngôn ngữ khác `language` (vi hoặc en). Câu code, công thức hay quá ngắn không tính."""
    if language not in ("vi", "en") or "\n    " in (text or ""):
        return []
    found = []
    for sentence in _sentences(text):
        plain = _CALL.sub(" ", _MATH.sub(" ", sentence))
        if _CODE_MARKS.search(plain):
            continue
        # Names written as one word with capitals inside (FileReader, ArrayList, maSinhVien) are names, not prose.
        words = [word for word in _WORD.findall(plain) if not any(ch.isupper() for ch in word[1:])]
        if len(words) < _SENTENCE_WORDS:
            continue
        vietnamese = sum(1 for word in words if _VIETNAMESE_LETTERS.search(word))
        if (language == "vi" and vietnamese == 0) or (language == "en" and vietnamese >= 2):
            found.append(sentence.strip())
    return found


def foreign_script_slots(
    deck: Dict[str, Any], allowed: str, language: str = ""
) -> List[Tuple[str, Callable[[str], None], List[str]]]:
    """Chỗ chữ có ký tự hệ chữ lạ hoặc có câu viết bằng ngôn ngữ khác, kèm các cụm lạ."""
    found = []
    language = str(language or "").lower()
    for text, write in _text_slots(deck if isinstance(deck, dict) else {}):
        runs = foreign_runs(text, allowed) + off_language_sentences(text, language)
        if runs:
            found.append((text, write, runs))
    return found


async def fix_foreign_script(content_extractor, deck: Dict[str, Any], *, allowed: str, language: str) -> Dict[str, Any]:
    """Viết lại đúng những chữ thuộc hệ chữ lạ; bản sửa còn ký tự lạ hoặc đổi độ dài quá nhiều thì giữ nguyên."""
    found = foreign_script_slots(deck, allowed, language)[:_MAX_FIXES]
    if not found:
        return deck
    code = str(language or "").lower()
    name = _LANGUAGE_NAMES.get(code, "the language of the rest of the text")

    async def fix(text: str, runs: List[str]) -> str | None:
        raw = await content_extractor._llm_completion_plain_text(
            [
                {"role": "system", "content": _SYSTEM.format(language=name, runs=", ".join(dict.fromkeys(runs)))},
                {"role": "user", "content": json.dumps({"text": text}, ensure_ascii=False)},
            ],
            max_tokens=max(200, len(text)),
            temperature=0.0,
            json_mode=True,
            json_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        )
        new = str((parse_json_response(raw) or {}).get("text") or "").strip()
        if (not new or foreign_runs(new, allowed) or off_language_sentences(new, code)
                or not 0.6 <= len(new) / max(1, len(text)) <= 1.6):
            return None
        return new

    results = await asyncio.gather(*(fix(text, runs) for text, _write, runs in found), return_exceptions=True)
    fixed = 0
    for (text, write, runs), new in zip(found, results):
        if isinstance(new, str):
            write(new)
            fixed += 1
        else:
            print(f"[foreign_script] kept {runs} in {text[:60]!r}: {new if isinstance(new, Exception) else 'no usable fix'}")
    print(f"[foreign_script] fixed {fixed}/{len(found)} texts with characters from another writing system")
    return deck
