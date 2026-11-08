"""Endpoint sửa bài: nhận lời nhắn sửa một bài đã hoàn thành và giao task sửa bài.

Route chỉ kiểm tra bài gốc, các slide được chỉ định và giới hạn của gói, rồi giao task cho
services/tasks/runner.py. Việc AI hiểu lời nhắn và viết lại slide nằm ở services/revision/revise_deck.py,
chạy trong services/tasks/revision_job.py.
"""
import uuid
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException

from dependencies import QueueDep
from services.deck.spec_payload import apply_current_spec, structured_content_from_spec_payload
from services.revision.rules import parse_revision_target_indices
from services.source.plan_limits import (
    form_wants_slide_images,
    resolve_plan_image_limit,
    text_asks_for_images,
    validate_plan_limits,
)
from services.tasks.runner import submit_task

router = APIRouter(prefix="/api", tags=["revision"])


@router.post("/revise-slide-spec")
async def revise_slide_spec(
    background_tasks: BackgroundTasks,
    queue: QueueDep,
    source_task_id: str = Form(...),
    revision_prompt: str = Form(...),
    plan: str = Form("pro"),
    slide_count: Optional[int] = Form(None),
    image_limit: Optional[int] = Form(None),
    generate_images: str = Form("true"),
    revision_scope: str = Form("auto"),
    slide_index: Optional[int] = Form(None),
    slide_number: Optional[int] = Form(None),
    context_slide_number: Optional[int] = Form(None),
    current_spec: Optional[str] = Form(None),
    target_slide_indices: Optional[str] = Form(None),
    target_slide_numbers: Optional[str] = Form(None),
):
    """Sửa một bài đã hoàn thành theo lời nhắn mới. Trả về task_id; bài mới có ở /api/status/{task_id}."""
    prompt = (revision_prompt or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="revision_prompt is required")

    source_status = await queue.get_task_status(source_task_id)
    if source_status.get("status") != "completed":
        raise HTTPException(status_code=400, detail="source_task_id must reference a completed slide spec task")
    source_result = source_status.get("result")
    if not isinstance(source_result, dict) or source_result.get("mode") != "json_spec":
        raise HTTPException(status_code=400, detail="source_task_id does not contain a JSON slide spec result")

    # Bài đang mở trong trình soạn (current_spec) là điểm xuất phát, để giữ các chỉnh sửa tay của giảng viên.
    try:
        source_result = apply_current_spec(source_result, current_spec)
        previous_structured = structured_content_from_spec_payload(source_result)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    source_adopted = bool(source_result.get("adopted"))
    plan_norm = (plan or "pro").strip().lower()
    source_slide_count = len(previous_structured.get("slides") or [])
    if context_slide_number is not None and not (1 <= context_slide_number <= source_slide_count):
        raise HTTPException(
            status_code=400, detail=f"context_slide_number must be between 1 and {source_slide_count}",
        )
    target_indices = parse_revision_target_indices(
        slide_count=source_slide_count,
        slide_index=slide_index,
        slide_number=slide_number,
        target_slide_indices=target_slide_indices,
        target_slide_numbers=target_slide_numbers,
    )
    # Chỉ các slide chỉ định qua form được cố định ở đây. Lời nhắn nói gì (slide nào, giữ slide nào, tiêu đề mới,
    # "slide này", số slide mới) do AI đọc khi task chạy (services/revision/intent.py), không đoán bằng từ khoá.
    scope_norm = (revision_scope or "auto").strip().lower()
    if scope_norm in {"deck", "full", "all"}:
        target_indices = []
    elif scope_norm in {"slide", "partial"} and not target_indices:
        if not context_slide_number:
            raise HTTPException(
                status_code=400,
                detail="revision_scope=slide requires slide_number, slide_index, target_slide_numbers, or the open slide.",
            )
        target_indices = [context_slide_number - 1]

    # Chỉ số slide người dùng yêu cầu rõ (ô form hoặc "N slide" trong lời nhắn) mới bị so với gói. Số slide hiện có
    # của bài không được chặn lần sửa: bài 11 slide ở gói FREE từng làm mọi lần sửa báo lỗi "11 > 10".
    validate_plan_limits(plan_norm, slide_count, raw_content=prompt)

    task_id = str(uuid.uuid4())
    want_images = form_wants_slide_images(generate_images) or text_asks_for_images(prompt)
    task_data = {
        "action": "revise_slide_spec",
        "source_task_id": source_task_id,
        "previous_content": previous_structured,
        "revision_prompt": prompt,
        "target_slide_indices": target_indices,
        "context_slide_number": context_slide_number,
        "plan": plan_norm,
        "slide_theme": str(source_result.get("slide_preset") or "modern"),
        "generate_images": "true" if want_images else "false",
        "image_limit": resolve_plan_image_limit(plan_norm, source_slide_count, image_limit),
        "adopted": source_adopted,
    }
    where = await submit_task(queue, task_id, task_data, background_tasks.add_task)
    return {
        "task_id": task_id,
        "source_task_id": source_task_id,
        "revision_scope": "slide" if target_indices else "deck",
        "target_slide_indices": target_indices,
        "status": "processing",
        "message": (
            "Revising JSON Spec via Redis worker..." if where == "worker"
            else "Revising JSON Spec asynchronously in BackgroundTasks."
        ),
        "check_status_url": f"/api/status/{task_id}",
    }
