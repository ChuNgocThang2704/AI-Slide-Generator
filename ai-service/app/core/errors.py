"""Mọi lỗi nghiệp vụ của AI service ở một chỗ: bảng mã lỗi và các lớp lỗi.

Mỗi lỗi mang một mã trong ErrorCode (mã HTTP + câu báo mặc định cho người dùng). Service ném lỗi, không biết gì về
HTTP; api/errors.py đổi lỗi thành phản hồi có cùng một dạng:

    {"code": "OUTLINE_TOO_LONG", "message": "<câu báo cho người dùng>", "data": {"max_slides": 10}}

cùng khung với phản hồi thành công (schemas/response.py). `message` luôn là chuỗi tiếng Việt đọc được (Document
Service đưa thẳng nó cho người dùng); `data` chỉ có khi lỗi kèm số liệu cho bên gọi. Các lớp lỗi vẫn kế thừa ValueError / LookupError như trước, nên chỗ nào đang bắt các lỗi
đó vẫn chạy như cũ.
"""
from enum import Enum
from typing import Any, Dict, Optional


class ErrorCode(Enum):
    """Mã lỗi: (mã HTTP, câu báo mặc định). Tên mã là giá trị `code` trong phản hồi."""

    # 400 — yêu cầu sai hoặc vượt giới hạn
    INVALID_REQUEST = (400, "Yêu cầu không hợp lệ.")
    MISSING_INPUT = (400, "Hãy nhập yêu cầu hoặc tải lên một tài liệu.")
    MISSING_FIELD = (400, "Thiếu thông tin bắt buộc.")
    UNSUPPORTED_FILE = (400, "Loại file không được hỗ trợ.")
    EMPTY_FILE = (400, "File rỗng.")
    FILE_TOO_LARGE = (400, "File quá lớn.")
    UNREADABLE_FILE = (400, "Không đọc được file. Hãy dùng file không bị khoá.")
    INVALID_SPEC = (400, "Bài slide gửi lên không hợp lệ.")
    SOURCE_NOT_READY = (400, "Bài gốc chưa tạo xong nên chưa sửa được.")
    DECK_MISMATCH = (400, "Kịch bản không khớp với bộ slide tải lên.")
    # 404, 405 — đường dẫn không có
    NOT_FOUND = (404, "Không tìm thấy đường dẫn này.")
    METHOD_NOT_ALLOWED = (405, "Đường dẫn này không nhận phương thức HTTP đã gửi.")
    # 409, 410, 422, 429 — dàn ý
    OUTLINE_TOO_LONG = (409, "Dàn ý vượt số slide tối đa của gói.")
    OUTLINE_EXPIRED = (410, "Dàn ý đã hết hạn. Hãy lập dàn ý mới.")
    INVALID_OUTLINE = (422, "Dàn ý gửi lên không hợp lệ.")
    OUTLINE_REVISION_FAILED = (422, "AI chưa sửa được dàn ý theo yêu cầu này.")
    REVISION_LIMIT_REACHED = (429, "Dàn ý này đã được AI sửa đủ số lần cho phép.")
    # 422 — FastAPI không đọc được dữ liệu gửi lên (thiếu trường, sai kiểu)
    VALIDATION_FAILED = (422, "Dữ liệu gửi lên thiếu hoặc sai định dạng.")
    # 500 — lỗi ngoài dự kiến
    INTERNAL_ERROR = (500, "AI service gặp lỗi ngoài dự kiến. Hãy thử lại sau.")

    def __init__(self, status: int, message: str):
        """Tách giá trị (mã HTTP, câu báo mặc định) của mỗi mã lỗi thành hai thuộc tính `status` và `message`."""
        self.status = status
        self.message = message


class AppError(Exception):
    """Lỗi nghiệp vụ có mã. `message` thay câu báo mặc định của mã; `data` là số liệu kèm theo cho bên gọi."""

    code: ErrorCode = ErrorCode.INVALID_REQUEST

    def __init__(self, code: Optional[ErrorCode] = None, message: Optional[str] = None,
                 data: Optional[Dict[str, Any]] = None):
        """`code` mặc định là mã của chính lớp lỗi; `message` thay câu báo mặc định; `data` là số liệu kèm theo cho bên gọi."""
        self.code = code or type(self).code
        self.message = message or self.code.message
        self.data = data
        super().__init__(self.message)

    @property
    def status_code(self) -> int:
        """Mã HTTP của lỗi, lấy từ `ErrorCode`."""
        return self.code.status


class InvalidRequest(AppError, ValueError):
    """Yêu cầu tạo hoặc sửa bài không hợp lệ (vượt giới hạn gói, yêu cầu quá chung chung...)."""

    def __init__(self, message: str):
        """`message` là câu báo cho người dùng (vượt giới hạn gói, yêu cầu quá chung chung...)."""
        super().__init__(ErrorCode.INVALID_REQUEST, message)


class OutlineExpired(AppError, LookupError):
    """Dàn ý đã lưu của task lập dàn ý không còn (quá hạn lưu hoặc id sai)."""

    code = ErrorCode.OUTLINE_EXPIRED


class InvalidOutline(AppError, ValueError):
    """Dàn ý người dùng gửi lên không đọc được hoặc vượt số slide của gói."""

    code = ErrorCode.INVALID_OUTLINE


class OutlineTooLong(AppError, ValueError):
    """Dàn ý AI sửa vẫn vượt số slide tối đa của gói sau lần sửa lại."""

    code = ErrorCode.OUTLINE_TOO_LONG

    def __init__(self, max_slides: int):
        """Ghi số slide tối đa của gói vào `data.max_slides` để bên gọi hiển thị cho người dùng."""
        super().__init__(
            message=f"Gói của bạn tạo tối đa {max_slides} slide, dàn ý sau khi sửa vẫn vượt số đó.",
            data={"max_slides": max_slides},
        )
        self.max_slides = max_slides


class OutlineRevisionFailed(AppError, ValueError):
    """AI trả về dàn ý sai cấu trúc kể cả sau lần nhờ sửa lại."""

    code = ErrorCode.OUTLINE_REVISION_FAILED


class RevisionLimitReached(AppError):
    """Dàn ý này đã được AI sửa đủ số lần cho phép."""

    code = ErrorCode.REVISION_LIMIT_REACHED


class TaskCancelledError(Exception):
    """Người dùng đã huỷ task đang chạy. Không phải AppError: chỉ là tín hiệu giữa các tầng, không đi ra HTTP;
    job bắt nó rồi ghi trạng thái `cancelled` vào hàng đợi."""


class DeckMismatch(AppError, ValueError):
    """Các dòng kịch bản trỏ tới slide mà bộ slide tải lên không có."""

    code = ErrorCode.DECK_MISMATCH

    def __init__(self, message: Optional[str] = None):
        """`message` nêu file có bao nhiêu slide và kịch bản trỏ tới slide nào; không truyền thì dùng câu mặc định."""
        super().__init__(message=message)
