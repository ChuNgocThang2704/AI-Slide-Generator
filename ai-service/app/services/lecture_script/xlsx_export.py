"""Xuất kịch bản giảng thành bảng Excel mà đội quay video làm việc theo.

Bố cục theo các file mẫu: một hàng tiêu đề gộp ô, một hàng "Thời lượng dự kiến" gộp ô, rồi bảng ba cột
PHÂN CẢNH / LỜI THOẠI / LƯU Ý DỰNG, chữ Times New Roman, hàng tiêu đề nền xanh đậm.
"""

from __future__ import annotations

import io
import math
import re
from typing import Any, Dict, List

_FONT = "Times New Roman"
_NAVY = "FF003366"
_TITLE_BLUE = "FF000080"
_CHARS_PER_LINE = 92          # what an 80-wide column of 11pt Times New Roman holds
_LINE_POINTS = 15.0


def _row_height(script: str) -> float:
    """Chiều cao hàng Excel vừa đủ cho lời thoại dài ngắn khác nhau."""
    lines = 0
    for paragraph in str(script or "").split("\n"):
        lines += max(1, math.ceil(len(paragraph) / _CHARS_PER_LINE))
    return min(409.0, max(30.0, lines * _LINE_POINTS + 6))


def sheet_name(title: str) -> str:
    """Tên trang tính hợp lệ của Excel (bỏ ký tự cấm, tối đa 31 ký tự)."""
    name = re.sub(r"[\[\]:*?/\\]", " ", str(title or "")).strip()
    return (name or "Kịch bản")[:31]


def build_workbook_of(scripts: List[Dict[str, Any]]) -> bytes:
    """Một file Excel gồm mỗi kịch bản một trang tính, như cách các video của một chương được giữ cùng nhau."""
    from openpyxl import Workbook

    workbook = Workbook()
    workbook.remove(workbook.active)
    used: set = set()
    for script in scripts:
        base = sheet_name(script.get("sheet") or script.get("title") or "Kịch bản")
        name, counter = base, 2
        while name.lower() in used:     # Excel refuses two sheets with one name
            suffix = f" ({counter})"
            name, counter = base[: 31 - len(suffix)] + suffix, counter + 1
        used.add(name.lower())
        _fill_sheet(workbook.create_sheet(title=name), script)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _fill_sheet(sheet, script: Dict[str, Any]) -> None:
    """Điền một trang tính: tiêu đề, các cột (cảnh, lời thoại, ghi chú, phụ đề) và định dạng."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    rows: List[Dict[str, Any]] = [row for row in (script.get("rows") or []) if isinstance(row, dict)]
    # The subtitle lines in the other language sit next to the script; with none, the sheet is the plain
    # three-column template. A Vietnamese deck gets English beside it, an English deck gets Vietnamese.
    english_script = script.get("language") == "en"
    with_subtitles = any(str(row.get("alt") or row.get("en") or "").strip() for row in rows)
    columns = "ABCD" if with_subtitles else "ABC"
    last = columns[-1]
    widths = [25, 80, 80, 35] if with_subtitles else [25, 80, 35]
    for column, width in zip(columns, widths):
        sheet.column_dimensions[column].width = width

    thin = Side(style="thin", color="FF000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    sheet.merge_cells(f"A1:{last}1")
    sheet["A1"] = str(script.get("title") or "Kịch bản bài giảng")
    sheet["A1"].font = Font(name=_FONT, size=14, bold=True, color=_TITLE_BLUE)
    sheet["A1"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    sheet.row_dimensions[1].height = 30

    minutes = script.get("duration_minutes")
    sheet.merge_cells(f"A2:{last}2")
    sheet["A2"] = f"Thời lượng dự kiến: {minutes} phút" if minutes else "Thời lượng dự kiến:  phút"
    sheet["A2"].font = Font(name=_FONT, size=12, bold=True, color="FF333333")
    sheet["A2"].alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[2].height = 24.75
    sheet.row_dimensions[3].height = 9.75

    if not with_subtitles:
        headings = ("PHÂN CẢNH", "LỜI THOẠI", "LƯU Ý DỰNG")
    elif english_script:
        headings = ("PHÂN CẢNH", "LỜI THOẠI (ENGLISH)", "LỜI THOẠI (TIẾNG VIỆT)", "LƯU Ý DỰNG")
    else:
        headings = ("PHÂN CẢNH", "LỜI THOẠI", "LỜI THOẠI (ENGLISH)", "LƯU Ý DỰNG")
    for column, heading in zip(columns, headings):
        cell = sheet[f"{column}4"]
        cell.value = heading
        cell.font = Font(name=_FONT, size=11, bold=True, color="FFFFFFFF")
        cell.fill = PatternFill(fill_type="solid", fgColor=_NAVY)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    sheet.row_dimensions[4].height = 22

    for offset, row in enumerate(rows):
        index = 5 + offset
        scene, script_text, note = str(row.get("scene") or ""), str(row.get("script") or ""), str(row.get("note") or "")
        subtitle = str(row.get("alt") or row.get("en") or "")
        values = (scene, script_text, subtitle, note) if with_subtitles else (scene, script_text, note)
        for column, value in zip(columns, values):
            cell = sheet[f"{column}{index}"]
            cell.value = value or None
            cell.font = Font(name=_FONT, size=11, bold=(column == "A"))
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
        sheet.row_dimensions[index].height = max(_row_height(script_text), _row_height(subtitle))
