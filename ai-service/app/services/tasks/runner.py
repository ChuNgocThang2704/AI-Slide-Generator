"""Chạy một task trong hàng đợi: đọc dữ liệu task, chọn job theo `action` rồi giao cho job đó.

- run_task: worker.py gọi cho mỗi task lấy ra từ Redis.
- submit_task: route gọi để giao một task mới. Có worker đang chạy thì đẩy vào Redis cho worker; không có worker
  (chạy thử trên máy cá nhân) thì chạy ngay ở nền trong tiến trình API, qua đúng cùng một job.
"""
import json
from typing import Any, Callable, Dict

from core.config import REDIS_OFFLOAD_WHEN_WORKER_ALIVE
from services.tasks.generation_job import run_slide_spec
from services.tasks.queue import RedisQueue, exc_to_error_message
from services.tasks.revision_job import run_revise_slide_spec


async def run_task(queue: RedisQueue, task_id: str) -> None:
    """Dispatcher — phân loại action và gọi handler tương ứng."""
    try:
        if queue.redis_client:
            task_key = f"task:{task_id}"
            task_json = await queue.redis_client.get(task_key)
            if not task_json:
                print(f"[queue] Task {task_id} not found in Redis (expired?)")
                return
            task_data = json.loads(task_json)
        else:
            task_data = queue.memory_queue.get(task_id)
            if not task_data:
                return

        if await queue.is_task_cancelled(task_id):
            return

        action = task_data.get("action")
        if action == "generate_slide_spec":
            await run_slide_spec(queue, task_id, task_data)
        elif action == "revise_slide_spec":
            await run_revise_slide_spec(queue, task_id, task_data)
        else:
            print(f"[queue] Unknown action '{action}' for task {task_id}")
            await queue.update_task_status(
                task_id, "error", progress=0,
                result={"error": f"Unknown action: {action}"},
            )
    except Exception as e:
        await queue.update_task_status(
            task_id, "error", progress=0,
            result={"error": exc_to_error_message(e)},
        )



async def submit_task(
    queue: RedisQueue, task_id: str, task_data: Dict[str, Any], run_in_background: Callable[..., Any],
) -> str:
    """Giao task cho worker qua Redis, hoặc chạy ngay ở nền khi không có worker; trả "worker" hay "in_process".

    `run_in_background(func, *args)` là cách chạy nền của nơi gọi (ở route là BackgroundTasks.add_task), để
    phần này không phụ thuộc FastAPI.
    """
    worker_ready = bool(queue.redis_client and await queue.has_active_worker())
    if worker_ready and REDIS_OFFLOAD_WHEN_WORKER_ALIVE:
        await queue.add_task(task_id, task_data)
        return "worker"
    await queue.save_task(task_id, task_data)
    run_in_background(run_task, queue, task_id)
    return "in_process"
