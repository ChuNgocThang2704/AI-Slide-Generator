# Statistic Service - Thống kê & báo cáo

## 1. Giới thiệu
Statistic Service tổng hợp số liệu cho trang quản trị và trang cá nhân. Dịch vụ **không có cơ sở dữ liệu riêng**: mỗi lần được gọi, nó hỏi `user-service`, `subscription-service` và `document-service` qua các API nội bộ (OpenFeign) rồi gộp thành dữ liệu sẵn sàng hiển thị. Dịch vụ cũng xuất báo cáo Excel (`.xlsx`).

---

## 2. Công nghệ
- Java 21, Spring Boot 3.2, Spring Security (JWT HS256), Spring Cloud OpenFeign, Apache POI (xuất Excel).
- Cổng mặc định `8086`, `context-path` là `/api/statistic`. Qua API Gateway: `/api/statistic/...`.
- Mọi múi giờ tính theo UTC.

---

## 3. Nguồn dữ liệu

| Dịch vụ | API nội bộ được gọi | Dùng để |
|---|---|---|
| subscription-service | `POST /internal/subscriptions/dashboard-stats` | Doanh thu, phân bổ gói, trạng thái giao dịch, gói sắp hết hạn |
| user-service | `POST /internal/users/dashboard-stats` | Số người dùng mới, tổng, email chưa xác thực, email theo id |
| document-service | `GET /internal/projects/dashboard-stats`, `/internal/projects/user-stats` | Số bài, số slide, hoạt động người dùng, lượt chạy AI |

Cách xử lý khi một service nguồn lỗi:
- Màn doanh thu: báo lỗi nếu `subscription-service` không trả lời.
- Màn hoạt động người dùng: báo lỗi nếu `document-service` lỗi. Nếu `user-service` hoặc `subscription-service` lỗi thì chỉ ghi log và phần số liệu đó mang giá trị 0 để trang vẫn hiển thị.
- Trang cá nhân (`/dashboard/me`): báo lỗi nếu `document-service` lỗi.

---

## 4. API

Tất cả nằm dưới `/dashboard` và cần header `Authorization: Bearer <JWT>`.

| Phương thức | Đường dẫn | Quyền | Mô tả |
|---|---|---|---|
| GET | `/dashboard/revenue` | ADMIN | Doanh thu và giao dịch |
| GET | `/dashboard/users` | ADMIN | Hoạt động người dùng và mức dùng AI |
| GET | `/dashboard/export?report=revenue\|users` | ADMIN | Tải báo cáo Excel của khoảng ngày đang lọc |
| GET | `/dashboard/me` | Đã đăng nhập | Thống kê cá nhân (id lấy từ JWT, không nhận từ yêu cầu) |

Các đường dẫn `/internal/**` không cần JWT nhưng Gateway chặn chúng.

**Tham số lọc chung** (không bắt buộc):
- `startDate`, `endDate`: định dạng `yyyy-MM-dd` hoặc `dd/MM/yyyy`.
- Mặc định `startDate` là 30 ngày trước, `endDate` là hôm nay. `endDate` được tính **bao gồm** cả ngày đó.
- Giá trị không đọc được sẽ dùng mặc định.
- Kỳ trước dài bằng kỳ đang lọc và nằm ngay trước đó, dùng để tính tăng trưởng.

**Quy ước tăng trưởng:** mỗi số liệu có dạng `{ previous_value, current_value, growth }`, trong đó `growth` là phần trăm thay đổi làm tròn 1 chữ số. Khi kỳ trước bằng 0 thì `growth = null` (giao diện nên hiển thị "Mới"), không phải 0% hay vô cực.

---

## 5. Cấu trúc dữ liệu trả về (trong `data`)

### 5.1. `/dashboard/revenue`
- `summary.total_revenue_vnd`: doanh thu PayOS (VNĐ).
- `summary.total_revenue_usd`: doanh thu Stripe (USD).
- `summary.active_subscriptions`: số gói đang hoạt động.
- `package_distribution`: mảng `{ package_name, count, percent }`.
- `transaction_status_distribution`: mảng `{ package_name, status, count, percent }`, gồm các trạng thái `PENDING`, `SUCCESS`, `CANCELLED`, `FAILED` và nhóm dữ liệu cũ chưa phân loại.
- `unclassified_payment_records`: số bản ghi thanh toán cũ chưa có trạng thái.

### 5.2. `/dashboard/users`
- `summary.total_users`, `summary.slides_generated`, `summary.average_slides_per_user`: mỗi số liệu theo quy ước tăng trưởng ở trên.
- `user_warnings`: `inactive_users_30d` (người dùng không tạo slide trong 30 ngày), `package_expiring_3d` (gói trả phí sắp hết hạn trong 3 ngày), `unverified_emails` (email chưa xác thực).
- `top_active_users` (tối đa 5), `top_increasers` (tối đa 3), `top_decreasers` (tối đa 3): mỗi dòng `{ email, package_tier, slides_count, growth }`. Người mới hoạt động (kỳ trước 0 slide) đứng đầu nhóm tăng.
- `yearly_slides_chart`: mảng `{ month, total_slides }` từ tháng 1 đến tháng hiện tại.
- `daily_slides_chart`: mảng `{ date, total_slides }` cho mọi ngày trong khoảng lọc, ngày không có dữ liệu là 0.

### 5.3. `/dashboard/me`
- `summary.projects_created` (có tăng trưởng), `summary.total_projects`, `summary.total_slides`.
- `ai_runs`: `succeeded`, `failed`, `success_rate` (% hoặc `null` nếu chưa có lượt nào), `average_seconds`.
- `status_counts`, `mode_counts`: số bài theo trạng thái và theo chế độ (bài giảng, thuyết trình).
- `daily_projects_chart`: mảng theo ngày.

### 5.4. `/dashboard/export`
Trả file `.xlsx` (Content-Disposition `attachment`). `report=users` cho báo cáo hoạt động (`bao-cao-hoat-dong_...xlsx`), giá trị khác cho báo cáo doanh thu (`bao-cao-doanh-thu_...xlsx`). Mỗi báo cáo có nhiều sheet (ví dụ "Tổng quan", "Phân bổ gói", "Giao dịch").

---

## 6. Cấu hình & biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `STATISTIC_SERVICE_PORT` | `8086` | Cổng |
| `JWT_SIGNER_KEY` | (xem `application.yml`) | Khóa ký JWT, trùng với các service khác |
| `USER_SERVICE_URL` | `http://localhost:8081` | Địa chỉ user-service |
| `SUBSCRIPTION_SERVICE_URL` | `http://localhost:8084` | Địa chỉ subscription-service (không kèm `context-path`) |
| `DOCUMENT_SERVICE_URL` | `http://localhost:8082` | Địa chỉ document-service |

---

## 7. Chạy dự án

### Docker Compose
```bash
docker compose up -d --build statistic-service
```
Cần các service nguồn (user, subscription, document) đã chạy để có số liệu.

### Chạy trực tiếp
```bash
mvn clean package -DskipTests
java -jar target/statistic-service-0.0.1-SNAPSHOT.jar
```

### Chạy test
```bash
mvn test
```
