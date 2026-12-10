"""Request và response của việc tạo bài (/api/generate-slide-spec) và nhận bài có sẵn (/api/adopt-slide-spec)."""
from typing import Any, Dict, List, Literal, Optional

from fastapi import Form
from pydantic import BaseModel

# Tên gói document-service gửi sang; giá trị khác bị từ chối ngay ở form (422).
PlanName = Literal["free", "pro", "ultra"]


class GenerateSlideSpecRequest(BaseModel):
    """Yêu cầu tạo bài. File tải lên (nếu có) là tham số riêng của route.

    - `text`: lời nhắn; có file thì là lời dặn thêm.
    - `plan`: gói của người dùng (free, pro, ultra), quyết định giới hạn ký tự, số slide, số ảnh.
    - `outline_only=true`: chỉ lập dàn ý để người dùng duyệt. Gửi lại kèm `outline_task_id` và `outline` (dàn ý đã
      sửa, JSON) thì bài được viết theo đúng dàn ý đó.
    - Các ô bật/tắt (`generate_images`, `outline_only`) là bool; form gửi "true"/"false", FastAPI tự đổi.
    """

    text: Optional[str] = None
    plan: PlanName = "pro"
    slide_count: Optional[int] = None
    image_limit: Optional[int] = None
    generate_images: bool = True
    mode: str = "auto"
    outline_only: bool = False
    outline_task_id: Optional[str] = None
    outline: Optional[str] = None

    @classmethod
    def as_form(
        cls,
        text: Optional[str] = Form(None),
        plan: PlanName = Form("pro"),
        slide_count: Optional[int] = Form(None),
        image_limit: Optional[int] = Form(None),
        generate_images: bool = Form(True),
        mode: str = Form("auto"),
        outline_only: bool = Form(False),
        outline_task_id: Optional[str] = Form(None),
        outline: Optional[str] = Form(None),
    ) -> "GenerateSlideSpecRequest":
        """Đọc các ô form của request (ô để trống được hiểu là không có giá trị)."""
        return cls(
            text=text, plan=plan, slide_count=slide_count, image_limit=image_limit,
            generate_images=generate_images, mode=mode, outline_only=outline_only,
            outline_task_id=outline_task_id, outline=outline,
        )


class AdoptSlideSpecRequest(BaseModel):
    """Bài người dùng đang mở trong trình soạn (JSON các slide), để đăng ký làm điểm xuất phát cho lần sửa."""

    spec: str
    title: str = ""
    slide_theme: Optional[str] = None

    @classmethod
    def as_form(
        cls,
        spec: str = Form(...),
        title: str = Form(""),
        slide_theme: Optional[str] = Form(None),
    ) -> "AdoptSlideSpecRequest":
        """Đọc các ô form của request."""
        return cls(spec=spec, title=title, slide_theme=slide_theme)


class ReviseOutlineRequest(BaseModel):
    """Yêu cầu AI sửa dàn ý đang duyệt: `outline` là dàn ý đang hiển thị (gồm cả chỗ người dùng đã sửa tay)."""

    outline_task_id: str
    instruction: str
    outline: str = ""
    plan: PlanName = "pro"

    @classmethod
    def as_form(
        cls,
        outline_task_id: str = Form(...),
        instruction: str = Form(...),
        outline: str = Form(""),
        plan: PlanName = Form("pro"),
    ) -> "ReviseOutlineRequest":
        """Đọc các ô form của request."""
        return cls(outline_task_id=outline_task_id, instruction=instruction, outline=outline, plan=plan)


class AdoptResult(BaseModel):
    """Bài đã được đăng ký thành một task hoàn thành."""

    task_id: str
    status: str
    slide_count: int


class OutlineRevision(BaseModel):
    """Dàn ý sau khi AI sửa theo yêu cầu của người dùng, ở dạng rút gọn để hiển thị và duyệt tiếp."""

    outline: List[Dict[str, Any]]
    deck_title: str = ""
    revisions_left: int = 0
