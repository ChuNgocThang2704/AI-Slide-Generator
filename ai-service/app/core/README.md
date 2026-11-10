# core/ — cấu hình và lỗi dùng chung

| File | Dùng để làm gì |
|---|---|
| `config.py` | Đọc cấu hình từ biến môi trường và file `.env` (`ai-service/.env`, `app/.env`): địa chỉ, khoá và model của máy tự host và Gemini, giới hạn theo gói, thư mục `uploads/` và `outputs/`. |
| `errors.py` | Lỗi nghiệp vụ không phụ thuộc HTTP. `InvalidRequest` (yêu cầu không hợp lệ) được `main.py` đổi thành HTTP 400. |

Mọi module đọc cấu hình bằng `from core.config import TEN_BIEN`. Không ghi khoá thật vào mã; khoá đặt trong `app/.env`
(không commit) hoặc biến môi trường của Docker.
