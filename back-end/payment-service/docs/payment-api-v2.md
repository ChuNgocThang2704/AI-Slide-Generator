# Payment API v2

## Mục tiêu

API v2 cung cấp một hợp đồng thống nhất cho Stripe và PayOS. Client chọn cổng thanh toán bằng path parameter thay vì phụ thuộc vào các endpoint riêng rẽ. Phiên bản API cũ vẫn được giữ nguyên để không làm gián đoạn frontend hiện tại.

Base URL local:

```text
http://localhost:8085/api/payment/v2
```

Base URL qua API Gateway phụ thuộc cấu hình triển khai, thông thường:

```text
https://<gateway-host>/api/payment/v2
```

## Nhà cung cấp được hỗ trợ

| Code | Tạo giao dịch | Tra cứu | Hủy link | Webhook |
|---|---:|---:|---:|---|
| `STRIPE` | Có | Có | Có | POST |
| `PAYOS` | Có | Có | Có | POST |

## Biến môi trường

### Cấu hình chung

```dotenv
JWT_SIGNER_KEY=<shared-jwt-signing-key>
APP_SUBSCRIPTION_SERVICE_URL=http://localhost:8084/api/subscription
```

Không dùng production secret trên máy phát triển hoặc trong source control.

## 1. Danh sách provider

```http
GET /api/payment/v2/providers
Authorization: Bearer <access-token>
```

Ví dụ phản hồi:

```json
{
  "code": 200,
  "data": [
    {
      "code": "PAYOS",
      "displayName": "PayOS",
      "currency": "VND",
      "createSupported": true,
      "querySupported": true,
      "cancelSupported": true,
      "webhookMethod": "POST",
      "webhookPath": "/api/payment/v2/webhooks/payos"
    }
  ]
}
```

Ứng dụng frontend nên đọc endpoint này thay vì hard-code danh sách cổng thanh toán.

## 2. Tạo giao dịch

```http
POST /api/payment/v2/providers/{provider}/payments
Authorization: Bearer <access-token>
Content-Type: application/json
```

Request:

```json
{
  "paymentCode": 202610120001,
  "amount": 199000,
  "description": "Nang cap goi Pro",
  "returnUrl": "https://app.example.com/payment/success",
  "cancelUrl": "https://app.example.com/payment/cancel"
}
```

`provider` nhận `stripe` hoặc `payos` và không phân biệt chữ hoa/thường.

Response:

```json
{
  "code": 200,
  "data": {
    "paymentCode": 202610120001,
    "paymentUrl": "https://sandbox-provider.example/pay/...",
    "paymentLinkId": "provider-request-id",
    "clientSecret": null,
    "status": "PENDING"
  }
}
```

### Quy tắc amount

- API nhận số tiền theo đơn vị cơ sở của hợp đồng hiện tại.
- PayOS nhận VND không có phần thập phân.
- Stripe xử lý đơn vị nhỏ nhất theo currency đã cấu hình.
- Client không được tự nhân 100 trước khi gọi API.

### Tính duy nhất của paymentCode

`paymentCode` phải là mã đơn hàng duy nhất, ổn định và có thể ánh xạ về subscription order. Không tái sử dụng mã của giao dịch đã hoàn thành.

## 3. Tra cứu giao dịch

```http
GET /api/payment/v2/providers/{provider}/payments/{paymentCode}
Authorization: Bearer <access-token>
```

Ví dụ:

```http
GET /api/payment/v2/providers/payos/payments/202610120001
```

Phản hồi giữ nguyên phần dữ liệu nghiệp vụ từ provider và bổ sung:

```json
{
  "provider": "PAYOS",
  "paymentCode": 202610120001
}
```

## 4. Hủy giao dịch

```http
POST /api/payment/v2/providers/{provider}/payments/{paymentCode}/cancel?reason=User%20cancelled
Authorization: Bearer <access-token>
```

Stripe và PayOS thực hiện hủy theo SDK tương ứng:

```json
{
  "code": 200,
  "data": {
    "provider": "PAYOS",
    "paymentCode": 202610120001,
    "status": "CANCELLED",
    "reason": "User cancelled"
  }
}
```

Frontend phải kiểm tra `cancelSupported` từ danh sách provider trước khi hiển thị nút hủy.

## 5. Webhook POST thống nhất

Endpoint sau hỗ trợ Stripe, PayOS và các provider POST khác:

```http
POST /api/payment/v2/webhooks/{provider}
```

Header chữ ký:

| Provider | Header |
|---|---|
| Stripe | `Stripe-Signature` |
| PayOS | `x-payos-signature` |
| Provider mở rộng | `x-payment-signature` |

## 6. Bảo mật

- Các endpoint webhook được permit public bằng một `SecurityFilterChain` có phạm vi riêng.
- Tất cả endpoint quản trị giao dịch và danh sách provider tiếp tục yêu cầu JWT.
- Không log secret, access key, full webhook payload hoặc thông tin thẻ.
- Request có chữ ký sai không được gọi subscription-service.
- Chỉ dùng endpoint sandbox khi phát triển và kiểm thử.
- Production secrets phải được cấp qua secret manager hoặc biến môi trường.

## 7. Idempotency

Provider có thể gửi cùng một webhook nhiều lần. `subscription-service` phải xử lý `orderCode` theo hướng idempotent:

1. Khóa hoặc đọc order theo `paymentCode`.
2. Nếu order đã hoàn thành, trả thành công mà không cấp gói lần hai.
3. Nếu order đang chờ, cập nhật trạng thái thanh toán và subscription trong cùng transaction.
4. Ghi provider transaction ID để phục vụ audit.

Payment-service hiện stateless và không thể tự đảm bảo idempotency xuyên lần gọi.

## 8. Chạy unit test

```powershell
cd D:\Code\AI-Slide-Generator\back-end\payment-service
mvn "-Dtest=PaymentProviderControllerTest" test
```

Test pass khi Maven kết thúc với:

```text
BUILD SUCCESS
Failures: 0
Errors: 0
```

## 9. Tương thích ngược

Các endpoint cũ vẫn hoạt động:

```text
POST /api/payment/create
GET  /api/payment/{paymentCode}
POST /api/payment/cancel
POST /api/payment/webhook/stripe
POST /api/payment/webhook/payos
```

Frontend có thể chuyển từng luồng sang `/v2` mà không cần migration đồng loạt.

## 10. Hạn chế đã biết

- Chưa có persistent payment ledger trong payment-service.
- Chưa có outbox/retry khi subscription-service tạm thời lỗi.
- Chưa có contract test trực tiếp với sandbox provider trong CI.

Các hạn chế này cần được xử lý theo từng commit riêng để giữ phạm vi review rõ ràng.
