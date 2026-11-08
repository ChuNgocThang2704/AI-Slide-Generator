"""Model dùng chung cho nhiều endpoint: thông tin dịch vụ, task đã nhận, trạng thái và huỷ task."""
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class ServiceInfo(BaseModel):
    """Trả lời của GET /: dịch vụ còn sống."""

    message: str
    version: str


class TaskAccepted(BaseModel):
    """Task đã được nhận và đang chạy ở nền; hỏi tiến độ ở `check_status_url`."""

    task_id: str
    status: str
    message: str
    check_status_url: str


class TaskStatus(BaseModel):
    """Trạng thái của một task: processing, completed, error, cancelled...; `result` là kết quả hoặc lỗi.

    Hàng đợi có thể ghi thêm trường (bản xem trước, số ảnh đã tạo...), nên mọi trường khác được giữ nguyên.
    """

    model_config = ConfigDict(extra="allow")

    status: str
    progress: Optional[int] = None
    result: Optional[Any] = None


class CancelResult(BaseModel):
    """Trả lời của yêu cầu huỷ task."""

    task_id: str
    status: str
    message: str
