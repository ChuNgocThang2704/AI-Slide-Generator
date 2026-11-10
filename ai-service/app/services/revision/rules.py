"""Công cụ nhỏ cho việc sửa bài. Việc hiểu lời nhắn (slide nào, thêm hay xoá, đổi hình gì, dịch sang đâu) do AI
làm ở revision/intent.py; ở đây không đoán ý bằng từ khoá, chỉ có:
  - đọc các trường slide mà form gửi lên thẳng;
  - cắt phần lời nhắn nói riêng về một slide (để làm mô tả ảnh);
  - đổi loại biểu đồ trong đặc tả và đổi slide nội bộ sang dòng của kết quả JSON.
"""
import json
import re
import unicodedata
from typing import Any, Dict, List, Optional

from services.quality.slide_text import plain_slide_text


def fold_revision_text(text: str) -> str:
    """Bỏ dấu, đổi đ thành d, viết thường để so khớp lời nhắn."""
    folded = unicodedata.normalize("NFD", str(text or "").lower())
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")
    return folded.replace("đ", "d").replace("Ä‘", "d")


def explicit_slide_instruction_from_prompt(text: str, slide_index: int) -> str:
    """Lấy phần lời nhắn nói riêng về một slide cụ thể."""
    marker_re = re.compile(
        r"\b(?:slide|trang)\s*(?:(?:số|so|thứ|thu)\s*)?(?:#\s*)?(\d+)\b",
        flags=re.IGNORECASE,
    )
    markers = list(marker_re.finditer(str(text or "")))
    for pos, marker in enumerate(markers):
        if int(marker.group(1)) - 1 != int(slide_index):
            continue
        end = markers[pos + 1].start() if pos + 1 < len(markers) else len(str(text or ""))
        return str(text or "")[marker.start():end].strip()
    return ""


def apply_explicit_chart_type_targets(chart_specs: Optional[dict], targets: Dict[int, str]) -> None:
    """Đổi loại biểu đồ của các slide theo yêu cầu rõ trong lời nhắn."""
    if not chart_specs or not targets:
        return
    for idx, chart_type in targets.items():
        spec = chart_specs.get(idx)
        if isinstance(spec, dict) and chart_type:
            spec["chart_type"] = chart_type
            spec["type"] = chart_type


def parse_revision_target_indices(
    *,
    slide_index: Optional[int] = None,
    slide_number: Optional[int] = None,
    target_slide_indices: Optional[str] = None,
    target_slide_numbers: Optional[str] = None,
    slide_count: int,
) -> List[int]:
    """Các slide (đánh số từ 0) mà form gửi lên thẳng trong các trường slide_index, slide_number,
    target_slide_indices, target_slide_numbers. Slide mà lời nhắn nhắc tới do AI đọc (revision/intent.py)."""
    targets = set()

    def add_index(value: Any, *, one_based: bool):
        """Thêm một số slide vào danh sách (đổi từ số đếm từ 1 nếu cần)."""
        try:
            n = int(value)
        except Exception:
            return
        idx = n - 1 if one_based else n
        if 0 <= idx < slide_count:
            targets.add(idx)

    def add_many(raw: Optional[str], *, one_based: bool):
        """Thêm nhiều slide từ chuỗi như "2-4, 7"."""
        if not raw:
            return
        text = str(raw).strip()
        if not text:
            return
        try:
            data = json.loads(text)
            if isinstance(data, list):
                for item in data:
                    add_index(item, one_based=one_based)
                return
            add_index(data, one_based=one_based)
            return
        except Exception:
            pass
        for part in re.split(r"[,;\s]+", text):
            if part.strip():
                add_index(part.strip(), one_based=one_based)

    add_index(slide_index, one_based=False)
    add_index(slide_number, one_based=True)
    add_many(target_slide_indices, one_based=False)
    add_many(target_slide_numbers, one_based=True)
    return sorted(targets)


def internal_slide_to_spec_row(idx: int, slide: Dict[str, Any]) -> Dict[str, Any]:
    """Đổi một slide nội bộ thành dòng của kết quả JSON trả về."""
    row: Dict[str, Any] = {
        "slide_id": str(slide.get("slide_id") or f"slide-{idx + 1:03d}"),
        "index": idx,
        "title": plain_slide_text(slide.get("title") or f"Slide {idx + 1}"),
        "bullets": [
            plain_slide_text(x)
            for x in (slide.get("bullets") or [])
            if plain_slide_text(x)
        ],
        "notes": plain_slide_text(slide.get("notes") or ""),
        "chart": slide.get("chart") if isinstance(slide.get("chart"), dict) else None,
        "table": slide.get("table") if isinstance(slide.get("table"), dict) else None,
        "image": None,
        "layout": str(slide.get("layout") or "text_only"),
        "primary_visual": None,
        "likely_multi_pptx_slides": bool(slide.get("likely_multi_pptx_slides")),
    }
    if slide.get("image_url"):
        row["image"] = {
            "url": str(slide.get("image_url")),
            "path": str(slide.get("image_url")),
            "mime": "image/jpeg",
        }
    if row["table"]:
        row["layout"] = "text_table"
        row["primary_visual"] = "table"
    elif row["chart"]:
        row["layout"] = "text_chart"
        row["primary_visual"] = "chart"
    elif row["image"]:
        row["layout"] = "text_image"
        row["primary_visual"] = "image"
    return row
