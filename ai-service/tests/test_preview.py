"""Kiểm tra bản xem trước (dàn ý, bản nháp): giữ tiêu đề và vài ý ngắn, chỉ đi kèm trạng thái khi đang xử lý."""

import asyncio

from services.deck.preview import preview_slides, report_preview
from services.tasks.queue import RedisQueue


def test_preview_keeps_titles_and_a_few_short_bullets():
    slides = [{"title": "Cover", "bullets": ["a", "", "b"], "layout": "intro", "notes": "secret"}] + [
        {"title": "S", "bullets": [f"b{i}" for i in range(9)], "layout": "text_only"}]
    preview = preview_slides(slides)
    assert preview[0] == {"title": "Cover", "bullets": ["a", "b"], "layout": "intro"}
    assert len(preview[1]["bullets"]) == 5
    outline = preview_slides([{"title": "Goals", "purpose": "What students learn", "layout_hint": "text_only"}],
                             from_outline=True)
    assert outline == [{"title": "Goals", "bullets": [], "layout": "text_only"}]


def test_a_preview_rides_on_the_status_while_processing_only():
    queue = RedisQueue.__new__(RedisQueue)
    queue.redis_client = None
    queue.memory_status = {}
    queue.memory_previews = {}
    queue.memory_queue = {}

    class Extractor:
        async def _report_preview(self, preview):
            await queue.save_preview("t1", preview)

    async def run():
        await queue.update_task_status("t1", "processing", progress=68, result={"images": {"done": 1, "total": 3}})
        await report_preview(Extractor(), [{"title": "A", "bullets": ["x"]}], "draft")
        during = await queue.get_task_status("t1")
        await queue.update_task_status("t1", "completed", progress=100, result={"slides": []})
        after = await queue.get_task_status("t1")
        return during, after

    during, after = asyncio.run(run())
    assert during["result"]["images"] == {"done": 1, "total": 3}
    assert during["result"]["preview"]["stage"] == "draft"
    assert "preview" not in after["result"]


def test_a_failing_preview_never_breaks_generation():
    class Broken:
        async def _report_preview(self, preview):
            raise RuntimeError("redis down")

    asyncio.run(report_preview(Broken(), [{"title": "A"}], "outline"))
    asyncio.run(report_preview(object(), [{"title": "A"}], "outline"))
