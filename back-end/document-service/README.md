# Document Service - Điều phối tạo & chỉnh sửa slide bằng AI

## 1. Giới thiệu
Document Service là dịch vụ trung tâm của nghiệp vụ tạo slide. Dịch vụ quản lý bài trình chiếu (project), tài liệu nguồn, từng trang slide, nhật ký tác vụ AI và bộ kịch bản bài giảng. Việc sinh nội dung do `ai-service` (Python/FastAPI) thực hiện; Document Service gọi sang đó, theo dõi tiến độ, lưu kết quả thành các trang slide rồi trừ hạn mức qua `subscription-service`. Frontend tự dựng giao diện, chỉnh sửa và xuất PDF/PPTX từ dữ liệu trang này.

---

## 2. Công nghệ
- Java 21, Spring Boot 3.2, Spring Security (JWT HS256), Spring Data JPA/Hibernate, Spring Cloud OpenFeign, `@Async` cho các tác vụ chạy lâu.
- **MySQL** (`document_service_db`), `ddl-auto: update`; địa chỉ mặc định có `createDatabaseIfNotExist=true`.
- **Redis** làm bộ nhớ đệm cho danh sách bài trình chiếu (cache `projects`, tự xóa khi có thay đổi).
- **S3** (AWS S3 mặc định, hoặc kho tương thích S3 nếu đặt `AWS_S3_ENDPOINT`) lưu tài liệu nguồn và tệp slide của bộ kịch bản.
- Gọi `ai-service` bằng HTTP (`RestTemplate`), gọi `subscription-service` bằng OpenFeign (`SubscriptionClient`).
- Cổng mặc định `8082`, `context-path` là `/api/document`. Giới hạn tải lên 50MB.
- Dịch vụ **không** dùng RabbitMQ để gửi hay nhận thông điệp (cấu hình RabbitMQ có sẵn nhưng chưa dùng).

---

## 3. Cấu trúc xử lý

| Lớp | Trách nhiệm |
|---|---|
| `ProjectService` | Tạo bài, lập dàn ý, chạy sinh slide bất đồng bộ, tiến độ, hủy tác vụ, danh sách và xóa bài |
| `SlideDeckService` | Chuyển bản deck JSON do AI trả về thành các trang slide, giữ lại phần người dùng đã sửa |
| `SlidePageService` | Đọc, sửa từng trang và đồng bộ toàn bộ trang slide |
| `SlideRevisionService` | Nhờ AI chỉnh sửa bài đã có (quota, gọi AI, lưu hoặc khôi phục khi lỗi) |
| `ProjectStatisticsService` | Số liệu thống kê cho statistic-service và trang cá nhân |
| `ProjectImageProxyService` | Tải ảnh của một bài qua máy chủ, chỉ cho phép địa chỉ thuộc bài đó |
| `ProjectNameGenerator`, `TextEncodingFixer` | Đặt tên bài từ yêu cầu; sửa chữ tiếng Việt bị lỗi mã hóa hai lần |
| `SourceDocumentService` | Tải lên, liệt kê, xóa tài liệu nguồn |
| `LectureScriptService`, `ScriptSetService` | Kịch bản bài giảng và các bộ kịch bản đã lưu |
| `AiService` | Gọi `ai-service` |

---

## 4. Luồng nghiệp vụ chính

### 4.1. Tạo bài trình chiếu
1. (Tùy chọn) **Lập dàn ý**: `POST /outline` trả về `taskId`; `GET /outline/{taskId}` xem kết quả; `POST /outline/{taskId}/revise` nhờ AI sửa dàn ý. Bước này chưa tạo bài và chưa trừ hạn mức. Chỉ người đã lập dàn ý mới đọc hoặc dùng được nó (danh sách này lưu trong bộ nhớ của tiến trình).
2. `POST /projects` tạo bài với trạng thái 0 (đang tạo). Nguồn nội dung là tài liệu đã tải lên (`sourceDocId`) hoặc địa chỉ tệp (`fileUrl`, `fileName`, `fileSize`), hoặc chỉ là yêu cầu (prompt) bằng văn bản; kèm, mẫu giao diện, chế độ (`lecture` bài giảng hoặc `presentation` thuyết trình) và dàn ý đã duyệt.
3. Trước khi tạo, dịch vụ kiểm tra hạn mức `MAX_SLIDES_PER_DAY` và tính cả các bài đang tạo trong 25 phút gần nhất, để nhiều yêu cầu cùng lúc không cùng vượt hạn mức. Các yêu cầu tạo của cùng một người dùng được xếp hàng từng cái một.
4. `generateSlidesAsync` (chạy nền) gửi yêu cầu sang `ai-service` (`/api/generate-slide-spec`), lấy `ai_task_id`, đợi kết quả, lưu `slide_pages`, rồi **trừ hạn mức khi bài hoàn thành**.
5. Frontend gọi `GET /projects/{id}/progress` để theo dõi (`processing`, `completed`, `failed`) và `GET /projects/{id}/task-logs` để xem nhật ký. `POST /projects/{id}/cancel` hủy tác vụ đang chạy, đánh dấu bài thất bại.
6. Trạng thái bài (`status`): 0 đang tạo, 1 hoàn thành, 2 thất bại. Trạng thái tác vụ AI: 0 chờ, 1 đang xử lý, 2 thành công, 3 thất bại.

### 4.2. Nhập bài từ PowerPoint
`POST /projects/import` (tên và mẫu giao diện) tạo một bài rỗng **không qua bước sinh bằng AI**; frontend đã đọc xong tệp `.pptx` (qua template-service) rồi điền các trang ngay sau đó bằng `POST /projects/{id}/pages/sync`.

### 4.3. Chỉnh sửa
- **Thủ công**: `POST /projects/{projectId}/pages/{pageId}` sửa một trang; `POST /projects/{id}/pages/sync` đồng bộ toàn bộ trang (thêm, xóa, đổi thứ tự).
- **Nhờ AI** (`POST /projects/{id}/revise`): kiểm tra và **trừ trước** hạn mức `MAX_REVISIONS_PER_DAY`, gửi yêu cầu cùng deck hiện tại sang AI. Nếu thất bại thì hoàn lại hạn mức và khôi phục tác vụ thành công trước đó, bài không bị hỏng. Frontend theo dõi tiến độ rồi tải lại các trang.
- `POST /projects/{id}` đổi tên hoặc thông tin bài.

### 4.4. Tài liệu nguồn
`POST /source-documents/upload` nhận PDF hoặc DOCX và lưu vào S3 theo khóa `documents/<userId>/<uuid>_<tên>`. Chỉ chủ sở hữu được dùng hoặc xóa tài liệu của mình.

### 4.5. Kịch bản bài giảng (`/lecture-script`)
Từ một bộ slide `.pptx`, AI viết lời thoại cho từng slide. Người dùng có thể nhờ AI sửa hoặc dịch, xuất ra Excel (`/export`) hoặc ghi lời thoại vào ghi chú của slide rồi xuất `.pptx` (`/export-pptx`). Các bộ kịch bản được lưu trong bảng `script_sets` (`/sets`), cùng tệp slide gốc lưu trên S3.

### 4.6. Thống kê nội bộ
`GET /internal/projects/dashboard-stats` và `/internal/projects/user-stats` phục vụ statistic-service. Gateway chặn `/internal/`, nên chỉ các service gọi trực tiếp với nhau mới dùng được.

---

## 5. Bảng cơ sở dữ liệu (MySQL)

| Bảng | Nội dung |
|---|---|
| `projects` | id, name, owner_id, source_doc_id, template_id, initial_prompt, slide_url, status, ai_task_id, presentation_mode, learning_objectives, deck_master |
| `slide_pages` | id, project_id, page_index, title, bullets, notes, chart, table_data, rich_text, elements (LONGTEXT), image_url, layout, primary_visual, likely_multi_pptx_slides, pedagogical_role, source_pages |
| `ai_task_logs` | id, project_id, task_type (0 trích xuất văn bản, 1 sinh ảnh), status, error_message, started_at, completed_at |
| `source_documents` | id, user_id, file_name, file_type (0 PDF, 1 DOCX, 2 văn bản nhập tay), file_size, url |
| `script_sets` | id, user_id, name, prompt, item_count, total_words, total_minutes, content |

Mọi bảng có cột audit (`created_at`, `updated_at`, `created_by`, `updated_by`) và `is_active` (xóa mềm).

---

## 6. Danh sách API

Đường dẫn dưới đây chưa gồm `/api/document`. Qua Gateway địa chỉ đầy đủ là `/api/document/...`. Mọi API cần JWT, trừ `/internal/**` và `/actuator/**`; mỗi người dùng chỉ truy cập được dữ liệu của mình.

| Nhóm | Phương thức và đường dẫn |
|---|---|
| Dàn ý | `POST /outline`, `GET /outline/{taskId}`, `POST /outline/{taskId}/revise` |
| Bài trình chiếu | `POST /projects`, `POST /projects/import`, `GET /projects` (tìm kiếm, phân trang), `GET /projects/{id}`, `POST /projects/{id}`, `DELETE /projects` (theo danh sách id) |
| Tiến độ | `GET /projects/{id}/progress`, `GET /projects/{id}/task-logs`, `POST /projects/{id}/cancel` |
| Chỉnh sửa | `GET /projects/{id}/pages`, `POST /projects/{projectId}/pages/{pageId}`, `POST /projects/{id}/pages/sync`, `POST /projects/{id}/revise`, `POST /theme-brief` |
| Ảnh | `GET /projects/{id}/image-proxy` |
| Tài liệu nguồn | `POST /source-documents/upload`, `GET /source-documents`, `GET /source-documents/{id}`, `GET /source-documents/{id}/view`, `GET /source-documents/view-url`, `DELETE /source-documents` |
| Kịch bản | `POST /lecture-script`, `/revise`, `/translate`, `GET /status/{taskId}`, `POST /export`, `POST /export-pptx`, `GET\|POST /sets`, `GET\|PUT\|DELETE /sets/{id}`, `PUT /sets/{id}/decks/{itemId}` (đều dưới `/lecture-script`) |
| Nội bộ | `GET /internal/projects/dashboard-stats`, `GET /internal/projects/user-stats` |

---

## 7. Cấu hình & biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DOCUMENT_SERVICE_PORT` | `8082` | Cổng |
| `DOC_DB_URL` (hoặc `DB_URL`) | `jdbc:mysql://localhost:3307/document_service_db?createDatabaseIfNotExist=true` | MySQL |
| `DOC_DB_USERNAME`, `DOC_DB_PASSWORD` | (xem `application.yml`) | Tài khoản CSDL |
| `REDIS_URL` | `redis://localhost:6379` | Redis (bộ nhớ đệm) |
| `JWT_SIGNER_KEY` | (xem `application.yml`) | Khóa ký JWT, trùng với các service khác |
| `AI_URL` | một địa chỉ IP cố định trong `application.yml` | Địa chỉ `ai-service`. **Luôn đặt lại** cho môi trường của bạn (Docker Compose đã đặt sẵn) |
| `APP_SUBSCRIPTION_SERVICE_URL` (hoặc `SUBSCRIPTION_SERVICE_URL`) | `http://localhost:8084` | Địa chỉ subscription-service (không kèm `context-path`) |
| `AWS_ACCESS_KEY`, `AWS_SECRET_KEY` | không có | **Bắt buộc**, khóa truy cập S3 |
| `AWS_REGION` | `ap-southeast-1` | Vùng của bucket |
| `AWS_S3_BUCKET` | không có | **Bắt buộc**, tên bucket |
| `AWS_S3_ENDPOINT`, `AWS_S3_PUBLIC_ENDPOINT` | rỗng | Chỉ đặt khi dùng kho tương thích S3 tự dựng |
| `RABBIT_HOST`, `RABBIT_USER`, `RABBIT_PASS`, `RABBIT_VHOST` | không có | Khai báo bắt buộc theo `application.yml` dù service chưa dùng RabbitMQ |

---

## 8. Chạy dự án

### Docker Compose
```bash
docker compose up -d --build document-service
```
Cần MySQL, Redis; để sinh slide cần thêm `ai-service`, `ai-worker` và `subscription-service`.

### Chạy trực tiếp
Yêu cầu: JDK 21, MySQL, Redis, một bucket S3.
```bash
mvn clean package -DskipTests
java -jar target/document-service-0.0.1-SNAPSHOT.jar
```

### Chạy test
```bash
mvn test
```
Có test cho `ImportedSlideReviser`, `ProjectNameGenerator` và `TextEncodingFixer`. Test nạp context (`DocumentServiceApplicationTests`) cần MySQL.
