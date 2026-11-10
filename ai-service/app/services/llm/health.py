"""Phân biệt lỗi "không nối được tới máy AI" với lỗi của riêng một lời gọi, để chỉ tạm bỏ qua máy khi máy thật sự
vắng mặt (máy GPU chưa thuê hoặc đã tắt).
"""
from __future__ import annotations

import httpx


def host_is_unreachable(error: BaseException) -> bool:
    """Lỗi cho thấy không nối được tới máy AI (khác với máy AI trả lời chậm hoặc trả lỗi).

    Chỉ trường hợp này mới đáng tạm bỏ qua cả máy AI: trả lời chậm (hết thời gian chờ đọc) hay lỗi HTTP chỉ là lượt gọi
    đó hỏng, các lượt sau vẫn nên thử lại máy AI thay vì chuyển hết sang nhà cung cấp dự phòng.
    """
    return isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout))
