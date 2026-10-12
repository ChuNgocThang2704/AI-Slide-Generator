# Payment API v2

## Mục tiêu

API v2 cung cấp một hợp đồng thống nhất cho Stripe, PayOS và MoMo. Client chọn cổng thanh toán bằng path parameter thay vì phụ thuộc vào các endpoint riêng rẽ. Phiên bản API cũ vẫn được giữ nguyên để không làm gián đoạn frontend hiện tại.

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
| `MOMO` | Có | Có | Không | POST |

MoMo không hỗ trợ việc hủy một payment URL đã tạo theo cùng cơ chế của Stripe/PayOS. Endpoint cancel vẫn trả về một trạng thái có cấu trúc để client không phải xử lý lỗi giao thức.

## Biến môi trường

### Cấu hình chung

```dotenv
JWT_SIGNER_KEY=<shared-jwt-signing-key>
APP_SUBSCRIPTION_SERVICE_URL=http://localhost:8084/api/subscription
```

### MoMo sandbox

```dotenv
MOMO_ENDPOINT=https://test-payment.momo.vn
MOMO_PARTNER_CODE=<sandbox-partner-code>
MOMO_ACCESS_KEY=<sandbox-access-key>
MOMO_SECRET_KEY=<sandbox-secret-key>
MOMO_IPN_URL=https://<public-host>/api/payment/v2/webhooks/momo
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
      "code": "MOMO",
      "displayName": "MoMo",
      "currency": "VND",
      "createSupported": true,
      "querySupported": true,
      "cancelSupported": false,
      "webhookMethod": "POST",
      "webhookPath": "/api/payment/v2/webhooks/momo"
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

`provider` nhận một trong `stripe`, `payos`, `momo` và không phân biệt chữ hoa/thường.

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
- MoMo và PayOS nhận VND không có phần thập phân.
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
GET /api/payment/v2/providers/momo/payments/202610120001
```

Phản hồi giữ nguyên phần dữ liệu nghiệp vụ từ provider và bổ sung:

```json
{
  "provider": "MOMO",
  "paymentCode": 202610120001
}
```

## 4. Hủy giao dịch

```http
POST /api/payment/v2/providers/{provider}/payments/{paymentCode}/cancel?reason=User%20cancelled
Authorization: Bearer <access-token>
```

Stripe và PayOS thực hiện hủy theo SDK tương ứng. MoMo trả:

```json
{
  "code": 200,
  "data": {
    "provider": "MOMO",
    "paymentCode": 202610120001,
    "status": "CANCEL_NOT_SUPPORTED",
    "reason": "User cancelled"
  }
}
```

Frontend phải kiểm tra `cancelSupported` từ danh sách provider trước khi hiển thị nút hủy.

## 5. MoMo webhook

```http
POST /api/payment/v2/webhooks/momo
Content-Type: application/json
```

Endpoint public nhưng payload chỉ được chấp nhận khi chữ ký HMAC-SHA256 hợp lệ. Chữ ký được tính từ các trường theo hợp đồng MoMo và `MOMO_SECRET_KEY`.

Khi `resultCode` bằng `0`, payment-service gọi:

```text
POST <subscription-service>/internal/payment-callback?orderCode=<paymentCode>
```

Nếu subscription-service tạm thời không phản hồi, webhook vẫn được xác nhận sau khi chữ ký hợp lệ. Cần có cơ chế retry/outbox ở phiên bản tiếp theo để đảm bảo đồng bộ cuối cùng.

## 6. Webhook POST thống nhất

Endpoint sau hỗ trợ Stripe, PayOS, MoMo và các provider POST khác:

```http
POST /api/payment/v2/webhooks/{provider}
```

Header chữ ký:

| Provider | Header |
|---|---|
| Stripe | `Stripe-Signature` |
| PayOS | `x-payos-signature` |
| MoMo | `x-momo-signature` hoặc chữ ký trong body |
| Provider mở rộng | `x-payment-signature` |

## 7. Bảo mật

- Các endpoint webhook được permit public bằng một `SecurityFilterChain` có phạm vi riêng.
- Tất cả endpoint quản trị giao dịch và danh sách provider tiếp tục yêu cầu JWT.
- Không log secret, access key, full webhook payload hoặc thông tin thẻ.
- So sánh chữ ký dùng constant-time comparison.
- Request có chữ ký sai không được gọi subscription-service.
- Chỉ dùng endpoint sandbox khi phát triển và kiểm thử.
- Production secrets phải được cấp qua secret manager hoặc biến môi trường.

## 8. Idempotency

Provider có thể gửi cùng một webhook nhiều lần. `subscription-service` phải xử lý `orderCode` theo hướng idempotent:

1. Khóa hoặc đọc order theo `paymentCode`.
2. Nếu order đã hoàn thành, trả thành công mà không cấp gói lần hai.
3. Nếu order đang chờ, cập nhật trạng thái thanh toán và subscription trong cùng transaction.
4. Ghi provider transaction ID để phục vụ audit.

Payment-service hiện stateless và không thể tự đảm bảo idempotency xuyên lần gọi.

## 9. Chạy unit test

```powershell
cd D:\Code\AI-Slide-Generator\back-end\payment-service
mvn "-Dtest=PaymentProviderControllerTest,PaymentSignatureUtilsTest,MomoPaymentStrategyTest" test
```

Test pass khi Maven kết thúc với:

```text
BUILD SUCCESS
Failures: 0
Errors: 0
```

## 10. Kiểm thử sandbox khuyến nghị

### MoMo

1. Cấu hình bộ credentials sandbox.
2. Public hóa IPN URL bằng môi trường test có HTTPS.
3. Tạo order duy nhất.
4. Thanh toán bằng ứng dụng/test flow MoMo.
5. Kiểm tra chữ ký webhook.
6. Kiểm tra subscription chỉ được kích hoạt một lần.
7. Gửi lại webhook để xác nhận idempotency.

## 11. Tương thích ngược

Các endpoint cũ vẫn hoạt động:

```text
POST /api/payment/create
GET  /api/payment/{paymentCode}
POST /api/payment/cancel
POST /api/payment/webhook/stripe
POST /api/payment/webhook/payos
```

Frontend có thể chuyển từng luồng sang `/v2` mà không cần migration đồng loạt.

## 12. Hạn chế đã biết

- Chưa có persistent payment ledger trong payment-service.
- Chưa có outbox/retry khi subscription-service tạm thời lỗi.
- MoMo không hỗ trợ cancel link qua interface hiện tại.
- Chưa có contract test trực tiếp với sandbox provider trong CI.

Các hạn chế này cần được xử lý theo từng commit riêng để giữ phạm vi review rõ ràng.

## 13. Provider readiness API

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
      "provider": "MOMO",
      "registered": true,
      "configured": false,
      "environment": "SANDBOX",
      "missingConfiguration": [
        "MOMO_IPN_URL"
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
GET /api/payment/v2/readiness/momo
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

MoMo cần:

```text
MOMO_PARTNER_CODE
MOMO_ACCESS_KEY
MOMO_SECRET_KEY
MOMO_IPN_URL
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

1. MoMo đủ cấu hình sandbox trả `configured=true`.
2. Provider có policy nhưng chưa đăng ký trả `registered=false`.
3. Provider không xác định có cảnh báo chưa có policy.
4. Danh sách provider luôn có thứ tự ổn định để monitoring dễ so sánh.

## 14. Reliable webhook và chống xử lý trùng

MoMo có thể gửi lại cùng một callback khi chưa nhận được phản hồi, mất kết nối hoặc timeout. Nếu mỗi callback đều kích hoạt subscription-service, một giao dịch có thể được ghi nhận nhiều lần.

Commit 5 cung cấp webhook endpoint mới với idempotency theo mã giao dịch của provider:

```http
POST /api/payment/v2/webhook-events/momo
```

Các endpoint này public để provider gọi trực tiếp, nhưng payload chỉ được xử lý sau khi chữ ký đã được xác minh.

### Luồng xử lý

```text
Provider callback
    -> parse payload
    -> xác minh HMAC bằng constant-time comparison
    -> kiểm tra payment code và provider transaction ID
    -> chuẩn hóa trạng thái SUCCESS / FAILED / PENDING
    -> claim idempotency key provider:eventId
    -> thông báo subscription-service đúng một lần nếu SUCCESS
    -> trả acknowledgement cho provider
```

Callback sai chữ ký không được đăng ký vào idempotency registry và không gọi subscription-service.

Nếu subscription-service ném lỗi, event cũng không được đánh dấu hoàn tất. Provider có thể retry để hệ thống xử lý lại khi dependency phục hồi.

### MoMo webhook

Request:

```http
POST /api/payment/v2/webhook-events/momo
Content-Type: application/json
X-Momo-Signature: <optional-signature>
```

Chữ ký có thể nằm trong header `X-Momo-Signature` hoặc trường `signature` của JSON. Header được ưu tiên khi cả hai cùng tồn tại.

Các trường tham gia chữ ký được canonicalize theo thứ tự tên trường:

```text
accessKey
amount
extraData
message
orderId
orderInfo
orderType
partnerCode
payType
requestId
responseTime
resultCode
transId
```

`accessKey` luôn lấy từ cấu hình server, không tin giá trị client gửi trong payload.

Phản hồi lần đầu:

```json
{
  "provider": "MOMO",
  "eventId": "4012345678",
  "paymentCode": 202610120001,
  "status": "SUCCESS",
  "duplicate": false,
  "subscriptionNotified": true,
  "receivedAt": "2026-10-12T10:15:30Z"
}
```

Khi MoMo gửi lại cùng `transId`, response có `duplicate=true` và subscription-service không được gọi lại.

### Chuẩn hóa trạng thái

| Provider | Điều kiện | Trạng thái nội bộ | Notify subscription |
|---|---|---|---|
| MoMo | `resultCode = 0` | `SUCCESS` | Có |
| MoMo | `resultCode != 0` | `FAILED` | Không |

### Idempotency registry

Registry mặc định giữ event đã hoàn tất trong 24 giờ và tối đa 10.000 event trên mỗi instance:

```properties
payment.webhook.idempotency-retention=PT24H
payment.webhook.idempotency-max-entries=10000
```

Registry xử lý cả callback tuần tự và callback đồng thời. Callback thứ hai chờ kết quả callback đang xử lý, sau đó nhận response duplicate thay vì chạy nghiệp vụ lần nữa.

Triển khai hiện tại lưu registry trong bộ nhớ tiến trình. Với nhiều replica production, nên thay bằng Redis hoặc database có unique constraint trên `(provider, event_id)` để bảo đảm idempotency xuyên instance.

### Unit test commit 5

```powershell
cd D:\Code\AI-Slide-Generator\back-end\payment-service
mvn "-Dtest=PaymentWebhookEventRegistryTest,ReliablePaymentWebhookServiceTest,ReliablePaymentWebhookControllerTest" test
```

Các trường hợp được kiểm tra:

1. Callback MoMo thành công chỉ notify subscription một lần.
2. Callback MoMo lặp lại được đánh dấu duplicate.
3. Callback MoMo sai chữ ký không notify subscription.
4. Giao dịch MoMo thất bại được ghi nhận nhưng không notify.
5. Processor lỗi không bị cache để provider có thể retry.
6. Cấu hình retention và capacity không hợp lệ bị từ chối.
