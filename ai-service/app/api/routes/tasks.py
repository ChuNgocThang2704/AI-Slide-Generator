"""Endpoint theo dõi task: hỏi trạng thái, tiến độ, kết quả của một task, và yêu cầu huỷ task đang chạy.

Mọi loại task (tạo bài, lập dàn ý, sửa bài, kịch bản thuyết trình) đều dùng chung hai endpoint này.
"""
from fastapi import APIRouter

from api.deps import QueueDep
from schemas.common import CancelResult, TaskStatus
from schemas.response import ApiResponse, ok

router = APIRouter(prefix="/api", tags=["tasks"])


@router.get("/status/{task_id}", response_model=ApiResponse[TaskStatus], response_model_exclude_unset=True)
async def get_status(task_id: str, queue: QueueDep):
    """Trả trạng thái, tiến độ và kết quả của một task (kèm bản xem trước nếu bài đang được viết)."""
    return ok(await queue.get_task_status(task_id))


@router.post("/cancel/{task_id}", response_model=ApiResponse[CancelResult])
async def cancel_task(task_id: str, queue: QueueDep):
    """Yêu cầu huỷ một task đang chạy; job sẽ dừng ở bước kiểm tra gần nhất."""
    status = await queue.cancel_task(task_id)
    return ok({
        "task_id": task_id,
        "status": status.get("status", "unknown"),
        "message": "Task cancellation requested",
    }, "Đã gửi yêu cầu huỷ.")
