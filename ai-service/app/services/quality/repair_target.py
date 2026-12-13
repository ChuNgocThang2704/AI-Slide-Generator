"""Bản sửa của AI thuộc slide nào: kiểm bằng nội dung, không tin hẳn vào số index AI tự ghi.

Các lượt soát chỉ được sửa vài câu và giữ nguyên phần còn lại, nên bản sửa đúng phải giống slide gốc của nó hơn mọi
slide khác. Khi AI trả nhiều slide một lúc, model nhỏ hay đánh số lệch một: bài khảo sát 12/12 có nội dung slide 5 ghi
đè lên slide 4, slide 7 lên slide 6, nên tiêu đề và nội dung lệch nhau cả bài.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Optional


def _words(text: Any) -> set:
    return {w for w in re.findall(r"\w+", str(text or "").casefold()) if len(w) > 1}


def _text(slide: Dict[str, Any]) -> str:
    return " ".join([*(str(b) for b in slide.get("bullets") or []), str(slide.get("notes") or "")])


def similarity(a: str, b: str) -> float:
    """Tỉ lệ chữ chung giữa hai đoạn (Jaccard trên tập từ)."""
    x, y = _words(a), _words(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def repair_target(item: Dict[str, Any], claimed: int, originals: Dict[int, Dict[str, Any]]) -> Optional[int]:
    """Slide mà bản sửa `item` thật sự thuộc về, trong các slide được nhờ sửa (`originals`); None khi không rõ.

    Giữ số AI ghi trừ khi bản sửa giống rõ rệt một slide khác hơn; khi đó gán sang slide ấy. Số AI ghi không thuộc
    các slide được nhờ sửa và bản sửa không giống slide nào thì bỏ, thay vì ghi đè nhầm một slide đúng."""
    text = _text(item)
    scores = {index: similarity(text, _text(slide)) for index, slide in originals.items()}
    if not scores:
        return None
    best = max(scores, key=lambda index: scores[index])
    if claimed in scores and scores[claimed] >= scores[best] - 0.1:
        return claimed   # a short repair shares few words with its slide, but none other is clearly closer
    return best if scores[best] >= 0.3 else None


def targets_in_order(items: Iterable[Dict[str, Any]], originals: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """Gán từng bản sửa vào slide của nó; hai bản sửa cùng một slide thì giữ bản giống slide gốc hơn."""
    placed: Dict[int, Dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            claimed = int(item.get("index"))
        except (TypeError, ValueError):
            claimed = -1
        index = repair_target(item, claimed, originals)
        if index is None:
            continue
        current = placed.get(index)
        if current is None or similarity(_text(item), _text(originals[index])) > similarity(_text(current), _text(originals[index])):
            placed[index] = item
    return placed


_VI = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.IGNORECASE)


def _language(text: str) -> str:
    letters = sum(ch.isalpha() for ch in text)
    return "vi" if letters and len(_VI.findall(text)) / letters > 0.03 else "en"


def is_an_edit(original: Dict[str, Any], bullets: Any) -> bool:
    """Bản sửa có còn là bản sửa của slide này không, hay đã thành một slide khác.

    Các lượt soát chỉ được bỏ hay sửa vài câu. Bản trả về đổi ngôn ngữ của slide, hoặc gần như không còn chữ nào của
    bản gốc (slide có từ ba ý trở lên), là model chép tài liệu vào thay cho slide: bài tiếng Anh 12/12 có hai slide
    bị thay bằng đoạn tài liệu tiếng Việt chép nguyên văn."""
    new = " ".join(str(b) for b in bullets or [])
    old = " ".join(str(b) for b in original.get("bullets") or [])
    if not new.strip() or not old.strip():
        return bool(new.strip())
    if _language(new) != _language(old):
        return False
    return len(original.get("bullets") or []) < 3 or similarity(new, old) >= 0.25

