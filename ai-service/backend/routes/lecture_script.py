"""Lecture script for an uploaded deck: write it, rewrite it on request, export it to Excel
or into the deck's own speaker notes.

A feature of its own: it reads a finished deck and never goes through slide generation.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from urllib.parse import quote
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

import routes.api as core
from services.lecture_script import (
    MAX_SLIDES, estimated_minutes, read_deck, tidy_script, translate_scripts, word_count, write_script,
)
from services.lecture_script_pptx import DeckMismatch, write_script_into_deck
from services.lecture_script_xlsx import build_workbook_of

router = APIRouter(prefix="/api/lecture-script")

_MAX_FILE_BYTES = 80 * 1024 * 1024
_running: set = set()   # keeps the background tasks referenced until they finish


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


def _start(
    task_id: str, slides: List[Dict[str, Any]], prompt: str, filename: str, previous_rows=None, first_video: bool = False,
    look_at_figures: bool = True,
) -> None:
    async def run() -> None:
        queue = core.redis_queue

        async def progress(value: int) -> None:
            await queue.update_task_status(task_id, "processing", progress=value)

        try:
            await progress(8)
            extractor = core._new_task_content_extractor(task_id)
            script = await write_script(
                extractor, slides, prompt=prompt, filename=filename,
                previous_rows=previous_rows, on_progress=progress, first_video=first_video,
                look_at_figures=look_at_figures,
            )
            await queue.update_task_status(task_id, "completed", progress=100, result={"script": script, "slides": slides})
        except Exception as error:
            print(f"[lecture_script] task {task_id} failed: {error!r}")
            message = str(error) if isinstance(error, (RuntimeError, ValueError)) else "Không tạo được kịch bản. Hãy thử lại."
            await queue.update_task_status(task_id, "error", progress=0, result={"message": message})

    task = asyncio.create_task(run())
    _running.add(task)
    task.add_done_callback(_running.discard)


@router.post("/generate")
async def generate(
    file: UploadFile = File(...), prompt: str = Form(""), first_video: str = Form("false"), figures: str = Form("true"),
):
    """Read the deck and start writing its script; poll /api/status/{task_id} for the result."""
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="File rỗng")
    if len(data) > _MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="File quá lớn (tối đa 80MB)")
    try:
        slides = await asyncio.to_thread(read_deck, data, file.filename or "")
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        print(f"[lecture_script] cannot read {file.filename!r}: {error!r}")
        raise HTTPException(status_code=400, detail="Không đọc được file. Hãy dùng file .pptx hoặc .pdf không bị khoá.")
    task_id = str(uuid.uuid4())
    await core.redis_queue.update_task_status(task_id, "processing", progress=3)
    _start(
        task_id, slides, prompt, file.filename or "",
        first_video=str(first_video).strip().lower() in {"1", "true", "yes", "on"},
        look_at_figures=str(figures).strip().lower() not in {"0", "false", "no", "off"},
    )
    return {"task_id": task_id, "slide_count": len(slides)}


@router.post("/translate")
async def translate(request: TranslateRequest):
    """Subtitle lines in the other language, paragraph for paragraph so the two languages stay side by side."""
    scripts = [str(text or "")[:20000] for text in request.scripts[:200]]
    if not any(text.strip() for text in scripts):
        raise HTTPException(status_code=400, detail="Chưa có lời thoại để dịch")
    task_id = str(uuid.uuid4())
    await core.redis_queue.update_task_status(task_id, "processing", progress=3)

    async def run() -> None:
        queue = core.redis_queue

        async def progress(value: int) -> None:
            await queue.update_task_status(task_id, "processing", progress=value)

        try:
            extractor = core._new_task_content_extractor(task_id)
            result = await translate_scripts(
                extractor, scripts, request.target, title=request.title[:200], note=request.note[:1500], on_progress=progress,
            )
            await queue.update_task_status(task_id, "completed", progress=100, result=result)
        except Exception as error:
            print(f"[lecture_script] translate {task_id} failed: {error!r}")
            await queue.update_task_status(task_id, "error", progress=0, result={"message": "Không dịch được. Hãy thử lại."})

    task = asyncio.create_task(run())
    _running.add(task)
    task.add_done_callback(_running.discard)
    return {"task_id": task_id}


@router.post("/revise")
async def revise(request: ReviseRequest):
    """Rewrite a script the user is looking at so it follows `prompt`."""
    if not request.slides or len(request.slides) > MAX_SLIDES:
        raise HTTPException(status_code=400, detail="Thiếu nội dung slide của kịch bản")
    if not request.prompt.strip():
        raise HTTPException(status_code=400, detail="Hãy mô tả điều bạn muốn chỉnh")
    slides = [
        {
            "number": int(slide.get("number") or index + 1), "title": str(slide.get("title") or "")[:200],
            "text": str(slide.get("text") or "")[:1400], "notes": str(slide.get("notes") or "")[:600],
            "has_figure": bool(slide.get("has_figure")), "figure": str(slide.get("figure") or "")[:700],
        }
        for index, slide in enumerate(request.slides) if isinstance(slide, dict)
    ]
    task_id = str(uuid.uuid4())
    await core.redis_queue.update_task_status(task_id, "processing", progress=3)
    _start(task_id, slides, request.prompt, request.filename, [row.model_dump() for row in request.rows])
    return {"task_id": task_id, "slide_count": len(slides)}


def _sheet_payload(sheet: ExportSheet) -> Optional[Dict[str, Any]]:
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
    """The scripts the user approved, as an .xlsx in the layout of a production script (a sheet each)."""
    sheets = [payload for payload in (_sheet_payload(sheet) for sheet in (request.sheets or [request])[:40]) if payload]
    if not sheets:
        raise HTTPException(status_code=400, detail="Kịch bản trống")
    data = await asyncio.to_thread(build_workbook_of, sheets)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename=\"kich-ban-dung.xlsx\"",
            "X-Script-Words": str(sum(word_count(row["script"]) for sheet in sheets for row in sheet["rows"])),
        },
    )


@router.post("/export-pptx")
async def export_pptx(
    file: UploadFile = File(...), rows: str = Form(...), language: str = Form("vi"), subtitles: str = Form("false"),
):
    """The deck the script was made from, with each slide's lines in its speaker notes.

    `rows` is the script as JSON ([{scene, slide, script, alt}]); `subtitles` adds the other
    language under each slide's lines. Only .pptx: a PDF has no notes to write into."""
    name = file.filename or "slides.pptx"
    if not name.lower().endswith(".pptx"):
        raise HTTPException(status_code=400, detail="Chỉ ghi được lời thoại vào file .pptx (file PDF không có phần ghi chú).")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="File rỗng")
    if len(data) > _MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="File quá lớn (tối đa 80MB)")
    try:
        parsed = json.loads(rows)
        script_rows = [ScriptRow(**row).model_dump() for row in parsed if isinstance(row, dict)]
    except Exception:
        raise HTTPException(status_code=400, detail="Kịch bản gửi lên không hợp lệ")
    if not any(row["script"].strip() for row in script_rows):
        raise HTTPException(status_code=400, detail="Kịch bản trống")
    try:
        out = await asyncio.to_thread(
            write_script_into_deck, data, script_rows,
            language="en" if language == "en" else "vi",
            with_subtitles=str(subtitles).strip().lower() in {"1", "true", "yes", "on"},
        )
    except DeckMismatch as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        print(f"[lecture_script] cannot write notes into {name!r}: {error!r}")
        raise HTTPException(status_code=400, detail="Không mở được file. Hãy dùng file .pptx không bị khoá.")
    stem = name[:-5]
    return Response(
        content=out,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f"attachment; filename=\"slides-loi-thoai.pptx\"; filename*=UTF-8''{quote(stem + ' - lời thoại.pptx')}"},
    )

