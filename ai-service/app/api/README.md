# api/ — lớp HTTP

| Mục | Dùng để làm gì |
|---|---|
| `deps.py` | Dependency injection: tạo các đối tượng dùng chung một lần lúc khởi động (`build_app_services`) và đưa cho route qua `Depends` (`QueueDep`, `FileProcessorDep`, `ExtractorFactoryDep`). Worker dựng các đối tượng này bằng cùng hàm. |
| `errors.py` | Đổi mọi lỗi thành phản hồi cùng khung với response thành công `{"code", "message", "data"?}` (`schemas/response.py`): lỗi nghiệp vụ (`core/errors.py`), đường dẫn không có (404/405), form thiếu hoặc sai trường (422, `data.errors`), lỗi ngoài dự kiến (500, không lộ nội dung lỗi). |
| `routes/` | Các endpoint, mỗi file một nhóm (xem `routes/README.md`). |

Route chỉ đọc request (qua schema trong `../schemas/`), gọi service và trả response; không chứa logic nghiệp vụ.
Route trả kết quả bằng `return ok(kết_quả)` và báo lỗi bằng `raise AppError(ErrorCode.X, "câu báo")`; không tự dựng dict trả về, không dùng `HTTPException`.
