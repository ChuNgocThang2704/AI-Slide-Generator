# Phân tích & thiết kế – phần của Dũng

> Bản dùng để ghép vào báo cáo là `Chuong4-PhanTichThietKe-Dung.docx`: đúng 3 use case được phân công (Tạo slide, Xem thống kê, Quản lý hồ sơ), mỗi use case một bảng đặc tả, kèm sơ đồ và bảng CSDL. Các mục UC nhỏ bên dưới chỉ là ghi chú kỹ thuật để tra cứu (thiết kế AI, công thức thống kê, API), không đưa thành use case riêng trong báo cáo.

Ba chức năng: **Tạo slide**, **Xem thống kê**, **Hồ sơ người dùng**.
Ảnh sơ đồ trong `hinh/`, mã nguồn PlantUML trong `diagrams/` (sửa rồi render lại:
`java -jar plantuml.jar -charset UTF-8 -tpng -o ../hinh diagrams/*.puml`).

Nội dung bám theo code nhánh `ai-service` (commit `44f6e36`).

---

## 1. Tác nhân

| Tác nhân | Mô tả |
|---|---|
| Người dùng | Giảng viên/người đã đăng ký. Thuộc một gói FREE / PRO / ULTRA, quyết định hạn mức. |
| Quản trị viên | Người dùng có vai trò ADMIN; kế thừa mọi chức năng của người dùng và xem thống kê toàn hệ thống. |
| AI Service | Hệ thống ngoài (FastAPI + worker Redis) gọi LLM để sinh nội dung slide. |

Biểu đồ use case tổng quát: `hinh/uc-tong-quat.png`.

---

## 2. Chức năng Tạo slide

### 2.1. Danh sách use case

| Mã | Tên | Tác nhân |
|---|---|---|
| UC01 | Tạo slide bằng AI | Người dùng, AI Service |
| UC02 | Theo dõi tiến trình / huỷ tạo slide | Người dùng |
| UC03 | Sửa slide bằng AI | Người dùng, AI Service |
| UC04 | Chỉnh sửa slide trong trình soạn thảo | Người dùng |
| UC05 | Xuất PPTX / PDF | Người dùng |

### 2.2. Đặc tả UC01 – Tạo slide bằng AI

| Mục | Nội dung |
|---|---|
| Tác nhân | Người dùng (chính), AI Service (phụ) |
| Mô tả | Người dùng mô tả chủ đề, có thể kèm tài liệu PDF/DOCX; hệ thống sinh bộ slide hoàn chỉnh (nội dung, ghi chú giảng, bảng, biểu đồ, ảnh minh hoạ). |
| Tiền điều kiện | Đã đăng nhập; còn lượt tạo trong ngày theo gói (FREE 3, PRO 20, ULTRA không giới hạn). |
| Hậu điều kiện | Bản ghi `projects` trạng thái DONE cùng các `slide_pages`; `ai_task_logs` ghi kết quả; trừ 1 lượt `MAX_SLIDES_PER_DAY`. |
| Luồng chính | 1. Người dùng mở trang Tạo slide, nhập yêu cầu, chọn số slide, ngôn ngữ, mẫu slide.<br>2. (Tuỳ chọn) chọn tài liệu có sẵn hoặc tải tài liệu mới; hệ thống lưu file lên S3.<br>3. Người dùng bấm "Tạo".<br>4. document-service kiểm tra yêu cầu hợp lệ và hỏi subscription-service hạn mức còn lại.<br>5. Hệ thống tạo project (CREATE), trả id cho giao diện, rồi gửi yêu cầu sang ai-service ở luồng nền.<br>6. ai-service áp giới hạn theo gói, đưa task vào hàng đợi Redis; worker xử lý theo quy trình ở mục 2.5.<br>7. Giao diện hỏi tiến trình định kỳ và hiển thị phần trăm, giai đoạn.<br>8. Khi xong, document-service lưu các slide, đặt DONE, trừ lượt; giao diện mở trình soạn thảo. |
| Luồng ngoại lệ | 4a. Yêu cầu < 10 ký tự hoặc < 3 từ có nghĩa, hoặc chỉ ghi "tạo slide từ file" → báo "Vui lòng mô tả rõ chủ đề…".<br>4b. Hết lượt trong ngày → `QUOTA_EXCEEDED`, gợi ý nâng cấp gói.<br>4c. Tài liệu chọn thuộc người khác → `ACCESS_DENIED`.<br>6a. Mô hình chính lỗi/quá tải → tự chuyển sang 9Router rồi Gemini.<br>6b. Worker lỗi → project FAILED, ghi `error_message`, không trừ lượt. |
| Yêu cầu phi chức năng | Không chặn request: tạo project trả về ngay, sinh slide chạy nền; có thể huỷ giữa chừng. |

Sơ đồ tuần tự: `hinh/seq-tao-slide.png` (gửi yêu cầu) và `hinh/seq-tao-slide-ai.png` (AI sinh slide, theo dõi tiến trình). Biểu đồ hoạt động của worker: `hinh/act-pipeline-ai.png`.

### 2.3. Đặc tả UC03 – Sửa slide bằng AI

| Mục | Nội dung |
|---|---|
| Tác nhân | Người dùng, AI Service |
| Mô tả | Người dùng ra lệnh bằng ngôn ngữ tự nhiên để AI chỉnh bộ slide đã có. |
| Tiền điều kiện | Project thuộc người dùng, đã DONE; còn lượt sửa trong ngày (FREE 2, PRO 10, ULTRA 30). |
| Hậu điều kiện | Slide được cập nhật; trừ 1 lượt `MAX_REVISIONS_PER_DAY`; thêm một `ai_task_logs`. |
| Luồng chính | 1. Trong trình soạn thảo, người dùng nhập yêu cầu sửa.<br>2. Hệ thống kiểm tra quyền sở hữu và hạn mức, trừ lượt.<br>3. Gửi bộ slide hiện tại + yêu cầu sang ai-service.<br>4. AI chỉ sửa phần liên quan, giữ nguyên phần còn lại.<br>5. Giao diện theo dõi tiến trình rồi hiển thị kết quả. |
| Luồng ngoại lệ | 2a. Hết lượt → `QUOTA_EXCEEDED`. 4a. AI lỗi → khôi phục task trước đó, project trở lại DONE với bộ slide cũ, hoàn lại lượt sửa đã trừ (`/internal/quota/revert`). |

Sơ đồ tuần tự: `hinh/seq-sua-slide-ai.png`.

### 2.4. Đặc tả tóm tắt UC02, UC04, UC05

| UC | Luồng chính | Ghi chú |
|---|---|---|
| UC02 Theo dõi / huỷ | Giao diện gọi `GET /projects/{id}/progress` mỗi vài giây; nút Huỷ gọi `POST /projects/{id}/cancel`, document-service gọi `/api/cancel/{task_id}`, worker dừng ở bước kế tiếp. | Tiến trình 10 → 100% theo giai đoạn. |
| UC04 Chỉnh sửa | Sửa chữ, bố cục, ảnh, bảng, biểu đồ, màu theme; hoàn tác/làm lại; tự lưu bằng `POST /projects/{id}/pages/sync`. | Chỉ chủ sở hữu được sửa. |
| UC05 Xuất | Dựng file PPTX có thể chỉnh sửa (chữ, bảng, biểu đồ gốc của PowerPoint) hoặc PDF ngay trên trình duyệt. | Không tốn lượt AI. |

### 2.5. Thiết kế phần AI (tóm tắt để viết chương mô hình)

| Thành phần | Thiết kế |
|---|---|
| Mô hình | Qwen tự host làm mô hình chính; dự phòng lần lượt 9Router → Gemini. |
| Đầu ra có cấu trúc | Yêu cầu JSON theo schema (guided JSON); nếu hỏng thì sửa (`try_fix_json`) hoặc gọi lại. |
| RAG | Chia đoạn 360 từ, chồng lấn 60; truy hồi lai BM25 (0.45) + embedding MiniLM 384 chiều (0.55); gộp xếp hạng bằng Reciprocal Rank Fusion, k = 60. |
| Phân loại | Nhận diện bài giảng hay thuyết trình để chọn giọng văn và cấu trúc. |
| Hậu xử lý | Cân bằng số slide, loại trùng lặp, lập kế hoạch bảng/biểu đồ/ảnh, kiểm tra chất lượng trang bìa và ảnh. |
| Hạ tầng | ai-service đưa task vào Redis (RPUSH), worker lấy bằng BLPOP; trạng thái/tiến trình lưu trong Redis. |
| Giới hạn theo gói | FREE: 10.000 ký tự tài liệu, 10 slide, 5 ảnh · PRO: 100.000 / 30 / 15 · ULTRA: 350.000 / 50 / 35. |

### 2.6. Biểu đồ lớp

`hinh/class-tao-slide.png`.

---

## 3. Chức năng Xem thống kê

### 3.1. Danh sách use case

| Mã | Tên | Tác nhân |
|---|---|---|
| UC06 | Thống kê doanh thu & giao dịch | Quản trị viên |
| UC07 | Thống kê người dùng & hoạt động AI | Quản trị viên |
| UC08 | Xuất báo cáo Excel (mở rộng UC06, UC07) | Quản trị viên |

### 3.2. Đặc tả UC07 – Thống kê người dùng & hoạt động

| Mục | Nội dung |
|---|---|
| Tác nhân | Quản trị viên |
| Tiền điều kiện | Đăng nhập với vai trò ADMIN. |
| Luồng chính | 1. Quản trị viên mở trang Quản trị, chọn khoảng thời gian (mặc định đầu tháng → hôm nay).<br>2. statistic-service xác định kỳ hiện tại và kỳ trước cùng độ dài.<br>3. Lần lượt lấy dữ liệu từ document-service (số bài, theo tháng/ngày, top người dùng), user-service (đăng ký mới, email chưa xác thực), subscription-service (gói sắp hết hạn, gói của từng người).<br>4. Tính tăng trưởng (%) giữa hai kỳ, số slide trung bình/người, xếp hạng người dùng tích cực, tăng mạnh, giảm mạnh và các cảnh báo.<br>5. Giao diện hiển thị thẻ KPI, biểu đồ theo tháng và theo ngày, bảng xếp hạng. |
| Luồng ngoại lệ | 1a. Không phải ADMIN → 403. 3a. document-service lỗi → báo lỗi tải thống kê; user/subscription-service lỗi → các trường tương ứng để trống. |

UC06 (sơ đồ `hinh/seq-thong-ke-doanh-thu.png`) có cấu trúc tương tự, dữ liệu lấy từ subscription-service: doanh thu VNĐ/USD hai kỳ, số gói đang hoạt động, phân bố theo gói, phân bố trạng thái giao dịch.

Sơ đồ tuần tự: `hinh/seq-thong-ke-admin.png`.

### 3.3. Đặc tả UC13 – Xem thống kê sử dụng (thuộc chức năng Hồ sơ người dùng, đặt ở đây vì dùng chung statistic-service)

| Mục | Nội dung |
|---|---|
| Tác nhân | Người dùng |
| Tiền điều kiện | Đã đăng nhập. |
| Hậu điều kiện | Không thay đổi dữ liệu. |
| Luồng chính | 1. Người dùng vào Tài khoản → tab "Thống kê của tôi", chọn 7 / 30 / 90 ngày.<br>2. statistic-service lấy id người dùng từ JWT.<br>3. document-service trả: số bài kỳ này/kỳ trước/tổng, tổng số slide, phân bố theo trạng thái và kiểu bài, số bài theo ngày, các lượt sinh AI (thành công, lỗi, thời gian từ `started_at` đến `completed_at`).<br>4. statistic-service tính tăng trưởng, tỷ lệ thành công, thời gian sinh trung bình, điền đủ các ngày trống.<br>5. Giao diện hiển thị 4 thẻ KPI, biểu đồ cột theo ngày, phân loại theo kiểu bài và trạng thái. Gói và hạn mức trong ngày xem ở trang Bảng giá, không lặp lại ở đây. |
| Luồng ngoại lệ | 3a. document-service lỗi → hiển thị lỗi và nút Thử lại. |
| Bảo mật | Không nhận `userId` từ request nên không xem được số liệu của người khác; API `/internal/**` bị gateway chặn từ bên ngoài. |

Sơ đồ tuần tự: `hinh/seq-thong-ke-ca-nhan.png`. Biểu đồ lớp: `hinh/class-thong-ke.png`.

### 3.4. Công thức

| Chỉ số | Cách tính |
|---|---|
| Kỳ trước | [start − (end − start), start) |
| Tăng trưởng | (hiện tại − kỳ trước) / kỳ trước × 100%, làm tròn 1 chữ số; kỳ trước = 0 thì không có phần trăm (null), giao diện và Excel ghi "Mới" |
| Slide TB/người (admin) | số bài trong kỳ / số người có tạo bài trong kỳ |
| Tỷ lệ sinh thành công | thành công / (thành công + lỗi); lượt đang chạy không tính |
| Thời gian sinh TB | trung bình (completed_at − started_at) của các lượt thành công |

---

## 4. Chức năng Hồ sơ người dùng

### 4.1. Danh sách use case

| Mã | Tên | Tác nhân |
|---|---|---|
| UC09 | Xem hồ sơ | Người dùng |
| UC10 | Cập nhật thông tin hồ sơ | Người dùng |
| UC11 | Cập nhật ảnh đại diện (tải ảnh lên S3) | Người dùng |
| UC12 | Đổi mật khẩu | Người dùng |
| UC13 | Xem thống kê sử dụng | Người dùng |

### 4.2. Đặc tả UC10 – Cập nhật thông tin hồ sơ

| Mục | Nội dung |
|---|---|
| Tác nhân | Người dùng |
| Tiền điều kiện | Đã đăng nhập. |
| Hậu điều kiện | `user_profiles` được cập nhật; giao diện cập nhật tên/ảnh ở thanh bên. |
| Luồng chính | 1. Người dùng vào Tài khoản → tab Hồ sơ.<br>2. Sửa tên hiển thị, số điện thoại, ngày sinh, URL ảnh đại diện (email chỉ xem).<br>3. Bấm Lưu; giao diện gửi `POST /api/users/{id}`.<br>4. user-service kiểm tra quyền (`ADMIN` hoặc id trùng chủ thể JWT), cập nhật và trả hồ sơ mới. |
| Luồng ngoại lệ | 2a. Tên trống → báo lỗi tại giao diện. 4a. Sửa hồ sơ người khác → 403. 4b. Gửi kèm `roles` mà không phải ADMIN → 403 (chặn tự nâng quyền). |

### 4.3. Đặc tả UC12 – Đổi mật khẩu

| Mục | Nội dung |
|---|---|
| Tác nhân | Người dùng |
| Tiền điều kiện | Đã đăng nhập. |
| Hậu điều kiện | Mật khẩu mới được mã hoá BCrypt; `password_set = true`. |
| Luồng chính | 1. Người dùng nhập mật khẩu hiện tại, mật khẩu mới, xác nhận.<br>2. Giao diện kiểm tra: mới ≥ 8 ký tự, xác nhận khớp, đã nhập mật khẩu hiện tại.<br>3. user-service so khớp mật khẩu hiện tại với bản băm.<br>4. Lưu mật khẩu mới, báo thành công. |
| Luồng thay thế | 1a. Tài khoản tạo bằng Google (mật khẩu ngẫu nhiên, người dùng không biết) → không hiện ô mật khẩu hiện tại; lần đặt đầu tiên không cần mật khẩu cũ. |
| Luồng ngoại lệ | 3a. Sai mật khẩu hiện tại → `CURRENT_PASSWORD_INCORRECT` "Mật khẩu hiện tại không đúng". |
| Lý do thiết kế | Nếu token bị lộ, kẻ tấn công không thể đổi mật khẩu để chiếm tài khoản. |

UC09: giao diện gọi `GET /api/users/my-info`, hiển thị hồ sơ và gói đang dùng.

Sơ đồ tuần tự: `hinh/seq-ho-so.png`. Biểu đồ lớp: `hinh/class-ho-so.png`.

---

## 5. Thiết kế cơ sở dữ liệu (các bảng liên quan)

Mỗi service có CSDL riêng: document-service và template-service dùng MySQL (`document_service_db`, `template_service_db`), user-service và subscription-service dùng PostgreSQL (`user_service_db`, `subscription_service_db`); liên kết giữa các service qua `user_id` (UUID), không có khoá ngoại xuyên service. Các bảng của document-service và user-service có cột kiểm toán (thời điểm tạo/sửa) và `is_active` để xoá mềm.

### document-service

| Bảng | Cột chính | Ý nghĩa |
|---|---|---|
| projects | id, name, owner_id, source_doc_id (FK), template_id, initial_prompt, status (0 CREATE, 1 DONE, 2 FAILED), ai_task_id, presentation_mode, learning_objectives, deck_master | Một bộ slide |
| slide_pages | id, project_id (FK), page_index, title, bullets, notes, chart, table_data, rich_text, elements, image_url, layout, primary_visual, pedagogical_role, source_pages | Một trang slide; các trường JSON lưu dạng TEXT |
| ai_task_logs | id, project_id (FK), task_type (0 sinh nội dung, 1 sinh ảnh), status (0 chờ, 1 đang chạy, 2 thành công, 3 lỗi), error_message, started_at, completed_at | Nhật ký mỗi lượt AI, dùng cho thống kê |
| source_documents | id, user_id, file_name, file_type (0 PDF, 1 DOCX), file_size, url | Tài liệu nguồn trên S3 |
| project_exports | id, project_id (FK), export_type (0 PPTX, 1 PDF), s3_url | File đã xuất |

### user-service

| Bảng | Cột chính | Ý nghĩa |
|---|---|---|
| users | id, username, email (unique), password (BCrypt), google_id (unique), status, email_verified, password_set, last_login_at | Tài khoản |
| user_profiles | user_id (PK, FK), full_name, avatar_url, date_of_birth, phone_number | Hồ sơ 1–1 với users |
| roles | name (PK), description | ADMIN, USER_FREE, USER_PRO, USER_ULTRA |
| user_roles | user_id, role_name | Nhiều–nhiều |

### subscription-service (đọc khi thống kê)

| Bảng | Cột chính | Ý nghĩa |
|---|---|---|
| subscription_packages | id, code, name, price_vnd, price_usd, billing_cycle | Gói |
| package_features | id, package_id (FK), feature_key, feature_value | Hạn mức của gói (MAX_SLIDES_PER_DAY…) |
| user_subscriptions | id, user_id, package_id (FK), start_date, expire_date, status, payment_*, paid_at | Gói người dùng đang dùng |
| user_feature_usages | id, user_id, feature_key, usage_value, last_reset_time | Lượt đã dùng trong ngày |
| subscription_history | id, user_id, action, previous_package_code, new_package_code, note | Lịch sử nâng cấp |

---

## 6. Danh sách API

| Chức năng | Phương thức & đường dẫn (qua gateway `/api`) | Quyền |
|---|---|---|
| Tải tài liệu | POST /document/source-documents/upload | Đăng nhập |
| Tạo slide | POST /document/projects | Đăng nhập |
| Tiến trình | GET /document/projects/{id}/progress | Chủ sở hữu |
| Huỷ | POST /document/projects/{id}/cancel | Chủ sở hữu |
| Sửa bằng AI | POST /document/projects/{id}/revise | Chủ sở hữu |
| Lưu slide | POST /document/projects/{id}/pages/sync | Chủ sở hữu |
| Thống kê doanh thu | GET /statistic/dashboard/revenue | ADMIN |
| Thống kê người dùng | GET /statistic/dashboard/users | ADMIN |
| Xuất báo cáo Excel | GET /statistic/dashboard/export?report=revenue\|users | ADMIN |
| Thống kê sử dụng (hồ sơ) | GET /statistic/dashboard/me | Đăng nhập |
| Xem hồ sơ | GET /users/my-info | Đăng nhập |
| Cập nhật hồ sơ / mật khẩu | POST /users/{id} | Chủ sở hữu hoặc ADMIN |
| Tải ảnh đại diện | POST /users/me/avatar (multipart) | Đăng nhập (chỉ ảnh của chính mình) |
| Xem ảnh đại diện | GET /users/public/avatars/{userId}/{tên ngẫu nhiên} | Công khai |

API nội bộ giữa các service (`/internal/**`) không đi qua gateway; gateway trả 404 nếu bị gọi từ ngoài.
