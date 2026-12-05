"""Endpoint kịch bản thuyết trình cho một bộ slide người dùng tải lên: viết kịch bản, viết lại theo lời nhắn, dịch lời
thoại, xuất ra Excel hoặc ghi vào phần ghi chú của chính file PPTX.

Đây là tính năng riêng: đọc một bộ slide có sẵn, không đi qua quy trình tạo bài. Việc viết và dịch chạy ở nền
(services/lecture_script/jobs.py); tiến độ hỏi ở /api/status/{task_id}.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from urllib.parse import quote
from typing import Any, Dict, Optional

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile
from fastapi.responses import Response

from api.deps import ExtractorFactoryDep, QueueDep
from core.errors import AppError, ErrorCode
from schemas.response import ApiResponse, ok
from schemas.lecture_script import (
    ExportPptxRequest, ExportRequest, ExportSheet, ReviseRequest, ScriptGenerateRequest, ScriptRow, ScriptTaskStarted,
    TranslateRequest,
)
from services.lecture_script.jobs import run_translate, run_write_script
from services.lecture_script.writer import (
    MAX_SLIDES, estimated_minutes, read_deck, tidy_script, word_count,
)
from services.lecture_script.pptx_export import write_script_into_deck
from services.lecture_script.xlsx_export import build_workbook_of

router = APIRouter(prefix="/api/lecture-script", tags=["lecture-script"])

_MAX_FILE_BYTES = 80 * 1024 * 1024


@router.post("/generate", response_model=ApiResponse[ScriptTaskStarted], response_model_exclude_none=True)
async def generate(
    background_tasks: BackgroundTasks, queue: QueueDep, new_extractor: ExtractorFactoryDep,
    form: Annotated[ScriptGenerateRequest, Depends(ScriptGenerateRequest.as_form)], file: UploadFile = File(...),
):
    """Đọc bộ slide người dùng tải lên rồi bắt đầu viết kịch bản; hỏi tiến độ ở /api/status/{task_id}."""
    data = await file.read()
    if not data:
        raise AppError(ErrorCode.EMPTY_FILE)
    if len(data) > _MAX_FILE_BYTES:
        raise AppError(ErrorCode.FILE_TOO_LARGE, "File quá lớn (tối đa 80MB).")
    try:
        slides = await asyncio.to_thread(read_deck, data, file.filename or "")
    except ValueError as error:   # read_deck báo lý do bằng tiếng Việt (sai loại file, không có slide, quá nhiều slide)
        raise AppError(ErrorCode.UNREADABLE_FILE, str(error)) from error
    except Exception as error:
        print(f"[lecture_script] cannot read {file.filename!r}: {error!r}")
        raise AppError(ErrorCode.UNREADABLE_FILE, "Không đọc được file. Hãy dùng file .pptx hoặc .pdf không bị khoá.")
    task_id = str(uuid.uuid4())
    await queue.update_task_status(task_id, "processing", progress=3)
    background_tasks.add_task(
        run_write_script, queue, new_extractor, task_id, slides, form.prompt, file.filename or "",
        first_video=str(form.first_video).strip().lower() in {"1", "true", "yes", "on"},
        look_at_figures=str(form.figures).strip().lower() not in {"0", "false", "no", "off"},
    )
    return ok({"task_id": task_id, "slide_count": len(slides)})


@router.post("/translate", response_model=ApiResponse[ScriptTaskStarted], response_model_exclude_none=True)
async def translate(
    request: TranslateRequest, background_tasks: BackgroundTasks, queue: QueueDep, new_extractor: ExtractorFactoryDep,
):
    """Dịch lời thoại sang ngôn ngữ còn lại, từng đoạn khớp từng đoạn của bản gốc."""
    scripts = [str(text or "")[:20000] for text in request.scripts[:200]]
    if not any(text.strip() for text in scripts):
        raise AppError(ErrorCode.MISSING_FIELD, "Chưa có lời thoại để dịch.")
    task_id = str(uuid.uuid4())
    await queue.update_task_status(task_id, "processing", progress=3)
    background_tasks.add_task(
        run_translate, queue, new_extractor, task_id, scripts, request.target,
        request.title[:200], request.note[:1500], request.mode,
    )
    return ok({"task_id": task_id})


@router.post("/revise", response_model=ApiResponse[ScriptTaskStarted], response_model_exclude_none=True)
async def revise(
    request: ReviseRequest, background_tasks: BackgroundTasks, queue: QueueDep, new_extractor: ExtractorFactoryDep,
):
    """Viết lại kịch bản đang xem theo lời nhắn của người dùng."""
    if not request.slides or len(request.slides) > MAX_SLIDES:
        raise AppError(ErrorCode.MISSING_FIELD, "Thiếu nội dung slide của kịch bản.")
    if not request.prompt.strip():
        raise AppError(ErrorCode.MISSING_FIELD, "Hãy mô tả điều bạn muốn chỉnh.")
    slides = [
        {
            "number": int(slide.get("number") or index + 1), "title": str(slide.get("title") or "")[:200],
            "text": str(slide.get("text") or "")[:1400], "notes": str(slide.get("notes") or "")[:600],
            "has_figure": bool(slide.get("has_figure")), "figure": str(slide.get("figure") or "")[:700],
        }
        for index, slide in enumerate(request.slides) if isinstance(slide, dict)
    ]
    task_id = str(uuid.uuid4())
    await queue.update_task_status(task_id, "processing", progress=3)
    background_tasks.add_task(
        run_write_script, queue, new_extractor, task_id, slides, request.prompt, request.filename,
        [row.model_dump() for row in request.rows], mode=request.mode,
    )
    return ok({"task_id": task_id, "slide_count": len(slides)})


def _sheet_payload(sheet: ExportSheet) -> Optional[Dict[str, Any]]:
    """Làm sạch và cắt độ dài một trang tính của kịch bản trước khi xuất Excel; trang trống thì trả None."""
    rows = [
        {"scene": row.scene.strip()[:60], "script": tidy_script(row.script), "note": row.note.strip()[:200], "alt": tidy_script(row.alt or row.en)}
        for row in sheet.rows if row.scene.strip() or row.script.strip()
    ]
    if not rows:
        return None
    return {
        "title": sheet.title.strip()[:200], "sheet": sheet.sheet.strip(),
        "language": "en" if sheet.language == "en" else "vi",
        "duration_minutes": sheet.duration_minutes or estimated_minutes(rows), "rows": rows,
    }


@router.post("/export")
async def export(request: ExportRequest):
    """Xuất các kịch bản đã duyệt thành file .xlsx theo bố cục bảng kịch bản."""
    sheets = [payload for payload in (_sheet_payload(sheet) for sheet in (request.sheets or [request])[:40]) if payload]
    if not sheets:
        raise AppError(ErrorCode.MISSING_FIELD, "Kịch bản trống.")
    data = await asyncio.to_thread(build_workbook_of, sheets)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename=\"kich-ban-thuyet-trinh.xlsx\"",
            "X-Script-Words": str(sum(word_count(row["script"]) for sheet in sheets for row in sheet["rows"])),
        },
    )


@router.post("/export-pptx")
async def export_pptx(
    form: Annotated[ExportPptxRequest, Depends(ExportPptxRequest.as_form)], file: UploadFile = File(...),
):
    """Ghi lời thoại của từng slide vào phần ghi chú của chính file PPTX gốc rồi trả file; chỉ nhận .pptx."""
    name = file.filename or "slides.pptx"
    if not name.lower().endswith(".pptx"):
        raise AppError(ErrorCode.UNSUPPORTED_FILE, "Chỉ ghi được lời thoại vào file .pptx (file PDF không có phần ghi chú).")
    data = await file.read()
    if not data:
        raise AppError(ErrorCode.EMPTY_FILE)
    if len(data) > _MAX_FILE_BYTES:
        raise AppError(ErrorCode.FILE_TOO_LARGE, "File quá lớn (tối đa 80MB).")
    try:
        parsed = json.loads(form.rows)
        script_rows = [ScriptRow(**row).model_dump() for row in parsed if isinstance(row, dict)]
    except Exception:
        raise AppError(ErrorCode.INVALID_REQUEST, "Kịch bản gửi lên không hợp lệ.")
    if not any(row["script"].strip() for row in script_rows):
        raise AppError(ErrorCode.MISSING_FIELD, "Kịch bản trống.")
    try:
        out = await asyncio.to_thread(
            write_script_into_deck, data, script_rows,
            language="en" if form.language == "en" else "vi",
            with_subtitles=str(form.subtitles).strip().lower() in {"1", "true", "yes", "on"},
        )
    except AppError:              # DeckMismatch: kịch bản trỏ tới slide mà file không có
        raise
    except Exception as error:
        print(f"[lecture_script] cannot write notes into {name!r}: {error!r}")
        raise AppError(ErrorCode.UNREADABLE_FILE, "Không mở được file. Hãy dùng file .pptx không bị khoá.")
    stem = name[:-5]
    return Response(
        content=out,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f"attachment; filename=\"slides-loi-thoai.pptx\"; filename*=UTF-8''{quote(stem + ' - lời thoại.pptx')}"},
    )

