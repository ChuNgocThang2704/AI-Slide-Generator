# Chạy FE và BE local

## Cách `.env` được sử dụng

Khi chạy lệnh từ thư mục gốc, Docker Compose tự đọc file `.env` cạnh `docker-compose.yml` để thay `${VARIABLE}`. Mỗi backend container cũng nhận file này qua `env_file`, sau đó các giá trị trong `environment` của từng service sẽ ghi đè những địa chỉ cần dùng trong mạng Docker.

- Chạy service trực tiếp trên máy: dùng `localhost` và cổng publish.
- Chạy service trong Docker: dùng hostname `postgres`, `mysql`, `redis`, `rabbitmq`, `user-service`, ...
- Không dùng `localhost` bên trong container để gọi một container khác.

`docker-compose.yml` đã khai báo các override Docker cần thiết nên không cần đổi các URL local trong `.env` sang hostname container.

Statistic-service dùng property riêng `app.subscription-service.base-url` để tránh bị biến `APP_SUBSCRIPTION_SERVICE_URL` (có context path và được document/payment service sử dụng) ghi đè, gây lặp `/api/subscription` trong Feign URL.

## Chạy backend bằng Docker, không chạy AI

Từ thư mục gốc:

```powershell
docker compose up -d --build postgres mysql redis rabbitmq user-service subscription-service payment-service document-service template-service notification-service statistic-service api-gateway
```

Document-service không còn bắt buộc AI phải khởi động cùng. File `ai-service/backend/.env` cũng là tùy chọn, nên lệnh trên không build hoặc chạy AI. Những API tạo nội dung bằng AI sẽ không hoạt động, còn đăng nhập, admin, subscription, payment, statistic và quản lý dữ liệu vẫn có thể chạy.

Muốn chạy cả AI sau này, thêm `ai-service ai-worker` vào danh sách service hoặc chạy `docker compose up -d --build` cho toàn bộ stack.

## Chạy frontend local

Mở terminal khác:

```powershell
cd front-end
npm install
npm run dev
```

Truy cập `http://localhost:5173`. FE đã được cấu hình gọi gateway tại `http://localhost:8080/api`.

## Database local

Lần khởi tạo volume đầu tiên:

- PostgreSQL tạo `user_service_db` và `subscription_service_db`.
- MySQL tạo `document_service_db` và `template_service_db`.
- Backend container kết nối qua cổng nội bộ PostgreSQL `5432` và MySQL `3306`.
- Cổng `3307` trong `.env` chỉ dành cho ứng dụng chạy trực tiếp trên máy truy cập MySQL container.

Các script trong `docker/*/init` chỉ tự chạy khi volume database còn mới. Nếu volume đã tồn tại nhưng thiếu database, cần tạo database thủ công hoặc chủ động tạo lại volume sau khi đã sao lưu dữ liệu.

## Dừng hệ thống

```powershell
docker compose down
```

Không thêm `-v` nếu muốn giữ dữ liệu database. `docker compose down -v` sẽ xóa các named volume và toàn bộ dữ liệu local bên trong chúng.

## Lưu ý bảo mật

Không commit file `.env`. Các secret PayOS, Stripe, Google, AWS và JWT đã từng được chia sẻ ra ngoài nên cần được rotate trước khi dùng cho môi trường thật.
