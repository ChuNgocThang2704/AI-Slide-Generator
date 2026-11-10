"""Request và response của tính năng kịch bản giảng (/api/lecture-script/*)."""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ScriptRow(BaseModel):
    scene: str = ""
    slide: Optional[int] = None
    script: str = ""
    note: str = ""
    alt: str = ""         # the same lines in the other language (the subtitles), paragraph for paragraph
    en: str = ""          # where `alt` was kept before it could be Vietnamese too; still read from saved sets


class TranslateRequest(BaseModel):
    scripts: List[str] = Field(default_factory=list)   # scripts to translate, one per row
    target: str = "en"                                 # the language to translate into: "en" or "vi"
    title: str = ""                                    # the lecture, as context
    note: str = ""                                     # what the user asked for when the script was written (how the lecturer speaks)


class ReviseRequest(BaseModel):
    slides: List[Dict[str, Any]] = Field(default_factory=list)
    rows: List[ScriptRow] = Field(default_factory=list)
    prompt: str = ""
    filename: str = ""


class ExportSheet(BaseModel):
    title: str = ""
    sheet: str = ""
    language: str = "vi"      # the language of `script`; `alt` is the other one
    duration_minutes: Optional[int] = None
    rows: List[ScriptRow] = Field(default_factory=list)


class ExportRequest(ExportSheet):
    # Several scripts in one workbook, a sheet each; when empty the request itself is the one sheet.
    sheets: List[ExportSheet] = Field(default_factory=list)


class ScriptTaskStarted(BaseModel):
    """Việc viết, viết lại hoặc dịch kịch bản đã bắt đầu ở nền; hỏi tiến độ ở /api/status/{task_id}."""

    task_id: str
    slide_count: Optional[int] = None
