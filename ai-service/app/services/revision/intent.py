"""Ý nghĩa có cấu trúc của một lời nhắn sửa bài, do bộ lập kế hoạch sửa bài (AI) đọc ra.

Luật từ khoá chỉ nhận ra những cách nói đã liệt kê nên không được dùng. Bộ lập kế hoạch vốn đã đọc lời nhắn để
chọn phạm vi sửa, nên cũng được hỏi luôn các thao tác cụ thể: thêm bao nhiêu slide và ở đâu, xoá slide nào, tiêu
đề mới, hình ảnh, lời nhắn nói về slide nào hoặc phải giữ nguyên slide nào, số slide mới, ngôn ngữ cần dịch sang.

`read_revision_request` là nơi duy nhất đọc lời nhắn sửa bài, và chỉ AI đọc: kết quả được dùng nguyên như vậy, kể
cả các trường để trống (nghĩa là "không yêu cầu"). Khi AI không trả lời được thì không đoán từ từ khoá; lần sửa bị
từ chối kèm lời báo thử lại.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from services.llm.json_utils import llm_flag

PLANNER_INTENT_RULES = (
    "Also read the concrete operations out of the request and return them under \"intent\" (use null, 0 or an "
    "empty list for whatever the request does not ask for; never guess):\n"
    "- add_slides: {\"count\": number of NEW slides to add, \"after_slide\": the slide number they come after, "
    "0 for the very beginning, null when no position is given}.\n"
    "- delete_slides: slide numbers to remove.\n"
    "- titles: [{\"slide\": number, \"title\": the exact new title text the user gave}]. Only when the user "
    "dictates the title text itself.\n"
    "- visuals: [{\"slide\": number, \"visual\": \"table\"|\"chart\"|\"image\"|\"none\", \"chart_type\": "
    "\"bar\"|\"line\"|\"pie\"|null, \"keep_text\": true when the user wants the table/chart ADDED to the slide's "
    "existing content, false when the slide should be turned into / replaced by it}]. \"none\" removes the slide's "
    "visual. Use the selected slide when the request says 'this slide'.\n"
    "- edit_slides: numbers of the existing slides the request asks to change, whether named by number, by "
    "position ('the last slide') or as 'this slide' (then the selected slide). Empty when it asks to change the "
    "whole deck or names no slide.\n"
    "- keep_slides: numbers of slides the request says to leave unchanged.\n"
    "- total_slides: how many slides the WHOLE deck should have after the edit, when the user states the "
    "deck's final size ('shorten the deck to 8 slides') or says how many slides to drop without naming which "
    "(then the current number of slides minus that number); null for 'edit 2 slides', 'add 2 slides' or when "
    "they name the slides to remove (delete_slides covers those).\n"
    "- language: \"vi\" or \"en\" when the request asks to translate the deck or slides into that language, else null.\n"
    "- translate_only: true when translating is the ONLY thing the request asks for (no shortening, rewriting, "
    "adding or removing anything), else false.\n"
    "- bullet_count: the exact number of bullets requested for the target slides, else null.\n"
    "- removes_content: true when the request asks to take content out or make the slides shorter, else false.\n"
)

PLANNER_INTENT_SHAPE = (
    ",\"intent\":{\"add_slides\":{\"count\":0,\"after_slide\":null},\"delete_slides\":[],\"titles\":[],"
    "\"visuals\":[{\"slide\":number,\"visual\":\"table|chart|image|none\",\"chart_type\":\"bar|line|pie|null\",\"keep_text\":false}],\"edit_slides\":[],\"keep_slides\":[],\"total_slides\":null,\"language\":null,"
    "\"translate_only\":false,\"bullet_count\":null,\"removes_content\":false}"
)

_CHART_TYPES = {"bar", "line", "pie"}
# The model names the kind in its own words ("column" for "biểu đồ cột"); unknown, the requested change was lost.
_CHART_ALIASES = {"column": "bar", "columns": "bar", "bar_chart": "bar", "histogram": "bar", "area": "line",
                  "line_chart": "line", "donut": "pie", "doughnut": "pie", "pie_chart": "pie"}
_VISUALS = {"table", "chart", "image", "none"}
_MAX_TOTAL_SLIDES = 60


@dataclass
class RevisionIntent:
    """Ý định sửa bài mà AI đọc được từ lời nhắn: thêm, xoá, đổi tiêu đề, đổi hình, sửa hay giữ nguyên slide nào (chỉ số tính từ 0)."""
    add_count: int = 0
    add_after: Optional[int] = None          # slide number the new slides follow; 0 = at the start
    delete: List[int] = field(default_factory=list)          # zero-based
    titles: Dict[int, str] = field(default_factory=dict)     # zero-based -> title
    visuals: Dict[int, str] = field(default_factory=dict)    # zero-based -> "table" | "chart"
    chart_types: Dict[int, str] = field(default_factory=dict)
    keep_text: Dict[int, bool] = field(default_factory=dict)
    edit: List[int] = field(default_factory=list)             # zero-based: slides the request asks to change
    keep: List[int] = field(default_factory=list)             # zero-based: slides to leave unchanged
    total_slides: Optional[int] = None       # the deck's size after the edit, when the user states it
    language: Optional[str] = None
    translate_only: Optional[bool] = None    # None: the planner did not say
    bullet_count: Optional[int] = None
    removes_content: bool = False

    def to_dict(self) -> Dict[str, Any]:
        """Đổi thành dict."""
        return {
            "add_count": self.add_count, "add_after": self.add_after, "delete": self.delete,
            "titles": self.titles, "visuals": self.visuals, "chart_types": self.chart_types,
            "keep_text": self.keep_text, "edit": self.edit, "keep": self.keep, "total_slides": self.total_slides,
            "language": self.language, "bullet_count": self.bullet_count,
            "removes_content": self.removes_content,
        }


def _int(value: Any) -> Optional[int]:
    """Đổi giá trị thành số nguyên; đúng/sai hay giá trị lạ thì trả None."""
    try:
        if isinstance(value, bool):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _slide_numbers(values: Any, slide_count: int) -> List[int]:
    """Đọc danh sách số slide (đánh số từ 1) thành vị trí (từ 0), bỏ số ngoài bài và số trùng."""
    found: List[int] = []
    for value in values if isinstance(values, list) else []:
        number = _int(value)
        if number and 1 <= number <= slide_count and number - 1 not in found:
            found.append(number - 1)
    return sorted(found)


def parse_intent(raw: Any, slide_count: int) -> RevisionIntent:
    """Đọc phần "ý định" mà AI lập kế hoạch sửa trả về (thêm, xoá, đổi tiêu đề, đổi hình, ngôn ngữ...); phần sai dạng bị bỏ."""
    intent = RevisionIntent()
    if not isinstance(raw, dict) or slide_count <= 0:
        return intent

    add = raw.get("add_slides")
    if isinstance(add, dict):
        count = _int(add.get("count"))
        if count and 0 < count <= 10:
            intent.add_count = count
            after = _int(add.get("after_slide"))
            if after is not None and 0 <= after <= slide_count:
                intent.add_after = after

    for value in raw.get("delete_slides") or []:
        number = _int(value)
        if number and 1 <= number <= slide_count and number - 1 not in intent.delete:
            intent.delete.append(number - 1)
    intent.delete.sort()
    if len(intent.delete) >= slide_count:   # never plan to delete the whole deck
        intent.delete = []

    final_count = slide_count + intent.add_count
    for item in raw.get("titles") or []:
        if not isinstance(item, dict):
            continue
        number = _int(item.get("slide"))
        title = " ".join(str(item.get("title") or "").split()).strip(" \"'“”")
        if number and 1 <= number <= slide_count and 2 <= len(title) <= 160:
            intent.titles[number - 1] = title

    for item in raw.get("visuals") or []:
        if not isinstance(item, dict):
            continue
        number = _int(item.get("slide"))
        visual = str(item.get("visual") or "").strip().lower()
        if not number or not 1 <= number <= final_count or visual not in _VISUALS:
            continue
        intent.visuals[number - 1] = visual
        chart_type = str(item.get("chart_type") or "").strip().lower().replace(" ", "_").replace("-", "_")
        chart_type = _CHART_ALIASES.get(chart_type, chart_type)
        if visual == "chart" and chart_type in _CHART_TYPES:
            intent.chart_types[number - 1] = chart_type
        intent.keep_text[number - 1] = bool(item.get("keep_text"))

    intent.keep = _slide_numbers(raw.get("keep_slides"), slide_count)
    intent.edit = [index for index in _slide_numbers(raw.get("edit_slides"), slide_count) if index not in intent.keep]
    total = _int(raw.get("total_slides"))
    if total and 2 <= total <= _MAX_TOTAL_SLIDES and total != slide_count and not intent.add_count and not intent.delete:
        intent.total_slides = total

    language = str(raw.get("language") or "").strip().lower()
    if language in {"vi", "en"}:
        intent.language = language
        if isinstance(raw.get("translate_only"), bool):
            intent.translate_only = raw["translate_only"]

    bullets = _int(raw.get("bullet_count"))
    if bullets and 1 <= bullets <= 10:
        intent.bullet_count = bullets
    intent.removes_content = llm_flag(raw.get("removes_content")) is True
    return intent


def read_revision_request(
    raw: Any,
    *,
    planner_succeeded: bool,
    slide_count: int,
    context_slide_number: Optional[int] = None,
) -> RevisionIntent:
    """Đọc lời nhắn sửa bài một lần, cho mọi bước sau dùng chung.

    Chỉ AI đọc lời nhắn: đọc được (`planner_succeeded`) thì dùng nguyên cách AI hiểu, kể cả chỗ AI để trống (nghĩa là
    người dùng không nhờ). AI lỗi thì không đoán ý bằng từ khoá: chỉ còn slide đang mở trong trình sửa (nếu có) là
    phạm vi sửa, và nơi gọi báo người dùng thử lại khi không có phạm vi nào.
    """
    if planner_succeeded:
        return parse_intent(raw, slide_count)
    intent = RevisionIntent()
    if context_slide_number and 1 <= context_slide_number <= slide_count:
        intent.edit = [context_slide_number - 1]
    return intent


def added_indices(intent: RevisionIntent, old_count: int, new_count: int) -> Optional[List[int]]:
    """Vị trí (từ 0) của các slide mới khi AI đã nêu chỗ chèn; không nêu thì trả None."""
    if intent.add_count <= 0 or intent.add_after is None or new_count <= old_count:
        return None
    count = min(intent.add_count, new_count - old_count)
    start = max(0, min(intent.add_after, new_count - count))
    return list(range(start, start + count))
