# API Gateway Service - Cổng vào duy nhất của hệ thống

## 1. Giới thiệu
API Gateway là điểm vào duy nhất (Single Entry Point) của hệ thống Tạo Slide bằng AI. Mọi yêu cầu từ trình duyệt đều đi qua đây trước khi được chuyển tới các microservice nghiệp vụ trong mạng nội bộ. Gateway làm bốn việc: định tuyến, xác thực token, giới hạn tải cho nhóm `/api/auth/**` và ghi log.

---

## 2. Kiến trúc & Công nghệ
- **Công nghệ**: Java 21, Spring Boot 3.2.5, Spring Cloud Gateway (Spring Cloud 2023.0.1, WebFlux, chạy trên Netty), Nimbus JOSE JWT.
- **Không có cơ sở dữ liệu riêng.** Gateway chỉ dùng **Redis** vào hai việc:
  - Lưu bộ đếm Token Bucket cho giới hạn tải.
  - Tra danh sách token đã đăng xuất (blacklist) do user-service ghi.
- **Không giải mã quyền hạn.** Gateway chỉ kiểm tra token có hợp lệ hay không. Mỗi service phía sau tự đọc JWT (qua `Authorization`) để biết người dùng và vai trò của họ. Gateway **không** thêm header `X-User-*`.

---

## 3. Chức năng chính

### 3.1. Định tuyến
| Đường dẫn ngoài | Service đích | Xử lý prefix |
|---|---|---|
| `/api/auth/**` | user-service | Bỏ 1 cấp (`/api`), service nhận `/auth/...` |
| `/api/users/**` | user-service | Bỏ 1 cấp |
| `/api/roles/**`, `/api/permissions/**` | user-service | Bỏ 1 cấp |
| `/api/document/**` | document-service | Giữ nguyên |
| `/api/template/**` | template-service | Giữ nguyên |
| `/api/subscription/**` | subscription-service | Giữ nguyên |
| `/api/payment/**` | payment-service | Giữ nguyên |
| `/api/statistic/**` | statistic-service | Giữ nguyên |

Các service document, template, subscription, payment và statistic cấu hình sẵn `context-path` dạng `/api/<tên>`, nên gateway không cần bỏ prefix. User-service không có `context-path`, vì vậy gateway bỏ `/api` trước khi chuyển tiếp. Notification-service không có route nào ra ngoài. Địa chỉ đích đọc từ biến môi trường (xem mục 4). Hệ thống hiện chưa có route nào cho WebSocket.

### 3.2. Xác thực token (`AuthenticationFilter`)
Bộ lọc toàn cục (`GlobalFilter`, thứ tự `-1`) xử lý theo thứ tự sau:
1. Đường dẫn chứa `/internal/` bị từ chối ngay với `404`. Các API nội bộ chỉ để service gọi nhau trực tiếp.
2. Đường dẫn công khai đi thẳng, không cần token: các endpoint đăng nhập, đăng ký, xác thực mã, quên và đặt lại mật khẩu, làm mới token, đăng nhập Google (`/api/auth/...`), webhook thanh toán (`/api/payment/webhook/`), ảnh mẫu công khai (`/api/template/public/assets/`) và ảnh đại diện công khai (`/api/users/public/avatars/`).
3. Các đường dẫn còn lại phải có `Authorization: Bearer <token>`. Gateway kiểm tra chữ ký (HS256, khóa `JWT_SIGNER_KEY`) và thời hạn.
4. Gateway tra Redis theo khóa `TOKEN_BLACK_LIST_<userId>_<jti>`. Nếu token đã bị đăng xuất thì trả `401`.

Lỗi trả về luôn có dạng JSON `{"code": <mã HTTP>, "message": "..."}`. Gateway không kiểm tra vai trò (ADMIN, USER_PRO...); việc phân quyền do từng service thực hiện.

### 3.3. Giới hạn tải (Redis Token Bucket)
- Chỉ áp dụng cho route `auth-route` (`/api/auth/**`), nhằm chống dò mật khẩu và spam đăng nhập.
- `replenishRate = 10` token mỗi giây, `burstCapacity = 20`.
- Khóa phân biệt là địa chỉ IP của client (`ipKeyResolver`).
- Các route khác hiện không bị giới hạn ở gateway.

### 3.4. Ghi log và xử lý lỗi
- `LoggingFilter` ghi phương thức, đường dẫn, mã trạng thái và thời gian xử lý của mỗi yêu cầu.
- `GatewayExceptionHandler` đổi mọi lỗi của gateway thành JSON thống nhất.

### 3.5. CORS
Cấu hình toàn cục: cho phép mọi origin và mọi header, các phương thức `GET, POST, PUT, DELETE, OPTIONS`, `maxAge = 3600`. Khi triển khai thật nên giới hạn lại `allowedOrigins`. Cấu hình hiện tại **không** có `PATCH`.

---

## 4. Cấu hình & Biến môi trường

Cấu hình nằm ở `src/main/resources/application.yml`. Dự án dùng `spring-dotenv` nên có thể khai báo trong file `.env`. Không ghi giá trị bí mật vào mã nguồn.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `GATEWAY_PORT` | `8080` | Cổng gateway |
| `REDIS_URL` | `redis://localhost:6379` | Địa chỉ Redis |
| `REDIS_SSL_ENABLED` | `false` | Bật SSL khi kết nối Redis |
| `JWT_SIGNER_KEY` | (không có) | Khóa ký JWT. **Phải trùng** với khóa của user-service |
| `USER_SERVICE_URL` | `http://localhost:8081` | Địa chỉ user-service |
| `DOCUMENT_SERVICE_URL` | `http://localhost:8082` | Địa chỉ document-service |
| `TEMPLATE_SERVICE_URL` | `http://localhost:8083` | Địa chỉ template-service |
| `SUBSCRIPTION_SERVICE_URL` | `http://localhost:8084` | Địa chỉ subscription-service |
| `PAYMENT_SERVICE_URL` | `http://localhost:8085` | Địa chỉ payment-service |
| `STATISTIC_SERVICE_URL` | `http://localhost:8086` | Địa chỉ statistic-service |

Cho phép tải lên tối đa 50MB (`spring.codec.max-in-memory-size`), phục vụ upload tài liệu và mẫu.

---

## 5. Chạy dự án

### Chạy bằng Docker Compose (khuyến nghị)
Ở thư mục gốc của dự án:
```bash
docker compose up -d --build api-gateway
```
Trong Compose, các địa chỉ service được trỏ tới tên container nội bộ (ví dụ `http://user-service:8081`) và Redis là `redis://redis:6379`. Gateway chỉ khởi động sau khi Redis sẵn sàng.

### Chạy trực tiếp
Yêu cầu: JDK 21 và Redis đang chạy.
```bash
mvn clean package -DskipTests
java -jar target/api-gateway-0.0.1-SNAPSHOT.jar
```
Đặt ít nhất `JWT_SIGNER_KEY` (trùng với user-service) trong môi trường hoặc file `.env`.

---

## 6. Lưu ý
- Gateway đứng trước mọi service, nên nếu `JWT_SIGNER_KEY` khác khóa của user-service thì mọi yêu cầu cần đăng nhập sẽ bị `401`.
- Token đã cấp vẫn được gateway chấp nhận cho đến khi hết hạn hoặc bị đưa vào blacklist. Gateway không kiểm tra trạng thái khóa của tài khoản; việc đăng nhập và làm mới token của tài khoản bị khóa do user-service chặn.
