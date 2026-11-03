# Payment Service - Stripe & PayOS Gateway Integrator (Tích hợp Thanh toán)

## 1. Giới thiệu
Payment Service là dịch vụ xử lý giao dịch thanh toán không lưu trạng thái (Stateless). Nó tích hợp Stripe (thẻ quốc tế) và PayOS (VietQR), xác thực webhook từ đối tác, rồi thông báo `subscription-service` kích hoạt gói tương ứng.

---

## 2. Công nghệ Sử dụng
- **Framework**: Spring Boot 3.x, Spring Web.
- **Thư viện tích hợp**: Stripe Java SDK, PayOS Java SDK.
- **Database**: **Stateless** (Không có database lưu dữ liệu riêng).
- **Giao tiếp**: OpenFeign gọi `subscription-service` và `subscription-service` gọi ngược lại để đối soát giao dịch.

---

## 3. Tính năng Chính & Cơ chế Hoạt động

### 3.1. Tích hợp Stripe Checkout
- Khởi tạo phiên thanh toán Stripe (Stripe Checkout Session) khi người dùng chọn gói Pro và click nâng cấp.
- Trả về đường dẫn của Stripe, FE sẽ điều hướng người dùng tới trang Stripe để thanh toán bảo mật.
- API nhận Webhook Stripe: `POST /api/payment/webhook/stripe`. Payload được xác thực bằng `Stripe-Signature` và `STRIPE_WEBHOOK_SECRET`.

### 3.2. Tích hợp PayOS (VietQR)
- Khởi tạo link thanh toán (Payment Link) qua API PayOS, sinh mã VietQR động có sẵn số tiền và mã hóa đơn nội bộ.
- API nhận Webhook PayOS: `POST /api/payment/webhook/payos`.
- Xác thực chữ ký webhook bằng cách tính toán chữ ký SHA256 dựa trên dữ liệu payload và khóa `PAYOS_CHECKSUM_KEY`, đảm bảo thông điệp không bị thay đổi trên đường truyền.

---

## 4. Cấu hình & Biến Môi trường

Các cấu hình chính được định nghĩa trong file `application.yml`. Hãy khai báo các biến này trong file `.env` gốc mà không viết cứng giá trị bí mật:

```yaml
server:
  port: ${PORT} # Cổng chạy (Mặc định: 8085)
  servlet:
    context-path: /api/payment

payos:
  client-id: ${PAYOS_CLIENT_ID}
  api-key: ${PAYOS_API_KEY}
  checksum-key: ${PAYOS_CHECKSUM_KEY}

stripe:
  secret-key: ${STRIPE_SECRET_KEY}
  webhook-secret: ${STRIPE_WEBHOOK_SECRET}
  currency: ${STRIPE_CURRENCY} # Loại tiền tệ giao dịch (usd hoặc vnd)

jwt:
  signerKey: ${JWT_SIGNER_KEY}

app:
  payment-callback-secret: ${PAYMENT_CALLBACK_SECRET} # dùng chung với subscription-service
  subscription-service:
    url: ${APP_SUBSCRIPTION_SERVICE_URL} # URL đích để kích hoạt gói khi thanh toán xong
```

---

## 5. Danh sách API Endpoints

| Phương thức | Đường dẫn API | Xác thực JWT | Mô tả |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/payment/create` | Nội bộ | Tạo Stripe Checkout hoặc PayOS payment link |
| `GET` | `/api/payment/internal/{paymentCode}?provider=...` | `X-Payment-Callback-Secret` | Đối soát payment với gateway; chỉ subscription-service sử dụng |
| `POST` | `/api/payment/webhook/stripe` | Chữ ký Stripe | Webhook Stripe xác nhận giao dịch |
| `POST` | `/api/payment/webhook/payos` | Chữ ký PayOS | Webhook PayOS xác nhận giao dịch |

---

## 6. Hướng dẫn Khởi chạy Local
1. Đảm bảo dịch vụ `subscription-service` đang chạy.
2. Lấy các khóa API key test từ Stripe Dashboard và PayOS Dashboard điền vào file `.env`.
3. Chạy lệnh:
   ```bash
   mvn clean package -DskipTests
   java -jar target/payment-service-0.0.1-SNAPSHOT.jar
   ```
