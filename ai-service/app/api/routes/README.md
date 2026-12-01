# routes/ — các endpoint HTTP

Mỗi file là một nhóm endpoint. Route chỉ làm phần HTTP: đọc form hoặc JSON, kiểm tra đầu vào, nhận đối tượng dùng
chung qua `Depends` (xem `../deps.py`), nhận và trả dữ liệu theo schema trong `../../schemas/`, gọi service rồi trả kết quả. Việc lâu được giao thành task chạy
nền và giao diện hỏi tiến độ ở `/api/status/{task_id}`.

| Endpoint | File | Việc |
|---|---|---|
| `GET /` | `health.py` | Kiểm tra dịch vụ còn sống |
| `POST /api/generate-slide-spec` | `generation.py` | Tạo bài (hoặc chỉ lập dàn ý để duyệt), trả `task_id` |
| `POST /api/adopt-slide-spec` | `generation.py` | Nhận bài có sẵn từ trình soạn làm điểm xuất phát cho lần sửa |
| `POST /api/revise-outline` | `generation.py` | AI sửa dàn ý đang duyệt theo yêu cầu của người dùng, trả dàn ý mới và số lần sửa còn lại |
| `POST /api/revise-slide-spec` | `revision.py` | Sửa bài đã hoàn thành theo lời nhắn, trả `task_id` |
| `GET /api/status/{task_id}`, `POST /api/cancel/{task_id}` | `tasks.py` | Tiến độ, kết quả, huỷ task |
| `POST /api/theme-brief` | `theme.py` | AI chọn phong cách mẫu slide theo chủ đề |
| `POST /api/lecture-script/*` | `lecture_script.py` | Kịch bản thuyết trình: viết, viết lại, dịch, xuất Excel, ghi vào PPTX |

Mọi URL và tên tham số giữ nguyên như Document Service (Java) đang gọi; chi tiết ở `../../api_specification.md`.
`__init__.py` liệt kê các router (`ALL_ROUTERS`) để `main.py` gắn vào ứng dụng.

## Các file

| File | Dùng để làm gì |
|---|---|
| `generation.py` | Endpoint tạo bài: nhận yêu cầu (lời nhắn và/hoặc file) và giao task tạo bài; nhận một bài có sẵn từ trình soạn. |
| `health.py` | Endpoint kiểm tra dịch vụ: AI service còn sống không (Docker và máy chủ dùng để kiểm tra tiến trình). |
| `lecture_script.py` | Endpoint kịch bản thuyết trình cho một bộ slide người dùng tải lên: viết kịch bản, viết lại theo lời nhắn, dịch lời thoại, xuất ra Excel hoặc ghi vào phần ghi chú của chính file PPTX. |
| `revision.py` | Endpoint sửa bài: nhận lời nhắn sửa một bài đã hoàn thành và giao task sửa bài. |
| `tasks.py` | Endpoint theo dõi task: hỏi trạng thái, tiến độ, kết quả của một task, và yêu cầu huỷ task đang chạy. |
| `theme.py` | Endpoint chọn phong cách mẫu slide: AI đọc chủ đề của bài và đề xuất màu, kiểu chữ, hoạ tiết. |
