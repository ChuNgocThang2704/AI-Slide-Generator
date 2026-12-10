"""Request và response của tính năng kịch bản thuyết trình (/api/lecture-script/*)."""
from typing import Any, Dict, List, Optional

from fastapi import Form
from pydantic import BaseModel, Field


class ScriptRow(BaseModel):
    """Một dòng kịch bản: cảnh, slide tương ứng, lời thoại, ghi chú và bản dịch (`alt`)."""
    scene: str = ""
    slide: Optional[int] = None
    script: str = ""
    note: str = ""
    alt: str = ""         # the same lines in the other language (the translation), paragraph for paragraph
    en: str = ""          # where `alt` was kept before it could be Vietnamese too; still read from saved sets


class TranslateRequest(BaseModel):
    """Yêu cầu dịch lời thoại của từng dòng sang ngôn ngữ còn lại."""
    scripts: List[str] = Field(default_factory=list)   # scripts to translate, one per row
    target: str = "en"                                 # the language to translate into: "en" or "vi"
    title: str = ""                                    # the talk, as context
    note: str = ""                                     # what the user asked for when the script was written (how the speaker talks)
    mode: str = "lecture"                              # the kind of deck; scripts saved before it existed are lectures


class ReviseRequest(BaseModel):
    """Yêu cầu viết lại kịch bản đang xem theo lời nhắn: nội dung slide, các dòng hiện có và lời nhắn."""
    slides: List[Dict[str, Any]] = Field(default_factory=list)
    rows: List[ScriptRow] = Field(default_factory=list)
    prompt: str = ""
    filename: str = ""
    mode: str = "lecture"     # the kind of deck; scripts saved before it existed are lectures


class ExportSheet(BaseModel):
    """Một trang tính trong file Excel kịch bản: tiêu đề, tên trang, ngôn ngữ của lời thoại và các dòng."""
    title: str = ""
    sheet: str = ""
    language: str = "vi"      # the language of `script`; `alt` is the other one
    duration_minutes: Optional[int] = None
    rows: List[ScriptRow] = Field(default_factory=list)


class ExportRequest(ExportSheet):
    # Several scripts in one workbook, a sheet each; when empty the request itself is the one sheet.
    """Yêu cầu xuất Excel: một trang tính, hoặc nhiều trang qua `sheets` (mỗi kịch bản một trang)."""
    sheets: List[ExportSheet] = Field(default_factory=list)


class ScriptGenerateRequest(BaseModel):
    """Yêu cầu viết kịch bản cho bộ slide tải lên (file là tham số riêng của route); các cờ là bool (form gửi "true"/"false")."""

    prompt: str = ""
    first_video: bool = False
    figures: bool = True

    @classmethod
    def as_form(
        cls, prompt: str = Form(""), first_video: bool = Form(False), figures: bool = Form(True),
    ) -> "ScriptGenerateRequest":
        """Đọc các ô form của request."""
        return cls(prompt=prompt, first_video=first_video, figures=figures)


class ExportPptxRequest(BaseModel):
    """Yêu cầu ghi lời thoại vào ghi chú của file PPTX (file là tham số riêng của route); `rows` là JSON các dòng."""

    rows: str
    language: str = "vi"
    subtitles: bool = False

    @classmethod
    def as_form(
        cls, rows: str = Form(...), language: str = Form("vi"), subtitles: bool = Form(False),
    ) -> "ExportPptxRequest":
        """Đọc các ô form của request."""
        return cls(rows=rows, language=language, subtitles=subtitles)


class ScriptTaskStarted(BaseModel):
    """Việc viết, viết lại hoặc dịch kịch bản đã bắt đầu ở nền; hỏi tiến độ ở /api/status/{task_id}."""

    task_id: str
    slide_count: Optional[int] = None
