"""Xây dựng các đặc tả biểu đồ có thể chỉnh sửa cho các slide chứa nhiều số liệu."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from services.content.request_reading import read_slides_without_chart
from services.images.validation import _write_debug_json as _write_debug_json_base
from services.visuals.data_review import _chart_points, _covered_by, _spec_fingerprint, review_visual_data_specs
from services.quality.slide_text import fold_text

_DEBUG_DIR = Path("outputs") / "debug"
_CATEGORY_NUMBER_RE = re.compile(
    r"(?:^|[.;,\n\-])\s*([^\d:;,\n]{2,48}?)\s*(?:[:=\-])\s*"
    r"[-+]?\d+(?:[.,]\d+)?\s*(?:%|k|m|trieu|ty|nghin)?",
    re.IGNORECASE,
)
_TIME_VALUE_RE = re.compile(
    r"\b(?:19|20)\d{2}\b\s*[:=\-]?\s*[-+]?\d+(?:[.,]\d+)?"
    r"|\b(?:q[1-4]|quy\s*[1-4]|thang\s*\d{1,2})\b\s*[:=\-]?\s*[-+]?\d+(?:[.,]\d+)?",
    re.IGNORECASE,
)
_MD_SEPARATOR_RE = re.compile(r"^\s*:?-{2,}:?\s*$")
_NUMERIC_TOKEN_RE = re.compile(r"[-+]?\d+(?:[.,]\d+)*(?:\s*%|\s*/\s*\d+)?", re.IGNORECASE)



_LABEL_LIMIT = 38


def _short_label(text: str, limit: int = _LABEL_LIMIT) -> str:
    """Nhãn biểu đồ gọn mà không cắt giữa chữ: bỏ phần giải thích trong ngoặc trước, rồi mới cắt ở ranh giới từ."""
    label = " ".join(str(text or "").split())
    if len(label) <= limit:
        return label
    without_note = re.sub(r"\s*\([^)]*\)?", "", label).strip(" ,;:-")
    if without_note and len(without_note) <= limit:
        return without_note
    cut = (without_note or label)[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{cut}…"

def _slide_context(slide: Dict[str, Any], max_chars: int = 700) -> str:
    """Ghép tiêu đề và vài ý đầu của slide thành một đoạn ngắn để đoán loại biểu đồ."""
    title = str(slide.get("title") or "").strip()
    bullets = slide.get("bullets") or slide.get("content") or []
    if isinstance(bullets, str):
        points = [bullets.strip()]
    else:
        points = [str(b).strip() for b in bullets[:6] if str(b).strip()]
    return ". ".join([title] + points)[:max_chars]


def chart_intent_from_slide(slide: Dict[str, Any], slide_spec: Optional[Dict[str, Any]] = None) -> Optional[str]:
    # 1. Ưu tiên đọc trực tiếp loại biểu đồ do AI tự quyết định trong slide spec (nếu có)
    """Loại biểu đồ của slide: ưu tiên loại AI đã chọn trong slide; không có thì chỉ nhận ra khi chính slide nhắc đến "biểu đồ" kèm loại. Không có thì trả None."""
    if slide_spec and isinstance(slide_spec, dict):
        ai_chart = slide_spec.get("chart")
        if isinstance(ai_chart, dict) and ai_chart.get("chart_type"):
            ai_type = str(ai_chart.get("chart_type")).strip().lower()
            if ai_type in _ALLOWED_CHART_TYPES:
                return ai_type
        # Kiểm tra nếu chart_type nằm trực tiếp ở mức slide
        if slide_spec.get("chart_type"):
            ai_type = str(slide_spec.get("chart_type")).strip().lower()
            if ai_type in _ALLOWED_CHART_TYPES:
                return ai_type

    # 2. AI không nêu loại: slide có nhắc đến biểu đồ thì lấy loại được gọi đúng tên ("biểu đồ tròn"), không thì cột.
    text = _slide_context(slide, max_chars=1200)
    if not re.search(r"\b(?:chart|bieu\s+do|graph)\b", fold_text(text)):
        return None
    return named_chart_type(text) or "bar"


def _parse_markdown_table(slide: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Đọc bảng kiểu Markdown (dòng có dấu |) trong các ý của slide thành tiêu đề cột và hàng."""
    bullets = slide.get("bullets") or slide.get("content") or []
    if isinstance(bullets, str):
        lines = [ln.strip() for ln in bullets.splitlines() if ln.strip()]
    else:
        lines = [str(b).strip() for b in bullets if str(b).strip()]
    table_lines = [ln for ln in lines if ln.count("|") >= 2]
    if len(table_lines) < 2:
        return None

    rows: List[List[str]] = []
    for line in table_lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or all(_MD_SEPARATOR_RE.match(c or "") for c in cells):
            continue
        rows.append(cells)
    if len(rows) < 2:
        return None
    headers = rows[0]
    body = rows[1:]
    if len(headers) < 2 or not body:
        return None
    return {"headers": headers, "rows": body}


def _has_comparable_numeric_evidence(text: str) -> bool:
    """Cổng chặn biểu đồ chung: có ít nhất hai số liệu liên quan đến các nhãn gần đó."""
    folded = fold_text(text)
    if folded.count("|") >= 4:
        return True
    if len(_CATEGORY_NUMBER_RE.findall(folded)) >= 2:
        return True
    if len(_TIME_VALUE_RE.findall(folded)) >= 2:
        return True
    return len(_NUMERIC_TOKEN_RE.findall(folded)) >= 3 and any(
        token in folded for token in ("%", "ty le", "score", "diem", "doanh", "chi phi", "kpi", "growth", "rate")
    )


def _chart_spec_has_text_evidence(spec: Dict[str, Any], text: str) -> bool:
    """Xác thực xem các nhãn và giá trị số liệu có được hỗ trợ bởi slide/văn bản gốc hay không."""
    folded = fold_text(text)
    folded_numeric = re.sub(r"[^\d%.,/\-+]", " ", folded)
    compact_numeric = re.sub(r"[^\d]", "", folded)
    labels = [str(x) for x in (spec.get("labels") or []) if str(x).strip()]
    values = spec.get("values") or []
    if len(labels) < 2 or len(values) < 2:
        return False
    label_hits = 0
    for label in labels[:8]:
        lf = fold_text(label)
        if lf and (lf in folded or any(tok in folded for tok in lf.split() if len(tok) >= 3)):
            label_hits += 1
    numeric_hits = 0
    for value in values[:8]:
        value_text = str(value)
        parsed = _parse_float_cell(value_text)
        if parsed is None:
            continue
        candidates = {str(int(parsed)) if float(parsed).is_integer() else str(parsed).rstrip("0").rstrip(".")}
        if 0 < parsed < 1 and spec.get("is_percent"):
            percent_value = parsed * 100
            percent_text = f"{percent_value:.6f}".rstrip("0").rstrip(".")
            candidates.update(
                {
                    percent_text,
                    percent_text.replace(".", ","),
                    str(int(round(percent_value))),
                }
            )
        if any(
            c and (c in folded_numeric or c.replace(".", "").replace(",", "") in compact_numeric)
            for c in candidates
        ):
            numeric_hits += 1
    return label_hits >= min(2, len(labels)) and numeric_hits >= min(2, len(values))


def _source_numbers(source: str) -> List[float]:
    """Mọi số trong lời nhắn và tài liệu của người dùng, đọc theo cả hai kiểu dấu (7,02 / 1.200 / 1,200)."""
    numbers: List[float] = []
    for token in re.findall(r"\d+(?:[.,]\d+)*", str(source or "")):
        readings = {_parse_float_cell(token)}
        if re.fullmatch(r"\d+[.,]\d{3}", token):          # 1.200 / 1,200 có thể là nghìn hoặc thập phân
            readings.add(float(token.replace(",", ".")))
        numbers.extend(value for value in readings if value is not None)
    return numbers


def _has_distinct_labels(spec: Dict[str, Any]) -> bool:
    """Mỗi cột, điểm hay miếng của biểu đồ phải có nhãn riêng; nhãn lặp lại nghĩa là bộ đọc số đã đọc sai."""
    labels = [fold_text(str(label)).strip() for label in (spec.get("labels") or [])]
    return len(labels) == len(set(labels))


def chart_values_in_source(spec: Dict[str, Any], source: str) -> bool:
    """Biểu đồ chỉ được vẽ số người dùng đưa: mọi giá trị phải có trong lời nhắn hoặc tài liệu.

    Chữ trên slide do AI viết nên không làm bằng chứng được: khi người dùng xin "có biểu đồ" mà không đưa số liệu,
    người viết hay tự đặt số (25, 60, 90) vào ý rồi biểu đồ đọc lại đúng các số đó. Phần trăm lưu dạng 0,45 được
    so với 45 trong nguồn; chênh do làm tròn (5,05 so với 5,0499...) vẫn tính là khớp.
    """
    known = _source_numbers(source)
    if not known:
        return False
    values = [
        value
        for series in (spec.get("series") or [{"values": spec.get("values") or []}])
        for value in (series.get("values") or [])
        if isinstance(value, (int, float))
    ]
    if not values:
        return False

    def found(value: float) -> bool:
        # Dấu được so riêng: nguồn viết số âm bằng nhiều cách (-2,1 / −2,1 / "giảm 2,1%"), nên chỉ so độ lớn.
        """Số liệu `value` có xuất hiện trong nguồn (`known`) không: so độ lớn, bỏ qua dấu, cho phép sai số làm tròn 0,15%."""
        value = abs(value)
        readings = [value, value * 100] if spec.get("is_percent") and value <= 1 else [value]
        return any(
            abs(reading - number) <= max(1e-6, 0.0015 * abs(number))
            for reading in readings
            for number in known
        )

    return all(found(float(value)) for value in values)


_ALLOWED_CHART_TYPES = frozenset(
    {
        "bar",
        "column",
        "line",
        "pie",
        "area",
        "doughnut",
        "column_stacked",
        "column_stacked_100",
        "bar_horizontal",
        "bar_stacked",
        "bar_stacked_100",
        "area_stacked",
        "line_smooth",
        "radar",
    }
)
# Đủ cho 12 tháng hay một vùng nhiều tỉnh. Dữ liệu dài hơn không bị cắt lặng lẽ: bước soát thấy thiếu số sẽ
# loại cả biểu đồ, nên giới hạn này chỉ chặn bảng số quá dài để vẽ.
_MAX_CATEGORIES = 20
_MAX_SERIES = 5


def _parse_float_cell(v: Any) -> Optional[float]:
    """Đọc một ô thành số (bỏ %, hiểu dấu phẩy thập phân); không phải số thì trả None."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)   # đã là số: 0.732 không được đọc lại như chuỗi "0.732" = 732 (dấu chấm hàng nghìn)
    text = str(v or "").strip().replace("%", "")
    match = re.search(r"[-+]?\d+(?:[.,]\d+)*", text)
    if not match:
        return None
    raw = match.group(0)
    if "." in raw and "," in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "." in raw:
        parts = raw.split(".")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            raw = "".join(parts)
    elif "," in raw:
        parts = raw.split(",")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            raw = "".join(parts)
        else:
            raw = raw.replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None


def _chart_from_markdown_table(slide: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Dựng biểu đồ từ bảng Markdown có cột nhãn và cột số."""
    table = _parse_markdown_table(slide)
    if not table:
        return None
    headers = [str(h).strip() for h in table["headers"]]
    rows = table["rows"]
    best_col = -1
    best_values: List[float] = []
    best_raw: List[str] = []
    for col in range(1, min(len(headers), 5)):
        values: List[float] = []
        raw_values: List[str] = []
        for row in rows[:_MAX_CATEGORIES]:
            if len(row) <= col:
                continue
            value = _parse_float_cell(row[col])
            if value is None:
                continue
            values.append(value)
            raw_values.append(str(row[col]))
        if len(values) > len(best_values):
            best_col = col
            best_values = values
            best_raw = raw_values
    if best_col < 1 or len(best_values) < 2:
        return None

    labels = [_short_label(row[0]) for row in rows[: len(best_values)] if row and str(row[0]).strip()]
    if len(labels) < 2:
        return None
    values = best_values[: len(labels)]
    header = headers[best_col] if best_col < len(headers) else "Data"
    context = _slide_context(slide, max_chars=1200).lower()
    is_percent = "%" in " ".join(best_raw) or any(k in str(header).lower() for k in ("%", "percent", "tăng", "growth", "rate", "ratio"))
    chart_type = chart_intent_from_slide(slide, slide_spec=slide) or ("pie" if any(k in context for k in ("thị phần", "thi phan")) else "bar")
    return normalize_chart_spec(
        {
            "title": str(slide.get("title") or header or "Tổng quan số liệu"),
            "chart_type": chart_type,
            "labels": labels,
            "values": values,
            "unit": "percent" if is_percent else "number",
            "is_percent": is_percent,
        }
    )


_AGGREGATE_LABEL = re.compile(
    r"\b(?:total|sum|overall|cumulative|grand total|full year|annual total|tong|tong cong|tong so|ca nam|luy ke|cong don)\b"
)


def _aggregate_index(labels: List[str], values: List[float]) -> Optional[int]:
    """Vị trí của điểm là tổng của các điểm khác (như "Tổng cả năm" đứng sau các quý), để loại khỏi biểu đồ."""
    if len(values) < 3:
        return None
    for index, label in enumerate(labels):
        if _AGGREGATE_LABEL.search(fold_text(label)):
            return index
    return None


def _pair_chart_from_lines(title: str, lines: List[str], chart_type: str) -> Optional[Dict[str, Any]]:
    """Dựng biểu đồ từ các dòng dạng "nhãn: số"."""
    labels: List[str] = []
    values: List[float] = []
    raw_values: List[str] = []
    for line in lines:
        s = str(line or "").strip().lstrip("-• ").strip()
        if ":" not in s:
            continue
        label, value_text = s.split(":", 1)
        label = label.strip()
        value_text = value_text.strip()
        if not label or not value_text:
            continue
        if fold_text(label).startswith(("goi y", "suggestion")):
            continue
        if ":" in value_text:   # "Doanh thu: 2021: 1.250" lists several values; the first number is a label (2021)
            continue
        value = _parse_float_cell(value_text)
        if value is None:
            continue
        labels.append(_short_label(label))
        values.append(value)
        raw_values.append(value_text)
        if len(labels) >= _MAX_CATEGORIES:
            break
    aggregate = _aggregate_index(labels, values)
    if aggregate is not None:
        for points in (labels, values, raw_values):
            del points[aggregate]
    if len(labels) < 2:
        return None
    percent_marks = {"%" in raw for raw in raw_values}
    if len(percent_marks) > 1:   # "4,12 điểm" beside "46%": two quantities, not one chart
        return None
    is_percent = percent_marks == {True}
    return normalize_chart_spec(
        {
            "title": title or "Tổng quan số liệu",
            "chart_type": chart_type or "bar",
            "labels": labels,
            "values": values,
            "unit": "percent" if is_percent else "number",
            "is_percent": is_percent,
        }
    )


_SERIES_PAREN = re.compile(r"^\s*([^:(]{2,40}?)\s*\(\s*([-+]?\d+(?:[.,]\d+)?)\s*([^\d()]{0,14}?)\s*\)\s*:")
_SERIES_COLON = re.compile(r"^\s*([^:(]{2,40}?)\s*:\s*([-+]?\d+(?:[.,]\d+)?)\s*([^\d\s.,;()]{0,8})(?=[\s.,;]|$)")


_BARE_SERIES_BULLET = re.compile(r"^\s*[^:(]{2,40}:\s*[-+]?\d+(?:[.,]\d+)?\s*\S{0,8}\s*$")


def drop_charted_series_bullets(slide: Dict[str, Any]) -> int:
    """Slide đã có biểu đồ thì bỏ những ý chỉ là một điểm dữ liệu của biểu đồ; trả về số ý đã bỏ."""
    bullets = [b for b in (slide.get("bullets") or []) if str(b).strip()]
    bare = [b for b in bullets if _BARE_SERIES_BULLET.match(str(b))]
    if len(bare) < 3 or len(bullets) - len(bare) < 2:
        return 0
    slide["bullets"] = [b for b in bullets if b not in bare]
    return len(bare)


def labelled_value_series(bullets: List[Any]) -> Optional[List[tuple]]:
    """[(label, value, unit)] when at least three bullets each open with a label and one value in a
    shared unit ("Quý 1 (12 tỷ VNĐ): ..." or "2023: 12 cuốn ..."); otherwise None."""
    series: List[tuple] = []
    for bullet in bullets or []:
        text = str(bullet or "")
        match = _SERIES_PAREN.match(text) or _SERIES_COLON.match(text)
        if not match:
            continue
        try:
            value = float(match.group(2).replace(",", "."))
        except ValueError:
            continue
        series.append((match.group(1).strip(), value, fold_text(match.group(3)).strip()))
    aggregate = _aggregate_index([label for label, _, _ in series], [value for _, value, _ in series])
    if aggregate is not None:
        del series[aggregate]
    if len(series) < 3:
        return None
    units = {unit for _, _, unit in series}
    return series if len(units) == 1 else None


_NAMED_TYPE = re.compile(
    r"(?:bieu\s*do|do\s*thi|chart|graph)\s+(?:hinh\s+|dang\s+)?(?P<vi>tron|duong|cot|thanh|mien|radar)\b"
    r"|\b(?P<en>pie|donut|doughnut|line|bar|column|area|radar)\s+(?:chart|graph)\b"
)
_NAMED_TYPE_MAP = {
    "tron": "pie", "pie": "pie", "donut": "doughnut", "doughnut": "doughnut",
    "duong": "line", "line": "line", "cot": "bar", "bar": "bar", "column": "bar",
    "thanh": "bar_horizontal", "mien": "area", "area": "area", "radar": "radar",
}
_TIME_LABEL = re.compile(
    r"^(?:nam\s+)?(?:19|20)\d{2}(?:\s*[-/]\s*(?:19|20)?\d{2})?$"
    r"|^(?:q|quy)\s*[1-4](?:\s*[/-]?\s*(?:19|20)?\d{2})?$"
    r"|^(?:thang|t|month)\s*\d{1,2}(?:\s*[/-]\s*(?:19|20)?\d{2})?$"
    r"|^\d{1,2}\s*[/-]\s*(?:19|20)?\d{2}$"
    r"|^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?(?:\s+(?:19|20)?\d{2})?$"
)
_SHARE_HINT = re.compile(r"thi\s+phan|co\s+cau|ty\s+trong|ti\s+trong|market\s+share|breakdown|share\s+of|proportion")
_TREND_HINT = re.compile(r"xu\s+huong|tang\s+truong|bien\s+dong|dien\s+bien|qua\s+cac\s+nam|theo\s+thoi\s+gian|trend|over\s+time|growth")


def named_chart_type(text: str) -> Optional[str]:
    """The chart type the text asks for by name ("biểu đồ tròn", "line chart"), else None."""
    match = _NAMED_TYPE.search(fold_text(text))
    if not match:
        return None
    chart_type = _NAMED_TYPE_MAP.get(match.group("vi") or match.group("en"))
    return chart_type if chart_type in _ALLOWED_CHART_TYPES else None


def suggest_chart_type(labels: List[Any], values: List[Any], is_percent: bool = False, text: str = "") -> str:
    """Gợi ý loại biểu đồ hợp với hình dạng dữ liệu khi không ai chỉ định (cột, đường, tròn...)."""
    folded = fold_text(text)
    numbers = [float(v) for v in values if isinstance(v, (int, float))]
    count = len(numbers)
    if count != len(labels) or count < 2:
        return "bar"
    total = sum(numbers)
    whole = abs(total - 100) <= 1.5 or (is_percent and abs(total - 1) <= 0.015)
    if 2 <= count <= 6 and min(numbers) >= 0 and (whole or (is_percent and _SHARE_HINT.search(folded) and total <= 101.5)):
        return "pie"
    temporal = all(_TIME_LABEL.match(fold_text(str(label)).strip()) for label in labels)
    if temporal and (count >= 4 or (count >= 3 and _TREND_HINT.search(folded))):
        return "line"
    if not temporal and (count > 7 or max(len(str(label)) for label in labels) > 22):
        return "bar_horizontal" if "bar_horizontal" in _ALLOWED_CHART_TYPES else "bar"
    return "bar"


def _retyped(spec: Optional[Dict[str, Any]], text: str) -> Optional[Dict[str, Any]]:
    """Đổi loại biểu đồ theo loại mà chữ nhắc tới, hoặc loại phù hợp với dữ liệu."""
    if not isinstance(spec, dict) or len(spec.get("series") or []) > 1:
        return spec
    chart_type = named_chart_type(text) or suggest_chart_type(
        spec.get("labels") or [], spec.get("values") or [], bool(spec.get("is_percent")), text,
    )
    if chart_type == spec.get("chart_type"):
        return spec
    return normalize_chart_spec({**spec, "chart_type": chart_type}) or spec


_INLINE_CHART_WORD = re.compile(r"biểu đồ|đồ thị|\bcharts?\b|\bgraphs?\b", re.IGNORECASE)
_INLINE_ITEM = re.compile(
    r"^\s*(?P<label>[^,;:=]{1,30}?)\s*(?:\blà\b|:|=|\bis\b|\bđạt\b|\bat\b)\s*"
    r"(?P<value>[-+]?\d+(?:[.,]\d+)?)\s*(?P<unit>%|[^\d,;.]{0,24})?\s*$",
    re.IGNORECASE,
)
_INLINE_TYPE_WORDS = re.compile(
    r"\b(?:cột|đường|tròn|thanh|miền|bar|line|pie|column|area|of|về|cho|thể hiện|showing|for|a|an|the)\b",
    re.IGNORECASE,
)


def _inline_series_candidates(raw_content: str) -> List[Dict[str, Any]]:
    """Charts the user dictates inside a sentence of the request:
    "một slide biểu đồ cột sản lượng theo năm: 2020 là 1,76 triệu tấn, 2021 là 1,74, 2022 là 1,85"."""
    candidates: List[Dict[str, Any]] = []
    seen: Set[tuple] = set()
    for sentence in re.split(r"[.!?](?:\s+|$)|\n", str(raw_content or "")):
        word = _INLINE_CHART_WORD.search(sentence)
        if not word:
            continue
        tail = sentence[word.end():]
        head, colon, data = tail.partition(":")
        if not colon:
            head, data = "", tail
        labels: List[str] = []
        values: List[float] = []
        unit = ""
        for item in re.split(r";|,\s+|\s+và\s+|\s+and\s+", data):
            match = _INLINE_ITEM.match(item)
            if not match:
                continue
            try:
                value = float(match.group("value").replace(",", "."))
            except ValueError:
                continue
            labels.append(" ".join(match.group("label").split()))
            values.append(value)
            unit = unit or " ".join((match.group("unit") or "").split())
        if len(labels) < 3 or len(set(labels)) != len(labels) or (tuple(labels), tuple(values)) in seen:
            continue
        seen.add((tuple(labels), tuple(values)))
        chart_type = named_chart_type(sentence) or suggest_chart_type(labels, values, unit == "%", sentence)
        subject = " ".join(_INLINE_TYPE_WORDS.sub(" ", head).split()).strip(" -–—")
        title = (subject[:1].upper() + subject[1:]) if subject else ""
        if title and unit and unit != "%":
            title = f"{title} ({unit})"
        spec = normalize_chart_spec({
            "title": title or "Tổng quan số liệu",
            "chart_type": chart_type,
            "labels": labels,
            "values": values,
            "unit": "percent" if unit == "%" else "number",
            "is_percent": unit == "%",
        })
        if spec:
            candidates.append({
                "source": "request_inline_series", "heading": title, "context": fold_text(sentence), "spec": spec,
            })
    return candidates


_LISTED_ITEM = re.compile(
    r"^\s*(?P<label>[^,;:=|\d][^,;:=|]{0,39}?|(?:19|20)\d{2}|[qQ][1-4])\s*(?:\blà\b|:|=|\bđạt\b|\bis\b|\bat\b)?\s*"
    r"(?P<value>[-−+]?\d+(?:[.,]\d+)*)\s*(?P<unit>%|[^\d,;|]{0,24}?)\s*$",
    re.IGNORECASE,
)


def _signed_number(text: str) -> Optional[float]:
    """Một số trong nguồn, kể cả dấu trừ Unicode (−2,1) và dấu phân cách nghìn (1.250)."""
    negative = text.strip().startswith(("-", "−"))
    value = _parse_float_cell(text.strip().lstrip("-−+"))
    if value is None:
        return None
    return -value if negative else value


def _listed_series_candidates(raw_content: str) -> List[Dict[str, Any]]:
    """Mọi dãy "nhãn số" người dùng liệt kê trong lời nhắn hay tài liệu, dù câu đó có nói "biểu đồ" hay không.

    Ví dụ "Doanh thu: 2021: 1.250 tỷ đồng; 2022: 1.480 tỷ đồng; ...", "Market share: Samsung 20%, Apple 19%, ..."
    hay "Q1 296, Q2 295, Q3 322, Q4 331". Mỗi đoạn (dòng hoặc câu) có từ ba mục, nhãn khác nhau, cùng một đơn vị là
    một bộ số; phần trước dấu hai chấm đầu tiên (nếu có) là tên bộ số. Nhờ vậy biểu đồ lấy số thẳng từ nguồn thay vì
    đọc lại chữ AI viết trên slide (chữ đó có khi chép sai số hoặc thiếu hẳn).
    """
    candidates: List[Dict[str, Any]] = []
    segments: List[str] = []
    # One item per line: consecutive "label: value" lines form one list, named by the line just above them.
    heading_line, block = "", []
    for line in str(raw_content or "").splitlines() + [""]:
        text = line.strip().lstrip("-•*+ ").strip()
        if text and text.count("|") < 2 and _LISTED_ITEM.match(text):
            block.append(text)
            continue
        if len(block) >= 3:
            segments.append((heading_line.rstrip(":") + ": " if heading_line else "") + "; ".join(block))
        block = []
        heading_line = text if text and len(text) <= 120 else ""
    for segment in segments + re.split(
        r"(?<=[^\d\s])[.!?](?:\s+|$)|(?<=\d)[.!?](?=\s+[^\d\s]|$)|\n", str(raw_content or "")
    ):
        segment = segment.strip()
        if not segment or segment.count("|") >= 2:
            continue
        parts = [part for part in re.split(r";|,\s+|\s+và\s+|\s+and\s+", segment) if part.strip()]
        if len(parts) < 3:
            continue
        heading = ""
        first = parts[0]
        # "Doanh thu: 2021: 1.250" / "Market share: Samsung 20%": the text before the first colon names the set.
        head, colon, rest = first.partition(":")
        if colon and _LISTED_ITEM.match(rest) and not _LISTED_ITEM.match(first):
            heading, parts[0] = head.strip(), rest
        elif colon and rest.count(":") >= 1 and _LISTED_ITEM.match(rest):
            heading, parts[0] = head.strip(), rest
        labels: List[str] = []
        values: List[float] = []
        units: Set[str] = set()
        for part in parts:
            match = _LISTED_ITEM.match(part)
            if not match:
                continue
            value = _signed_number(match.group("value"))
            if value is None:
                continue
            labels.append(" ".join(match.group("label").split()))
            values.append(value)
            units.add(" ".join((match.group("unit") or "").split()))
        folded_labels = [fold_text(label) for label in labels]
        if len(labels) < 3 or len(set(folded_labels)) != len(labels) or len({fold_text(u) for u in units}) > 1:
            continue
        unit = next(iter(units), "")
        percent = unit == "%"
        # A long heading is the request sentence itself ("Tạo 6 slide về ... kèm biểu đồ"): good for matching, not a title.
        title = heading[:1].upper() + heading[1:] if heading and len(heading) <= 60 else ""
        if title and unit and not percent:
            title = f"{title} ({unit})"
        spec = normalize_chart_spec({
            "title": title or "Tổng quan số liệu",
            "chart_type": named_chart_type(fold_text(segment)) or suggest_chart_type(labels, values, percent, segment),
            "labels": labels,
            "values": values,
            "unit": "percent" if percent else "number",
            "is_percent": percent,
        })
        if spec:
            candidates.append({
                "source": "listed_series", "heading": heading, "context": fold_text(segment), "spec": spec,
            })
    return candidates


_NUMBER_LIST = re.compile(
    r"(?P<values>\d+(?:[.,]\d+)?(?:\s*(?:;|,\s|\s(?:và|and)\s)\s*\d+(?:[.,]\d+)?){2,11})"
    r"\s*(?P<unit>%|[^\d.;!?\n]{0,30}?)"
    r"(?=\s*(?:$|[.;!?]|\b(?:in|for|from|over|across|trong|cho|từ|tu|qua|lần lượt|respectively)\b))",
    re.IGNORECASE,
)
_QUARTER_RANGE = re.compile(
    r"\b(?P<word>Q|quý\s*)(?P<a>[1-4])\s*(?:to|through|-|–|—|đến|tới)\s*(?:Q|quý\s*)?(?P<b>[1-4])\b",
    re.IGNORECASE,
)
_YEAR_RANGE = re.compile(r"\b(?P<a>(?:19|20)\d{2})\s*(?:to|through|-|–|—|đến|tới)\s*(?P<b>(?:19|20)\d{2})\b")
_LEAD_WORDS = re.compile(
    r"\s*\b(?:was|were|is|are|reached|totalled|totaled|là|đạt|lần lượt là|lần lượt|respectively|of)\s*$",
    re.IGNORECASE,
)


def _range_series_candidates(raw_content: str) -> List[Dict[str, Any]]:
    """A series the user dictates as a list of values over a range of quarters or years:
    "Revenue in 2025 was 1.2, 1.8, 2.5 and 3.1 million USD in Q1 to Q4", or
    "doanh thu từ 2021 đến 2024 lần lượt là 12; 15; 18 và 22 tỷ đồng".
    Only taken when the number of values matches the length of the range exactly."""
    candidates: List[Dict[str, Any]] = []
    for sentence in re.split(r"(?<!\d)[.!?](?:\s+|$)|\n", str(raw_content or "")):
        numbers = _NUMBER_LIST.search(sentence)
        if not numbers:
            continue
        try:
            values = [float(item.replace(",", ".")) for item in re.split(r"\s*(?:;|,\s|\s(?:và|and)\s)\s*", numbers.group("values"))]
        except ValueError:
            continue
        rest = sentence[:numbers.start()] + " " + sentence[numbers.end():]
        quarter = _QUARTER_RANGE.search(rest)
        year = _YEAR_RANGE.search(rest)
        labels: List[str] = []
        if quarter and int(quarter.group("b")) - int(quarter.group("a")) + 1 == len(values):
            word = "Quý " if quarter.group("word").lower().startswith("quý") else "Q"
            labels = [f"{word}{n}" for n in range(int(quarter.group("a")), int(quarter.group("b")) + 1)]
        elif year and int(year.group("b")) - int(year.group("a")) + 1 == len(values):
            labels = [str(n) for n in range(int(year.group("a")), int(year.group("b")) + 1)]
        if not labels:
            continue
        unit = " ".join((numbers.group("unit") or "").split()).strip(" ,")
        subject = _LEAD_WORDS.sub("", sentence[:numbers.start()]).strip(" ,:–-")
        subject = re.sub(r"\s*\b(?:from|từ|in|trong)\s*$", "", subject, flags=re.IGNORECASE).strip(" ,:–-")
        title = (subject[:1].upper() + subject[1:])[:80] if subject else "Tổng quan số liệu"
        if unit and unit != "%":
            title = f"{title} ({unit})"
        spec = normalize_chart_spec({
            "title": title,
            "chart_type": named_chart_type(sentence) or suggest_chart_type(labels, values, unit == "%", sentence),
            "labels": labels,
            "values": values,
            "unit": "percent" if unit == "%" else "number",
            "is_percent": unit == "%",
        })
        if spec:
            candidates.append({"source": "request_range_series", "heading": title, "context": fold_text(sentence), "spec": spec})
    return candidates


def _raw_chart_candidates(raw_content: str) -> List[Dict[str, Any]]:
    """Tìm trong văn bản gốc các chuỗi số liệu có thể thành biểu đồ, theo từng mục."""
    lines = str(raw_content or "").splitlines()
    candidates: List[Dict[str, Any]] = _inline_series_candidates(raw_content)
    for extra in (_range_series_candidates(raw_content), _listed_series_candidates(raw_content)):
        candidates += [
            candidate for candidate in extra
            if not any(_spec_fingerprint(candidate["spec"]) == _spec_fingerprint(other["spec"]) for other in candidates)
        ]
    current_heading = ""
    section_lines: List[str] = []

    def flush_section() -> None:
        """Chốt mục đang đọc và tìm biểu đồ trong các dòng của mục đó."""
        if not section_lines:
            return
        context = fold_text(" ".join([current_heading] + section_lines))
        fake_slide = {"title": current_heading, "content": "\n".join(section_lines)}
        chart_type = chart_intent_from_slide(fake_slide)

        i = 0
        while i < len(section_lines):
            if section_lines[i].strip().count("|") < 2:
                i += 1
                continue
            table_lines: List[str] = []
            while i < len(section_lines) and section_lines[i].strip().count("|") >= 2:
                table_lines.append(section_lines[i].strip())
                i += 1
            table_context = fold_text(" ".join([current_heading] + table_lines + section_lines[i:i + 4]))
            if not any(k in table_context for k in ("bieu do", "chart", "graph", "radar", "cot", "tron", "duong", "pie", "bar", "line")):
                continue
            spec = _chart_from_markdown_table({"title": current_heading, "content": "\n".join(table_lines + section_lines[i:i + 4])})
            if spec and not named_chart_type(table_context):
                spec = _retyped(spec, table_context)
            if spec:
                candidates.append({"source": "raw_markdown", "heading": current_heading, "context": table_context, "spec": spec})

        spec = _pair_chart_from_lines(current_heading, section_lines, chart_type or "bar")
        if spec and not chart_type:
            # Mục không gọi tên loại biểu đồ: chọn theo hình dạng số liệu (tỉ lệ cộng đủ 100% thành biểu đồ tròn...).
            spec = _retyped(spec, context)
        if spec and (chart_type or len(spec.get("labels") or []) >= 2):
            candidates.append({"source": "raw_pairs", "heading": current_heading, "context": context, "spec": spec})

    for raw_line in lines:
        line = raw_line.strip()
        if line.startswith("#"):
            flush_section()
            # The document's own numbering ("7.2. Nồng độ CO2...") means nothing on a slide's chart.
            current_heading = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", line.lstrip("#").strip())
            section_lines = []
            continue
        if line:
            section_lines.append(line)
    flush_section()
    return candidates


def _explicit_chart_requests(raw_content: str, slide_count: int) -> Dict[int, Dict[str, Any]]:
    """Tìm trong lời dặn các yêu cầu vẽ biểu đồ ghi rõ slide nào, loại nào, dữ liệu nào."""
    text = str(raw_content or "")
    marker_re = re.compile(
        r"(?:\b(?:slide|trang)\s*(?:(?:số|so|thứ|thu)\s*)?(?:#\s*)?(?P<slide>\d+)\b"
        r"|^[ \t]*(?P<item>\d+)[.)][ \t]+)",
        flags=re.IGNORECASE | re.MULTILINE,
    )
    markers = list(marker_re.finditer(text))
    out: Dict[int, Dict[str, Any]] = {}
    for pos, marker in enumerate(markers):
        idx = int(marker.group("slide") or marker.group("item")) - 1
        if not (0 <= idx < slide_count):
            continue
        end = markers[pos + 1].start() if pos + 1 < len(markers) else len(text)
        segment = text[marker.end():end].strip()
        folded = fold_text(segment)
        if not re.search(r"\b(?:bieu\s*do|chart|graph)\b", folded):
            continue
        named_type = named_chart_type(segment)
        if named_type:
            chart_type = named_type
        elif re.search(r"\b(?:duong|line)\b", folded):
            chart_type = named_type = "line"
        elif re.search(r"\b(?:tron|pie)\b", folded):
            chart_type = named_type = "pie"
        elif re.search(r"\b(?:cot|column|bar)\b", folded):
            chart_type = named_type = "bar"
        else:
            chart_type = "bar"
        titles = {"line": "Biểu đồ đường", "bar": "Biểu đồ cột", "pie": "Biểu đồ tròn"}

        # Natural requests often provide a label range followed by a separate
        # value list: "2021-2025 with values 13, 16, 20, 25, 31".
        range_match = re.search(r"\b(\d{4})\s*[-–—]\s*(\d{4})\b", segment)
        values_match = re.search(
            r"\b(?:cac\s+)?(?:gia\s+tri|du\s+lieu|values?|data)\s*"
            r"(?::|la|are|gom|including)?\s*(.{1,180})",
            fold_text(segment),
        )
        if range_match and values_match:
            start_year, end_year = int(range_match.group(1)), int(range_match.group(2))
            labels = [str(year) for year in range(start_year, end_year + 1)] if end_year >= start_year else []
            values = [
                value for value in (
                    _parse_float_cell(token)
                    for token in re.findall(r"[-+]?\d+(?:[.,]\d+)?", values_match.group(1))
                ) if value is not None
            ]
            if len(labels) >= 2 and len(labels) == len(values):
                if not named_type:
                    chart_type = suggest_chart_type(labels, values, "%" in segment, segment)
                spec = normalize_chart_spec({
                    "title": titles.get(chart_type, "Biểu đồ"),
                    "chart_type": chart_type,
                    "labels": labels,
                    "values": values,
                    "unit": "percent" if "%" in segment else "number",
                    "is_percent": "%" in segment,
                })
                if spec:
                    out[idx] = spec
                    continue

        chunks = [part.strip(" .") for part in re.split(r"[,;]", segment) if part.strip(" .")]
        labels: List[str] = []
        values: List[float] = []
        raw_values: List[str] = []
        for chunk_pos, chunk in enumerate(chunks):
            if chunk_pos == 0:
                chunk = re.split(
                    r"\b(?:với|voi|gồm|gom|dữ\s+liệu|du\s+lieu|so\s+sánh|so\s+sanh)\b",
                    chunk,
                    flags=re.IGNORECASE,
                )[-1].strip(" :.-")
            numbers = list(re.finditer(r"[-+]?\d+(?:[.,]\d+)?", chunk))
            if not numbers:
                continue
            number = numbers[-1]
            label = chunk[:number.start()].strip(" :.-")
            if ":" in label:
                label = label.rsplit(":", 1)[-1].strip(" :.-")
            if not label:
                continue
            value = _parse_float_cell(number.group(0))
            if value is None:
                continue
            label_map = {
                "sinh vien": "Sinh viên",
                "giang vien": "Giảng viên",
                "khach": "Khách",
            }
            labels.append(label_map.get(fold_text(label), _short_label(label)))
            values.append(value)
            raw_values.append(chunk[number.start():])
            if len(labels) >= _MAX_CATEGORIES:
                break
        if len(labels) < 2:
            continue
        if not named_type:
            chart_type = suggest_chart_type(labels, values, "%" in " ".join(raw_values), segment)
        spec = normalize_chart_spec(
            {
                "title": titles.get(chart_type, "Biểu đồ"),
                "chart_type": chart_type,
                "labels": labels,
                "values": values,
                "unit": "percent" if "%" in " ".join(raw_values) else "number",
                "is_percent": "%" in " ".join(raw_values),
            }
        )
        if spec:
            out[idx] = spec
    return out


def _slide_match_score(slide: Dict[str, Any], candidate: Dict[str, Any]) -> int:
    """Điểm khớp giữa một biểu đồ ứng viên và một slide, dựa trên các từ chung."""
    spec = candidate.get("spec") or {}
    slide_text = fold_text(
        " ".join(
            [str(slide.get("title") or "")]
            + [str(x) for x in (slide.get("bullets") or slide.get("content") or [])]
        )
    )
    score = 0
    heading = fold_text(str(candidate.get("heading") or ""))
    if heading and any(tok in slide_text for tok in heading.split() if len(tok) >= 4):
        score += 2
    for label in spec.get("labels") or []:
        lf = fold_text(str(label))
        if lf and lf in slide_text:
            score += 2
    for value in spec.get("values") or []:
        vf = str(value)
        if vf and vf in slide_text:
            score += 1
    return score


def normalize_chart_spec(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Chuẩn hoá một biểu đồ về dạng chung (loại, nhãn, giá trị, đơn vị) và giới hạn độ dài; không hợp lệ thì trả None."""
    if not isinstance(raw, dict):
        return None
    labels_raw = raw.get("labels") or []
    if not isinstance(labels_raw, list):
        return None
    def trim_text(value: Any, limit: int) -> str:
        """Gọn khoảng trắng và cắt chữ cho vừa giới hạn, cắt ở ranh giới từ."""
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        if len(text) <= limit:
            return text
        cut = text[:limit].rstrip()
        if limit < len(text) and not text[limit].isspace():
            boundary = cut.rfind(" ")
            if boundary > max(8, limit // 2):
                cut = cut[:boundary]
        return cut.rstrip(" ,;:-")

    labels = [trim_text(x, 38) for x in labels_raw if str(x).strip()]
    if len(labels) < 2:
        return None
    labels = labels[:_MAX_CATEGORIES]

    is_percent = bool(raw.get("is_percent")) or str(raw.get("unit") or "").lower() == "percent"

    series_out: List[Dict[str, Any]] = []
    series_raw = raw.get("series")
    if isinstance(series_raw, list) and series_raw:
        for item in series_raw[:_MAX_SERIES]:
            if not isinstance(item, dict):
                continue
            name = trim_text(item.get("name") or "Series", 40)
            vals_raw = item.get("values") or []
            if not isinstance(vals_raw, list):
                continue
            vals: List[float] = []
            for v in vals_raw:
                f = _parse_float_cell(v)
                if f is None:
                    continue
                vals.append(f)
            n = min(len(labels), len(vals))
            if n < 2:
                continue
            vals = vals[:n]
            if is_percent and any(abs(x) > 1 for x in vals):
                vals = [x / 100.0 for x in vals]   # cả dãy cùng một thang: 45, -2,1 -> 0,45, -0,021
            series_out.append({"name": name, "values": vals})
    else:
        values_raw = raw.get("values") or []
        if not isinstance(values_raw, list):
            return None
        values: List[float] = []
        for value in values_raw:
            f = _parse_float_cell(value)
            if f is None:
                continue
            values.append(f)
        n = min(len(labels), len(values))
        if n < 2:
            return None
        values = values[:n]
        if is_percent and any(abs(v) > 1 for v in values):
            values = [v / 100.0 for v in values]   # cả dãy cùng một thang: 45, -2,1 -> 0,45, -0,021
        sname = trim_text(raw.get("series_name") or raw.get("title") or "Data", 40) or "Data"
        series_out.append({"name": sname, "values": values})

    if not series_out:
        return None

    n_cat = min(len(labels), min(len(s["values"]) for s in series_out))
    if n_cat < 2:
        return None
    labels = labels[:n_cat]
    for s in series_out:
        s["values"] = s["values"][:n_cat]

    chart_type = str(raw.get("chart_type") or "bar").strip().lower().replace(" ", "_")
    if chart_type == "column":
        chart_type = "bar"
    if chart_type not in _ALLOWED_CHART_TYPES:
        chart_type = "bar"

    if chart_type in {"pie", "doughnut"} and len(series_out) > 1:
        series_out = [series_out[0]]

    title = trim_text(raw.get("title") or "Tổng quan số liệu", 80)
    primary_values = series_out[0]["values"]
    return {
        "title": title,
        "chart_type": chart_type,
        "labels": labels,
        "series": series_out,
        "values": primary_values,
        "unit": str(raw.get("unit") or ("percent" if is_percent else "number")).strip().lower(),
        "is_percent": is_percent,
    }


def _write_debug_json(task_id: str, records: list[Dict[str, Any]]) -> None:
    """Ghi các bản ghi dựng biểu đồ ra outputs/debug/<task>_charts.json để xem lại khi cần."""
    _write_debug_json_base(task_id, "charts", records)


def _write_quality_report(task_id: str, records: list[Dict[str, Any]]) -> None:
    """Ghi báo cáo chất lượng biểu đồ ra file debug theo task_id."""
    if not records:
        return
    try:
        _DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        statuses: Dict[str, int] = {}
        chart_types: Dict[str, int] = {}
        point_counts = []
        for record in records:
            status = str(record.get("status") or "unknown")
            statuses[status] = statuses.get(status, 0) + 1
            spec = record.get("spec") or {}
            if isinstance(spec, dict):
                chart_type = str(spec.get("chart_type") or "unknown")
                chart_types[chart_type] = chart_types.get(chart_type, 0) + 1
                labels = spec.get("labels") or []
                if isinstance(labels, list):
                    point_counts.append(len(labels))

        report = {
            "task_id": task_id,
            "total_data_candidates": len(records),
            "statuses": statuses,
            "created_charts": statuses.get("created", 0),
            "invalid_or_empty": statuses.get("invalid_or_empty", 0),
            "chart_types": chart_types,
            "avg_points_per_chart": round(sum(point_counts) / len(point_counts), 2)
            if point_counts
            else None,
            "invalid_records": [
                {
                    "slide_index": r.get("slide_index"),
                    "title": r.get("title"),
                    "raw": r.get("raw"),
                }
                for r in records
                if r.get("status") != "created"
            ],
        }
        path = _DEBUG_DIR / f"{task_id}_chart_quality.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[slide_charts] quality report: {path}")
    except Exception as e:
        print(f"[slide_charts] quality report error: {e}")


def _user_chart_from_slide(slide: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Lấy biểu đồ người dùng đã tự đưa vào slide, nếu có."""
    c = slide.get("chart")
    if isinstance(c, dict):
        return normalize_chart_spec(c)
    return None


def _chart_from_inline_table(slide: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Chuyển bảng "nhãn - giá trị" của slide có ý định làm biểu đồ thành biểu đồ chỉnh sửa được."""
    if not chart_intent_from_slide(slide, slide_spec=slide):
        return None
    table = slide.get("table")
    if not isinstance(table, dict):
        return None
    headers = [str(value or "").strip() for value in (table.get("headers") or [])]
    rows = [row for row in (table.get("rows") or []) if isinstance(row, list)]
    if len(headers) < 2 or len(rows) < 2:
        return None

    labels = [str(row[0] if row else "").strip() for row in rows]
    if any(not label for label in labels):
        return None
    series = []
    for column in range(1, len(headers)):
        values = []
        for row in rows:
            if column >= len(row):
                values = []
                break
            value = _parse_float_cell(row[column])
            if value is None:
                values = []
                break
            values.append(value)
        if len(values) == len(labels):
            series.append({"name": headers[column] or f"Series {column}", "values": values})
    if not series:
        return None

    chart_type = chart_intent_from_slide(slide, slide_spec=slide) or "bar"
    if chart_type == "bar" and all(re.fullmatch(r"(?:19|20)\d{2}", label) for label in labels):
        chart_type = "line"
    return normalize_chart_spec({
        "title": str(table.get("title") or slide.get("title") or "Biểu đồ"),
        "chart_type": chart_type,
        "labels": labels,
        "series": series,
        "unit": "percent" if any("%" in str(cell) for row in rows for cell in row) else "number",
    })


async def _rescue_planned_charts_with_ai(
    content_extractor,
    structured: Dict[str, Any],
    out: Dict[int, Dict[str, Any]],
    debug_records: list[Dict[str, Any]],
    *,
    skip: Set[int],
    raw_content: str,
    visual_plan: Optional[Dict[int, str]],
) -> Tuple[Dict[int, Dict[str, Any]], list[Dict[str, Any]]]:
    """Slide đã được chọn làm biểu đồ mà cuối cùng không có biểu đồ hợp lệ: nhờ AI đọc số liệu từ slide cùng lời dặn.

    Các bộ đọc số theo luật ở trên chạy trước và AI chỉ được hỏi khi không bộ nào ra kết quả, nên một biểu đồ rác do
    bộ luật đọc sai (rồi bị bước soát loại) làm mất luôn biểu đồ người dùng yêu cầu. Ở đây AI được hỏi cho đúng những
    slide đó, và biểu đồ AI trích ra cũng phải qua bước soát số liệu như mọi biểu đồ khác.
    """
    slides = structured.get("slides") or []
    if not hasattr(content_extractor, "extract_chart_spec"):
        return out, debug_records
    missing: List[int] = []
    for key, visual in (visual_plan or {}).items():
        try:
            idx = int(key)
        except (TypeError, ValueError):
            continue
        if (
            str(visual or "").strip().lower() == "chart" and idx not in out and idx not in skip
            and 0 <= idx < len(slides) and isinstance(slides[idx], dict)
        ):
            missing.append(idx)
    if not missing:
        return out, debug_records
    rescued: Dict[int, Dict[str, Any]] = {}
    for idx in sorted(set(missing)):
        slide = slides[idx]
        # Nguồn thường có nhiều bộ số (doanh thu, tăng trưởng...). Báo cho AI bộ nào đã vẽ ở slide khác để nó lấy
        # đúng bộ số của slide này, thay vì lấy lại bộ đầu tiên rồi bị loại vì trùng.
        charted = [
            f"{spec.get('title') or ''}: {[s.get('values') for s in spec.get('series') or []]}"
            for other, spec in sorted({**out, **rescued}.items()) if other != idx
        ]
        context = " ".join([
            _slide_context(slide, max_chars=1200),
            f"USER REQUEST AND SOURCE (the data may be stated here): {raw_content[:3000]}",
            (f"ALREADY CHARTED ON OTHER SLIDES, do not chart these numbers again; use the numbers this slide is about: "
             f"{'; '.join(charted)}") if charted else "",
        ])
        try:
            raw = await content_extractor.extract_chart_spec({"context": context, "slide": slide})
        except Exception as error:
            print(f"[slide_charts] slide {idx} AI chart rescue failed: {error!r}")
            continue
        spec = normalize_chart_spec(raw)
        status = "created" if spec and _chart_spec_has_text_evidence(spec, context) else "invalid_or_empty"
        debug_records.append({
            "slide_index": idx,
            "title": str(slide.get("title") or ""),
            "context": "ai_rescue_for_planned_chart",
            "raw": raw,
            "spec": spec,
            "status": status,
        })
        if status == "created":
            rescued[idx] = spec
            print(f"[slide_charts] slide {idx} chart: AI rescue {spec['chart_type']} {len(spec['labels'])} point(s)")
    # Biểu đồ cứu được trùng số liệu (hay chỉ là một phần số) của biểu đồ đã có ở slide khác thì bỏ: một bộ số
    # chỉ vẽ một lần, và biểu đồ đã qua soát trước được giữ.
    for idx in [i for i, spec in rescued.items() if any(_covered_by(_chart_points(spec), _chart_points(o)) for o in out.values())]:
        rescued.pop(idx)
        for rec in debug_records:
            if rec.get("slide_index") == idx and rec.get("context") == "ai_rescue_for_planned_chart":
                rec["status"] = "duplicate_rejected"
        print(f"[slide_charts] slide {idx} AI rescue dropped: same data as a chart on another slide")
    if rescued:
        rescued, debug_records = await review_visual_data_specs(
            content_extractor, structured, rescued, debug_records, kind="chart", raw_content=raw_content,
        )
        out.update(rescued)
    return out, debug_records


async def build_chart_specs_for_slides(
    content_extractor,
    structured: Dict[str, Any],
    *,
    task_id: str = "",
    should_stop: Optional[Any] = None,
    table_indices: Optional[Set[int]] = None,
    raw_content: str = "",
    visual_plan: Optional[Dict[int, str]] = None,
    values_from_source: bool = False,
) -> Dict[int, Dict[str, Any]]:
    """Trả về {slide_index: đặc tả biểu đồ có thể chỉnh sửa} cho các slide nhiều số liệu.

    values_from_source: khi tạo bài mới, raw_content là toàn bộ lời nhắn và tài liệu của người dùng, nên biểu đồ
    có số không nằm trong đó bị bỏ (xem chart_values_in_source). Lúc sửa bài, raw_content chỉ là lời yêu cầu sửa,
    còn số liệu nằm sẵn trong bài cũ, nên bước này không chạy.
    """
    slides = structured.get("slides") or []
    if not slides:
        return {}

    if structured.get("_explicit_slide_mode"):
        out: Dict[int, Dict[str, Any]] = {}
        debug_records: list[Dict[str, Any]] = []
        for idx, slide in enumerate(slides):
            if not isinstance(slide, dict):
                continue
            user = _user_chart_from_slide(slide)
            if not user:
                continue
            out[idx] = user
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "context": "explicit_inline_chart",
                    "raw": slide.get("chart"),
                    "spec": user,
                    "status": "created",
                }
            )
            print(f"[slide_charts] slide {idx} chart: explicit inline {user['chart_type']} {len(user['labels'])} point(s)")
        if task_id:
            _write_debug_json(task_id, debug_records)
            _write_quality_report(task_id, debug_records)
        return out

    skip: Set[int] = set(table_indices or ())

    out: Dict[int, Dict[str, Any]] = {}
    debug_records: list[Dict[str, Any]] = []
    assigned_raw: Set[int] = set()

    explicit_requests = _explicit_chart_requests(raw_content, len(slides))
    for idx, spec in explicit_requests.items():
        # Explicit user data is stronger evidence than a generated visual
        # plan or a table inferred by another quality pass.
        out[idx] = spec
        assigned_raw.add(idx)
        debug_records.append(
            {
                "slide_index": idx,
                "title": str((slides[idx] or {}).get("title") or ""),
                "context": "explicit_slide_chart_request",
                "spec": spec,
                "status": "created",
            }
        )
        print(f"[slide_charts] slide {idx} chart: explicit {spec['chart_type']} {len(spec['labels'])} point(s)")

    raw_candidates = _raw_chart_candidates(raw_content)
    if raw_candidates:
        used_slides: Set[int] = set(assigned_raw)
        for cand_idx, candidate in enumerate(raw_candidates):
            best_idx = -1
            best_score = 0
            for idx, slide in enumerate(slides):
                if idx in used_slides or idx in skip or not isinstance(slide, dict):
                    continue
                planned_visual = str(
                    (visual_plan or {}).get(idx)
                    or (visual_plan or {}).get(str(idx))
                    or ""
                ).strip().lower()
                if planned_visual and planned_visual != "chart":
                    continue
                score = _slide_match_score(slide, candidate)
                if score > best_score:
                    best_score = score
                    best_idx = idx
            if best_idx < 0 or best_score < 1:
                debug_records.append(
                    {
                        "slide_index": None,
                        "title": str(candidate.get("heading") or ""),
                        "context": candidate.get("context"),
                        "raw": candidate,
                        "spec": candidate.get("spec"),
                        "status": "unmatched",
                    }
                )
                continue
            spec = candidate.get("spec")
            evidence_text = " ".join([
                str(candidate.get("heading") or ""),
                str(candidate.get("context") or ""),
                _slide_context(slides[best_idx], max_chars=1200),
                raw_content[:4000],
            ])
            if not isinstance(spec, dict) or not _chart_spec_has_text_evidence(spec, evidence_text):
                debug_records.append(
                    {
                        "slide_index": best_idx,
                        "title": str((slides[best_idx] or {}).get("title") or candidate.get("heading") or ""),
                        "context": candidate.get("context"),
                        "raw": candidate,
                        "spec": spec,
                        "status": "no_text_evidence",
                        "match_score": best_score,
                    }
                )
                continue
            out[best_idx] = spec
            assigned_raw.add(best_idx)
            used_slides.add(best_idx)
            debug_records.append(
                {
                    "slide_index": best_idx,
                    "title": str((slides[best_idx] or {}).get("title") or candidate.get("heading") or ""),
                    "context": candidate.get("context"),
                    "raw": candidate,
                    "spec": spec,
                    "status": "created",
                    "match_score": best_score,
                }
            )
            print(f"[slide_charts] slide {best_idx} chart: raw {spec['chart_type']} {len(spec['labels'])} point(s)")

    for idx, slide in enumerate(slides):
        if should_stop is not None and await should_stop():
            break
        if not isinstance(slide, dict):
            continue
        if idx in assigned_raw:
            continue

        user = _user_chart_from_slide(slide)
        if user:
            out[idx] = user
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "context": "user_json",
                    "raw": slide.get("chart"),
                    "spec": user,
                    "status": "created",
                }
            )
            print(
                f"[slide_charts] slide {idx} chart: user {user['chart_type']} "
                f"{len(user['labels'])} cat, {len(user.get('series') or [])} series"
            )
            continue

        inline_table_chart = _chart_from_inline_table(slide)
        if inline_table_chart:
            inline_table_chart = _retyped(inline_table_chart, _slide_context(slide, max_chars=1200))
            out[idx] = inline_table_chart
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "context": "chart_intended_inline_table",
                    "raw": slide.get("table"),
                    "spec": inline_table_chart,
                    "status": "created",
                }
            )
            print(
                f"[slide_charts] slide {idx} chart: converted inline table "
                f"to {inline_table_chart['chart_type']} with {len(inline_table_chart['labels'])} point(s)"
            )
            continue

        planned_visual = str((visual_plan or {}).get(idx) or "").strip().lower()
        if planned_visual and planned_visual != "chart":
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "context": "visual_plan",
                    "status": f"skipped_planned_{planned_visual}",
                }
            )
            continue

        markdown_chart = _chart_from_markdown_table(slide)
        if markdown_chart and (idx not in skip or chart_intent_from_slide(slide, slide_spec=slide)):
            markdown_chart = _retyped(markdown_chart, _slide_context(slide, max_chars=1200))
            out[idx] = markdown_chart
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "context": "markdown_table",
                    "raw": _parse_markdown_table(slide),
                    "spec": markdown_chart,
                    "status": "created",
                }
            )
            print(
                f"[slide_charts] slide {idx} chart: markdown {markdown_chart['chart_type']} "
                f"{len(markdown_chart['labels'])} point(s)"
            )
            continue

        if idx in skip:
            continue
        # A malformed or unmatched raw candidate elsewhere must not disable
        # this slide's own pair/LLM fallback. assigned_raw already prevents
        # duplicate extraction for candidates that were successfully mapped.

        pair_chart = _pair_chart_from_lines(
            str(slide.get("title") or ""),
            [str(x) for x in (slide.get("bullets") or slide.get("content") or [])]
            if not isinstance(slide.get("bullets") or slide.get("content") or [], str)
            else str(slide.get("bullets") or slide.get("content") or "").splitlines(),
            chart_intent_from_slide(slide, slide_spec=slide) or "bar",
        )
        if pair_chart:
            pair_chart = _retyped(pair_chart, _slide_context(slide, max_chars=1200))
            out[idx] = pair_chart
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "context": "pair_lines",
                    "raw": _slide_context(slide),
                    "spec": pair_chart,
                    "status": "created",
                }
            )
            print(
                f"[slide_charts] slide {idx} chart: pairs {pair_chart['chart_type']} "
                f"{len(pair_chart['labels'])} point(s)"
            )
            continue

        if not hasattr(content_extractor, "extract_chart_spec"):
            continue
        context = _slide_context(slide)
        if not _has_comparable_numeric_evidence(" ".join([context, raw_content[:1200]])):
            continue
        raw = await content_extractor.extract_chart_spec(
            {"context": context, "slide": slide}
        )
        spec = normalize_chart_spec(raw)
        if spec and not _chart_spec_has_text_evidence(spec, " ".join([context, raw_content[:4000]])):
            spec = None
        debug_record: Dict[str, Any] = {
            "slide_index": idx,
            "title": str(slide.get("title") or ""),
            "context": context,
            "raw": raw,
            "spec": spec,
            "status": "created" if spec else "invalid_or_empty",
        }
        debug_records.append(debug_record)
        if spec:
            out[idx] = spec
            print(
                f"[slide_charts] slide {idx} chart: "
                f"{spec['chart_type']} {len(spec['labels'])} point(s)"
            )
    for idx in list(out):
        if idx in explicit_requests:
            continue
        planned_visual = str(
            (visual_plan or {}).get(idx)
            or (visual_plan or {}).get(str(idx))
            or ""
        ).strip().lower()
        if planned_visual and planned_visual != "chart":
            out.pop(idx, None)

    for idx in [i for i, spec in out.items() if not _has_distinct_labels(spec)]:
        out.pop(idx)
        debug_records.append({"slide_index": idx, "context": "labels", "status": "repeated_labels"})
        print(f"[slide_charts] slide {idx} chart dropped: its category labels repeat")
    out, debug_records = await review_visual_data_specs(
        content_extractor,
        structured,
        out,
        debug_records,
        kind="chart",
        raw_content=raw_content,
    )
    out, debug_records = await _rescue_planned_charts_with_ai(
        content_extractor, structured, out, debug_records,
        skip=skip, raw_content=raw_content, visual_plan=visual_plan,
    )
    if values_from_source:
        for idx in [i for i, spec in out.items() if not chart_values_in_source(spec, raw_content)]:
            spec = out.pop(idx)
            debug_records.append({
                "slide_index": idx,
                "title": str((slides[idx] or {}).get("title") or "") if 0 <= idx < len(slides) else "",
                "context": "source_values",
                "spec": spec,
                "status": "values_not_in_source",
            })
            print(f"[slide_charts] slide {idx} chart dropped: its values are not in the user's request or source")
    if task_id:
        _write_debug_json(task_id, debug_records)
        _write_quality_report(task_id, debug_records)
    for idx in out:
        if 0 <= idx < len(slides) and isinstance(slides[idx], dict):
            drop_charted_series_bullets(slides[idx])
    wish = str(getattr(content_extractor, "_user_instruction", "") or raw_content or "")
    if out and wish.strip():
        # Người dùng nói không muốn biểu đồ thì bỏ, dù chữ của họ có đủ số liệu để vẽ.
        for idx in await read_slides_without_chart(content_extractor, wish, len(slides)):
            if out.pop(idx, None) is not None:
                print(f"[slide_charts] slide {idx} chart removed: the user asked for no chart there")
    return out
