# docker/ — khởi tạo database và cấu hình triển khai

| File | Dùng để làm gì |
|---|---|
| `postgres/init/01-create-databases.sql` | Tạo `user_service_db` và `subscription_service_db` khi volume PostgreSQL còn mới |
| `mysql/init/01-create-databases.sh` | Tạo `document_service_db` và `template_service_db` khi volume MySQL còn mới |
| `azure-nginx.conf` | Nginx trên máy chủ triển khai: phục vụ giao diện đã build, chuyển `/api/` tới gateway, `/outputs/images/` tới AI service |
| [AZURE.md](AZURE.md) | Các lệnh triển khai backend và ghi chú vận hành trên máy chủ |

Script trong `*/init` chỉ tự chạy lần đầu, khi volume database chưa có dữ liệu. Volume đã có mà thiếu database thì tạo
tay hoặc tạo lại volume sau khi sao lưu. `docker-compose.azure.yml` ở thư mục gốc là phần ghi đè cho máy chủ triển khai
(giới hạn bộ nhớ, chỉ mở cổng database trên loopback).
