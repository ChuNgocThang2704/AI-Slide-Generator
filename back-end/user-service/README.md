# User Service - Định danh, Xác thực & Phân quyền

## 1. Giới thiệu
User Service quản lý tài khoản của hệ thống tạo slide bằng AI: đăng ký, đăng nhập (email và mật khẩu, hoặc Google OAuth2), xác thực email bằng mã OTP, quên và đặt lại mật khẩu, hồ sơ cá nhân, ảnh đại diện, vai trò và quyền hạn (RBAC). Dịch vụ cũng cấp và thu hồi JWT, đồng thời cung cấp chức năng quản lý thành viên cho quản trị viên.

---

## 2. Công nghệ
- **Framework**: Java 21, Spring Boot 3.2, Spring Security (OAuth2 Resource Server, nhận JWT HS256), Spring Data JPA/Hibernate.
- **Cơ sở dữ liệu**: PostgreSQL (`user_service_db`). Hibernate tự cập nhật cấu trúc bảng (`ddl-auto: update`).
- **Redis**: lưu mã OTP, phiên đặt lại mật khẩu, danh sách token đã đăng xuất (blacklist) và mốc thu hồi phiên của tài khoản bị xóa hoặc bị khóa.
- **RabbitMQ**: đẩy yêu cầu gửi email sang hàng đợi `notification_queue`. Việc gửi email do `notification-service` đảm nhiệm.
- **S3**: lưu ảnh đại diện (AWS S3 mặc định, hoặc kho tương thích S3 nếu đặt `AWS_S3_ENDPOINT`).
- Cổng mặc định `8081`. Dịch vụ **không** có `context-path`; khi đi qua API Gateway, tiền tố `/api` được bỏ trước khi chuyển tới đây.

---

## 3. Chức năng chính

### 3.1. Đăng ký và xác thực email
1. `POST /auth/register` tạo tài khoản với vai trò `USER` và trạng thái 0 (mới tạo).
2. Hệ thống sinh mã xác thực 8 chữ số, lưu Redis 15 phút và gửi thông điệp loại `REGISTRATION_VERIFY` vào `notification_queue`.
3. `POST /auth/verify-code` xác nhận mã, đặt `email_verified = true`. `POST /auth/resend-verification` gửi lại mã.
4. Tài khoản chưa xác thực email không đăng nhập được.

### 3.2. Đăng nhập, token và đăng xuất
- **Đăng nhập email/mật khẩu** (`POST /auth/login`): mật khẩu mã hóa BCrypt. Trả về cặp `token` (access) và `refreshToken`.
- **Đăng nhập Google**: `GET /auth/google/login` trả địa chỉ xác thực của Google; sau đó `POST /auth/google/redirect` nhận `code`, đổi lấy thông tin người dùng, tạo mới hoặc liên kết tài khoản rồi cấp token.
- **Token** là JWT HS256 ký bằng `JWT_SIGNER_KEY`, có `sub`, `email`, `scope`, `token_type`, `jti`. Mặc định access có hiệu lực theo cấu hình. Token **không** được lưu trong CSDL.
- **Làm mới token** (`POST /auth/refresh`): kiểm tra refresh token, đưa token cũ vào blacklist rồi cấp cặp mới.
- **Đăng xuất** (`POST /auth/logout`): đưa `jti` của access token vào blacklist Redis với thời gian sống bằng thời hạn còn lại. API Gateway tra blacklist này ở mỗi yêu cầu.
- **Tài khoản bị khóa** (trạng thái 3) hoặc **bị xóa**: không thể đăng nhập (kể cả Google) hay làm mới token; trả `403` mã `1518`. Đồng thời user-service ghi khóa `USER_REVOKED_<userId>` (thời điểm, tính bằng giây) vào Redis, tồn tại bằng thời hạn refresh token. API Gateway từ chối mọi token được cấp tại hoặc trước thời điểm đó, nên các phiên đang mở bị cắt ngay chứ không phải chờ hết hạn. Mở khóa rồi đăng nhập lại sẽ cấp token mới và dùng bình thường.

### 3.3. Quên và đặt lại mật khẩu
1. `POST /auth/forgot-password`: gửi OTP qua email (`RESET_PASSWORD`), lưu Redis 15 phút.
2. `POST /auth/verify-reset-code`: xác nhận OTP, mở phiên đặt lại 5 phút (khóa `RESET_VERIFIED_<email>`).
3. `POST /auth/reset-password`: đặt mật khẩu mới trong thời hạn phiên.

### 3.4. Phân quyền (RBAC)
- Hai vai trò, được tạo sẵn khi khởi động: `USER` (người dùng) và `ADMIN` (quản trị viên). Mỗi tài khoản có **đúng một** vai trò.
- Bốn quyền hạn (`PermissionEnum`), đều cấp cho `ADMIN`; `USER` không có quyền hạn nào:

  | Quyền hạn | Bảo vệ |
  |---|---|
  | `USER_MANAGE` | Quản lý thành viên: `/users`, `/users/admin/**`, `DELETE /users/{userId}`; xem/sửa `/users/{userId}` của người khác |
  | `ROLE_MANAGE` | `/roles/**`, `/permissions/**` |
  | `PACKAGE_MANAGE` | Quản lý gói ở subscription-service |
  | `STATISTIC_VIEW` | Thống kê quản trị ở statistic-service |

- Quyền hạn nằm trong claim `scope` của JWT, các service kiểm bằng `hasAuthority(...)`.
- Tài khoản quản trị mẫu tạo sẵn khi CSDL trống: email `admin@aislide.com`. Mật khẩu mặc định được ghi cứng trong `ApplicationInitConfig` để dùng khi phát triển; **phải đổi ngay** khi triển khai thật.

### 3.5. Quản lý thành viên (quản trị viên)
Tạo, xem, tìm kiếm có phân trang, sửa và xóa mềm tài khoản. Khi tạo mật khẩu tối thiểu 6 ký tự, email không trùng, vai trò mặc định `USER`; chỉ nhận vai trò `USER` hoặc `ADMIN`. Bật quyền quản trị đổi `USER` thành `ADMIN`, tắt thì ngược lại; gói cước không bị ảnh hưởng.

### 3.6. Hồ sơ và ảnh đại diện
- Người dùng tự cập nhật họ tên, ngày sinh, số điện thoại, ảnh đại diện và mật khẩu. Đổi mật khẩu của chính mình cần nhập đúng mật khẩu hiện tại (trừ tài khoản Google chưa từng đặt mật khẩu). Chỉ quản trị viên mới được đổi vai trò.
- Ảnh đại diện: tải lên JPG, PNG hoặc WebP, tối đa 2MB (kiểm tra theo chữ ký tệp),lưu trên S3.

### 3.7. API nội bộ
`POST /internal/users/dashboard-stats` cung cấp số liệu người dùng cho statistic-service. Gateway chặn mọi đường dẫn `/internal/` nên chỉ gọi được trực tiếp giữa các service.

---

## 4. Bảng cơ sở dữ liệu (PostgreSQL)

| Bảng | Nội dung |
|---|---|
| `users` | id, username, password, email, google_id, password_set, status, email_verified, last_login_at và các cột audit |
| `user_profiles` | user_id, full_name, avatar_url, date_of_birth, phone_number |
| `roles` | name, description |
| `permissions` | name, description |
| `user_roles` | user_id, role_name |
| `role_permission` | role_name, permission_name|

Mọi bảng đều có `created_at`, `updated_at`, `created_by`, `updated_by` và `is_active` (xóa mềm).

---

## 5. Danh sách API

Đường dẫn dưới đây là đường dẫn trong service. Qua Gateway thêm tiền tố `/api` (ví dụ `/api/auth/login`).

| Phương thức | Đường dẫn                                          | Mô tả                        |
|---|----------------------------------------------------|------------------------------|
| POST | `/auth/register`                                   | Đăng ký                      |
| POST | `/auth/verify-code`                                | Xác thực email bằng mã       |
| POST | `/auth/resend-verification`                        | Gửi lại mã xác thực          |
| POST | `/auth/login`                                      | Đăng nhập                    |
| POST | `/auth/refresh`                                    | Làm mới token                |
| POST | `/auth/logout`                                     | Đăng xuất, thu hồi token     |
| GET | `/auth/google/login`                               | Lấy địa chỉ đăng nhập Google |
| POST | `/auth/google/redirect`                            | Đăng nhập Google bằng `code` |
| POST | `/auth/forgot-password`                            | Gửi OTP quên mật khẩu        |
| POST | `/auth/verify-reset-code`                          | Xác nhận OTP                 |
| POST | `/auth/reset-password`                             | Đặt mật khẩu mới             |
| GET | `/users/my-info`                                   | Thông tin của tôi            |
| POST | `/users/{userId}`                                  | Cập nhật hồ sơ, mật khẩu |
| GET | `/users/{userId}`                                  | Xem một người dùng |
| POST | `/users/me/avatar`                                 | Tải ảnh đại diện (multipart, trường `file`) |
| GET | `/users/public/avatars/{userId}/{file}`            | Ảnh đại diện                 |
| GET | `/users`                                           | Danh sách, tìm kiếm, phân trang |
| POST | `/users/admin`                                     | Tạo tài khoản |
| GET | `/users/admin/{userId}`                            | Xem tài khoản |
| PUT | `/users/admin/{userId}`                            | Sửa tài khoản |
| DELETE | `/users/{userId}`                                  | Xóa mềm tài khoản |
| GET/POST | `/roles`, DELETE `/roles/{role}`                   | Quản lý vai trò |
| GET/POST | `/permissions`, DELETE `/permissions/{permission}` | Quản lý quyền |

---

## 6. Cấu hình & biến môi trường

Cấu hình ở `src/main/resources/application.yml`, nạp từ biến môi trường hoặc file `.env`. Không ghi giá trị bí mật vào mã nguồn.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `USER_SERVICE_PORT` | `8081` | Cổng |
| `USER_DB_URL`| `user_service_db` | Kết nối PostgreSQL |
| `USER_DB_USERNAME`, `USER_DB_PASSWORD` | | Tài khoản CSDL |
| `REDIS_URL` | `redis://localhost:6379` | Redis |
| `RABBIT_HOST`, `RABBIT_PORT`, `RABBIT_USER`, `RABBIT_PASS`, `RABBIT_VHOST` | không có | **Bắt buộc**, kết nối RabbitMQ |
| `RABBIT_SSL_ENABLED` | `true` | Bật SSL cho RabbitMQ (đặt `false` khi chạy local) |
| `RABBIT_QUEUE` | `notification_queue` | Tên hàng đợi gửi email |
| `JWT_SIGNER_KEY` | | Khóa ký JWT, **phải trùng** với API Gateway |
| `JWT_VALID_DURATION` | `3600` | Thời hạn access token (giây) |
| `JWT_REFRESH_DURATION` | `36000` | Thời hạn refresh token (giây) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_SECRET`, `GOOGLE_REDIRECT_URL` | rỗng | Đăng nhập Google |
| `USER_INFO_URI`, `TOKEN_GOOGLE_URI` | địa chỉ chuẩn của Google | Điểm cuối OAuth2 của Google |
| `AWS_ACCESS_KEY`, `AWS_SECRET_KEY`, `AWS_REGION`, `AWS_S3_BUCKET` | region `ap-southeast-1` | Lưu ảnh đại diện |
| `AWS_S3_ENDPOINT`, `AWS_S3_PUBLIC_ENDPOINT` | rỗng | Chỉ đặt khi dùng kho tương thích S3 tự dựng |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | không có | Khai báo bắt buộc theo `application.yml`; hiện service không tự gửi email, việc đó do notification-service làm |

---

## 7. Chạy dự án

### Docker Compose
Ở thư mục gốc:
```bash
docker compose up -d --build user-service
```

### Chạy trực tiếp
Yêu cầu: JDK 21, PostgreSQL (tạo database `user_service_db`), Redis, RabbitMQ.
```bash
mvn clean package -DskipTests
java -jar target/user-service-0.0.1-SNAPSHOT.jar
```

### Chạy test
```bash
mvn test
```
Các test dịch vụ dùng Mockito. Hai test nạp context (`UserServiceApplicationTests`, `BackEndApplicationTests`) cần CSDL thật hoặc đang đặt sai package, nên có thể lỗi khi không có môi trường đầy đủ.
