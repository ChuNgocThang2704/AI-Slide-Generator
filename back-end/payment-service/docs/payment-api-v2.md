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
mvn "-Dtest=PaymentProviderControllerTest,PaymentProviderReadinessServiceTest" test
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

## 11. Provider readiness API

Commit 3 bổ sung API chẩn đoán cấu hình mà không trả secret hoặc giá trị cấu hình thực tế.

### Kiểm tra toàn bộ provider

```http
GET /api/payment/v2/readiness
Authorization: Bearer <access-token>
```

Ví dụ phản hồi:

```json
{
  "code": 200,
  "data": [
    {
      "provider": "PAYOS",
      "registered": true,
      "configured": false,
      "environment": "PRODUCTION",
      "missingConfiguration": [
        "PAYOS_CHECKSUM_KEY"
      ],
      "warnings": [],
      "checkedAt": "2026-10-12T12:00:00Z"
    }
  ]
}
```

### Kiểm tra một provider

```http
GET /api/payment/v2/readiness/{provider}
Authorization: Bearer <access-token>
```

Ví dụ:

```http
GET /api/payment/v2/readiness/payos
```

### Ý nghĩa các trường

| Trường | Ý nghĩa |
|---|---|
| `provider` | Mã provider được chuẩn hóa thành chữ hoa |
| `registered` | Strategy tương ứng đã tồn tại trong Spring context |
| `configured` | Strategy đã đăng ký và toàn bộ cấu hình bắt buộc có giá trị hợp lệ |
| `environment` | `SANDBOX`, `PRODUCTION`, `INVALID` hoặc `UNKNOWN` |
| `missingConfiguration` | Chỉ chứa tên biến thiếu, không chứa giá trị hoặc secret |
| `warnings` | Cảnh báo cấu hình không an toàn hoặc provider chưa đăng ký |
| `checkedAt` | Thời điểm UTC thực hiện kiểm tra |

### Điều kiện readiness

Stripe cần:

```text
STRIPE_SECRET_KEY
STRIPE_WEBHOOK_SECRET
```

PayOS cần:

```text
PAYOS_CLIENT_ID
PAYOS_API_KEY
PAYOS_CHECKSUM_KEY
```

Các giá trị rỗng, bắt đầu bằng `mock_`, chứa `placeholder`, bằng `changeme` hoặc dạng `<value>` được xem là chưa cấu hình.

### Nhận diện môi trường

- Endpoint hoặc key chứa `test`/`sandbox` được phân loại `SANDBOX`.
- Stripe key bắt đầu bằng `sk_test_` được phân loại `SANDBOX`.
- Giá trị mock/placeholder được phân loại `INVALID`.
- Giá trị có vẻ hợp lệ và không mang dấu hiệu sandbox được phân loại `PRODUCTION`.
- Không đủ thông tin được phân loại `UNKNOWN`.

Kết quả này chỉ là kiểm tra cấu hình tĩnh. `configured=true` không đảm bảo credentials được provider chấp nhận hoặc provider đang hoạt động.

### Bảo mật readiness endpoint

- Endpoint yêu cầu JWT và không thuộc security chain public của webhook.
- Response không chứa endpoint đầy đủ, API key, secret, terminal code hoặc partner code.
- Không sử dụng endpoint này như public health check trên Internet.
- Monitoring nội bộ có thể cảnh báo khi `registered=false` hoặc `configured=false`.

### Unit test commit 3

```powershell
cd D:\Code\AI-Slide-Generator\back-end\payment-service
mvn "-Dtest=PaymentProviderReadinessServiceTest" test
```

Các trường hợp được kiểm tra:

1. PayOS đủ cấu hình trả `configured=true`.
2. Provider có policy nhưng chưa đăng ký trả `registered=false`.
3. Provider không xác định có cảnh báo chưa có policy.
4. Danh sách provider luôn có thứ tự ổn định để monitoring dễ so sánh.
