"""Khung response chung của mọi endpoint: thành công hay lỗi đều có cùng ba trường.

    {"code": "OK",                "message": "Thành công.",       "data": {...kết quả...}}
    {"code": "OUTLINE_EXPIRED",   "message": "Dàn ý đã hết hạn.", "data": {...số liệu kèm theo, nếu có}}

- `code`: "OK" khi thành công; khi lỗi là tên mã trong core/errors.py (ErrorCode). Bên gọi rẽ nhánh theo trường này.
- `message`: câu tiếng Việt đọc được, đưa thẳng cho người dùng.
- `data`: kết quả của endpoint (đúng model khai báo ở `response_model=ApiResponse[Model]`); khi lỗi là số liệu kèm theo.

Route không tự dựng dict trả về: `return ok(kết_quả)`. Muốn báo lỗi thì `raise AppError(ErrorCode.X, "câu báo")`
(api/errors.py đổi lỗi thành đúng khung này). HTTP status vẫn là mã thật (200, 400, 410...).

File tải về (Excel, PPTX) và thư mục /outputs trả thẳng nội dung file, không bọc.
"""
from typing import Any, Dict, Generic, Optional, TypeVar

from pydantic import BaseModel

T = TypeVar("T")

OK = "OK"
DEFAULT_OK_MESSAGE = "Thành công."


class ApiResponse(BaseModel, Generic[T]):
    """Khung chung. Khai báo `response_model=ApiResponse[Model]` để /docs mô tả đúng phần `data`."""

    code: str = OK
    message: str = DEFAULT_OK_MESSAGE
    data: Optional[T] = None


class ErrorResponse(BaseModel):
    """Khung của phản hồi lỗi (cùng ba trường); `data` là số liệu kèm theo, thường không có."""

    code: str
    message: str
    data: Optional[Dict[str, Any]] = None


def ok(data: Any = None, message: str = DEFAULT_OK_MESSAGE) -> ApiResponse:
    """Phản hồi thành công. Cả ba trường được đặt rõ để `response_model_exclude_unset` không làm mất `code`, `message`."""
    return ApiResponse(code=OK, message=message, data=data)
