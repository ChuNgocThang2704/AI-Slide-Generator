"""Viết hoa tiêu đề tiếng Việt theo kiểu tiếng Việt (chỉ chữ đầu câu và tên riêng).

Mô hình hay viết tiêu đề tiếng Việt theo kiểu tiếng Anh ("Tổng Quan Về Các Mô Hình Dịch Vụ"), đọc như bản dịch.
Từ nào là tên riêng được đọc từ chính bài: từ được viết hoa ở giữa câu (Huế, Nguyễn, Google) và không bao giờ
viết thường trong bài thì giữ chữ hoa.
"""
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

_VI_MARKS = re.compile(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.IGNORECASE)
_EDGE = re.compile(r"^([^\w]*)(.*?)([^\w]*)$", re.UNICODE)
_SENTENCE_END = (".", "!", "?", ":", ";", "·", "•", "—", "–", "-")
# One Vietnamese syllable written without tone marks (Trong, Quan, Chia): an English name such as
# Google, Cloud or Amazon does not fit this shape.
_VI_SYLLABLE = re.compile(
    r"^(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnprstvx])?"
    r"(?:uye|uya|oai|oay|uoi|ieu|yeu|uou|ai|ao|au|ay|eo|eu|ia|ie|iu|oa|oe|oi|ua|ue|ui|uo|uy|ye|[aeiouy])"
    r"(?:ng|nh|ch|[cmnpt])?$",
    re.IGNORECASE,
)


def _core(token: str) -> Tuple[str, str, str]:
    """Tách một từ thành dấu đứng trước, phần chữ và dấu đứng sau."""
    match = _EDGE.match(token)
    return (match.group(1), match.group(2), match.group(3)) if match else ("", token, "")


def _is_capitalised_word(word: str) -> bool:
    # "Tổng" yes; "IaaS", "OSI", "TCP/IP", "5G" are acronyms and stay as they are.
    """Từ chỉ viết hoa chữ đầu, như "Hệ", "Python"."""
    return bool(word) and word.isalpha() and word[0].isupper() and word[1:] == word[1:].lower() and len(word) > 1


def _body_evidence(texts: Iterable[str]) -> Tuple[Set[str], Set[str]]:
    """Thu các từ được viết hoa và viết thường giữa câu trong phần thân bài, làm căn cứ biết đó có phải tên riêng không.

    Một từ bài viết hoa ở giữa câu dù chỉ một lần được coi là tên riêng, kể cả khi chỗ khác bài viết nó thường:
    tiếng Việt có nhiều tên riêng trùng với từ thường ("Pháp" và "phương pháp", "định luật Ôm" và "24 ôm",
    "Python" và lệnh `python`). Trước đây những từ này bị loại khỏi danh sách tên riêng nên tiêu đề in ra
    "pháp và Đức", "định luật ôm". Để sót một chữ hoa thừa còn hơn viết thường một tên riêng.
    """
    capital: Set[str] = set()
    lower: Set[str] = set()
    for text in texts:
        previous = ""
        for token in str(text or "").split():
            _, word, _ = _core(token)
            if word.isalpha():
                sentence_start = not previous or previous.endswith(_SENTENCE_END) or previous.startswith("(")
                if word.islower():
                    lower.add(word)
                elif _is_capitalised_word(word) and not sentence_start:
                    capital.add(word.lower())
            previous = token
    return capital, lower


def _looks_title_cased(words: List[str]) -> bool:
    """Tiêu đề viết hoa chữ đầu mọi từ kiểu tiếng Anh ("Cách Mạng Công Nghiệp")."""
    if len(words) < 3:
        return False
    rest = words[1:]
    capped = sum(1 for w in rest if _is_capitalised_word(w))
    return capped >= 2 and capped >= 0.7 * len(rest)


_PART_BREAK = re.compile(r"\s*[·•|\n;]\s*|(?<=[.!?:])\s+")


def _plain_text_parts(text: str) -> List[str]:
    """Các đoạn của một đoạn văn không viết hoa kiểu tiêu đề tiếng Anh.

    Mục lục hay danh sách tiêu đề chép lại ("Áp Lực Đô Thị Hóa Và Nhu Cầu Quy Hoạch · Lợi Ích…") viết hoa mọi chữ:
    đó không phải bằng chứng tên riêng, dù nó nằm ở ý trên slide hay trong ghi chú.
    """
    parts = [part for part in _PART_BREAK.split(str(text or "")) if part and part.strip()]
    return [
        part for part in parts
        if not _looks_title_cased([_core(token)[1] for token in part.split() if _core(token)[1].isalpha()])
    ]


def sentence_case_title(title: str, proper: Set[str], seen_lower: Set[str]) -> str:
    """One Vietnamese title in Vietnamese capitals.

    A title that capitalises (almost) every word is lowered except for names. In a title that is
    already mostly right, only the stray capitals the deck itself writes in lower case are lowered
    ("Mô hình Trách nhiệm Chia sẻ"), and a capital right after another kept capital is left alone
    (Việt Nam, Hồ Chí Minh).
    """
    text = str(title or "")
    if len(_VI_MARKS.findall(text)) < 2:
        return text
    tokens = text.split(" ")
    words = [_core(t)[1] for t in tokens if _core(t)[1].isalpha()]
    title_cased = _looks_title_cased(words)
    out: List[str] = []
    first = True
    in_parens = False
    after_break = False
    previous_kept_capital = False
    for token in tokens:
        lead, word, trail = _core(token)
        if "(" in lead:
            in_parens = True
        if title_cased:
            keep = (
                first or in_parens or after_break or not _is_capitalised_word(word)
                or word.lower() in proper
                # A word without Vietnamese marks may be a name (Google, Amazon): lower it only when it
                # is a Vietnamese syllable or the deck writes it in lower case.
                or (not _VI_MARKS.search(word) and not _VI_SYLLABLE.match(word) and word.lower() not in seen_lower)
            )
        else:
            keep = (
                first or in_parens or after_break or not _is_capitalised_word(word)
                or previous_kept_capital or word.lower() in proper or word.lower() not in seen_lower
            )
        out.append(token if keep else f"{lead}{word.lower()}{trail}")
        if any(ch.isalpha() for ch in word):   # a section number ("5.2.") does not start the sentence
            previous_kept_capital = keep and _is_capitalised_word(word) and not first
            first = False
        after_break = bool(word) and trail.rstrip().endswith((":", "·", "|")) or (not word and token.strip() in {"·", "|", "-", "—", "–"})
        if after_break:
            previous_kept_capital = False
        if ")" in trail:
            in_parens = False
    return " ".join(out)


def sentence_case_deck_titles(structured: Dict[str, Any], indices: Optional[Iterable[int]] = None) -> List[int]:
    """Sửa tiêu đề bài, tiêu đề slide và dòng mục lục ở bìa về kiểu chỉ viết hoa chữ đầu câu và tên riêng; trả về vị trí các slide đã đổi."""
    if not isinstance(structured, dict):
        return []
    slides = [s for s in (structured.get("slides") or []) if isinstance(s, dict)]
    body: List[str] = []
    for slide in slides:
        # The cover's agenda repeats the titles in their (wrong) capitals: it is no evidence. Nor is a list of titles
        # written anywhere else, in a bullet or in the speaker notes.
        if str(slide.get("layout") or "").lower() not in {"intro", "title"}:
            for bullet in slide.get("bullets") or []:
                if isinstance(bullet, str):
                    body.extend(_plain_text_parts(bullet))
        body.extend(_plain_text_parts(str(slide.get("notes") or slide.get("script") or "")))
    proper, seen_lower = _body_evidence(body)

    def fix(value: str) -> str:
        # The cover's subtitle is often the agenda: "Khái Niệm Cơ Bản · Hạ Tầng (IaaS)".
        """Sửa từng phần của tiêu đề (tách bằng dấu " · ")."""
        return " · ".join(sentence_case_title(part.strip(), proper, seen_lower) for part in str(value).split(" · "))

    if isinstance(structured.get("title"), str):
        structured["title"] = fix(structured["title"])
    wanted = set(indices) if indices is not None else None
    changed: List[int] = []
    for idx, slide in enumerate(structured.get("slides") or []):
        if not isinstance(slide, dict) or (wanted is not None and idx not in wanted):
            continue
        before = (slide.get("title"), list(slide.get("bullets") or []))
        if isinstance(slide.get("title"), str):
            slide["title"] = fix(slide["title"])
        if str(slide.get("layout") or "").lower() in {"intro", "title"} and isinstance(slide.get("bullets"), list):
            slide["bullets"] = [fix(b) if isinstance(b, str) else b for b in slide["bullets"]]
        if (slide.get("title"), list(slide.get("bullets") or [])) != before:
            changed.append(idx)
    return changed
