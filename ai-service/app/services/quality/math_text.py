"""Công thức trên slide: gạch đầu dòng và ô bảng giữ LaTeX giữa hai dấu $ để web dựng bằng KaTeX và file PPTX
chèn thành ảnh; tiêu đề và ghi chú (lời giảng, được đọc thành tiếng) đổi thành chữ và ký hiệu Unicode
(x² − 4ac, Δ, a/b).

Chỉ đổi đoạn nằm giữa hai dấu $ trông như công thức và các lệnh toán có tên trong bảng dưới; dấu $ của mã nguồn
(`${name}`, `$HOME`, giá tiền "$5 và $10") giữ nguyên.
"""
from __future__ import annotations

import re
from typing import Any, Dict

from services.quality.technical import _code_text

_COMMANDS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "theta": "θ",
    "lambda": "λ", "mu": "μ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "varphi": "φ",
    "omega": "ω", "Delta": "Δ", "Gamma": "Γ", "Theta": "Θ", "Lambda": "Λ", "Sigma": "Σ", "Phi": "Φ",
    "Omega": "Ω", "Pi": "Π",
    "pm": "±", "mp": "∓", "times": "×", "cdot": "·", "div": "÷", "neq": "≠", "ne": "≠", "leq": "≤", "le": "≤",
    "geq": "≥", "ge": "≥", "approx": "≈", "equiv": "≡", "infty": "∞", "to": "→", "rightarrow": "→",
    "Rightarrow": "⇒", "leftarrow": "←", "Leftrightarrow": "⇔", "iff": "⇔", "implies": "⇒", "in": "∈",
    "notin": "∉", "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩", "emptyset": "∅", "varnothing": "∅",
    "forall": "∀", "exists": "∃", "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂", "nabla": "∇",
    "angle": "∠", "perp": "⊥", "parallel": "∥", "circ": "°", "degree": "°", "ldots": "…", "dots": "…",
    "cdots": "⋯", "quad": " ", "qquad": " ", "log": "log", "ln": "ln", "sin": "sin", "cos": "cos", "tan": "tan",
    "lim": "lim", "max": "max", "min": "min",
}
# Quy tắc viết công thức gửi kèm mọi prompt viết hay sửa nội dung slide.
MATH_RULE = (
    r"Mathematics: in bullets and table cells write every formula, matrix or symbolic expression as LaTeX between "
    r"single dollar signs, for example $x=\frac{-b\pm\sqrt{\Delta}}{2a}$ or "
    r"$A=\begin{bmatrix}1&2\\3&4\end{bmatrix}$; copy formulas the source writes in $...$ exactly, and never spell "
    r"a formula out in words, Unicode tricks or ASCII art. Inside JSON strings every LaTeX backslash is escaped "
    r"(\\frac). Titles and speaker notes stay plain text: the notes say a formula in words. Numbers, "
    r"percentages, units and chemical formulas on the slide itself are written with digits and symbols (99,8%, "
    r"CO2, 15 °C), never spelled out. Text without mathematics stays as it is, and program code is never put "
    r"between dollar signs."
)
_SETS = {"R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ"}
_SUPER = str.maketrans("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ")
_SUB = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")

# Between two dollars: not "${", no space just inside the dollars (TeX writes "$x$", prices write "$5 and $").
_INLINE = re.compile(r"\$\$?(?!\{)(?=\S)([^$\n]{1,300}?)(?<=\S)\$\$?")
_NAMED = re.compile(r"\\(" + "|".join(sorted(_COMMANDS, key=len, reverse=True)) + r")(?![A-Za-z])")
_GROUP = r"\{((?:[^{}]|\{[^{}]*\})*)\}"


def _script(body: str, table: Dict[int, int], marker: str) -> str:
    """Viết số mũ, chỉ số dưới bằng ký tự Unicode khi mọi ký tự đều có bản nhỏ; không thì giữ dạng x^(n+1)."""
    body = body.strip()
    if body and all(ord(ch) in table for ch in body):
        return body.translate(table)
    return f"{marker}({body})" if len(body) > 1 else f"{marker}{body}"


_MATRIX = re.compile(r"\\begin\{([pbvBV]?matrix|array)\}(?:\{[^}]*\})?(.*?)\\end\{\1\}", re.DOTALL)


def _matrix(match: "re.Match[str]") -> str:
    """Ma trận LaTeX thành dạng đọc được trên một dòng: [1 2; 3 4]. Trước đây chỉ bị bỏ dấu "\\" và ngoặc nên
    ghi chú hiện "beginbmatrix 7 & 1 8 & 2 endbmatrix" (bài ma trận 12/12)."""
    rows = [row.strip() for row in re.split(r"\\\\", match.group(2)) if row.strip()]
    cells = [" ".join(_formula(cell.strip()) for cell in row.split("&")) for row in rows]
    return "[" + "; ".join(cells) + "]"


def _formula(tex: str) -> str:
    """Đổi phần thân một công thức LaTeX thành chữ thuần."""
    t = _MATRIX.sub(_matrix, tex)
    t = re.sub(r"\\(?:left|right|displaystyle|limits|,|;|!|:)", " ", t)
    t = re.sub(r"\\(?:text|mathrm|operatorname|textbf|mathbf|mathit)\s*" + _GROUP, r"\1", t)
    t = re.sub(r"\\mathbb\s*\{?([A-Z])\}?", lambda m: _SETS.get(m.group(1), m.group(1)), t)
    for _ in range(3):  # nested \frac and \sqrt
        t = re.sub(r"\\[dt]?frac\s*" + _GROUP + r"\s*" + _GROUP, lambda m: _ratio(m.group(1), m.group(2)), t)
        t = re.sub(r"\\sqrt\s*\[([^\]]+)\]\s*" + _GROUP, lambda m: f"{_root(m.group(1))}{_wrap(m.group(2))}", t)
        t = re.sub(r"\\sqrt\s*" + _GROUP, lambda m: f"√{_wrap(m.group(1))}", t)
    t = re.sub(r"\^\s*\{?\s*(?:\\circ|o)\s*\}?", "°", t)   # 25^{\circ}C, 25^{o}C: dấu độ
    t = _NAMED.sub(lambda m: _COMMANDS[m.group(1)], t)
    t = re.sub(r"\^\s*" + _GROUP, lambda m: _script(m.group(1), _SUPER, "^"), t)
    t = re.sub(r"\^\s*([0-9n])", lambda m: m.group(1).translate(_SUPER), t)
    t = re.sub(r"_\s*" + _GROUP, lambda m: _script(m.group(1), _SUB, "_"), t)
    t = re.sub(r"_\s*([0-9])", lambda m: m.group(1).translate(_SUB), t)
    t = t.replace("{", "").replace("}", "").replace("\\", "")
    return re.sub(r"\s{2,}", " ", t).strip()


def _wrap(body: str) -> str:
    """Bọc ngoặc khi biểu thức dưới căn hoặc trong phân số có nhiều hơn một số hạng."""
    inner = _formula(body)
    return inner if re.fullmatch(r"[\w.,²³√π]+", inner) else f"({inner})"


def _ratio(numerator: str, denominator: str) -> str:
    """\\frac{a}{b} thành a/b, có ngoặc khi cần."""
    return f"{_wrap(numerator)}/{_wrap(denominator)}"


def _root(index: str) -> str:
    """Căn bậc ba, bậc bốn có ký hiệu riêng; bậc khác viết dạng chỉ số."""
    return {"3": "∛", "4": "∜"}.get(index.strip(), f"{index.strip().translate(_SUPER)}√")


def _looks_like_math(body: str) -> bool:
    """Đoạn giữa hai dấu $ là công thức khi bắt đầu bằng chữ hay lệnh ($a, b, c$, $MgO$, $\\Delta$) hoặc có phép
    toán; mở đầu bằng chữ số mà không có phép toán là giá tiền ("$5 và $10")."""
    return bool(re.match(r"[A-Za-z\\(]", body) or re.search(r"[\^_=<>+\-*/\\]", body))


# Model viết "\text" trong JSON mà quên thoát dấu "\", nên khi đọc JSON "\t", "\r", "\f", "\b" thành ký tự điều
# khiển và lệnh mất chữ đầu ("<tab>ext{Δ}", "<CR>ightarrow"). Ghép lại khi phần còn lại khớp đúng tên một lệnh.
_EATEN_NAMES = sorted(
    {*_COMMANDS, "text", "textbf", "frac", "dfrac", "tfrac", "right", "mathrm", "mathbf", "binom", "boxed",
     "begin", "bmod", "boldsymbol", "bigl", "bigr", "tilde", "triangle", "rangle", "rceil", "rfloor"},
    key=len,
    reverse=True,
)
_CONTROL = {"t": "\t", "r": "\r", "f": "\f", "b": "\b"}
_EATEN = re.compile(
    "("
    + "|".join(re.escape(_CONTROL[name[0]] + name[1:]) for name in _EATEN_NAMES if name[0] in _CONTROL)
    + "|\n(?:eq|abla|otin)"
    + ")(?![A-Za-z])"
)
_LETTER_OF = {"\t": "t", "\r": "r", "\f": "f", "\b": "b", "\n": "n"}
_BOLD = re.compile(r"(?<!\*)\*\*(?=\S)([^*\n]+?)(?<=\S)\*\*(?!\*)")


def _restore_eaten(text: str) -> str:
    """Ghép lại lệnh LaTeX mà bước đọc JSON đã nuốt mất dấu "\" và chữ đầu."""
    return _EATEN.sub(lambda m: "\\" + _LETTER_OF[m.group(1)[0]] + m.group(1)[1:], text)


def plain_math(text: Any) -> Any:
    """Đổi mọi công thức LaTeX trong một chuỗi thành chữ thuần; giá trị không phải chuỗi trả lại nguyên."""
    if not isinstance(text, str):
        return text
    # Code is kept as written: in a program "\n" is an escaped newline and "\t" a tab, so the code line
    # 'q = 11\ne = 3' must not become 'q = 11≠ = 3' through the LaTeX command \ne.
    if _code_text(text)[1]:
        return text
    text = _restore_eaten(text)
    if "$" not in text and "\\" not in text:
        return text
    out = _INLINE.sub(
        lambda m: _formula(m.group(1)) if _looks_like_math(m.group(1)) else _unwrap_plain_number(m.group(0)), text
    )
    # Lệnh rời ngoài dấu $ chỉ đổi ở chữ một dòng: khối mã nhiều dòng có "\n", "\t" là cú pháp.
    if "\\" in out and "\n" not in out:
        out = _MATRIX.sub(_matrix, out)
        out = re.sub(r"\\[dt]?frac\s*" + _GROUP + r"\s*" + _GROUP, lambda m: _ratio(m.group(1), m.group(2)), out)
        out = re.sub(r"\\sqrt\s*" + _GROUP, lambda m: f"√{_wrap(m.group(1))}", out)
        out = re.sub(r"\\mathbb\s*\{?([A-Z])\}?", lambda m: _SETS.get(m.group(1), m.group(1)), out)
        out = _NAMED.sub(lambda m: _COMMANDS[m.group(1)], out)
    return out


def latex_math(text: Any) -> Any:
    """Chữ hiện trên slide (gạch đầu dòng, ô bảng): công thức giữa hai dấu $ giữ nguyên để dựng bằng KaTeX, chỉ ghép
    lại lệnh bị bước đọc JSON nuốt mất. Lệnh rời ngoài dấu $ (KaTeX không dựng) vẫn đổi thành ký hiệu Unicode."""
    if not isinstance(text, str):
        return text
    if _code_text(text)[1]:
        return text
    text = _restore_eaten(text)
    if "\\" not in text and "$" not in text:
        return text
    text = _close_unpaired_dollar(_repair_matrices(text))
    parts = re.split(r"(\$\$[^$]+\$\$|\$[^$\n]+\$)", text)
    for i in range(len(parts)):
        if i % 2:
            parts[i] = _unwrap_prose(_unwrap_plain_number(parts[i]))
        else:
            if "\\" in parts[i] and "\n" not in parts[i]:
                parts[i] = plain_math(parts[i])
            # A lone dollar left before a word ("prints: $Tài nguyên đã được giải phóng.") opens nothing.
            parts[i] = _LONE_DOLLAR.sub("", parts[i])
    return "".join(parts)


_PROSE_WORD = re.compile(r"[^\W\d_]{2,}")
_VIETNAMESE_LETTER = re.compile("[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.IGNORECASE)
_LONE_DOLLAR = re.compile(r"\$(?=[^\W\d_])(?![A-Za-z]*\\)")


_TEX_MARK = re.compile(r"\\[A-Za-z]+|[\^_]")
_ENV = r"(?:[pbvBV]?matrix|array|cases|aligned)"
# A word of the sentence around a formula: has a Vietnamese letter, or is a lowercase word of three or more letters;
# a command name ("\\begin") or a symbol name ("RuBP", "ATP") is not.
_SENTENCE_WORD = re.compile(r"(?<![\\\w])[^\W\d_]{2,}(?!\w)")


def _masked(text: str) -> str:
    """The text with what is inside braces blanked: words there ("\\text{hợp chất}") belong to the formula."""
    out, depth = [], 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        out.append(" " if depth and ch not in "{}" else ch)
    return "".join(out)


def _formula_start(head: str) -> int:
    """Where a formula written without its opening $ begins: after the last word of the sentence before it, or
    after a label ("Ví dụ 3.11: Ma trận A = \\begin{bmatrix}..." starts at "A")."""
    masked = _masked(head)
    start = masked.rfind(": ") + 2 if ": " in masked else 0
    for m in _SENTENCE_WORD.finditer(masked, start):
        word = m.group(0)
        if _VIETNAMESE_LETTER.search(word) or (word.islower() and len(word) >= 3):
            start = m.end()
    while start < len(head) and head[start] in " ,;":
        start += 1
    return start


def _repair_matrices(text: str) -> str:
    """Rows of a matrix lose their "\\\\" when the model writes one backslash in JSON ("1&0\\0&1"), and "\\end"
    turns into a line break plus "end" ("\\n" eaten): KaTeX then draws one row, or nothing. Inside a matrix a lone
    backslash before a space, digit or sign is a row break; a missing \\end is put back at the end of the line."""
    if "begin{" not in text:
        return text
    text = re.sub(r"(?<!\\)\n?(?<![\\\w])end\{(" + _ENV + r")\}", r"\\end{\1}", text)
    text = re.sub(r"\s*\n\s*(?=\\end\{" + _ENV + r"\})", " ", text)

    def rows(m: re.Match) -> str:
        # A line break inside a matrix keeps the formula from being read as one (the $...$ span is one line).
        body = re.sub(r"\s*\n\s*", " ", m.group(2))
        return m.group(1) + re.sub(r"(?<!\\)\\(?![\\A-Za-z])(?=[\s\d+\-.])", r"\\\\", body) + m.group(3)

    text = re.sub(r"(\\begin\{" + _ENV + r"\})(.*?)(\\end\{" + _ENV + r"\}|$)", rows, text, flags=re.S)
    opened = re.findall(r"\\begin\{(" + _ENV + r")\}", text)
    closed = re.findall(r"\\end\{(" + _ENV + r")\}", text)
    # Only a line cut off inside its last matrix gets the end back; several open matrices are something else.
    if len(opened) == len(closed) + 1 and "$" not in text[text.rindex("\\begin{"):]:
        body = text.rstrip(" .;,")
        text = body + f" \\end{{{opened[-1]}}}" + text[len(body):]
    return text


def _close_unpaired_dollar(text: str) -> str:
    """A formula whose opening (or closing) $ the model forgot ("H_2O \\xrightarrow{...} 2e^-$, $ADP...$", bài quang
    hợp 13/12) pairs every later $ wrongly, so all formulas of the line show as raw code. With an odd count of $,
    the run before the first $ (or after the last) that reads as a formula gets the missing sign; it starts after
    the last word of the sentence or label. A matrix with no $ at all is wrapped the same way."""
    if "$$" in text:
        return text
    count = text.count("$")
    if count == 0:
        if not re.search(r"\\begin\{" + _ENV + r"\}", text):
            return text
        start = _formula_start(text[:text.index("\\begin{")])
        body = text.rstrip(" .;,")
        return text[:start] + "$" + body[start:] + "$" + text[len(body):]
    if count % 2 == 0:
        return text
    first, last = text.index("$"), text.rindex("$")
    head = text[:first]
    start = _formula_start(head)
    if _TEX_MARK.search(head[start:]) and not _VIETNAMESE_LETTER.search(_masked(head[start:])):
        return text[:start] + "$" + text[start:]
    tail = text[last + 1:]
    end = len(tail.rstrip(" .;,"))
    if _TEX_MARK.search(tail[:end]) and not _VIETNAMESE_LETTER.search(_masked(tail[:end])):
        return text[:last + 1] + tail[:end] + "$" + tail[end:]
    return text


def _unwrap_prose(span: str) -> str:
    """Chữ thường bị bọc như công thức ("$Lỗi : Không thể chia cho 0$", bài Java 13/12) hiện thành chữ nghiêng dính
    liền nhau vì KaTeX bỏ dấu cách: gỡ dấu $ khi bên trong là lời (có chữ tiếng Việt, hoặc từ ba từ trở lên) và không
    có lệnh, mũ hay chỉ số nào."""
    if not span.startswith("$"):
        return span
    body = span.strip("$")
    if body != body.strip() or re.search(r"[\\^_{}]", body):  # "$5 và $10": two prices, kept
        return span
    words = _PROSE_WORD.findall(body)
    if _VIETNAMESE_LETTER.search(body) or len(words) >= 3:
        return body.strip()
    return span


# Thân công thức chỉ có số, chữ và đơn vị (không lệnh nào ngoài \text, không phép toán, mũ hay chỉ số).
_PLAIN_NUMBER = re.compile(r"[-+]?\d[\d.,]*(?:\s*[A-Za-zÀ-ỹ%°]+)?")


def _unwrap_plain_number(span: str) -> str:
    """"$142.984$", "$2000\\text{m}$" là số thường bị bọc nhầm: trả về chữ thuần ("142.984", "2000 m") để không
    hiện bằng phông công thức. Công thức thật ($x^2$, $419,3 - 280$) giữ nguyên."""
    body = span.strip("$")
    if body != body.strip():          # "$5 và $10": hai giá tiền, không phải một công thức
        return span
    unit = re.sub(r"\s*\\(?:text|mathrm)\s*\{([^{}]*)\}", r" \1", body).strip()
    if unit != body:                  # số kèm đơn vị viết bằng \text{...}
        return unit if _PLAIN_NUMBER.fullmatch(unit) else span
    return body if re.fullmatch(r"[-+]?\d[\d.,]*", body) else span


_WRAPPED_LINE = re.compile(r"^(\s*)\$([^$]+)\$\s*$")


def unwrap_code_lines(text: Any) -> Any:
    """Dòng code bị viết như công thức ("$total += score$"): gỡ dấu $ để khối code hiện như code.

    Chỉ gỡ khi cả dòng nằm trong $...$ và bên trong là cú pháp code (bắt đầu như một câu lệnh Python, không có lệnh
    LaTeX nào); công thức thật như "$\\Delta = 64$" giữ nguyên. Luật công thức từng đè lên code (bài Python 12/12)."""
    if not isinstance(text, str) or "$" not in text or "\n" not in text:
        return text
    lines = text.split("\n")
    wrapped = {i: m for i, m in ((i, _WRAPPED_LINE.match(line)) for i, line in enumerate(lines)) if m and "\\" not in m.group(2)}
    # The block is code when one wrapped line starts like a statement (for, if, def, print...); a block of equations
    # such as "$x_1 = 3$" lines has none, and keeps its formulas.
    if not any(_code_text(m.group(2))[1] and re.match(r"\s*[a-z]+\b(?!\s*[=+\-*/])", m.group(2)) for m in wrapped.values()):
        return text
    for i, match in wrapped.items():
        inner = match.group(2).strip()
        if _statement(inner):
            lines[i] = match.group(1) + inner
    return "\n".join(lines)


def _statement(code: str) -> bool:
    """Một dòng là câu lệnh Python hợp lệ (dòng mở khối như "for x in xs:" được thêm thân để thử)."""
    import ast

    if re.fullmatch(r"(?:else|try|finally|elif\s.+|except\b.*)\s*:", code):
        return True   # continues a block opened on an earlier line
    for candidate in (code, code + "\n    pass"):
        try:
            ast.parse(candidate)
            return True
        except SyntaxError:
            continue
    return False


_LITERAL_BREAK = re.compile(r"(?:\\r)?\\n")


def _real_line_breaks(text: str) -> str:
    """Chữ "\\n" nguyên văn (gạch chéo rồi chữ n) trong tiêu đề hay ghi chú thành xuống dòng thật.

    Model viết xuống dòng thành hai ký tự "\\n" khi nó thoát chuỗi hai lần (ghi chú bài ma trận 12/12 hiện
    "...[0 0; 0 0].\\n\\nGiải Bài 3.3..."). Chỉ áp cho tiêu đề và ghi chú: trong code của gạch đầu dòng "\\n" là cú
    pháp và được giữ nguyên."""
    return _LITERAL_BREAK.sub("\n", text) if "\\n" in text else text


def plain_math_in_deck(deck: Dict[str, Any]) -> Dict[str, Any]:
    """Tiêu đề và ghi chú thành chữ thuần (`plain_math`); gạch đầu dòng và ô bảng giữ LaTeX (`latex_math`).
    Sửa tại chỗ, trả lại chính bài."""
    if not isinstance(deck, dict):
        return deck
    for slide in deck.get("slides") or []:
        if not isinstance(slide, dict):
            continue
        for key in ("title", "notes", "script"):
            if isinstance(slide.get(key), str):
                # Tiêu đề và ghi chú là chữ để đọc, không phải mã: "**đậm**" là dấu Markdown, bỏ đi.
                slide[key] = _BOLD.sub(r"\1", plain_math(_real_line_breaks(slide[key])))
        for key in ("bullets", "content"):
            if isinstance(slide.get(key), list):
                slide[key] = [latex_math(unwrap_code_lines(value)) for value in slide[key]]
        table = slide.get("table")
        if isinstance(table, dict):
            table["title"] = plain_math(table.get("title"))
            table["headers"] = [latex_math(value) for value in table.get("headers") or []]
            table["rows"] = [
                [latex_math(value) for value in row] if isinstance(row, list) else row
                for row in table.get("rows") or []
            ]
    return deck
