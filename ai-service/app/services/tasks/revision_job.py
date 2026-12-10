"""Job sửa bài: chạy một task "revise_slide_spec" (sửa một bài đã hoàn thành theo lời nhắn).

Đọc dữ liệu task do route /api/revise-slide-spec dựng, gọi services/revision/revise_deck.py để làm lần sửa, rồi
ghi trạng thái (processing, completed, cancelled, error) và kết quả vào hàng đợi.
"""
from typing import Any, Dict

from services.content.extractor import TaskCancelledError
from services.tasks.queue import RedisQueue, exc_to_error_message
from services.revision.revise_deck import build_revised_slide_spec_payload
from services.source.plan_limits import form_wants_slide_images


async def run_revise_slide_spec(queue: RedisQueue, task_id: str, task_data: Dict[str, Any]):
    """Sửa một bài đã hoàn thành theo lời nhắn, ghi tiến độ và kết quả vào Redis."""
    try:
        await queue.update_task_status(task_id, "processing", progress=10)

        previous_content = task_data.get("previous_content")
        revision_prompt = str(task_data.get("revision_prompt") or "").strip()
        if not previous_content:
            raise ValueError("task_data missing 'previous_content'")
        if not revision_prompt:
            raise ValueError("task_data missing 'revision_prompt'")

        async def should_stop() -> bool:
            """Cho biết task đã bị huỷ chưa."""
            return await queue.is_task_cancelled(task_id)

        want_img = form_wants_slide_images(task_data.get("generate_images", True))

        await queue.update_task_status(task_id, "processing", progress=35)
        spec_payload = await build_revised_slide_spec_payload(
            task_id=task_id,
            previous_structured_content=previous_content,
            revision_prompt=revision_prompt,
            slide_theme=task_data.get("slide_theme"),
            want_images=want_img,
            image_limit=int(task_data.get("image_limit") or 0),
            plan=(task_data.get("plan") or "pro"),
            should_stop=should_stop,
            target_slide_indices=task_data.get("target_slide_indices") or [],
            context_slide_number=task_data.get("context_slide_number"),
            user_authored=bool(task_data.get("adopted")),
        )
        if task_data.get("adopted"):
            spec_payload["adopted"] = True  # later revisions of this deck stay user-authored
        spec_payload["source_task_id"] = task_data.get("source_task_id")
        spec_payload["revision_prompt"] = revision_prompt

        if await queue.is_task_cancelled(task_id):
            return

        await queue.update_task_status(
            task_id,
            "completed",
            progress=100,
            result=spec_payload,
        )
        print(f"[worker] Task {task_id}: JSON Spec revision done")

    except TaskCancelledError:
        await queue.update_task_status(
            task_id,
            "cancelled",
            progress=0,
            result={"message": "Task cancelled by user"},
        )
    except Exception as e:
        print(f"[worker] Task {task_id} error: {e}")
        await queue.update_task_status(
            task_id,
            "error",
            progress=0,
            result={"error": exc_to_error_message(e)},
        )

