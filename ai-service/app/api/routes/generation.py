"""Endpoint tạo bài: nhận yêu cầu (lời nhắn và/hoặc file) và giao task tạo bài; nhận một bài có sẵn từ trình soạn.

Route chỉ làm phần HTTP: đọc form, lưu file tải lên, kiểm tra giới hạn của gói, dựng dữ liệu task rồi giao cho
services/tasks/runner.py. Toàn bộ việc viết bài nằm ở services/tasks/generation_job.py.
Document Service (Java) gọi /api/generate-slide-spec rồi hỏi /api/status/{task_id} để lấy tiến độ và kết quả.
"""
import uuid
from pathlib import Path
from typing import Annotated, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile

from api.deps import ExtractorFactoryDep, FileProcessorDep, QueueDep
from core.config import UPLOAD_DIR
from schemas.common import TaskAccepted
from schemas.generation import AdoptResult, AdoptSlideSpecRequest, GenerateSlideSpecRequest, OutlineRevision
from services.deck.outline_review import approved_outline_for
from services.deck.outline_revision import OutlineTooLong, RevisionLimitReached, revise_outline_task
from services.deck.spec_payload import (
    apply_current_spec,
    build_slide_spec_payload,
    structured_content_from_spec_payload,
)
from services.quality.grounding_policy import sparse_document_slide_cap
from services.source.plan_limits import (
    form_wants_slide_images,
    plan_slide_maximum,
    resolve_plan_image_limit,
    text_asks_for_images,
    validate_generation_instruction,
    validate_plan_limits,
)
from services.tasks.runner import submit_task

router = APIRouter(prefix="/api", tags=["generation"])

_ACCEPTED_FILES = {".docx", ".pdf", ".txt"}


def _flag(value: Optional[str]) -> bool:
    """Đọc một ô bật/tắt của form ("true", "1", "yes", "on")."""
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


@router.post("/generate-slide-spec", response_model=TaskAccepted)
async def generate_slide_spec(
    background_tasks: BackgroundTasks,
    queue: QueueDep,
    file_processor: FileProcessorDep,
    form: Annotated[GenerateSlideSpecRequest, Depends(GenerateSlideSpecRequest.as_form)],
    file: UploadFile = File(None),
):
    """Tạo bài từ một yêu cầu (text) và/hoặc một file, trả về `task_id` ngay; bài được làm ở nền.

    Duyệt dàn ý (deck/outline_review.py): `outline_only=true` chỉ lập dàn ý, kết quả của task là dàn ý để người
    dùng xem. Gửi lại cùng yêu cầu kèm `outline_task_id` (id task lập dàn ý) và `outline` (dàn ý đã sửa, JSON) thì
    bài được viết theo đúng dàn ý đó. Kết quả không có file PPTX: front-end tự dựng và xuất.
    """
    chosen_mode = str(form.mode or "").strip().lower()
    chosen_mode = chosen_mode if chosen_mode in {"lecture", "presentation"} else ""
    outline_only_flag = _flag(form.outline_only)
    task_id = str(uuid.uuid4())
    plan_norm = (form.plan or "pro").strip().lower()

    # Dàn ý người dùng đã duyệt: đọc lại ngay để báo lỗi sớm nếu đã quá hạn hoặc vượt số slide của gói.
    approved_outline: Optional[dict] = None
    if form.outline_task_id and not outline_only_flag:
        try:
            approved_outline = await approved_outline_for(
                queue, form.outline_task_id.strip(), form.outline, max_slides=plan_slide_maximum(plan_norm),
            )
        except LookupError as error:
            raise HTTPException(status_code=410, detail=str(error))
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error))

    # Đọc file tải lên thành văn bản. File PDF được giữ lại để lấy hình trong tài liệu làm ảnh minh hoạ.
    file_content = ""
    source_file_path: Optional[str] = None
    if file:
        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in _ACCEPTED_FILES:
            raise HTTPException(status_code=400, detail="File type not supported")
        file_path = UPLOAD_DIR / f"{task_id}{file_ext}"
        file_path.write_bytes(await file.read())
        file_content = await file_processor.process_file(file_path)
        if file_ext == ".pdf":
            source_file_path = str(file_path)

    # Yêu cầu phải đủ rõ. Có file thì yêu cầu là lời dặn thêm; không có file thì yêu cầu chính là nội dung.
    validated_instruction = validate_generation_instruction(form.text, has_file=bool(file_content))
    user_instruction: Optional[str] = None
    if file_content:
        raw_content = file_content
        user_instruction = validated_instruction
    elif validated_instruction:
        raw_content = validated_instruction
    else:
        raise HTTPException(status_code=400, detail="Provide at least one of: text, file")

    # Giới hạn của gói (số ký tự, số slide); số slide đọc từ lời nhắn trước, không có mới đọc từ nội dung.
    target_slides, _ = validate_plan_limits(
        plan_norm, form.slide_count, raw_content=raw_content, count_detection_content=form.text or raw_content,
    )
    slide_count_notice: Optional[str] = None
    if file_content and target_slides:
        # Tài liệu ít dữ kiện không đủ cho nhiều slide mà không lặp hay bịa thêm: giảm số slide và báo lý do.
        requested = target_slides
        target_slides = sparse_document_slide_cap(raw_content, target_slides)
        if target_slides < requested:
            slide_count_notice = (
                f"Tài liệu nguồn không có đủ dữ kiện để tạo {requested} slide như yêu cầu "
                f"mà không lặp lại hoặc bịa thêm nội dung, nên hệ thống đã tạo {target_slides} slide."
            )
    if approved_outline:
        # Dàn ý đã duyệt quyết định số slide; mọi bước sau khoá bài theo đúng dàn ý đó.
        target_slides = len(approved_outline["plan"]["outline"])
        slide_count_notice = None

    want_images = form_wants_slide_images(form.generate_images) or bool(form.text and text_asks_for_images(form.text))
    task_data = {
        "action": "generate_slide_spec",
        "raw_content": raw_content,
        "user_instruction": user_instruction,
        "content": None,
        "plan": plan_norm,
        "slide_count": target_slides,
        "slide_theme": "modern",
        "generate_images": "true" if want_images else "false",
        "image_limit": resolve_plan_image_limit(plan_norm, target_slides, form.image_limit),
        "source_file_path": source_file_path,
        "source_is_document": bool(file_content),
        "slide_count_notice": slide_count_notice,
        "fast": _flag(form.fast),
        "mode": chosen_mode,
        "outline_only": outline_only_flag,
        "approved_outline": approved_outline,
    }
    where = await submit_task(queue, task_id, task_data, background_tasks.add_task)
    return {
        "task_id": task_id,
        "status": "processing",
        "message": (
            "Processing JSON Spec via Redis worker..." if where == "worker"
            else "Processing JSON Spec asynchronously in BackgroundTasks."
        ),
        "check_status_url": f"/api/status/{task_id}",
    }


@router.post("/adopt-slide-spec", response_model=AdoptResult)
async def adopt_slide_spec(
    queue: QueueDep,
    form: Annotated[AdoptSlideSpecRequest, Depends(AdoptSlideSpecRequest.as_form)],
):
    """Nhận một bài có sẵn (từ trình soạn) và đăng ký thành task đã hoàn thành để các lần sửa sau có điểm bắt đầu; trả về task_id."""
    try:
        adopted = apply_current_spec({"deck": {"title": form.title, "slides": []}}, form.spec)
        structured = structured_content_from_spec_payload(adopted)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    if form.title.strip():
        structured["title"] = form.title.strip()

    rows = structured.get("slides") or []
    task_id = str(uuid.uuid4())
    spec_payload = build_slide_spec_payload(
        task_id=task_id,
        structured_content=structured,
        chart_specs={idx: row["chart"] for idx, row in enumerate(rows) if isinstance(row.get("chart"), dict)},
        table_specs={idx: row["table"] for idx, row in enumerate(rows) if isinstance(row.get("table"), dict)},
        # The slides carry their image URLs already (template assets, uploads); passing them
        # as generated paths would rewrite those URLs into this task's output directory.
        image_paths=None,
        slide_theme=form.slide_theme,
    )
    spec_payload["adopted"] = True
    await queue.update_task_status(task_id, "completed", progress=100, result=spec_payload)
    return {
        "task_id": task_id,
        "status": "completed",
        "slide_count": len(spec_payload.get("deck", {}).get("slides") or []),
    }


@router.post("/revise-outline", response_model=OutlineRevision)
async def revise_outline(
    queue: QueueDep,
    new_extractor: ExtractorFactoryDep,
    outline_task_id: str = Form(...),
    instruction: str = Form(...),
    outline: str = Form(""),
    plan: str = Form("pro"),
):
    """AI sửa dàn ý đang duyệt theo yêu cầu của người dùng; `outline` là dàn ý đang hiển thị (gồm cả chỗ đã sửa tay).

    Dàn ý mới thay dàn ý đã lưu của task lập dàn ý, nên bước viết bài sau đó dùng đúng dàn ý này.
    """
    text = (instruction or "").strip()[:1000]
    if len(text) < 3:
        raise HTTPException(status_code=400, detail="instruction is required")
    try:
        return await revise_outline_task(
            queue, new_extractor("revise-outline"), outline_task_id.strip(), outline, text,
            max_slides=plan_slide_maximum(plan),
        )
    except LookupError as error:
        raise HTTPException(status_code=410, detail=str(error))
    except RevisionLimitReached:
        raise HTTPException(status_code=429, detail="revision limit reached")
    except OutlineTooLong as error:
        raise HTTPException(status_code=409, detail={"max_slides": error.max_slides})
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
