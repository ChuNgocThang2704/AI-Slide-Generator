# back-end/ — Java microservices

Các dịch vụ nghiệp vụ của LecGen, viết bằng Spring Boot 3.2 trên Java 21. Mỗi thư mục là một dịch vụ độc lập (Maven,
`Dockerfile` riêng) và có README mô tả nhiệm vụ, API và cấu hình của dịch vụ đó.

| Dịch vụ | Cổng | Cơ sở dữ liệu | Nhiệm vụ |
|---|---|---|---|
| [api-gateway](api-gateway/README.md) | 8080 | Redis (bộ đếm giới hạn tần suất) | Cổng vào duy nhất của giao diện: kiểm tra JWT, giới hạn tần suất, chuyển request |
| [user-service](user-service/README.md) | 8081 | PostgreSQL | Tài khoản, đăng nhập (cả Google), hồ sơ, ảnh đại diện, phân quyền |
| [document-service](document-service/README.md) | 8082 | MySQL | Bài trình chiếu, slide, tài liệu; điều phối tác vụ AI (nơi duy nhất gọi AI Service) |
| [template-service](template-service/README.md) | 8083 | MySQL | Mẫu giao diện slide, mẫu PowerPoint người dùng tải lên |
| [subscription-service](subscription-service/README.md) | 8084 | PostgreSQL | Gói dịch vụ, hạn mức (`package_features`), quyền của gói |
| [payment-service](payment-service/README.md) | 8085 | — | Thanh toán PayOS và Stripe, nhận webhook |
| [statistic-service](statistic-service/README.md) | 8086 | — | Thống kê cá nhân và hệ thống, báo cáo Excel |
| [notification-service](notification-service/README.md) | — | — | Gửi email nhận từ hàng đợi RabbitMQ |

## Giao tiếp

- Giao diện chỉ gọi `api-gateway`; các dịch vụ gọi nhau đồng bộ bằng OpenFeign (REST).
- Việc gửi email đi qua RabbitMQ để dịch vụ gửi không phải chờ máy chủ email.
- Trong mạng Docker, dịch vụ gọi nhau bằng tên container (`http://user-service:8081`), không dùng `localhost`.

## Chạy

Tất cả dịch vụ được khởi chạy cùng nhau bằng `docker-compose.yml` ở thư mục gốc (xem [README gốc](../README.md)).
Sau khi tạo lại một dịch vụ Java, khởi động lại `api-gateway` để cổng nhận địa chỉ container mới.
