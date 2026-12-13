"""Đọc file DOCX thành văn bản cho AI, giữ đúng những gì người viết thấy trong Word.

- Đi theo đúng thứ tự trong thân tài liệu: đoạn văn và bảng nằm xen nhau như trong bài (bảng không dồn xuống cuối).
- Công thức Word (Equation, OMML) đổi thành LaTeX: `$...$` khi nằm trong câu, `$$...$$` khi đứng thành dòng riêng.
  python-docx `paragraph.text` bỏ hẳn công thức nên trước đây câu "theo công thức ... với Δ" mất luôn công thức.
- Tiêu đề (Heading 1-3, Title) thành `#`, `##`, `###`; mục danh sách giữ số thứ tự hoặc gạch đầu dòng của Word.
- Bảng thành bảng Markdown, mỗi hàng một dòng; ô gộp ngang chỉ ghi một lần.
- Chữ trong hộp chữ (text box) cũng được đọc.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

from docx import Document

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _tag(el) -> str:
    """Tên thẻ kèm tiền tố ngắn: 'w:p', 'm:f'..."""
    tag = el.tag if isinstance(el.tag, str) else ""
    if tag.startswith("{" + _W + "}"):
        return "w:" + tag[len(_W) + 2:]
    if tag.startswith("{" + _M + "}"):
        return "m:" + tag[len(_M) + 2:]
    return tag


def _attr(el, name: str) -> Optional[str]:
    """Đọc thuộc tính m:val / w:val của một thẻ."""
    if el is None:
        return None
    return el.get("{%s}%s" % (_M, name)) or el.get("{%s}%s" % (_W, name))


def _child(el, tag: str):
    """Thẻ con đầu tiên có tên `tag` (dạng 'm:num')."""
    if el is None:
        return None
    for ch in el:
        if _tag(ch) == tag:
            return ch
    return None


# --------------------------------------------------------------------------------------------------- OMML -> LaTeX

_SYMBOLS = {
    "×": r"\times ", "·": r"\cdot ", "÷": r"\div ", "±": r"\pm ", "∓": r"\mp ", "≤": r"\le ", "≥": r"\ge ",
    "≠": r"\ne ", "≈": r"\approx ", "≡": r"\equiv ", "∞": r"\infty ", "→": r"\to ", "⇒": r"\Rightarrow ",
    "⇔": r"\Leftrightarrow ", "∈": r"\in ", "∉": r"\notin ", "⊂": r"\subset ", "⊆": r"\subseteq ", "∪": r"\cup ",
    "∩": r"\cap ", "∅": r"\emptyset ", "∀": r"\forall ", "∃": r"\exists ", "∂": r"\partial ", "∇": r"\nabla ",
    "α": r"\alpha ", "β": r"\beta ", "γ": r"\gamma ", "δ": r"\delta ", "ε": r"\varepsilon ", "θ": r"\theta ",
    "λ": r"\lambda ", "μ": r"\mu ", "π": r"\pi ", "ρ": r"\rho ", "σ": r"\sigma ", "τ": r"\tau ", "φ": r"\varphi ",
    "ω": r"\omega ", "Δ": r"\Delta ", "Γ": r"\Gamma ", "Θ": r"\Theta ", "Λ": r"\Lambda ", "Σ": r"\Sigma ",
    "Φ": r"\Phi ", "Ω": r"\Omega ", "Π": r"\Pi ", "…": r"\ldots ", "⋯": r"\cdots ", "⋮": r"\vdots ", "⋱": r"\ddots ",
    "−": "-", "√": r"\surd ", "′": "'", "ℝ": r"\mathbb{R}", "ℕ": r"\mathbb{N}", "ℤ": r"\mathbb{Z}", "ℚ": r"\mathbb{Q}",
    "ℂ": r"\mathbb{C}", "{": r"\{", "}": r"\}", "%": r"\%", "#": r"\#", "&": r"\&",
}
_NARY = {"∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∬": r"\iint", "∭": r"\iiint", "∮": r"\oint",
         "⋃": r"\bigcup", "⋂": r"\bigcap"}
_ACCENTS = {"̂": r"\hat", "̄": r"\bar", "̅": r"\bar", "⃗": r"\vec", "̃": r"\tilde",
            "̇": r"\dot", "̈": r"\ddot", "̌": r"\check"}
_FUNCS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "log",
          "ln", "lg", "exp", "lim", "max", "min", "sup", "inf", "det", "deg", "dim", "ker", "gcd"}
_DELIMS = {"(": "(", ")": ")", "[": "[", "]": "]", "{": r"\{", "}": r"\}", "|": "|", "‖": r"\|",
           "⌈": r"\lceil", "⌉": r"\rceil", "⌊": r"\lfloor", "⌋": r"\rfloor", "〈": r"\langle", "〉": r"\rangle",
           "⟨": r"\langle", "⟩": r"\rangle", "": "."}


def _math_text(text: str) -> str:
    """Chữ trong công thức: ký hiệu Unicode thành lệnh LaTeX để KaTeX dựng chắc chắn."""
    return "".join(_SYMBOLS.get(ch, ch) for ch in text)


def _kids(el) -> str:
    """LaTeX của toàn bộ thẻ con, bỏ qua phần thuộc tính (…Pr)."""
    return "".join(_omml(ch) for ch in el if not _tag(ch).endswith("Pr"))


def _part(el, tag: str) -> str:
    """LaTeX của thẻ con `tag` (m:e, m:num, m:sub...), rỗng nếu không có."""
    ch = _child(el, tag)
    return _kids(ch).strip() if ch is not None else ""


def _group(latex: str) -> str:
    """Bọc ngoặc nhọn khi cần cho chỉ số trên/dưới."""
    return latex if len(latex) == 1 else "{" + latex + "}"


def _omml(el) -> str:
    """Đổi một thẻ OMML thành LaTeX (các cấu trúc Word Equation thường gặp; thẻ lạ thì đọc phần bên trong)."""
    tag = _tag(el)
    if tag == "m:r":
        return "".join(_math_text(t.text or "") for t in el if _tag(t) == "m:t")
    if tag == "m:t":
        return _math_text(el.text or "")
    if tag == "m:f":
        num, den = _part(el, "m:num"), _part(el, "m:den")
        kind = _attr(_child(_child(el, "m:fPr"), "m:type"), "val")
        if kind == "lin":
            return f"{num}/{den}"
        if kind == "noBar":
            return r"\genfrac{}{}{0pt}{}{%s}{%s}" % (num, den)
        return r"\frac{%s}{%s}" % (num, den)
    if tag == "m:sSup":
        return f"{_group(_part(el, 'm:e'))}^{_group(_part(el, 'm:sup'))}"
    if tag == "m:sSub":
        return f"{_group(_part(el, 'm:e'))}_{_group(_part(el, 'm:sub'))}"
    if tag == "m:sSubSup":
        return f"{_group(_part(el, 'm:e'))}_{_group(_part(el, 'm:sub'))}^{_group(_part(el, 'm:sup'))}"
    if tag == "m:sPre":
        return f"{{}}_{_group(_part(el, 'm:sub'))}^{_group(_part(el, 'm:sup'))}{_part(el, 'm:e')}"
    if tag == "m:rad":
        deg = _part(el, "m:deg")
        hidden = _attr(_child(_child(el, "m:radPr"), "m:degHide"), "val") in ("1", "on", "true")
        body = _part(el, "m:e")
        return r"\sqrt[%s]{%s}" % (deg, body) if deg and not hidden else r"\sqrt{%s}" % body
    if tag == "m:d":
        pr = _child(el, "m:dPr")
        beg = _attr(_child(pr, "m:begChr"), "val")
        end = _attr(_child(pr, "m:endChr"), "val")
        sep = _attr(_child(pr, "m:sepChr"), "val")
        beg = "(" if beg is None else beg
        end = ")" if end is None else end
        sep = "|" if sep is None else sep
        parts = [_kids(e).strip() for e in el if _tag(e) == "m:e"]
        body = (" " + _math_text(sep) + " ").join(parts) if sep != "|" else r" \mid ".join(parts)
        return r"\left%s %s \right%s" % (_DELIMS.get(beg, _math_text(beg)), body, _DELIMS.get(end, _math_text(end)))
    if tag == "m:m":
        rows = []
        for mr in el:
            if _tag(mr) == "m:mr":
                rows.append(" & ".join(_kids(e).strip() for e in mr if _tag(e) == "m:e"))
        return r"\begin{matrix} %s \end{matrix}" % r" \\ ".join(rows)
    if tag == "m:eqArr":
        rows = [_kids(e).strip() for e in el if _tag(e) == "m:e"]
        return r"\begin{aligned} %s \end{aligned}" % r" \\ ".join(rows)
    if tag == "m:nary":
        pr = _child(el, "m:naryPr")
        chr_ = _attr(_child(pr, "m:chr"), "val") or "∫"
        op = _NARY.get(chr_, _math_text(chr_))
        sub, sup = _part(el, "m:sub"), _part(el, "m:sup")
        return op + (f"_{_group(sub)}" if sub else "") + (f"^{_group(sup)}" if sup else "") + " " + _part(el, "m:e")
    if tag == "m:func":
        name = _part(el, "m:fName").strip()
        cmd = "\\" + name if name in _FUNCS else (name if name.startswith("\\") or "_" in name or "^" in name
                                                   else r"\operatorname{%s}" % name)
        return f"{cmd} {_part(el, 'm:e')}"
    if tag == "m:limLow":
        return f"{_part(el, 'm:e')}_{_group(_part(el, 'm:lim'))}"
    if tag == "m:limUpp":
        return f"{_part(el, 'm:e')}^{_group(_part(el, 'm:lim'))}"
    if tag == "m:acc":
        chr_ = _attr(_child(_child(el, "m:accPr"), "m:chr"), "val") or "̂"
        return r"%s{%s}" % (_ACCENTS.get(chr_, r"\hat"), _part(el, "m:e"))
    if tag == "m:bar":
        pos = _attr(_child(_child(el, "m:barPr"), "m:pos"), "val") or "bot"
        return r"%s{%s}" % (r"\overline" if pos == "top" else r"\underline", _part(el, "m:e"))
    if tag == "m:groupChr":
        pos = _attr(_child(_child(el, "m:groupChrPr"), "m:pos"), "val") or "bot"
        return r"%s{%s}" % (r"\overbrace" if pos == "top" else r"\underbrace", _part(el, "m:e"))
    if tag.endswith("Pr"):
        return ""
    return _kids(el)


def _clean_latex(latex: str) -> str:
    """Gọn khoảng trắng thừa trong LaTeX."""
    latex = re.sub(r"\s+", " ", latex).strip()
    return re.sub(r"\s+([_^}])", r"\1", latex)


# ------------------------------------------------------------------------------------------------ paragraphs/tables

def _inline_text(el) -> str:
    """Chữ của một đoạn theo đúng thứ tự, công thức trong câu thành $...$."""
    out: List[str] = []
    for ch in el:
        tag = _tag(ch)
        if tag == "m:oMath":
            latex = _clean_latex(_omml(ch))
            if latex:
                out.append(f" ${latex}$ ")
        elif tag == "m:oMathPara":
            for math in ch:
                if _tag(math) == "m:oMath":
                    latex = _clean_latex(_omml(math))
                    if latex:
                        out.append(f"\n$${latex}$$\n")
        elif tag == "w:t":
            out.append(ch.text or "")
        elif tag == "w:tab":
            out.append(" ")
        elif tag in ("w:br", "w:cr"):
            out.append("\n")
        elif tag == "w:txbxContent":
            out.append("\n" + "\n".join(_inline_text(p) for p in ch.iter("{%s}p" % _W)) + "\n")
        elif tag in ("w:delText", "w:instrText", "w:rPr", "w:pPr", "w:fldChar"):
            continue
        else:
            out.append(_inline_text(ch))
    return "".join(out)


def _normalize(text: str) -> str:
    """Gọn khoảng trắng trong từng dòng, giữ ngắt dòng có chủ ý."""
    text = text.replace(" ", " ").replace("_x000D_", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


class _Numbering:
    """Tra kiểu đánh số của mục danh sách (số hay gạch đầu dòng) và đếm số thứ tự theo từng danh sách, từng cấp."""

    def __init__(self, doc):
        self.formats: Dict[tuple, str] = {}
        self.counters: Dict[tuple, int] = {}
        try:
            root = doc.part.numbering_part.element
        except Exception:
            return
        abstract = {}
        for an in root.iter("{%s}abstractNum" % _W):
            levels = {}
            for lvl in an.iter("{%s}lvl" % _W):
                fmt = _attr(_child(lvl, "w:numFmt"), "val") or "bullet"
                levels[lvl.get("{%s}ilvl" % _W)] = fmt
            abstract[an.get("{%s}abstractNumId" % _W)] = levels
        for num in root.iter("{%s}num" % _W):
            levels = abstract.get(_attr(_child(num, "w:abstractNumId"), "val"), {})
            for ilvl, fmt in levels.items():
                self.formats[(num.get("{%s}numId" % _W), ilvl)] = fmt

    def marker(self, num_id: str, ilvl: str) -> str:
        """Dấu đầu dòng cho mục: '1.', 'a.' hoặc '-'."""
        fmt = self.formats.get((num_id, ilvl), "bullet")
        if fmt in ("bullet", "none"):
            return "-"
        key = (num_id, ilvl)
        self.counters[key] = self.counters.get(key, 0) + 1
        # Mục cấp trên mới thì cấp dưới đếm lại từ đầu.
        for other in list(self.counters):
            if other[0] == num_id and int(other[1] or 0) > int(ilvl or 0):
                del self.counters[other]
        n = self.counters[key]
        if fmt in ("lowerLetter", "upperLetter"):
            letter = chr(ord("a") + (n - 1) % 26)
            return (letter.upper() if fmt == "upperLetter" else letter) + "."
        if fmt in ("lowerRoman", "upperRoman"):
            roman = _roman(n)
            return (roman.upper() if fmt == "upperRoman" else roman) + "."
        return f"{n}."


def _roman(n: int) -> str:
    """Số La Mã chữ thường."""
    out = ""
    for value, sym in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"),
                       (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= value:
            out += sym
            n -= value
    return out


def _style_numpr(doc, style_id: str):
    """Đánh số đặt trong style (như "List Number", "List Bullet") chứ không trong đoạn: lần theo style và style gốc."""
    seen = set()
    while style_id and style_id not in seen:
        seen.add(style_id)
        try:
            style = doc.styles.get_by_id(style_id, 1)
        except Exception:
            return None
        if style is None:
            return None
        numpr = _child(_child(style.element, "w:pPr"), "w:numPr")
        if numpr is not None:
            return numpr
        based = _child(style.element, "w:basedOn")
        style_id = _attr(based, "val") if based is not None else None
    return None


def _paragraph_block(p, doc, numbering: _Numbering) -> str:
    """Một đoạn văn: chữ + công thức, kèm dấu tiêu đề hoặc dấu danh sách."""
    text = _normalize(_inline_text(p))
    if not text:
        return ""
    ppr = _child(p, "w:pPr")
    style_id = _attr(_child(ppr, "w:pStyle"), "val") or ""
    style_name = ""
    if style_id:
        try:
            style_name = doc.styles.get_by_id(style_id, 1).name or ""
        except Exception:
            style_name = style_id
    lowered = style_name.lower().replace(" ", "")
    if lowered.startswith("title") or lowered in ("heading1", "heading1char"):
        return f"# {text}"
    if lowered.startswith("heading"):
        level = re.sub(r"\D", "", lowered) or "4"
        return "#" * min(4, int(level)) + " " + text
    numpr = _child(ppr, "w:numPr")
    if numpr is None and style_id:
        numpr = _style_numpr(doc, style_id)
    if numpr is not None:
        num_id = _attr(_child(numpr, "w:numId"), "val")
        ilvl = _attr(_child(numpr, "w:ilvl"), "val") or "0"
        if num_id and num_id != "0":
            indent = "  " * int(ilvl or 0)
            return f"{indent}{numbering.marker(num_id, ilvl)} {text}"
    return text


def _cell_text(tc) -> str:
    """Chữ trong một ô bảng, các đoạn nối bằng '; ' (một hàng Markdown chỉ được một dòng)."""
    parts = [_normalize(_inline_text(p)).replace("\n", " ") for p in tc.iter("{%s}p" % _W)]
    return re.sub(r"\s+", " ", "; ".join(part for part in parts if part)).replace("|", "/").strip()


def _table_block(tbl) -> str:
    """Bảng thành Markdown, mỗi hàng một dòng; ô gộp ngang (gridSpan) chỉ ghi chữ ở ô đầu."""
    rows: List[List[str]] = []
    for tr in tbl:
        if _tag(tr) != "w:tr":
            continue
        cells: List[str] = []
        for tc in tr:
            if _tag(tc) != "w:tc":
                continue
            span = _attr(_child(_child(tc, "w:tcPr"), "w:gridSpan"), "val")
            cells.append(_cell_text(tc))
            cells.extend([""] * (int(span) - 1 if span and span.isdigit() else 0))
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(rows[0]) + " |", "| " + " | ".join("---" for _ in rows[0]) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


def read_docx(file_path: Path) -> str:
    """Toàn bộ nội dung DOCX theo đúng thứ tự, các khối cách nhau một dòng trống."""
    doc = Document(file_path)
    numbering = _Numbering(doc)
    blocks: List[str] = []
    for el in doc.element.body:
        tag = _tag(el)
        if tag == "w:p":
            block = _paragraph_block(el, doc, numbering)
        elif tag == "w:tbl":
            block = _table_block(el)
        elif tag == "w:sdt":
            content = _child(el, "w:sdtContent")
            block = "\n\n".join(
                filter(None, (_paragraph_block(p, doc, numbering) if _tag(p) == "w:p" else _table_block(p)
                              for p in (content if content is not None else [])
                              if _tag(p) in ("w:p", "w:tbl")))
            )
        else:
            block = ""
        if block:
            blocks.append(block)
    return "\n\n".join(blocks)
