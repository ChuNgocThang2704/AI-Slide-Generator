# Payment Service - Tích hợp thanh toán Stripe & PayOS

## 1. Giới thiệu
Payment Service là cầu nối giữa hệ thống và hai cổng thanh toán: **Stripe** (thẻ quốc tế, USD) và **PayOS** (VietQR, VNĐ). Dịch vụ không có cơ sở dữ liệu riêng. Nó chỉ tạo link thanh toán, nhận và xác thực webhook, tra cứu hoặc hủy giao dịch tại cổng, rồi báo cho `subscription-service` kích hoạt gói. Dữ liệu đơn hàng và trạng thái thanh toán được lưu ở bảng `user_subscriptions` của subscription-service.

---

## 2. Công nghệ
- Java 21, Spring Boot 3.2, Spring Security (JWT HS256), Spring Cloud OpenFeign.
- Stripe Java SDK, PayOS Java SDK.
- Cổng mặc định `8085`, `context-path` là `/api/payment`.
- Mẫu thiết kế **Strategy**: `PaymentStrategy` có hai cài đặt là `StripePaymentStrategy` và `PayOSPaymentStrategy`. `PaymentStrategyFactory` chọn theo tên cổng, không phân biệt hoa thường, mặc định là Stripe nếu không truyền. Cổng không hỗ trợ trả lỗi `PAYMENT_LINK_CREATION_FAILED`.

---

## 3. Chức năng chính

### 3.1. Tạo link thanh toán (`POST /create`)
Do subscription-service gọi khi người dùng nâng cấp gói (không gọi trực tiếp từ trình duyệt).
- **Stripe**: tạo Checkout Session một lần (`mode = payment`), kèm `orderCode` trong metadata. Đơn vị tiền lấy từ `STRIPE_CURRENCY` (mặc định `usd`); với USD số tiền được nhân 100 (cent). Trả về `paymentUrl` và `clientSecret`.
- **PayOS**: tạo Payment Link với `orderCode`, số tiền và mô tả, trả về địa chỉ trang thanh toán của PayOS (`checkoutUrl`), trang này hiển thị mã VietQR.
- Link Stripe thành công sẽ quay về địa chỉ `returnUrl` kèm `session_id` và `paymentCode`.

### 3.2. Webhook
- `POST /webhook/stripe`: kiểm tra chữ ký bằng header `Stripe-Signature` và `STRIPE_WEBHOOK_SECRET`. Chỉ các sự kiện `checkout.session.completed` và `payment_intent.succeeded` được coi là thanh toán thành công.
- `POST /webhook/payos`: SDK PayOS kiểm tra chữ ký bằng `PAYOS_CHECKSUM_KEY`. Chỉ xử lý khi mã kết quả là `00` hoặc mô tả là `SUCCESS`.
- Chữ ký sai trả lỗi `INVALID_WEBHOOK_SIGNATURE`.
- Khi hợp lệ, service gọi `POST /internal/payment-callback?orderCode=...` của subscription-service, kèm header `X-Payment-Callback-Secret`. Nếu gọi thất bại, lỗi chỉ được ghi log và webhook vẫn trả thành công; đơn đó sẽ được subscription-service đối soát lại theo lịch hằng ngày.

### 3.3. Tra cứu và hủy
- `GET /internal/{paymentCode}?provider=STRIPE|PAYOS`: lấy trạng thái đơn tại cổng (trạng thái, số tiền, loại tiền). Subscription-service dùng để đối soát khi mất webhook. Yêu cầu header `X-Payment-Callback-Secret`.
- `POST /cancel`: hủy đơn. Service thử Stripe trước, nếu lỗi thì thử PayOS.

---

## 4. Danh sách API

Đường dẫn dưới đây chưa gồm `/api/payment`. Qua Gateway địa chỉ đầy đủ là `/api/payment/...`.

| Phương thức | Đường dẫn | Bảo vệ | Mô tả |
|---|---|---|---|
| POST | `/create` | Không cần JWT tại service | Tạo link Stripe hoặc PayOS |
| GET | `/internal/{paymentCode}` | Header `X-Payment-Callback-Secret` | Tra cứu đơn tại cổng thanh toán |
| POST | `/cancel` | JWT | Hủy giao dịch |
| POST | `/webhook/stripe` | Chữ ký Stripe | Nhận webhook Stripe |
| POST | `/webhook/payos` | Chữ ký PayOS | Nhận webhook PayOS |

Lưu ý bảo mật: `/create` không đòi JWT ở mức service vì chỉ được gọi giữa các service. Qua API Gateway, đường dẫn này vẫn cần token đăng nhập, chỉ các webhook là công khai. Vì vậy không mở cổng 8085 ra Internet; chỉ để Gateway và các service trong mạng nội bộ truy cập.

---

## 5. Cấu hình & biến môi trường

Cấu hình ở `src/main/resources/application.yml`. Không ghi giá trị bí mật vào mã nguồn; chỉ dùng khóa thử nghiệm khi phát triển.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `PORT` | `8085` | Cổng |
| `PAYOS_CLIENT_ID`, `PAYOS_API_KEY`, `PAYOS_CHECKSUM_KEY` | giá trị giả `mock_*` | Khóa PayOS. Nếu để mặc định thì không tạo được link thật |
| `STRIPE_SECRET_KEY` | (không có) | Khóa bí mật Stripe |
| `STRIPE_WEBHOOK_SECRET` | `whsec_mock_webhook_secret` | Bí mật ký webhook Stripe |
| `STRIPE_CURRENCY` | `usd` | Loại tiền của Stripe (`usd` hoặc `vnd`) |
| `JWT_SIGNER_KEY` | (xem `application.yml`) | Khóa ký JWT, trùng với các service khác |
| `PAYMENT_CALLBACK_SECRET` | không có | Bí mật dùng chung với subscription-service. Docker Compose đặt mặc định `change-this-in-production`, **phải đổi** khi triển khai thật |
| `APP_SUBSCRIPTION_SERVICE_URL` | `http://localhost:8084/api/subscription` | Địa chỉ subscription-service (đã gồm `context-path`) |

---

## 6. Chạy dự án

### Docker Compose
```bash
docker compose up -d --build payment-service
```

### Chạy trực tiếp
Yêu cầu: JDK 21 và subscription-service đang chạy.
```bash
mvn clean package -DskipTests
java -jar target/payment-service-0.0.1-SNAPSHOT.jar
```

### Thử webhook ở máy local
Cổng thanh toán cần gọi được vào địa chỉ công khai của `/api/payment/webhook/...`. Khi phát triển có thể dùng Stripe CLI (`stripe listen --forward-to localhost:8080/api/payment/webhook/stripe`) hoặc một đường hầm như ngrok cho PayOS.

### Chạy test
```bash
mvn test
```
Test dùng Mockito, gồm kiểm tra chọn cổng thanh toán, thứ tự thử khi hủy và định tuyến webhook.
