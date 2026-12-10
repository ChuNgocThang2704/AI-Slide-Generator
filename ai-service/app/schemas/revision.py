"""Request và response của việc sửa bài theo lời nhắn (/api/revise-slide-spec)."""
from typing import List, Optional

from fastapi import Form
from pydantic import BaseModel

from schemas.common import TaskAccepted
from schemas.generation import PlanName


class ReviseSlideSpecRequest(BaseModel):
    """Yêu cầu sửa một bài đã hoàn thành.

    - `source_task_id`: task chứa bài cần sửa; `current_spec`: bài đang mở trong trình soạn (giữ các chỉnh tay).
    - Slide được sửa có thể chỉ định qua `slide_index`, `slide_number`, `target_slide_*` hoặc `context_slide_number`
      (slide đang mở); không chỉ định thì AI đọc lời nhắn để biết.
    - `revision_scope`: auto, deck (cả bài) hoặc slide.
    """

    source_task_id: str
    revision_prompt: str
    plan: PlanName = "pro"
    slide_count: Optional[int] = None
    image_limit: Optional[int] = None
    generate_images: bool = True
    revision_scope: str = "auto"
    slide_index: Optional[int] = None
    slide_number: Optional[int] = None
    context_slide_number: Optional[int] = None
    current_spec: Optional[str] = None
    target_slide_indices: Optional[str] = None
    target_slide_numbers: Optional[str] = None

    @classmethod
    def as_form(
        cls,
        source_task_id: str = Form(...),
        revision_prompt: str = Form(...),
        plan: PlanName = Form("pro"),
        slide_count: Optional[int] = Form(None),
        image_limit: Optional[int] = Form(None),
        generate_images: bool = Form(True),
        revision_scope: str = Form("auto"),
        slide_index: Optional[int] = Form(None),
        slide_number: Optional[int] = Form(None),
        context_slide_number: Optional[int] = Form(None),
        current_spec: Optional[str] = Form(None),
        target_slide_indices: Optional[str] = Form(None),
        target_slide_numbers: Optional[str] = Form(None),
    ) -> "ReviseSlideSpecRequest":
        """Đọc các ô form của request (ô để trống được hiểu là không có giá trị)."""
        return cls(
            source_task_id=source_task_id, revision_prompt=revision_prompt, plan=plan, slide_count=slide_count,
            image_limit=image_limit, generate_images=generate_images, revision_scope=revision_scope,
            slide_index=slide_index, slide_number=slide_number, context_slide_number=context_slide_number,
            current_spec=current_spec, target_slide_indices=target_slide_indices,
            target_slide_numbers=target_slide_numbers,
        )


class RevisionAccepted(TaskAccepted):
    """Lần sửa đã được nhận: phạm vi (deck hoặc slide) và các slide được chỉ định sẵn."""

    source_task_id: str
    revision_scope: str
    target_slide_indices: List[int]
