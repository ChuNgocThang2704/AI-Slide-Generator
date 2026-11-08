"""Hàng đợi task trên Redis: lưu task, trạng thái, tiến độ, bản xem trước và cờ huỷ của từng bài.

RedisQueue chỉ lưu và đọc dữ liệu, không chạy bài. Việc chạy một task nằm ở services/tasks/runner.py và các job
(generation_job.py, revision_job.py). Không có Redis (chạy thử trên máy cá nhân) thì dữ liệu được giữ trong bộ nhớ
của tiến trình.
"""
import json
import os
from typing import Any, Dict, Optional


def exc_to_error_message(exc: BaseException) -> str:
    """Luôn trả chuỗi không rỗng — tránh UI hiện 'Unknown error' khi str(exc) == ''."""
    name = type(exc).__name__
    s = str(exc).strip()

    if name == "ReadTimeout":
        base = (
            "ReadTimeout: vLLM không kịp trả hết response (sinh slide/JSON lâu, queue server, hoặc mạng chậm). "
            "Đặt VLLM_TIMEOUT_SEC cao hơn (ví dụ 900), hoặc giảm tải GPU / max-num-seqs trên vLLM."
        )
        return f"{base} Chi tiết: {s}" if s else base

    if name in ("ConnectError", "LocalProtocolError"):
        return (
            f"Không kết nối được tới máy chủ LLM (vLLM). Kiểm tra: LLM_PRIMARY_BASE_URL / firewall / VPN / "
            f"máy chủ có chạy vLLM và mở port không. Chi tiết: {s or name}"
        )
    low = s.lower()
    if "connection attempts failed" in low or "connection refused" in low:
        return (
            "Không kết nối được tới máy chủ LLM (thường là vLLM). "
            "Kiểm tra biến LLM_PRIMARY_BASE_URL, ping/telnet tới host:port, VPN/firewall, và xem tiến trình "
            f"`vllm serve` còn chạy. Chi tiết: {s}"
        )

    if s:
        return s
    return f"{name} (no message)"



# Keep completed specs long enough for users to revise older presentations.
_TASK_TTL = max(
    14_400,
    int(os.getenv("REDIS_TASK_TTL_SECONDS", str(30 * 24 * 60 * 60))),
)


class RedisQueue:
    """Quản lý task queue với Redis (async-safe).

    Kết nối được kiểm tra đồng bộ khi khởi tạo để phát hiện sớm Redis không
    sẵn sàng.  Mọi thao tác I/O với Redis đều dùng redis.asyncio để không
    chặn event loop của FastAPI/Uvicorn.
    """

    WORKER_HEARTBEAT_KEY = "worker:heartbeat"
    WORKER_HEARTBEAT_TTL = 15

    def __init__(self, redis_url: str = None):
        """Kết nối Redis; không có Redis thì dùng bộ nhớ trong tiến trình để thử nghiệm."""
        if redis_url is None:
            redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")

        self.redis_client = None  # redis.asyncio client, None nếu không có Redis
        self.memory_queue: Dict[str, Any] = {}
        self.memory_status: Dict[str, Any] = {}
        self.memory_previews: Dict[str, Any] = {}
        self.memory_outlines: Dict[str, Any] = {}

        # Kiểm tra nhanh bằng sync redis (chỉ để phát hiện Redis có sẵn không)
        try:
            # pyrefly: ignore [missing-import]
            import redis as _redis_sync
            _sc = _redis_sync.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
            )
            _sc.ping()
            _sc.close()

            # Redis OK — tạo async client cho mọi thao tác thực tế
            # pyrefly: ignore [missing-import]
            import redis.asyncio as aioredis
            self.redis_client = aioredis.from_url(redis_url, decode_responses=True)
        except Exception as e:
            print(f"Warning: Redis not available: {e}")
            print("Using in-memory queue instead")

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    async def add_task(self, task_id: str, task_data: Dict[str, Any]):
        """Thêm task vào queue."""
        if self.redis_client:
            task_key = f"task:{task_id}"
            status_key = f"status:{task_id}"

            await self.redis_client.setex(task_key, _TASK_TTL, json.dumps(task_data))
            await self.redis_client.setex(
                status_key, _TASK_TTL,
                json.dumps({"status": "pending", "progress": 0})
            )
            # rpush → BLPOP sẽ lấy từ đầu (fifo) — dùng nhất quán
            await self.redis_client.rpush("task_queue", task_id)
        else:
            self.memory_queue[task_id] = task_data
            self.memory_status[task_id] = {"status": "pending", "progress": 0}

    async def save_task(self, task_id: str, task_data: Dict[str, Any]):
        """Lưu task để chạy ngay trong tiến trình này (không có worker): như add_task nhưng không đẩy vào hàng
        chờ, để một worker khởi động sau không chạy lại task đó."""
        if self.redis_client:
            await self.redis_client.setex(f"task:{task_id}", _TASK_TTL, json.dumps(task_data))
            await self.redis_client.setex(
                f"status:{task_id}", _TASK_TTL, json.dumps({"status": "pending", "progress": 0})
            )
        else:
            self.memory_queue[task_id] = task_data
            self.memory_status[task_id] = {"status": "pending", "progress": 0}

    async def save_outline_context(self, task_id: str, context: Dict[str, Any]) -> None:
        """Lưu dàn ý vừa lập và nguồn đã chuẩn bị, để bước viết bài sau khi người dùng duyệt dùng lại."""
        if self.redis_client:
            await self.redis_client.setex(f"outline:{task_id}", _TASK_TTL, json.dumps(context, ensure_ascii=False))
        else:
            self.memory_outlines[task_id] = context

    async def load_outline_context(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Đọc lại phần đã lưu ở `save_outline_context`; hết hạn hoặc không có thì trả None."""
        if not task_id:
            return None
        if self.redis_client:
            raw = await self.redis_client.get(f"outline:{task_id}")
            return json.loads(raw) if raw else None
        return self.memory_outlines.get(task_id)

    async def mark_worker_alive(self):
        """Ghi nhận worker đang hoạt động để API quyết định có nên dùng queue hay không."""
        if not self.redis_client:
            return
        await self.redis_client.setex(
            self.WORKER_HEARTBEAT_KEY,
            self.WORKER_HEARTBEAT_TTL,
            "1",
        )

    async def has_active_worker(self) -> bool:
        """Kiểm tra có worker Redis đang sống gần đây hay không."""
        if not self.redis_client:
            return False
        return bool(await self.redis_client.exists(self.WORKER_HEARTBEAT_KEY))

    async def save_preview(self, task_id: str, preview: Dict[str, Any]) -> None:
        """Lưu bản xem trước (dàn ý hoặc bản nháp) của bài đang sinh, tách khỏi trạng thái để các lần cập nhật
        tiến độ sau không ghi đè mất."""
        if self.redis_client:
            await self.redis_client.setex(f"preview:{task_id}", _TASK_TTL, json.dumps(preview, ensure_ascii=False))
        else:
            self.memory_previews[task_id] = preview

    async def _with_preview(self, task_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Gắn bản xem trước vào `result.preview` khi bài còn đang chờ hoặc đang sinh."""
        if data.get("status") not in {"pending", "processing"}:
            return data
        try:
            if self.redis_client:
                raw = await self.redis_client.get(f"preview:{task_id}")
                preview = json.loads(raw) if raw else None
            else:
                preview = self.memory_previews.get(task_id)
        except Exception as error:
            print(f"[preview] read failed: {error}")
            preview = None
        if not preview:
            return data
        result = data.get("result") if isinstance(data.get("result"), dict) else {}
        return {**data, "result": {**result, "preview": preview}}

    async def get_task_status(self, task_id: str) -> Dict[str, Any]:
        """Lấy trạng thái task."""
        return await self._with_preview(task_id, await self._read_task_status(task_id))

    async def _read_task_status(self, task_id: str) -> Dict[str, Any]:
        """Đọc trạng thái task đã lưu (kèm vị trí trong hàng đợi khi đang chờ)."""
        if self.redis_client:
            status_key = f"status:{task_id}"
            status_json = await self.redis_client.get(status_key)
            if status_json:
                data = json.loads(status_json)
                # Nếu task đang pending, tính toán vị trí trong hàng đợi
                if data.get("status") == "pending":
                    try:
                        queue_list = await self.redis_client.lrange("task_queue", 0, -1)
                        queue_ids = [q.decode("utf-8") if isinstance(q, bytes) else str(q) for q in queue_list]
                        if task_id in queue_ids:
                            idx = queue_ids.index(task_id)
                            data["queue_position"] = idx + 1
                            data["queue_total"] = len(queue_ids)
                        else:
                            data["queue_position"] = 0
                            data["queue_total"] = len(queue_list)
                    except Exception as e:
                        print(f"Error calculating queue position: {e}")
                return data
            return {"status": "not_found", "progress": 0}
        
        data = self.memory_status.get(task_id, {"status": "not_found", "progress": 0})
        if data.get("status") == "pending":
            try:
                queue_ids = list(self.memory_queue.keys())
                if task_id in queue_ids:
                    idx = queue_ids.index(task_id)
                    data["queue_position"] = idx + 1
                    data["queue_total"] = len(queue_ids)
                else:
                    data["queue_position"] = 0
                    data["queue_total"] = len(queue_ids)
            except Exception:
                pass
        return data

    async def update_task_status(
        self,
        task_id: str,
        status: str,
        progress: int = 0,
        result: Optional[Dict[str, Any]] = None,
    ):
        """Cập nhật trạng thái task."""
        status_data: Dict[str, Any] = {"status": status, "progress": progress}
        if result:
            status_data["result"] = result

        if self.redis_client:
            status_key = f"status:{task_id}"
            await self.redis_client.setex(status_key, _TASK_TTL, json.dumps(status_data))
        else:
            self.memory_status[task_id] = status_data

    async def cancel_task(self, task_id: str) -> Dict[str, Any]:
        """Đánh dấu task bị hủy; loại khỏi queue nếu còn pending."""
        current = await self.get_task_status(task_id)
        current_status = current.get("status")

        if current_status in {"completed", "error", "cancelled", "not_found"}:
            return current

        if self.redis_client:
            await self.redis_client.lrem("task_queue", 0, task_id)
        else:
            self.memory_queue.pop(task_id, None)

        await self.update_task_status(
            task_id,
            "cancelled",
            progress=current.get("progress", 0),
            result={"message": "Task cancelled by user"},
        )
        return await self.get_task_status(task_id)

    async def is_task_cancelled(self, task_id: str) -> bool:
        """Người dùng đã bấm huỷ task này chưa."""
        status = await self.get_task_status(task_id)
        return status.get("status") == "cancelled"

    async def blpop_task(self, timeout: int = 10) -> Optional[str]:
        """Blocking pop — trả task_id hoặc None nếu hết timeout.

        Chỉ dùng được khi có Redis.  Worker gọi hàm này thay vì rpop+sleep.
        """
        if not self.redis_client:
            return None
        result = await self.redis_client.blpop("task_queue", timeout=timeout)
        if result is None:
            return None
        # result = (key_bytes, task_id)
        return result[1]

    # ------------------------------------------------------------------
    # Task processing
    # ------------------------------------------------------------------

