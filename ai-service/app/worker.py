"""Tiến trình worker: lấy task tạo bài và sửa bài từ hàng đợi Redis rồi chạy chúng.

Chạy song song với API (main.py):  python worker.py
Worker chờ task bằng Redis BLPOP nên không tốn CPU khi hàng đợi trống, chạy tối đa WORKER_CONCURRENCY bài cùng lúc,
báo "còn sống" để API biết có worker, và dừng gọn khi nhận Ctrl+C hoặc SIGTERM. Mỗi task được giao cho
services/tasks/runner.py, cùng một chỗ mà API dùng khi không có worker.
"""
import asyncio
import signal
import sys

# Configure console encoding to UTF-8 to prevent charmap/UnicodeEncodeError on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


from api.deps import build_app_services
from core.config import WORKER_CONCURRENCY
from services.tasks.queue import RedisQueue
from services.tasks.runner import run_task


def _print_worker_banner():
    """In cấu hình chính của worker lúc khởi động (Redis, model, địa chỉ AI, địa chỉ ảnh)."""
    try:
        from core.config import (
            GEMINI_MODEL,
            IMAGE_GEN_API_BASE_URL,
            REDIS_OFFLOAD_WHEN_WORKER_ALIVE,
            REDIS_URL,
            llm_primary_base_url,
            llm_primary_model,
        )
        print("=" * 60)
        print("  Slide queue worker")
        print(f"  REDIS_URL            : {REDIS_URL}")
        print(f"  GEMINI_MODEL         : {GEMINI_MODEL}")
        print(f"  LLM_PRIMARY          : {llm_primary_base_url() or '(empty: Gemini only)'} {llm_primary_model()}")
        print(f"  IMAGE_GEN_API_BASE_URL: {IMAGE_GEN_API_BASE_URL or '(empty)'}")
        print(f"  REDIS_OFFLOAD_ACTIVE : {REDIS_OFFLOAD_WHEN_WORKER_ALIVE}")
        print("=" * 60)
    except Exception as e:
        print(f"(Could not load config banner: {e})")


class TaskWorker:
    """Worker lấy task từ Redis queue và xử lý bất đồng bộ."""

    # Thời gian BLPOP block chờ task (giây).  Sau timeout worker cập nhật
    # heartbeat rồi block tiếp — không tốn CPU khi queue trống.
    _BLPOP_TIMEOUT = 10
    # Decks a worker builds at once. The project waits for its deck from the moment it is sent, queue
    # time included, so lecturers who start together must not wait in a line one deck long.
    _CONCURRENCY = WORKER_CONCURRENCY

    def __init__(self):
        """Tạo các đối tượng dùng chung (hàng đợi Redis...) bằng cùng hàm mà API dùng (dependencies.py)."""
        self.services = build_app_services()
        self.redis_queue: RedisQueue = self.services.queue
        self._stop_event = asyncio.Event()
        self._running: set[asyncio.Task] = set()

    async def _run_task(self, task_id: str, slot: asyncio.Semaphore) -> None:
        """Xử lý một task rồi trả lại chỗ trống cho worker; lỗi không văng ra làm dừng vòng lặp."""
        try:
            # Lỗi của bài được job bắt và ghi vào trạng thái task (services/tasks/runner.py).
            await run_task(self.redis_queue, task_id)
        except Exception as e:
            print(f"[worker] Task {task_id} failed outside its handler: {e}")
        finally:
            slot.release()

    async def start(self):
        """Vòng lặp chính của worker."""
        _print_worker_banner()

        if not self.redis_queue.redis_client:
            print("[worker] Redis unavailable — worker requires Redis to operate.")
            print("[worker] Start Redis then restart the worker.")
            return

        print(
            f"[worker] Ready. Blocking on task_queue (BLPOP timeout={self._BLPOP_TIMEOUT}s, "
            f"up to {self._CONCURRENCY} tasks at once)..."
        )
        slot = asyncio.Semaphore(self._CONCURRENCY)

        while not self._stop_event.is_set():
            try:
                # Heartbeat trước mỗi lần block để API biết worker còn sống
                await self.redis_queue.mark_worker_alive()
                # A task is taken off the queue only when there is room to start it.
                try:
                    await asyncio.wait_for(slot.acquire(), timeout=self._BLPOP_TIMEOUT)
                except asyncio.TimeoutError:
                    continue

                try:
                    task_id = await self.redis_queue.blpop_task(timeout=self._BLPOP_TIMEOUT)
                except BaseException:
                    slot.release()
                    raise

                if task_id is None:
                    # Timeout bình thường — lặp lại để cập nhật heartbeat
                    slot.release()
                    continue

                print(f"[worker] Dequeued task: {task_id}")
                task = asyncio.create_task(self._run_task(task_id, slot))
                self._running.add(task)
                task.add_done_callback(self._running.discard)

            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[worker] Unexpected error in main loop: {e}")
                # Chờ ngắn trước khi thử lại để tránh spam log khi Redis lỗi
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(),
                        timeout=5.0,
                    )
                except asyncio.TimeoutError:
                    pass

        if self._running:
            print(f"[worker] Waiting for {len(self._running)} running task(s)...")
            await asyncio.gather(*self._running, return_exceptions=True)
        print("[worker] Loop exited.")

    def stop(self):
        """Ra hiệu cho vòng lặp dừng sau lần xử lý task hiện tại xong."""
        self._stop_event.set()


async def main():
    """Chạy worker cho đến khi nhận tín hiệu dừng (Ctrl+C hoặc SIGTERM)."""
    worker = TaskWorker()

    loop = asyncio.get_running_loop()

    def _handle_signal():
        """Khi nhận tín hiệu dừng, báo worker ngừng nhận việc mới và làm nốt việc đang chạy."""
        print("\n[worker] Shutdown signal received — stopping after current task...")
        worker.stop()

    # Đăng ký signal handler (Unix: SIGINT + SIGTERM; Windows: chỉ qua KeyboardInterrupt)
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _handle_signal)

    try:
        await worker.start()
    except KeyboardInterrupt:
        # Windows fallback
        print("\n[worker] KeyboardInterrupt — stopping...")
        worker.stop()
    finally:
        print("[worker] Stopped.")


if __name__ == "__main__":
    asyncio.run(main())
