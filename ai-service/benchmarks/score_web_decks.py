"""Chấm các bài sinh qua web thật theo bộ đề web_cases.json, chỉ bằng code (không gọi AI).

Mỗi chỉ số đếm một kiểu lỗi đã gặp khi đọc bài bằng mắt, để sửa một lượt soát hay một luật xong thì chạy lại bộ đề
và biết ngay bài tốt lên hay tệ đi, thay vì đọc lại từng bài:

- sai số slide, sai ngôn ngữ (đề tiếng Anh ra bài tiếng Việt), thiếu chủ đề đề bài đã nêu;
- slide mỏng (dưới hai ý, không bảng hay biểu đồ), slide quá dày, ý lặp, ý chép lại ô của bảng;
- đề xin code mà không có khối code nào, đề xin câu hỏi mà không có câu hỏi nào;
- chữ hỏng: lệnh LaTeX lọt ra ngoài công thức, ma trận thành "beginbmatrix", dấu tab, rào Markdown;
- phép tính sai: mọi phép tính hai số viết trên slide ("419,3 - 316,9 = 102,4") được tính lại.

Cách dùng: python benchmarks/score_web_decks.py THU_MUC_BAI [THU_MUC_BAI_SO_SANH]
Thư mục chứa {id}.json do run_web_cases.py lưu. Có thư mục thứ hai thì in thêm cột so sánh.
"""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))

from services.quality.deck_coherence import _restates_table  # noqa: E402

_VI = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.IGNORECASE)
_BROKEN = re.compile(
    r"(?<![\\\w])(?:begin|end)\s*\{?[pbvBV]?matrix|extperthousand|\t|```"
    # Markdown bold left in the text: ** around words, not Python's i**2 or a printed row of asterisks.
    r"|(?<![\w*])\*\*[^\W\d_][^*\n]{0,80}?[^\W_]\*\*(?![\w*])"
)
_COMMAND = re.compile(r"\\[A-Za-z]{2,}")
_NUMBER = r"-?\d+(?:[.,]\d+)*"
_ARITHMETIC = re.compile(
    rf"(?<![\w.,^/])({_NUMBER})\s*([+\-−×x*/:])\s*({_NUMBER})\s*(?:=|≈)\s*({_NUMBER})(?![\w^]|[.,]\d)"
)
_QUESTION = re.compile(r"\?|^\s*(?:câu|bài|bài tập|exercise|question|task)\s*\d", re.IGNORECASE)
_CODE_LINE = re.compile(r"[=(){}\[\]:;]")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text or "").lower())
    return re.sub(r"[̀-ͯ]", "", text).replace("đ", "d")


def _number(text: str) -> Optional[float]:
    """Số viết kiểu Việt ("1.234,5", "102,4") hoặc kiểu Anh ("1,234.5", "102.4")."""
    text = text.replace("−", "-")
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") else text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")  # the decks write decimals with a comma
    try:
        return float(text)
    except ValueError:
        return None


def _decimals(text: str) -> int:
    match = re.search(r"[.,](\d+)$", text)
    return len(match.group(1)) if match else 0


def arithmetic_errors(text: str) -> List[str]:
    """Các phép tính hai số viết sai trong một đoạn chữ ("a op b = c" mà a op b khác c quá mức làm tròn)."""
    plain = text.replace("$", " ").replace("\\times", "×").replace("\\cdot", "×").replace("{,}", ",")
    errors = []
    for match in _ARITHMETIC.finditer(plain):
        before = plain[:match.start()].rstrip()
        if before and before[-1] in "+-−×*/:(":
            continue  # part of a longer expression ("10 + 15 + 8 = 33"), not a two-number sum
        a, op, b, c = (match.group(i) for i in range(1, 5))
        x, y, z = _number(a), _number(b), _number(c)
        if x is None or y is None or z is None:
            continue
        if op in "x" and not re.search(r"\d\s*x\s*\d", match.group(0)):
            continue
        value = {"+": x + y, "-": x - y, "−": x - y, "×": x * y, "x": x * y, "*": x * y,
                 "/": x / y if y else None, ":": x / y if y else None}[op]
        if value is None:
            continue
        tolerance = max(0.5 * 10 ** -_decimals(c) + 1e-9, abs(z) * 0.005)
        if abs(value - z) > tolerance:
            errors.append(match.group(0).strip())
    return errors


def _pages(path: Path) -> List[Dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    pages = data.get("pages") if isinstance(data, dict) else data
    return [json.loads(p) if isinstance(p, str) else p for p in pages or []]


def _visible(page: Dict[str, Any]) -> str:
    parts = [str(page.get("title") or ""), *[str(b) for b in page.get("bullets") or []]]
    table = page.get("table") if isinstance(page.get("table"), dict) else None
    if table:
        parts += [str(c) for c in table.get("headers") or []]
        parts += [str(c) for row in table.get("rows") or [] if isinstance(row, list) for c in row]
    return "\n".join(parts)


def _language(text: str) -> str:
    letters = sum(ch.isalpha() for ch in text)
    return "vi" if letters and len(_VI.findall(text)) / letters > 0.03 else "en"


def _broken(page: Dict[str, Any]) -> bool:
    """Slide có chữ hỏng: lệnh LaTeX ngoài công thức (gạch đầu dòng, ô bảng) hay trong tiêu đề, ghi chú (vốn là chữ
    thường), ma trận thành "beginbmatrix", dấu tab, rào Markdown."""
    shown = _visible(page)
    notes = str(page.get("notes") or "")
    outside_math = re.sub(r"\$[^$]*\$", " ", shown.split("\n", 1)[1] if "\n" in shown else "")
    return bool(_BROKEN.search(shown + notes) or _COMMAND.search(outside_math)
                or _COMMAND.search(str(page.get("title") or "") + "\n" + notes))


def score(case: Dict[str, Any], pages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Các chỉ số của một bài theo đề của nó."""
    body = [p for p in pages if str(p.get("layout") or "") not in {"intro", "title", "thankyou", "thank_you"}]
    visible = "\n".join(_visible(p) for p in pages)
    notes = "\n".join(str(p.get("notes") or "") for p in pages)
    folded = _fold(visible)
    bullets = [str(b) for p in pages for b in p.get("bullets") or []]
    return {
        "slides_ok": len(pages) == case["slides"],
        "language_ok": _language(visible) == case["language"],
        "missing_topics": [t for t in case.get("topics", []) if _fold(t) not in folded],
        "thin_slides": sum(len(p.get("bullets") or []) < 2 and not p.get("table") and not p.get("chart") for p in body),
        "dense_slides": sum(len(p.get("bullets") or []) > 6
                            or sum(len(str(b).split()) for b in p.get("bullets") or []) > 120 for p in body),
        "repeated_bullets": sum(len(p.get("bullets") or []) - len({_fold(b) for b in p.get("bullets") or []}) for p in pages),
        "table_restated": sum(bool(_restates_table([str(b) for b in p.get("bullets") or []], p.get("table"))) for p in pages),
        "code_missing": bool(case.get("needs_code")) and not any(
            "\n" in b and sum(bool(_CODE_LINE.search(line)) for line in b.splitlines()) >= 2 for b in bullets),
        # A task on an exercise or check slide counts, however it is phrased ("Write a loop that...").
        "questions_missing": bool(case.get("needs_questions")) and not any(_QUESTION.search(b) for b in bullets)
                             and not any(p.get("bullets") for p in pages
                                         if str(p.get("pedagogicalRole") or "") in {"practice", "knowledge_check"}),
        "chart_missing": bool(case.get("needs_chart")) and not any(p.get("chart") for p in pages),
        "broken_text": [str(p.get("title") or "")[:40] for p in pages if _broken(p)],
        "arithmetic_errors": arithmetic_errors(visible + "\n" + notes),
    }


_COUNTED = ["thin_slides", "dense_slides", "repeated_bullets", "table_restated"]
_FLAGS = ["slides_ok", "language_ok", "code_missing", "questions_missing", "chart_missing"]


def defects(row: Dict[str, Any]) -> int:
    """Tổng số lỗi của một bài: mỗi chỉ số sai, mỗi chủ đề thiếu, mỗi slide lỗi, mỗi phép tính sai là một."""
    total = sum(row[k] for k in _COUNTED) + len(row["missing_topics"]) + len(row["arithmetic_errors"])
    total += len(row["broken_text"])
    total += (not row["slides_ok"]) + (not row["language_ok"])
    total += row["code_missing"] + row["questions_missing"] + row["chart_missing"]
    return int(total)


def _table(folder: Path, cases: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    rows = {}
    for case in cases:
        path = folder / f"{case['id']}.json"
        if path.exists():
            rows[case["id"]] = score(case, _pages(path))
    return rows


def main() -> int:
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        return 2
    cases = json.loads((HERE / os.environ.get("PSLIDE_CASES", "web_cases.json")).read_text(encoding="utf-8"))
    current = _table(Path(sys.argv[1]), cases)
    before = _table(Path(sys.argv[2]), cases) if len(sys.argv) == 3 else {}
    sys.stdout.reconfigure(encoding="utf-8")
    for case_id, row in current.items():
        old = before.get(case_id)
        compare = f"  (trước: {defects(old)})" if old else ""
        print(f"\n## {case_id}: {defects(row)} lỗi{compare}")
        for key, value in row.items():
            bad = (key in _FLAGS and value is (key not in ("slides_ok", "language_ok"))) or \
                  (key in _COUNTED and value) or (isinstance(value, list) and value)
            if bad:
                print(f"   {key}: {value}")
    total = sum(defects(r) for r in current.values())
    line = f"\nTổng: {total} lỗi trên {len(current)} bài"
    if before:
        shared = [k for k in current if k in before]
        line += (f" | cùng {len(shared)} bài: {sum(defects(current[k]) for k in shared)} lỗi, "
                 f"trước {sum(defects(before[k]) for k in shared)}")
    print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
