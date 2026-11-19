"""Đổi mọi lỗi thành phản hồi JSON cùng khung với phản hồi thành công (schemas/response.py; mã lỗi ở core/errors.py).

    {"code": "<TÊN_MÃ>", "message": "<câu báo cho người dùng>", "data": {...}}   # data chỉ có khi cần

- AppError (lỗi nghiệp vụ): mã HTTP và câu báo lấy từ chính lỗi.
- HTTPException của Starlette (đường dẫn không có, sai phương thức...): NOT_FOUND, METHOD_NOT_ALLOWED...
- RequestValidationError (form thiếu trường, sai kiểu): 422 VALIDATION_FAILED, `data.errors` liệt kê từng trường.
- Lỗi khác: 500 INTERNAL_ERROR với câu báo chung; chi tiết lỗi chỉ ghi vào log, không gửi ra ngoài.
"""
import traceback
from typing import Any, Dict, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.errors import AppError, ErrorCode
from schemas.response import ErrorResponse

_BY_STATUS = {code.status: code for code in (ErrorCode.NOT_FOUND, ErrorCode.METHOD_NOT_ALLOWED)}

# Ghi vào tài liệu /docs: mọi endpoint có thể trả các lỗi này với dạng ErrorResponse.
ERROR_RESPONSES: Dict[int | str, Dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Yêu cầu sai hoặc vượt giới hạn của gói"},
    422: {"model": ErrorResponse, "description": "Dữ liệu gửi lên thiếu hoặc sai định dạng"},
    500: {"model": ErrorResponse, "description": "Lỗi ngoài dự kiến"},
}


def error_response(code: ErrorCode, message: Optional[str] = None, data: Optional[Dict[str, Any]] = None,
                   status: Optional[int] = None) -> JSONResponse:
    """Một phản hồi lỗi theo khung chung."""
    body: Dict[str, Any] = {"code": code.name, "message": message or code.message}
    if data:
        body["data"] = data
    return JSONResponse(status_code=status or code.status, content=body)


async def _app_error(_request: Request, error: AppError) -> JSONResponse:
    """Lỗi nghiệp vụ (AppError): trả đúng mã HTTP và câu báo của chính lỗi đó."""
    return error_response(error.code, error.message, error.data)


async def _http_error(_request: Request, error: StarletteHTTPException) -> JSONResponse:
    """Lỗi HTTP của Starlette (đường dẫn không có, sai phương thức): đổi sang khung phản hồi chung."""
    code = _BY_STATUS.get(error.status_code, ErrorCode.INVALID_REQUEST)
    message = error.detail if isinstance(error.detail, str) and error.status_code not in _BY_STATUS else None
    return error_response(code, message, status=error.status_code)


async def _validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
    """Form hoặc JSON thiếu trường hay sai kiểu: trả 422, liệt kê từng trường lỗi trong `data.errors`."""
    fields = [
        {"field": ".".join(str(part) for part in item.get("loc", ())[1:]) or "body", "message": item.get("msg", "")}
        for item in error.errors()
    ]
    names = ", ".join(entry["field"] for entry in fields)
    message = f"{ErrorCode.VALIDATION_FAILED.message} Trường: {names}." if names else None
    return error_response(ErrorCode.VALIDATION_FAILED, message, {"errors": fields})


async def _unexpected_error(request: Request, error: Exception) -> JSONResponse:
    """Lỗi ngoài dự kiến: ghi đầy đủ vào log, nhưng chỉ trả câu báo chung để nội dung lỗi không lộ ra ngoài."""
    print(f"[error] {request.method} {request.url.path}: {type(error).__name__}: {error}")
    traceback.print_exception(error)
    return error_response(ErrorCode.INTERNAL_ERROR)


def register_error_handlers(app: FastAPI) -> None:
    """Gắn các hàm đổi lỗi thành phản hồi vào ứng dụng (main.py gọi khi dựng app)."""
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unexpected_error)
