"""Kiểm tra worker chạy nhiều bài cùng lúc (tối đa WORKER_CONCURRENCY) và làm xong các bài đang chạy khi dừng."""

import asyncio
from types import SimpleNamespace


def test_worker_builds_several_decks_at_once_and_finishes_them_on_stop(monkeypatch):
    import worker

    class FakeQueue:
        redis_client = True

        def __init__(self):
            self.waiting = ["a", "b", "c", "d"]
            self.active = 0
            self.peak = 0
            self.done = []

        async def mark_worker_alive(self):
            pass

        async def blpop_task(self, timeout):
            if self.waiting:
                return self.waiting.pop(0)
            await asyncio.sleep(0.01)
            return None

    async def fake_run_task(queue, task_id):
        queue.active += 1
        queue.peak = max(queue.peak, queue.active)
        await asyncio.sleep(0.1)
        queue.active -= 1
        queue.done.append(task_id)

    monkeypatch.setattr(worker, "build_app_services", lambda: SimpleNamespace(queue=FakeQueue()))
    monkeypatch.setattr(worker, "run_task", fake_run_task)

    async def run():
        task_worker = worker.TaskWorker()
        task_worker._BLPOP_TIMEOUT = 0.05
        loop = asyncio.create_task(task_worker.start())
        await asyncio.sleep(0.15)
        task_worker.stop()
        await loop
        return task_worker.redis_queue

    queue = asyncio.run(run())
    assert queue.peak == worker.TaskWorker._CONCURRENCY == 3
    assert sorted(queue.done) == ["a", "b", "c", "d"]
