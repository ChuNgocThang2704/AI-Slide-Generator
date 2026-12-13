# PSlide

PSlide là hệ thống tạo, quản lý và chỉnh sửa bài trình chiếu bằng AI. Người dùng nhập yêu cầu, dùng lại
tài liệu đã tải lên hoặc gửi PDF/DOCX; hệ thống lập dàn ý để người dùng duyệt, viết bài theo dàn ý bằng mô hình mở
Qwen3.5-9B tự triển khai, rồi trả về deck JSON để giao diện web hiển thị, chỉnh sửa và xuất PPTX/PDF.

Chức năng chính:

- Tạo slide từ yêu cầu hoặc tài liệu; xem, sửa, kéo thả dàn ý trước khi viết.
- Trình soạn thảo slide, sửa bài bằng lời nhắn tự nhiên, xuất PPTX và PDF ngay trên trình duyệt.
- Bảng, biểu đồ chỉnh sửa được; ảnh minh hoạ từ tài liệu, ảnh kho hoặc AI, có kiểm duyệt.
- Kịch bản thuyết trình cho bộ slide có sẵn (AI tự nhận bài giảng hay bài thuyết trình), xuất Excel.
- Quản lý bài trình chiếu, tài liệu, mẫu slide, mẫu PowerPoint riêng; gói dịch vụ, thanh toán PayOS/Stripe.
- Thống kê cá nhân; khu vực quản trị người dùng, gói, doanh thu, hoạt động.

## Video demo

[![Video demo PSlide](https://img.youtube.com/vi/M_4pqpqkHSc/maxresdefault.jpg)](https://www.youtube.com/watch?v=M_4pqpqkHSc)

Bấm vào ảnh để xem trên YouTube.

## Kiến trúc

```mermaid
flowchart LR
    FE[React + Vite] --> GW[Spring Cloud Gateway :8080]
    GW --> USER[User Service :8081]
    GW --> DOC[Document Service :8082]
    GW --> TEMPLATE[Template Service :8083]
    GW --> SUB[Subscription Service :8084]
    GW --> PAY[Payment Service :8085]
    GW --> STAT[Statistic Service :8086]
    USER -. RabbitMQ .-> NOTI[Notification Service]
    DOC --> AI[FastAPI AI Service :8000]
    AI --> REDIS[(Redis Queue)]
    REDIS --> WORKER[AI Worker]
    WORKER --> VLLM[Qwen3.5-9B qua vLLM]
    WORKER --> FLUX[FLUX.1-schnell]
    WORKER --> GEMINI[Gemini API dự phòng]
```

- FE chỉ gọi Java BE qua API Gateway; Document Service là nơi duy nhất gọi AI Service.
- Document Service lưu project, slide và điều phối tác vụ AI; Redis Queue tách API khỏi các tác vụ AI chạy lâu.
- Mọi lời gọi mô hình thử Qwen3.5-9B tự host (vLLM, máy GPU riêng) trước, lỗi kết nối thì sang thẳng Gemini API.
- Ảnh minh hoạ: hình trong tài liệu nguồn nếu khớp slide, rồi FLUX.1-schnell tự host (máy GPU riêng), Imagen 4 dự
  phòng, cuối cùng là ảnh kho Pexels/Wikimedia (ảnh kho cũng không khớp slide thì slide chỉ để chữ); gói Free không dùng ảnh AI.
- Dữ liệu: PostgreSQL (người dùng, gói), MySQL (tài liệu, template), file trên Amazon S3, email qua RabbitMQ.
- Triển khai: FE trên Vercel; BE bằng Docker Compose ([docker/AZURE.md](docker/AZURE.md));
  máy chủ mô hình theo [deploy/gpu-host/README.md](deploy/gpu-host/README.md).

## Thư mục

```text
back-end/        Java microservices (mỗi service có README riêng)
front-end/       React/Vite application
ai-service/      FastAPI, worker và pipeline AI; scripts/ là máy chủ ảnh FLUX
deploy/gpu-host/ Cài vLLM + Qwen3.5-9B trên máy GPU
docker/          Khởi tạo database, cấu hình triển khai
```

## Chạy local

### `.env`

Chép `.env.example` thành `.env` ở thư mục gốc rồi điền giá trị. Docker Compose đọc file này để thay `${VARIABLE}`,
và mỗi backend container nhận nó qua `env_file`; phần `environment` trong `docker-compose.yml` ghi đè các địa chỉ cần
dùng trong mạng Docker.

- Chạy service trực tiếp trên máy: dùng `localhost` và cổng publish.
- Chạy trong Docker: dùng hostname `postgres`, `mysql`, `redis`, `rabbitmq`, `user-service`, ...; không dùng
  `localhost` bên trong container để gọi container khác.
- Statistic-service dùng property riêng `app.subscription-service.base-url` để không bị `APP_SUBSCRIPTION_SERVICE_URL`
  (có context path) ghi đè, gây lặp `/api/subscription` trong Feign URL.

### Backend và hạ tầng

```bash
docker compose up -d --build
```

Gateway: `http://localhost:8080`. Muốn chạy backend mà không cần AI, liệt kê service:

```bash
docker compose up -d --build postgres mysql redis rabbitmq user-service subscription-service payment-service \
  document-service template-service notification-service statistic-service api-gateway
```

Khi đó các API tạo nội dung bằng AI không hoạt động; đăng nhập, quản trị, gói, thanh toán, thống kê vẫn chạy.

### AI Service

Chép `ai-service/app/.env.example` thành `ai-service/app/.env` (file `.env` duy nhất của AI service) rồi điền khoá và
địa chỉ máy chủ:

```env
REDIS_URL=redis://redis:6379/0
LLM_PRIMARY_BASE_URL=http://<vllm-host>:<port>
LLM_PRIMARY_MODEL=Qwen3.5-9B
LLM_PRIMARY_API_KEY=<khoá máy vLLM>
GEMINI_API_KEY=<khoá Gemini>
IMAGE_GEN_API_BASE_URL=http://<flux-host>:<port>
```

Mọi thông số khác (thời gian chờ, ngưỡng chất lượng...) là hằng số trong `ai-service/app/core/config.py`.

```bash
docker compose up -d --build ai-service ai-worker redis
```

AI Swagger: `http://localhost:8000/docs`. `ai-service` và `ai-worker` là hai image riêng: sửa `ai-service/` thì build lại cả hai.

### Frontend

```bash
cd front-end
npm ci
npm run dev -- --host 0.0.0.0 --port 5173
```

FE mặc định dùng hostname hiện tại và cổng gateway `8080`; chỉ đặt `VITE_API_BASE_URL` khi Gateway ở URL khác.

### Database

Lần khởi tạo volume đầu tiên, PostgreSQL tạo `user_service_db`, `subscription_service_db`; MySQL tạo
`document_service_db`, `template_service_db`. Script trong `docker/*/init` chỉ chạy khi volume còn mới; volume đã có mà
thiếu database thì tạo tay.

`docker compose down` giữ dữ liệu; `docker compose down -v` xoá các volume và toàn bộ dữ liệu local.

## Luồng tạo slide

1. FE tải tài liệu lên nếu có, rồi gọi `POST /api/document/projects` với yêu cầu và metadata file.
2. FE hỏi định kỳ `GET /api/document/projects/{projectId}/progress`; dàn ý và bản nháp hiện mờ trong lúc chờ.
3. Người dùng xem, sửa và duyệt dàn ý; hệ thống viết bài theo dàn ý đã khoá.
4. Khi `projectStatus=1` và `aiStatus=completed`, FE lấy `/pages` và hiển thị deck.
5. FE tự lưu thay đổi thủ công qua `pages/sync`, xuất PDF hoặc PPTX ngay trên trình duyệt.

## Luồng sửa bằng AI

1. FE gọi `POST /api/document/projects/{projectId}/revise` với `revisionScope="auto"`; `contextSlideNumber` chỉ là
   slide đang mở, không khoá phạm vi sửa.
2. AI tự xác định cần sửa một slide, nhiều slide, thêm/xoá slide hay cả bài; slide ngoài phạm vi giữ nguyên theo `slide_id`.
3. FE hỏi tiến độ rồi tải lại toàn bộ `/pages`. Sửa thất bại thì BE khôi phục `aiTaskId` của bản thành công gần nhất.

## Gói và giới hạn

Giới hạn của từng gói (số slide, số ký tự, số ảnh, quyền tải mẫu PowerPoint) do Subscription Service quản lý trong
bảng `package_features` và được xác định từ tài khoản đăng nhập; FE không tự gửi gói. AI Service đọc các giới hạn này
qua `GET /packages`; số trong `config.py` chỉ là dự phòng khi chạy một mình.

## Bảo mật

Không commit `.env`, `ai-service/app/.env`, `service-account.json` hay `scripts/flux-server.env`; `.env.example` chỉ
chứa tên biến. Các secret PayOS, Stripe, Google, AWS và JWT đã từng được chia sẻ ra ngoài nên cần rotate trước khi
dùng cho môi trường thật.

## Nhóm thực hiện

| Thành viên | GitHub | Phụ trách |
|---|---|---|
| Nguyễn Trí Dũng | [dungnguyen2112](https://github.com/dungnguyen2112) | Đánh giá, lựa chọn và triển khai mô hình AI; quy trình sinh slide bằng AI (lập dàn ý, sinh slide theo dàn ý, kiểm soát chất lượng); thống kê doanh thu, thống kê hoạt động, quản lý hồ sơ cá nhân; triển khai hệ thống |
| Chu Ngọc Thắng | [ChuNgocThang2704](https://github.com/ChuNgocThang2704) | Khung kiến trúc microservices; quản lý thành viên và giao diện quản trị; chỉnh sửa slide (đồng bộ trang slide, AI sửa slide, áp dụng template người dùng hoặc AI tạo); thanh toán gói dịch vụ |
| Đào Đức Hiếu | [hieudwc](https://github.com/hieudwc) | Giao diện cơ bản (thanh điều hướng, chủ đề sáng/tối, đa ngôn ngữ, giao diện thích ứng, trang quản lý bài trình chiếu); quản lý tài liệu; quản lý template; tạo kịch bản thuyết trình bằng AI và xuất Excel |

## Tài liệu

- [ai-service/README.md](ai-service/README.md): pipeline AI, mô hình, máy chủ FLUX.
- [ai-service/api_specification.md](ai-service/api_specification.md): hợp đồng API Java BE → AI Service.
- [back-end/document-service/README.md](back-end/document-service/README.md): Document Service.
- [deploy/gpu-host/README.md](deploy/gpu-host/README.md): cài vLLM trên máy GPU, số đo hiệu năng.
