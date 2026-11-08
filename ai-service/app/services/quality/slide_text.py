"""Lấy chữ hiển thị của slide (bỏ Markdown, thẻ HTML, ký hiệu trang trí) và so khớp chữ không dấu.
"""
import html
import re
import unicodedata
from typing import Any, List


# Only real HTML tags are markup. A bare "<...>" span is content: "x < 5 và y > 3", List<Integer>.
_HTML_TAG_RE = re.compile(
    r"</?(?:a|b|i|u|s|em|strong|mark|small|big|span|div|p|br|hr|font|code|pre|kbd|sup|sub|ul|ol|li|"
    r"h[1-6]|blockquote|table|thead|tbody|tr|td|th)(?:\s[^<>\n]{0,80})?\s*/?>",
    re.IGNORECASE,
)
# Bullet glyphs the model sometimes types; they are decoration wherever they appear.
_DECORATIVE_GLYPH_RE = re.compile(r"[\u2022\u25e6\u25aa\u25ab\u25a0\u25a1\u25cf\u25cb\u25c6\u25c7\u2605\u2606\u2713\u2714\u2717\u2718\u279c\u2794\u27a4\u25ba\u25b6]")
# An arrow opening a line is a bullet marker too; inside a line it means something (A → B).
_LEADING_ARROW_RE = re.compile(r"^\s*[\u2192\u21d2\u21a6]+\s*")
# Symbols outside the math (Sm) and currency (Sc) classes that still carry meaning on a slide.
_SYMBOL_KEEP = set("%\u2030\u00b0^")


def _fold_compatibility(text: str) -> str:
    """Chuẩn hoá NFKC, trừ chỉ số trên và chỉ số dưới: O(n²) và log₂ không được biến thành "O(n2)" và "log2"."""
    folded = []
    for ch in unicodedata.normalize("NFC", text):
        if unicodedata.decomposition(ch).startswith(("<super>", "<sub>")):
            folded.append(ch)
        else:
            folded.append(unicodedata.normalize("NFKC", ch))
    return unicodedata.normalize("NFC", "".join(folded))


def visible_slide_characters(value: Any) -> str:
    """Slide text with markup tags, decorative glyphs and control characters removed.

    Mathematical, logical and set symbols (∪ ∩ ⋈ ∈ ≤ ≥ ≠ → ⇒ ∑ √ ...) are content and are
    kept. Markdown is left to the caller, whose rules differ.
    """
    t = _fold_compatibility(html.unescape(str(value or ""))).strip()
    if not t:
        return ""
    t = t.translate(str.maketrans({
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2026": "...",
    }))
    t = _HTML_TAG_RE.sub(" ", t)
    t = _DECORATIVE_GLYPH_RE.sub(" ", t)
    t = _LEADING_ARROW_RE.sub("", t)
    cleaned_chars: List[str] = []
    for ch in t:
        if ch == "\ufffd":
            continue
        cat = unicodedata.category(ch)
        if cat[0] == "C":
            cleaned_chars.append(" ")
            continue
        if cat[0] == "S" and cat not in ("Sm", "Sc") and ch not in _SYMBOL_KEEP:
            cleaned_chars.append(" ")
            continue
        cleaned_chars.append(ch)
    return "".join(cleaned_chars)


def plain_slide_text(value: Any) -> str:
    """Chữ người xem thấy trên slide, đã bỏ ký hiệu Markdown."""
    t = visible_slide_characters(value)
    if not t:
        return ""
    t = re.sub(r"^\s*(?:[-+*]|•)\s+", "", t)
    # Strip only a leading list marker. Internal stars and underscores are
    # valid programming syntax and must survive API payload serialization.
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


def plain_slide_block(value: Any) -> str:
    """Làm sạch chữ nhưng giữ xuống dòng và thụt lề của khối code."""
    raw = str(value or "")
    if "\n" not in raw and "\r" not in raw:
        return plain_slide_text(raw)
    lines: List[str] = []
    for source_line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not source_line.strip():
            if lines and lines[-1] != "":
                lines.append("")
            continue
        leading = len(source_line) - len(source_line.lstrip(" "))
        cleaned = plain_slide_text(source_line.strip())
        if cleaned:
            lines.append(f"{' ' * leading}{cleaned}")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def fold_text(text: Any) -> str:
    """Lower-case text without diacritics (đ becomes d), for comparing Vietnamese words."""
    normalized = unicodedata.normalize("NFKD", str(text or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()
