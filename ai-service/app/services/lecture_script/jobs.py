"""Job nền của tính năng kịch bản thuyết trình: viết (hoặc viết lại) kịch bản cho một bộ slide, và dịch lời thoại.

Route routes/lecture_script.py tạo task rồi giao các hàm này cho BackgroundTasks; mỗi job ghi tiến độ, kết quả
hoặc câu báo lỗi vào hàng đợi, và giao diện hỏi /api/status/{task_id}.
"""
from typing import Any, Callable, Dict, List, Optional

from services.content.extractor import ContentExtractor
from services.lecture_script.writer import translate_scripts, write_script
from services.tasks.queue import RedisQueue


async def run_write_script(
    queue: RedisQueue,
    new_extractor: Callable[[str], ContentExtractor],
    task_id: str,
    slides: List[Dict[str, Any]],
    prompt: str,
    filename: str,
    previous_rows: Optional[List[Dict[str, Any]]] = None,
    first_video: bool = False,
    look_at_figures: bool = True,
    mode: str = "auto",
) -> None:
    """AI viết kịch bản cho từng slide (hoặc viết lại theo lời nhắn khi có `previous_rows`), báo tiến độ, ghi kết quả."""

    async def progress(value: int) -> None:
        """Cập nhật phần trăm tiến độ của task."""
        await queue.update_task_status(task_id, "processing", progress=value)

    try:
        await progress(8)
        script = await write_script(
            new_extractor(task_id), slides, prompt=prompt, filename=filename,
            previous_rows=previous_rows, on_progress=progress, first_video=first_video,
            look_at_figures=look_at_figures, mode=mode,
        )
        await queue.update_task_status(task_id, "completed", progress=100, result={"script": script, "slides": slides})
    except Exception as error:
        print(f"[lecture_script] task {task_id} failed: {error!r}")
        message = str(error) if isinstance(error, (RuntimeError, ValueError)) else "Không tạo được kịch bản. Hãy thử lại."
        await queue.update_task_status(task_id, "error", progress=0, result={"message": message})


async def run_translate(
    queue: RedisQueue,
    new_extractor: Callable[[str], ContentExtractor],
    task_id: str,
    scripts: List[str],
    target: str,
    title: str,
    note: str,
    mode: str = "lecture",
) -> None:
    """Dịch các lời thoại sang ngôn ngữ còn lại, ghi kết quả hoặc câu báo lỗi."""

    async def progress(value: int) -> None:
        """Cập nhật phần trăm tiến độ của task."""
        await queue.update_task_status(task_id, "processing", progress=value)

    try:
        result = await translate_scripts(
            new_extractor(task_id), scripts, target, title=title, note=note, on_progress=progress, mode=mode,
        )
        await queue.update_task_status(task_id, "completed", progress=100, result=result)
    except Exception as error:
        print(f"[lecture_script] translate {task_id} failed: {error!r}")
        await queue.update_task_status(task_id, "error", progress=0, result={"message": "Không dịch được. Hãy thử lại."})
