# schemas/ — dữ liệu vào và ra của các endpoint

Model Pydantic mô tả request và response. Trang `/docs` (Swagger) đọc từ đây nên ghi đúng từng endpoint nhận gì,
trả gì.

- **Request dạng form.** Document Service (Java) gửi multipart form (có thể kèm file), nên mỗi model request có
  `as_form` đọc từng ô `Form(...)` rồi dựng model; route nhận nó qua `Depends(Model.as_form)`. Ô để trống được hiểu
  là không có giá trị, giống hệt cách đọc form trước đây. (Không dùng kiểu "form model" của FastAPI vì nó không đi
  chung được với ô tải file.)
- **Response.** Mọi response có cùng khung `{code, message, data}` (`response.py`): route `return ok(kết_quả)` và khai báo
  `response_model=ApiResponse[Model]`, `Model` là phần `data`. Lỗi dùng cùng khung (`api/errors.py`).
  Route khai báo `response_model`. `TaskStatus` giữ mọi trường hàng đợi ghi thêm (`extra="allow"`);
  các endpoint có trường tuỳ chọn dùng `response_model_exclude_none`/`exclude_unset` để JSON giữ nguyên như trước.

| File | Dùng để làm gì |
|---|---|
| `response.py` | Khung response chung `ApiResponse[T]` (`code`, `message`, `data`), `ErrorResponse` và hàm `ok()`. Route không tự dựng dict trả về. |
| `common.py` | Model dùng chung: thông tin dịch vụ, task đã nhận, trạng thái và huỷ task. |
| `generation.py` | Request và response của tạo bài (`/api/generate-slide-spec`) và nhận bài có sẵn (`/api/adopt-slide-spec`). |
| `revision.py` | Request và response của sửa bài theo lời nhắn (`/api/revise-slide-spec`). |
| `theme.py` | Response của chọn phong cách mẫu slide (`/api/theme-brief`). |
| `lecture_script.py` | Request và response của kịch bản thuyết trình (`/api/lecture-script/*`). |
