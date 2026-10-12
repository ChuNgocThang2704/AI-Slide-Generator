# Payment API v2

## Mục tiêu

API v2 cung cấp một hợp đồng thống nhất cho Stripe, PayOS, MoMo và VNPay. Client chọn cổng thanh toán bằng path parameter thay vì phụ thuộc vào các endpoint riêng rẽ. Phiên bản API cũ vẫn được giữ nguyên để không làm gián đoạn frontend hiện tại.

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
| `VNPAY` | Có | Có giới hạn | Không | GET IPN |

MoMo và VNPay không hỗ trợ việc hủy một payment URL đã tạo theo cùng cơ chế của Stripe/PayOS. Endpoint cancel vẫn trả về một trạng thái có cấu trúc để client không phải xử lý lỗi giao thức.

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

### VNPay sandbox

```dotenv
VNPAY_PAYMENT_URL=https://sandbox.vnpayment.vn/paymentv2/vpcpay.html
VNPAY_QUERY_URL=https://sandbox.vnpayment.vn/merchant_webapi/api/transaction
VNPAY_TMN_CODE=<sandbox-terminal-code>
VNPAY_HASH_SECRET=<sandbox-hash-secret>
```

IPN URL khai báo trong VNPay merchant portal:

```text
https://<public-host>/api/payment/v2/webhooks/vnpay
```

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
    },
    {
      "code": "VNPAY",
      "displayName": "VNPay",
      "currency": "VND",
      "createSupported": true,
      "querySupported": true,
      "cancelSupported": false,
      "webhookMethod": "GET",
      "webhookPath": "/api/payment/v2/webhooks/vnpay"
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

`provider` nhận một trong `stripe`, `payos`, `momo`, `vnpay` và không phân biệt chữ hoa/thường.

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
- MoMo, PayOS và VNPay nhận VND không có phần thập phân.
- VNPay tự nhân amount với 100 khi tạo tham số `vnp_Amount`.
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

VNPay yêu cầu thời gian giao dịch gốc khi gọi query API. Phiên bản hiện tại phù hợp nhất với truy vấn ngay sau khi tạo. Một bản tiếp theo nên lưu `vnp_CreateDate` cùng order hoặc nhận transaction date từ subscription-service.

## 4. Hủy giao dịch

```http
POST /api/payment/v2/providers/{provider}/payments/{paymentCode}/cancel?reason=User%20cancelled
Authorization: Bearer <access-token>
```

Stripe và PayOS thực hiện hủy theo SDK tương ứng. MoMo và VNPay trả:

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

## 6. VNPay IPN

```http
GET /api/payment/v2/webhooks/vnpay?<vnpay-parameters>
```

VNPay gửi IPN bằng query parameters. Controller chuyển các tham số thành payload chuẩn hóa và strategy xác minh `vnp_SecureHash` bằng HMAC-SHA512.

Phản hồi thành công:

```json
{
  "RspCode": "00",
  "Message": "Confirm Success"
}
```

Sai chữ ký:

```json
{
  "RspCode": "97",
  "Message": "Invalid Signature"
}
```

Lỗi không xác định:

```json
{
  "RspCode": "99",
  "Message": "Unknown Error"
}
```

Chỉ giao dịch có cả `vnp_ResponseCode=00` và `vnp_TransactionStatus=00` mới kích hoạt subscription.

## 7. Webhook POST thống nhất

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
| VNPay POST | `x-vnpay-signature` |
| Provider mở rộng | `x-payment-signature` |

## 8. Bảo mật

- Các endpoint webhook được permit public bằng một `SecurityFilterChain` có phạm vi riêng.
- Tất cả endpoint quản trị giao dịch và danh sách provider tiếp tục yêu cầu JWT.
- Không log secret, access key, full webhook payload hoặc thông tin thẻ.
- So sánh chữ ký dùng constant-time comparison.
- Request có chữ ký sai không được gọi subscription-service.
- Chỉ dùng endpoint sandbox khi phát triển và kiểm thử.
- Production secrets phải được cấp qua secret manager hoặc biến môi trường.

## 9. Idempotency

Provider có thể gửi cùng một webhook nhiều lần. `subscription-service` phải xử lý `orderCode` theo hướng idempotent:

1. Khóa hoặc đọc order theo `paymentCode`.
2. Nếu order đã hoàn thành, trả thành công mà không cấp gói lần hai.
3. Nếu order đang chờ, cập nhật trạng thái thanh toán và subscription trong cùng transaction.
4. Ghi provider transaction ID để phục vụ audit.

Payment-service hiện stateless và không thể tự đảm bảo idempotency xuyên lần gọi.

## 10. Chạy unit test

```powershell
cd D:\Code\AI-Slide-Generator\back-end\payment-service
mvn "-Dtest=PaymentProviderControllerTest,PaymentSignatureUtilsTest,MomoPaymentStrategyTest,VnPayPaymentStrategyTest" test
```

Test pass khi Maven kết thúc với:

```text
BUILD SUCCESS
Failures: 0
Errors: 0
```

## 11. Kiểm thử sandbox khuyến nghị

### MoMo

1. Cấu hình bộ credentials sandbox.
2. Public hóa IPN URL bằng môi trường test có HTTPS.
3. Tạo order duy nhất.
4. Thanh toán bằng ứng dụng/test flow MoMo.
5. Kiểm tra chữ ký webhook.
6. Kiểm tra subscription chỉ được kích hoạt một lần.
7. Gửi lại webhook để xác nhận idempotency.

### VNPay

1. Cấu hình terminal code và hash secret sandbox.
2. Khai báo đúng IPN URL trên merchant portal.
3. Tạo URL và kiểm tra `vnp_Amount` bằng amount nhân 100.
4. Thực hiện giao dịch với thẻ test.
5. Xác nhận response code và transaction status.
6. Kiểm tra callback có chữ ký sai trả `RspCode=97`.
7. Kiểm tra subscription chỉ được kích hoạt một lần.

## 12. Tương thích ngược

Các endpoint cũ vẫn hoạt động:

```text
POST /api/payment/create
GET  /api/payment/{paymentCode}
POST /api/payment/cancel
POST /api/payment/webhook/stripe
POST /api/payment/webhook/payos
```

Frontend có thể chuyển từng luồng sang `/v2` mà không cần migration đồng loạt.

## 13. Hạn chế đã biết

- Chưa có persistent payment ledger trong payment-service.
- Chưa có outbox/retry khi subscription-service tạm thời lỗi.
- MoMo/VNPay không hỗ trợ cancel link qua interface hiện tại.
- Endpoint tra cứu VNPay tổng quát không có transaction date; dùng endpoint query chi tiết ở mục 15 cho giao dịch thực tế.
- IP client của VNPay create request đang dùng giá trị server-side mặc định.
- Chưa có contract test trực tiếp với sandbox provider trong CI.

Các hạn chế này cần được xử lý theo từng commit riêng để giữ phạm vi review rõ ràng.

## 14. Provider readiness API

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
GET /api/payment/v2/readiness/vnpay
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

VNPay cần:

```text
VNPAY_TMN_CODE
VNPAY_HASH_SECRET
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
2. Placeholder không được xem là secret hợp lệ.
3. Response không làm lộ giá trị terminal code hoặc placeholder.
4. Provider có policy nhưng chưa đăng ký trả `registered=false`.
5. Provider không xác định có cảnh báo chưa có policy.
6. Danh sách provider luôn có thứ tự ổn định để monitoring dễ so sánh.

## 15. Tra cứu VNPay với transaction date

VNPay yêu cầu `vnp_TransactionDate` là thời điểm tạo giao dịch ban đầu. Không được dùng payment code hoặc thời điểm tra cứu thay cho giá trị này.

Endpoint chính xác cho VNPay:

```http
GET /api/payment/v2/providers/vnpay/payments/{paymentCode}/query?transactionDate=yyyyMMddHHmmss
Authorization: Bearer <access-token>
```

Ví dụ:

```http
GET /api/payment/v2/providers/vnpay/payments/202610120001/query?transactionDate=20261012183045
```

Phản hồi:

```json
{
  "code": 200,
  "data": {
    "vnp_ResponseCode": "00",
    "vnp_TransactionStatus": "00",
    "provider": "VNPAY",
    "paymentCode": 202610120001,
    "queriedTransactionDate": "20261012183045"
  }
}
```

### Validation

`transactionDate` phải:

- gồm đúng 14 chữ số;
- theo định dạng `yyyyMMddHHmmss`;
- biểu diễn ngày giờ có thật;
- là thời gian tạo giao dịch ban đầu theo múi giờ Việt Nam.

Các giá trị sau bị từ chối trước khi gọi VNPay:

```text
2026-10-12
20261012
20260230010101
not-a-date
```

### Nội dung request querydr

Service gửi các trường:

```text
vnp_RequestId
vnp_Version
vnp_Command
vnp_TmnCode
vnp_TxnRef
vnp_OrderInfo
vnp_TransactionDate
vnp_CreateDate
vnp_IpAddr
vnp_SecureHash
```

`vnp_SecureHash` là HMAC-SHA512 của chuỗi:

```text
requestId|version|command|tmnCode|txnRef|transactionDate|createDate|ipAddress|orderInfo
```

### Địa chỉ IP

Controller lấy IP từ `HttpServletRequest.getRemoteAddr()` thay vì cố định `127.0.0.1`.

Khi chạy sau reverse proxy, chỉ nên tin `X-Forwarded-For` sau khi cấu hình proxy tin cậy tại gateway/container. Endpoint hiện không trực tiếp nhận IP do client truyền lên, tránh việc client tự giả mạo trường ký.

### Nguồn transaction date

Frontend không nên tự đoán transaction date. Giá trị nên được lưu cùng payment order ở subscription-service tại thời điểm tạo giao dịch, rồi gửi lại khi cần tra cứu.

Nếu hệ thống chưa lưu trường này, có thể dùng transaction date nhận từ callback đã xác minh chữ ký. Không dùng thời gian hiện tại cho giao dịch cũ.

### Unit test commit 4

```powershell
cd D:\Code\AI-Slide-Generator\back-end\payment-service
mvn "-Dtest=VnPayTransactionQueryServiceTest" test
```

Test xác nhận:

1. Transaction date gốc được đưa vào JSON gửi VNPay.
2. IP lấy từ HTTP request được đưa vào payload ký.
3. Chữ ký có đúng độ dài HMAC-SHA512.
4. Sai định dạng ngày bị chặn trước network call.
5. Ngày không tồn tại bị chặn trước network call.
6. Thiếu credentials bị chặn trước network call.

## 16. Reliable webhook và chống xử lý trùng

MoMo và VNPay có thể gửi lại cùng một callback khi chưa nhận được phản hồi, mất kết nối hoặc timeout. Nếu mỗi callback đều kích hoạt subscription-service, một giao dịch có thể được ghi nhận nhiều lần.

Commit 5 cung cấp webhook endpoint mới với idempotency theo mã giao dịch của provider:

```http
POST /api/payment/v2/webhook-events/momo
GET  /api/payment/v2/webhook-events/vnpay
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

### VNPay IPN

Request:

```http
GET /api/payment/v2/webhook-events/vnpay?vnp_TxnRef=202610120001&vnp_TransactionNo=...&vnp_SecureHash=...
```

Service loại `vnp_SecureHash` và `vnp_SecureHashType` khỏi tập tham số trước khi tạo canonical query và kiểm tra HMAC-SHA512.

Phản hồi hợp lệ lần đầu:

```json
{
  "RspCode": "00",
  "Message": "Confirm Success"
}
```

Phản hồi cho event đã xử lý:

```json
{
  "RspCode": "00",
  "Message": "Order already confirmed"
}
```

Sai chữ ký vẫn trả HTTP 200 theo giao thức IPN của VNPay, với nội dung:

```json
{
  "RspCode": "97",
  "Message": "Invalid Signature"
}
```

### Chuẩn hóa trạng thái

| Provider | Điều kiện | Trạng thái nội bộ | Notify subscription |
|---|---|---|---|
| MoMo | `resultCode = 0` | `SUCCESS` | Có |
| MoMo | `resultCode != 0` | `FAILED` | Không |
| VNPay | response code và transaction status đều `00` | `SUCCESS` | Có |
| VNPay | transaction status trống, `01` hoặc `02` | `PENDING` | Không |
| VNPay | Các trạng thái còn lại | `FAILED` | Không |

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
5. Callback VNPay thành công chỉ notify subscription một lần.
6. Giao dịch VNPay chưa hoàn tất được chuẩn hóa thành `PENDING`.
7. Callback VNPay sai chữ ký trả lỗi giao thức phù hợp.
8. Processor lỗi không bị cache để provider có thể retry.
9. Cấu hình retention và capacity không hợp lệ bị từ chối.
