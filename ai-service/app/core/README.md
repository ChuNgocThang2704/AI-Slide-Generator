# core/ — cấu hình và lỗi dùng chung

| File | Dùng để làm gì |
|---|---|
| `config.py` | Cấu hình ở MỘT nơi. Chỉ khoá bí mật, địa chỉ máy chủ và tên model đọc từ biến môi trường / `app/.env` (danh sách ở đầu file và ở `.env.example`); mọi thông số khác (thời gian chờ, ngưỡng chất lượng, giới hạn theo gói, số luồng) là hằng số cố định, chọn theo giá trị đang chạy thật. `tests/test_config.py` bảo đảm không file nào khác đọc biến môi trường. |
| `errors.py` | Mọi lỗi nghiệp vụ ở một chỗ: bảng mã `ErrorCode` (mã HTTP + câu báo mặc định) và các lớp lỗi (`AppError`, `InvalidRequest`, `OutlineExpired`, `InvalidOutline`, `OutlineTooLong`, `OutlineRevisionFailed`, `RevisionLimitReached`, `DeckMismatch`) và `TaskCancelledError` (tín hiệu huỷ task, không phải `AppError`). Không phụ thuộc HTTP; `api/errors.py` đổi chúng thành phản hồi. |

Mọi module đọc cấu hình bằng `from core.config import TEN_BIEN` (riêng máy tự host đọc qua hàm `llm_primary_base_url()`,
`llm_primary_model()`, `llm_primary_api_key()` vì giá trị được đọc lại mỗi lần gọi). Không ghi khoá thật vào mã; khoá đặt
trong `app/.env` (không commit) hoặc biến môi trường của Docker. Muốn đổi một thông số cố định thì sửa trong `config.py` và commit.
