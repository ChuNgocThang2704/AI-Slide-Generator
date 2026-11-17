# Template Service - Kho mẫu giao diện slide

## 1. Giới thiệu
Template Service quản lý các mẫu giao diện slide. Một mẫu có thể là:
- **Mẫu dùng chung** do hệ thống cung cấp (`is_premium` đánh dấu mẫu dành cho gói trả phí).
- **Mẫu PowerPoint của người dùng** (`CUSTOM_PPTX`): người dùng tải một tệp `.pptx`, dịch vụ phân tích bố cục, màu sắc, hình ảnh để dùng làm mẫu.
- **Mẫu AI sinh ra** (`GENERATED_THEME`): lưu từ một mã giao diện do AI tạo theo yêu cầu.
- **Bài đã nhập để chỉnh sửa** (`IMPORT_PPTX`): mở một bộ slide thật từ tệp `.pptx`, giữ nguyên từng slide để chỉnh sửa.

Dịch vụ cũng ghép nội dung slide vào bố cục phù hợp của mẫu (`/{id}/match`) để trình soạn thảo hiển thị.

---

## 2. Công nghệ
- Java 21, Spring Boot 3.2, Spring Security (JWT HS256), Spring Data JPA/Hibernate.
- **MySQL** (`template_service_db`). `ddl-auto: update`; địa chỉ mặc định có `createDatabaseIfNotExist=true` nên database tự được tạo.
- **Apache POI** để đọc tệp `.pptx` (`PowerPointTemplateParser`).
- **S3** để lưu tệp mẫu và hình ảnh của mẫu (AWS S3 mặc định, hoặc kho tương thích S3 nếu đặt `AWS_S3_ENDPOINT`).
- Cổng mặc định `8083`, `context-path` là `/api/template`. Giới hạn tải lên 50MB.

---

## 3. Chức năng chính

### 3.1. Phân tích mẫu PowerPoint
Khi tải một tệp `.pptx` (`POST /custom`), dịch vụ:
1. Kiểm tra đuôi tệp, sai định dạng trả `INVALID_FILE_FORMAT`.
2. Đọc từng layout, lấy màu chủ đạo, màu nền, phần tử văn bản, hình, hình khối và lưu thành `manifest_json` (`TemplateManifest`). Tệp lỗi trả `INVALID_TEMPLATE_FILE`.
3. Tải tệp gốc lên S3 (`templates/custom/...`) và lưu hình ảnh của mẫu thành các tệp riêng.
4. Tạo bản ghi `templates` với `source_type = CUSTOM_PPTX`, `parse_status = READY`.

`POST /custom/{id}/reparse` đọc lại tệp đã lưu bằng trình phân tích mới nhất (khi trình phân tích được nâng cấp).

### 3.2. Nhập bộ slide để chỉnh sửa
`POST /import` phân tích một tệp `.pptx` giữ nguyên **từng slide** (chữ, ảnh, hình theo đúng thứ tự) thay vì rút gọn thành bố cục mẫu. Kết quả đồng thời lưu thành một mẫu riêng (`IMPORT_PPTX`).

### 3.3. Ghép nội dung vào bố cục
`POST /{id}/match` nhận nội dung một slide, chọn bố cục phù hợp nhất (`TemplateLayoutMatcher`) và trả về các phần tử đã đặt vị trí. Đường dẫn hình `asset:<tên>` trong mẫu được đổi thành địa chỉ có thể tải qua `/template/public/assets/{id}/{tên}`.

### 3.4. Mẫu do AI sinh
`POST /custom/generated` lưu một mẫu từ mã giao diện ngắn (trường `code`, lưu ở `description`). Lưu cùng một mã hai lần chỉ trả lại mẫu đã có của chính người dùng.

### 3.5. Quyền xem và quyền sở hữu
- Mẫu `CUSTOM_PPTX`, `GENERATED_THEME` và `IMPORT_PPTX` là **riêng tư**: chỉ người tạo (`created_by`) xem, khớp và xóa được. Người khác truy cập sẽ nhận `TEMPLATE_NOT_FOUND`.
- Danh sách `GET /get-all` gồm mẫu dùng chung và mẫu riêng của người đang đăng nhập. `GET /public` chỉ gồm mẫu dùng chung.
- Hình ảnh của mẫu được tải công khai theo `id` ngẫu nhiên (UUID) để thẻ `<img>` hiển thị được.
- Hiện **chưa có kiểm tra vai trò ADMIN** ở các API tạo, sửa mẫu dùng chung và danh mục: mọi người dùng đã đăng nhập đều gọi được. Việc xóa thì chỉ áp dụng cho mẫu riêng của chính chủ.

---

## 4. Bảng cơ sở dữ liệu (MySQL)

| Bảng | Nội dung |
|---|---|
| `categories` | id, name (duy nhất), description |
| `templates` | id, category_id, name, description, s3_url, num_slides, is_premium, source_type, parse_status, primary_color, background_color, manifest_json (LONGTEXT) |

Cả hai bảng đều có cột audit (`created_at`, `updated_at`, `created_by`, `updated_by`) và `is_active` (xóa mềm).

---

## 5. Danh sách API

Đường dẫn dưới đây chưa gồm `/api/template`. Qua Gateway địa chỉ đầy đủ là `/api/template/...`. Mọi API cần JWT, trừ `/public/**`.

| Phương thức | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/get-all?search=&page=&size=` | Mẫu dùng chung và mẫu riêng của tôi, có phân trang |
| GET | `/public?search=&page=&size=` | Chỉ mẫu dùng chung (không cần JWT) |
| GET | `/{id}` | Chi tiết một mẫu |
| GET | `/{id}/view` | Địa chỉ ký sẵn (presigned URL) để xem tệp mẫu |
| GET | `/public/assets/{id}/{name}` | Hình ảnh của mẫu, công khai, cache 7 ngày |
| POST | `/upload` | Tải một tệp `.pptx` lên S3 và trả địa chỉ (chưa tạo mẫu) |
| POST | `/custom` | Tải và phân tích `.pptx` thành mẫu riêng (tham số `file`, tùy chọn `name`) |
| POST | `/custom/generated` | Lưu mẫu AI sinh từ `code` |
| POST | `/custom/{id}/reparse` | Phân tích lại mẫu riêng |
| POST | `/import` | Nhập bộ slide `.pptx` để chỉnh sửa |
| POST | `/{id}/match` | Ghép nội dung slide vào bố cục |
| POST | `/save` | Tạo hoặc cập nhật bản ghi mẫu (tên, mô tả, `is_premium`, danh mục, `s3_url`) |
| DELETE | `/custom/{id}` | Xóa mẫu riêng của tôi cùng hình ảnh |
| DELETE | `/delete` | Xóa nhiều mẫu riêng theo danh sách id |
| GET | `/categories?search=&page=&size=` | Danh sách danh mục |
| GET | `/categories/{id}` | Một danh mục |
| POST | `/categories` | Tạo hoặc sửa danh mục |
| DELETE | `/categories` | Xóa danh mục theo danh sách id |

Các đường dẫn `/public/**` và `/actuator/**` không cần JWT; Gateway cũng mở riêng `/api/template/public/assets/`.

---

## 6. Cấu hình & biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `TEMPLATE_SERVICE_PORT` | `8083` | Cổng |
| `TEMPLATE_DB_URL` (hoặc `DB_URL`) | `jdbc:mysql://localhost:3307/template_service_db?createDatabaseIfNotExist=true` | MySQL |
| `TEMPLATE_DB_USERNAME`, `TEMPLATE_DB_PASSWORD` | (xem `application.yml`) | Tài khoản CSDL |
| `JWT_SIGNER_KEY` | (xem `application.yml`) | Khóa ký JWT, trùng với các service khác |
| `AWS_ACCESS_KEY`, `AWS_SECRET_KEY` | không có | **Bắt buộc** (không có giá trị mặc định), khóa truy cập S3 |
| `AWS_REGION` | `ap-southeast-1` | Vùng của bucket |
| `AWS_S3_BUCKET` | không có | **Bắt buộc**, tên bucket |
| `AWS_S3_ENDPOINT`, `AWS_S3_PUBLIC_ENDPOINT` | rỗng | Chỉ đặt khi dùng kho tương thích S3 tự dựng |

---

## 7. Chạy dự án

### Docker Compose
```bash
docker compose up -d --build template-service
```

### Chạy trực tiếp
Yêu cầu: JDK 21, MySQL và một bucket S3.
```bash
mvn clean package -DskipTests
java -jar target/template-service-0.0.1-SNAPSHOT.jar
```

### Chạy test
```bash
mvn test
```
Có test cho trình phân tích PowerPoint và quyền sở hữu mẫu. Test nạp context (`TemplateServiceApplicationTests`) cần MySQL thật.
