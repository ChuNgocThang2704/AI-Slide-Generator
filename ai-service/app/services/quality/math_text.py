"""Đổi công thức LaTeX mà AI lỡ viết ($x^2 - 4ac$, \\Delta, \\frac{a}{b}) thành chữ và ký hiệu Unicode (x² − 4ac, Δ,
a/b), vì slide, trình chiếu và file PPTX đều hiển thị chữ thuần, không dựng công thức.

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


def _formula(tex: str) -> str:
    """Đổi phần thân một công thức LaTeX thành chữ thuần."""
    t = tex
    t = re.sub(r"\\(?:left|right|displaystyle|limits|,|;|!|:)", " ", t)
    t = re.sub(r"\\(?:text|mathrm|operatorname|textbf|mathbf|mathit)\s*" + _GROUP, r"\1", t)
    t = re.sub(r"\\mathbb\s*\{?([A-Z])\}?", lambda m: _SETS.get(m.group(1), m.group(1)), t)
    for _ in range(3):  # nested \frac and \sqrt
        t = re.sub(r"\\[dt]?frac\s*" + _GROUP + r"\s*" + _GROUP, lambda m: _ratio(m.group(1), m.group(2)), t)
        t = re.sub(r"\\sqrt\s*\[([^\]]+)\]\s*" + _GROUP, lambda m: f"{_root(m.group(1))}{_wrap(m.group(2))}", t)
        t = re.sub(r"\\sqrt\s*" + _GROUP, lambda m: f"√{_wrap(m.group(1))}", t)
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
    return bool(re.match(r"[A-Za-z\\(]", body) or re.search(r"[\^_=<>+\-*/]", body))


# Model viết "\text" trong JSON mà quên thoát dấu "\", nên khi đọc JSON "\t", "\r", "\f", "\b" thành ký tự điều
# khiển và lệnh mất chữ đầu ("<tab>ext{Δ}", "<CR>ightarrow"). Ghép lại khi phần còn lại khớp đúng tên một lệnh.
_EATEN_NAMES = sorted(
    {*_COMMANDS, "text", "textbf", "frac", "dfrac", "tfrac", "right", "mathrm", "mathbf", "binom", "boxed"},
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
    out = _INLINE.sub(lambda m: _formula(m.group(1)) if _looks_like_math(m.group(1)) else m.group(0), text)
    # Lệnh rời ngoài dấu $ chỉ đổi ở chữ một dòng: khối mã nhiều dòng có "\n", "\t" là cú pháp.
    if "\\" in out and "\n" not in out:
        out = re.sub(r"\\[dt]?frac\s*" + _GROUP + r"\s*" + _GROUP, lambda m: _ratio(m.group(1), m.group(2)), out)
        out = re.sub(r"\\sqrt\s*" + _GROUP, lambda m: f"√{_wrap(m.group(1))}", out)
        out = re.sub(r"\\mathbb\s*\{?([A-Z])\}?", lambda m: _SETS.get(m.group(1), m.group(1)), out)
        out = _NAMED.sub(lambda m: _COMMANDS[m.group(1)], out)
    return out


def plain_math_in_deck(deck: Dict[str, Any]) -> Dict[str, Any]:
    """Áp `plain_math` cho tiêu đề, gạch đầu dòng, ghi chú và bảng của mọi slide (sửa tại chỗ, trả lại chính bài)."""
    if not isinstance(deck, dict):
        return deck
    for slide in deck.get("slides") or []:
        if not isinstance(slide, dict):
            continue
        for key in ("title", "notes", "script"):
            if isinstance(slide.get(key), str):
                # Tiêu đề và ghi chú là chữ để đọc, không phải mã: "**đậm**" là dấu Markdown, bỏ đi.
                slide[key] = _BOLD.sub(r"\1", plain_math(slide[key]))
        for key in ("bullets", "content"):
            if isinstance(slide.get(key), list):
                slide[key] = [plain_math(value) for value in slide[key]]
        table = slide.get("table")
        if isinstance(table, dict):
            table["title"] = plain_math(table.get("title"))
            table["headers"] = [plain_math(value) for value in table.get("headers") or []]
            table["rows"] = [
                [plain_math(value) for value in row] if isinstance(row, list) else row
                for row in table.get("rows") or []
            ]
    return deck
