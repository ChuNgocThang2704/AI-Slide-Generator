"""Tiến độ của một task sinh bài, chia theo chặng.

Mỗi chặng (lập dàn ý và viết bài, rà soát và hoàn thiện, tạo ảnh...) có một khoảng phần trăm và số lời gọi AI ước
lượng. Trong chặng, phần trăm tăng sau mỗi lời gọi AI xong, tiến dần về cuối khoảng theo 1 - e^(-gọi/ước lượng): ước
lượng sai chỉ làm thanh chạy nhanh hay chậm hơn chứ không bao giờ vượt khỏi chặng, và phần trăm không bao giờ lùi.
"""

from __future__ import annotations

import math
from typing import Any, Awaitable, Callable, Dict, Optional

Write = Callable[[int, Optional[Dict[str, Any]]], Awaitable[None]]


class StageProgress:
    """Thanh tiến độ của một task: chia thành các chặng, trong mỗi chặng phần trăm tăng dần theo từng lời gọi AI."""
    def __init__(self, write: Write) -> None:
        """`write` là hàm ghi phần trăm vào trạng thái của task."""
        self._write = write
        self.shown = 0
        self._stage: Optional[tuple] = None
        self._calls = 0

    async def stage(self, start: int, end: int, expected_calls: float) -> None:
        """Vào chặng mới: phần trăm nhảy lên đầu chặng rồi tăng theo từng lời gọi AI."""
        self._stage = (start, end, max(1.0, float(expected_calls)))
        self._calls = 0
        await self.set(start)

    def stop(self) -> None:
        """Ngừng tăng theo lời gọi AI (các bước sau tự báo tiến độ của mình)."""
        self._stage = None

    async def set(self, value: float, result: Optional[Dict[str, Any]] = None) -> None:
        """Báo một mốc; mốc thấp hơn mốc đã hiện thì giữ nguyên phần trăm (vẫn ghi `result` nếu có)."""
        value = int(value)
        if value > self.shown:
            self.shown = value
        elif result is None:
            return
        await self._write(self.shown, result)

    async def floor(self, value: float) -> None:
        """Một bước xong sớm hơn dự kiến (ví dụ đã có dàn ý): đẩy phần trăm lên ít nhất mốc này, trong chặng hiện tại."""
        if self._stage:
            await self.set(min(value, self._stage[1] - 1))

    async def call_done(self) -> None:
        """Một lời gọi AI vừa xong."""
        if not self._stage:
            return
        self._calls += 1
        start, end, expected = self._stage
        await self.set(start + (end - start) * (1 - math.exp(-self._calls / expected)))
