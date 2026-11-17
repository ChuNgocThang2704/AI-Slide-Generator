# Notification Service - Gửi email bất đồng bộ

## 1. Giới thiệu
Notification Service là dịch vụ chạy ngầm, không có cơ sở dữ liệu và **không có API HTTP nào cho client**. Dịch vụ lắng nghe một hàng đợi **RabbitMQ**; các service khác (hiện là user-service) chỉ cần đẩy một thông điệp vào hàng đợi, dịch vụ này sẽ dựng email HTML từ mẫu và gửi qua SMTP.

---

## 2. Công nghệ
- Java 21, Spring Boot 3.2, Spring AMQP (RabbitMQ), Spring Boot Starter Mail (`JavaMailSender`), Thymeleaf.
- Thông điệp được chuyển đổi JSON bằng `Jackson2JsonMessageConverter`.
- Cổng mặc định `8090`. Trong Docker Compose không mở cổng này ra ngoài vì không có API nào để gọi.

---

## 3. Cơ chế hoạt động

### 3.1. Nhận thông điệp
- `EmailConsumer` lắng nghe hàng đợi `${RABBIT_QUEUE}` (mặc định `notification_queue`). Hàng đợi được khai báo bền vững (durable) ở `RabbitConfig`, nên tự được tạo nếu chưa có.
- Nội dung thông điệp (`EmailRequest`):

| Trường | Ý nghĩa |
|---|---|
| `to` | Email người nhận |
| `type` | Loại thư, dùng để chọn cách gửi |
| `payload` | Các biến điền vào mẫu thư (`code`, `email`, ...) |
| `subject` | Có trong cấu trúc nhưng **không được dùng**; tiêu đề do từng loại thư quyết định |

### 3.2. Các loại thư hiện có (mẫu thiết kế Strategy)
Mỗi loại thư là một bean `EmailStrategy` đặt theo tên của `type`:

| `type` | Tiêu đề | Mẫu Thymeleaf | Dùng cho |
|---|---|---|---|
| `REGISTRATION_VERIFY` | `[LecGen] Mã xác thực tài khoản` | `verification-email.html` | Gửi mã xác thực khi đăng ký |
| `RESET_PASSWORD` | `[PSlideAI] Yêu cầu đặt lại mật khẩu` | `reset-password-email.html` | Gửi OTP quên mật khẩu |

Nếu `type` không khớp loại nào, thông điệp bị bỏ qua và chỉ ghi cảnh báo. Muốn thêm loại thư mới, tạo một lớp `@Component("TÊN_LOẠI")` cài đặt `EmailStrategy` và một mẫu HTML trong `src/main/resources/templates/`.

### 3.3. Gửi thư
`MailService` dựng nội dung từ mẫu Thymeleaf (UTF-8), đặt người gửi là địa chỉ `MAIL_USERNAME` với tên hiển thị `MAIL_FROM_NAME`, rồi gửi qua `smtp.gmail.com:587` (STARTTLS).

---

## 4. Lưu ý và hạn chế hiện tại
- Chưa có cơ chế gửi lại có kiểm soát. Lỗi dựng hoặc đóng gói thư (`MessagingException`) chỉ được ghi log và thông điệp coi như đã xử lý xong, nên email đó mất. Lỗi khi gửi qua SMTP (`MailException`) không được bắt, nên với cấu hình mặc định của Spring AMQP thông điệp có thể bị đưa lại hàng đợi và thử lại liên tục cho tới khi SMTP hoạt động. Chưa cấu hình giới hạn số lần thử hay hàng đợi lỗi (dead-letter).
- Hai mẫu thư đều hiển thị biến `username`, nhưng user-service hiện chỉ gửi `email` và `code`, nên lời chào có thể để trống.
- Tên thương hiệu trong tiêu đề hai loại thư chưa thống nhất (`LecGen` và `PSlideAI`).
- Dịch vụ chưa có loại thư cho hóa đơn hay cảnh báo hạn mức.

---

## 5. Cấu hình & biến môi trường

Cấu hình ở `src/main/resources/application.yaml`. Không ghi mật khẩu vào mã nguồn.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `NOTIFICATION_PORT` | `8090` | Cổng |
| `RABBIT_HOST`, `RABBIT_PORT`, `RABBIT_USER`, `RABBIT_PASS`, `RABBIT_VHOST` | không có | **Bắt buộc**, kết nối RabbitMQ |
| `RABBIT_SSL_ENABLED` | `true` | Đặt `false` khi chạy RabbitMQ local |
| `RABBIT_QUEUE` | `notification_queue` | Tên hàng đợi, phải trùng với user-service |
| `MAIL_USERNAME` | không có | **Bắt buộc**, địa chỉ Gmail gửi thư |
| `MAIL_PASSWORD` | không có | **Bắt buộc**, mật khẩu ứng dụng (App Password) của Gmail, không phải mật khẩu đăng nhập |
| `MAIL_FROM_NAME` | `LecGen` | Tên hiển thị của người gửi |

---

## 6. Chạy dự án

### Docker Compose
```bash
docker compose up -d --build notification-service
```

### Chạy trực tiếp
Yêu cầu: JDK 21 và RabbitMQ đang chạy.
```bash
mvn clean package -DskipTests
java -jar target/notification-service-0.0.1-SNAPSHOT.jar
```
Có thể thử bằng cách đăng ký một tài khoản ở user-service rồi kiểm tra hộp thư (hoặc log của dịch vụ).

### Chạy test
```bash
mvn test
```
