# Subscription Service - Gói cước, hạn mức & vòng đời đăng ký

## 1. Giới thiệu
Subscription Service quản lý các gói dịch vụ (Free, Pro, Ultra; mỗi gói có bản theo tháng và theo năm), quyền lợi và hạn mức sử dụng của từng người dùng (số slide tạo mỗi ngày, số lần nhờ AI chỉnh sửa mỗi ngày...). Dịch vụ cũng giữ trạng thái đơn thanh toán của mỗi lượt đăng ký: Payment-service chỉ tạo link và xác minh với cổng thanh toán, còn dữ liệu đơn nằm ở đây.

---

## 2. Công nghệ
- Java 21, Spring Boot 3.2, Spring Security (OAuth2 Resource Server, JWT HS256), Spring Data JPA/Hibernate, Spring Cloud OpenFeign.
- **PostgreSQL** (`subscription_service_db`). Khi khởi động, `DatabaseInitConfig` tự tạo database nếu chưa có; Hibernate tự cập nhật cấu trúc bảng (`ddl-auto: update`).
- Cổng mặc định `8084`, `context-path` là `/api/subscription`.
- **Hạn mức được lưu trong PostgreSQL**, bảng `user_feature_usages`, không phải trong Redis.

---

## 3. Chức năng chính

### 3.1. Gói cước và quyền lợi
Dữ liệu mẫu được tạo khi khởi động (`ApplicationInitConfig`, chỉ tạo nếu chưa có):

| Gói | Giá tháng (VNĐ / USD) | Giá năm (VNĐ / USD) | Slide/ngày | Ảnh/slide | Chỉnh sửa AI/ngày | Mẫu tùy chỉnh |
|---|---|---|---|---|---|-|
| FREE | 0 / 0 | không có | 3 | 5 | 2 | không |
| PRO | 199.000 / 10 | 1.990.000 / 100 | 20 | 15 | 10 | không |
| ULTRA | 499.000 / 20 | 4.990.000 / 200 | không giới hạn (999999) | 35 | 30 | có |

Quyền lợi là các cặp khóa-giá trị trong bảng `package_features`: `MAX_SLIDES_PER_DAY`, `MAX_IMAGES_PER_SLIDE`, `MAX_REVISIONS_PER_DAY`, `ALLOW_CUSTOM_TEMPLATE` (0/1). Quản trị viên sửa gói và quyền lợi qua `/admin/packages/...`. Màn hình Gói cước của trang quản trị sửa giá và hạn mức trong một lần lưu (`PUT /admin/packages/{id}` kèm `features`): hạn mức áp cho cả gói tháng và gói năm cùng mã, chỉ sửa được khóa gói đang có, giá trị được kiểm tra (công tắc 0/1, giới hạn một bài từ 1, lượt dùng từ 0, tối đa 999999 = không giới hạn).

### 3.2. Hạn mức (quota)
- `GET /users/quotas` cho người dùng xem hạn mức còn lại.
- API nội bộ để document-service gọi: kiểm tra (`/internal/quota/check`), trừ (`/internal/quota/consume`) và hoàn lại (`/internal/quota/revert`, dùng khi tác vụ AI thất bại).
- Bộ đếm được **đặt lại**: khi truy cập, nếu khóa có `DAY` và lần đặt lại gần nhất là ngày trước thì đếm lại từ 0; khóa có `MONTH` thì đặt lại theo tháng. Không có tác vụ nền riêng cho việc này.
- Khóa không có trong gói được coi là không giới hạn. Hoàn quota không bao giờ làm bộ đếm nhỏ hơn 0.

### 3.3. Nâng cấp và thanh toán
1. `POST /users/upgrade` (gói, chu kỳ, cổng `PAYOS` hoặc `STRIPE`, mặc định Stripe). Gói FREE chuyển ngay; gói trả phí tạo đơn trạng thái chờ thanh toán với mã đơn `order_code`, gọi payment-service (`PaymentClient`) để lấy link thanh toán.
2. Tạo đơn mới sẽ làm hết hạn các đơn đang chờ thanh toán trước đó của cùng người dùng.
3. Khi thanh toán xong, payment-service gọi `POST /internal/payment-callback?orderCode=...` kèm header. Callback chạy lặp lại không gây lỗi (idempotent) nhờ khóa dòng và phiên bản (`@Version`).
4. Quy tắc kích hoạt: Thanh toán cùng gói đang dùng thì **cộng thêm một chu kỳ** (30 ngày, hoặc 1 năm với gói năm) vào hạn hiện tại; khác gói thì chuyển sang gói mới, gói cũ hết hạn.
5. `POST /users/payments/{orderCode}/verify` cho phép người dùng kiểm tra lại đơn nếu webhook bị lỡ. Service hỏi cổng thanh toán, đối chiếu **số tiền** rồi mới kích hoạt. `GET /users/payments/{orderCode}/status` chỉ xem trạng thái.
6. `POST /users/cancel` hủy gia hạn (gói vẫn dùng đến hết hạn), `POST /users/reactivate` bật lại.

Trạng thái đăng ký (`status`): 0 chờ thanh toán, 1 đang hoạt động, 2 hết hạn, 3 đã hủy. Mỗi thay đổi được ghi vào `subscription_history` (đăng ký, nâng cấp, hạ cấp, hủy, gia hạn).

### 3.4. Tác vụ định kỳ
Chạy lúc 01:00 mỗi ngày: 
- `SubscriptionExpiryScheduler`: đưa các gói trả phí đã quá hạn về hết hạn và tạo lại gói Free cho người dùng đó (`SUBSCRIPTION_EXPIRY_CRON`).
- `PaymentReconciliationScheduler`: đối soát các đơn còn chờ thanh toán với cổng thanh toán, kích hoạt nếu đã thanh toán (`PAYMENT_RECONCILIATION_CRON`). Đơn chờ quá `app.pending-payment-expiry-hours` (mặc định 24 giờ) được đánh dấu hết hạn.

### 3.5. Thống kê
`POST /internal/subscriptions/dashboard-stats` cung cấp số liệu doanh thu, phân bổ gói, phân bổ trạng thái giao dịch cho statistic-service.

---

## 4. Bảng cơ sở dữ liệu (PostgreSQL)

| Bảng | Nội dung |
|---|---|
| `subscription_packages` | id, code, name, description, price_vnd, price_usd, billing_cycle (0 tháng, 1 năm). Duy nhất theo (code, billing_cycle) |
| `package_features` | id, package_id, feature_key, feature_value. Duy nhất theo (package_id, feature_key) |
| `user_subscriptions` | id, version, user_id, package_id, start_date, expire_date, status, quota_reset_date, order_code (duy nhất), payment_provider, payment_amount, payment_currency, payment_status, paid_at |
| `user_feature_usages` | id, user_id, feature_key, usage_value, last_reset_time. Duy nhất theo (user_id, feature_key) |
| `subscription_history` | id, user_id, action, previous_package_code, new_package_code, note |

Mọi bảng có cột audit (`created_at`, `updated_at`, `created_by`, `updated_by`) và `is_active` (xóa mềm).

---

## 5. Danh sách API

Đường dẫn dưới đây chưa gồm `/api/subscription`. Qua Gateway, địa chỉ đầy đủ là `/api/subscription/...`.

| Phương thức | Đường dẫn | Mô tả                |
|---|---|----------------------|
| GET | `/packages`, `/packages/{code}` | Xem gói cước         |
| GET | `/users`  | Gói đang dùng        |
| GET | `/users/quotas`  | Hạn mức còn lại      |
| GET | `/users/history` | Lịch sử thay đổi gói |
| POST | `/users/upgrade` | Nâng cấp             |
| POST | `/users/payments/{orderCode}/verify` | Kiểm tra và kích hoạt đơn |
| GET | `/users/payments/{orderCode}/status` | Trạng thái đơn |
| POST | `/users/cancel`, `/users/reactivate` | Hủy, bật lại gia hạn |
| POST | `/users/admin/package-codes` | Lấy mã gói người dùng (cần quyền hạn `PACKAGE_MANAGE`) |
| POST/PUT/DELETE | `/admin/packages...`, `/admin/packages/{id}/features...` | Quản lý gói và quyền lợi (cần quyền hạn `PACKAGE_MANAGE`) |
| GET | `/internal/quota/check` |Kiểm tra hạn mức |
| POST | `/internal/quota/consume`, `/internal/quota/revert` | Trừ, hoàn hạn mức |
| GET | `/internal/users/{userId}/status` | Gói và vai trò hiệu lực của người dùng |
| POST | `/internal/payment-callback` | Kích hoạt gói sau thanh toán |
| POST | `/internal/subscriptions/dashboard-stats` | Số liệu cho thống kê |

Các đường dẫn `/internal/**` không cần JWT nhưng API Gateway chặn chúng, nên chỉ các service gọi trực tiếp với nhau mới dùng được.

---

## 6. Cấu hình & biến môi trường

Cấu hình ở `src/main/resources/application.yml`. Không ghi giá trị bí mật vào mã nguồn.

| Biến | Mặc định | Ý nghĩa                                        |
|---|---|------------------------------------------------|
| `SUBSCRIPTION_SERVICE_PORT` | `8084` | Cổng                                           |
| `SUB_DB_URL` | subscription_service_db` | PostgreSQL                                     |
| `SUB_DB_USERNAME`, `SUB_DB_PASSWORD` | Tài khoản CSDL |
| `JWT_SIGNER_KEY`  | Khóa ký JWT |
| `PAYMENT_CALLBACK_SECRET` | không có | Dùng chung với payment-service cho callback    |
| `PAYMENT_SERVICE_URL` | `http://localhost:8085/api/payment` | Địa chỉ payment-service |
| `PAYOS_RETURN_URL`, `PAYOS_CANCEL_URL` | `http://localhost:5173/success`, `.../cancel` | Trang quay lại sau thanh toán                  |
| `PAYMENT_RECONCILIATION_CRON`, `SUBSCRIPTION_EXPIRY_CRON` | `0 0 1 * * *` | Lịch chạy tác vụ nền                           |

---

## 7. Chạy dự án

### Docker Compose
```bash
docker compose up -d --build subscription-service
```

### Chạy trực tiếp
Yêu cầu: JDK 21 và PostgreSQL.
```bash
mvn clean package -DskipTests
java -jar target/subscription-service-0.0.1-SNAPSHOT.jar
```

### Chạy test
```bash
mvn test
```
Các test của dịch vụ dùng Mockito. Test nạp context (`SubscriptionServiceApplicationTests`) cần PostgreSQL thật nên có thể lỗi khi không có môi trường đầy đủ.
