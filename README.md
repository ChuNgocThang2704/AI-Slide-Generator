# LecGen — Hệ thống tạo bài giảng và bài thuyết trình bằng AI

> Giảng viên nhập yêu cầu hoặc tải tài liệu lên; LecGen lập dàn ý để duyệt, viết bài theo dàn ý bằng mô hình mở
> Qwen3.5-9B tự triển khai, rồi cho chỉnh sửa trên trình soạn thảo và xuất PPTX/PDF.

## 1. Nhóm thực hiện

| # | Họ tên | GitHub | Phụ trách chính |
|---|---|---|---|
| 1 | Nguyễn Trí Dũng | [dungnguyen2112](https://github.com/dungnguyen2112) | AI Service (quy trình sinh slide, vLLM, FLUX), Document Service, trình soạn thảo slide, triển khai |
| 2 | Chu Ngọc Thắng | [ChuNgocThang2704](https://github.com/ChuNgocThang2704) | User, Subscription, Payment, Statistic, Notification Service, API Gateway |
| 3 | Hieu Duc | — | Giao diện người dùng, Template Service |

## 2. Bài toán và ý tưởng

- **Bài toán:** soạn một bộ slide bài giảng mất nhiều giờ; các công cụ AI phổ biến sinh cả bài một lần, khó kiểm soát
  cấu trúc, dễ bịa số liệu và phụ thuộc dịch vụ trả phí.
- **Ý tưởng:** lập dàn ý trước để người dùng duyệt và khoá, sau đó mới viết theo dàn ý; các lượt soát lỗi theo từng
  loại lỗi (mạch lạc, bám nguồn, chặn kết quả bịa, trùng lặp); mô hình mở tự host, Gemini API chỉ làm dự phòng.
- **Tác nhân:** người dùng (giảng viên, người thuyết trình) và quản trị viên.
- **Phạm vi:** tạo, sửa, quản lý bài trình chiếu; tài liệu và mẫu slide; gói dịch vụ và thanh toán; thống kê.
- **Ngoài phạm vi:** huấn luyện lại (fine-tune) mô hình, cộng tác nhiều người trên cùng một bài.

## 3. Chức năng

- [x] Tạo slide từ yêu cầu hoặc tài liệu PDF/DOCX/TXT; duyệt, sửa, kéo thả dàn ý trước khi viết
- [x] Trình soạn thảo slide; sửa bài bằng lời nhắn tự nhiên; xuất PPTX và PDF
- [x] Bảng, biểu đồ chỉnh sửa được; ảnh minh hoạ từ tài liệu, ảnh kho hoặc AI, có kiểm duyệt
- [x] Kịch bản bài giảng cho bộ slide có sẵn, xuất Excel
- [x] Quản lý tài liệu, mẫu slide, mẫu PowerPoint riêng (gói Ultra)
- [x] Đăng nhập bằng tài khoản hoặc Google; hồ sơ và ảnh đại diện
- [x] Gói dịch vụ, hạn mức AI, thanh toán PayOS và Stripe, email thông báo
- [x] Thống kê cá nhân; quản trị người dùng, gói, doanh thu, hoạt động, báo cáo Excel

## 4. Kiến trúc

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

| Thành phần | Nhiệm vụ | Công nghệ | Cổng |
|---|---|---|---|
| Frontend | Giao diện, trình soạn thảo, xuất PPTX/PDF | React 19, Vite, Zustand, TipTap, PptxGenJS | 5173 |
| API Gateway | Cổng vào duy nhất, kiểm tra JWT, giới hạn tần suất | Spring Cloud Gateway | 8080 |
| User Service | Tài khoản, đăng nhập (cả Google), hồ sơ, phân quyền | Spring Boot, PostgreSQL | 8081 |
| Document Service | Bài trình chiếu, slide, tài liệu, điều phối tác vụ AI | Spring Boot, MySQL | 8082 |
| Template Service | Mẫu slide, mẫu PowerPoint người dùng tải lên | Spring Boot, MySQL | 8083 |
| Subscription Service | Gói dịch vụ, hạn mức, quyền của gói | Spring Boot, PostgreSQL | 8084 |
| Payment Service | Thanh toán PayOS, Stripe | Spring Boot | 8085 |
| Statistic Service | Thống kê cá nhân và hệ thống, báo cáo Excel | Spring Boot, OpenFeign | 8086 |
| Notification Service | Gửi email từ hàng đợi | Spring Boot, RabbitMQ | — |
| AI Service + Worker | Lập dàn ý, viết, soát lỗi, ảnh, kịch bản giảng | Python, FastAPI, Redis Queue | 8000 |
| Máy chủ mô hình | Phục vụ Qwen3.5-9B (FP8) | vLLM trên GPU NVIDIA 16 GB | riêng |
| Máy chủ ảnh | Sinh ảnh FLUX.1-schnell, chấm CLIP | PyTorch, GPU riêng | riêng |

- FE chỉ gọi Java BE qua API Gateway; Document Service là nơi duy nhất gọi AI Service.
- Mỗi service có cơ sở dữ liệu riêng; file lưu trên Amazon S3.
- Mọi lời gọi mô hình thử máy tự host trước, lỗi kết nối thì sang thẳng Gemini API (có ngắt mạch).
- Triển khai: FE trên Vercel; BE bằng Docker Compose ([docker/AZURE.md](docker/AZURE.md)); máy chủ mô hình theo
  [deploy/gpu-host/README.md](deploy/gpu-host/README.md); máy chủ ảnh theo [ai-service/scripts/README.md](ai-service/scripts/README.md).

## 5. Chạy nhanh

```bash
cp .env.example .env                                  # điền giá trị
cp ai-service/app/.env.example ai-service/app/.env    # khoá và địa chỉ máy chủ mô hình
docker compose up -d --build                          # toàn bộ backend + AI service
cd front-end && npm ci && npm run dev                 # http://localhost:5173
```

Gateway: `http://localhost:8080`; AI Swagger: `http://localhost:8000/docs`.

### Biến môi trường

- `.env` ở thư mục gốc: Docker Compose dùng để thay `${VARIABLE}`, mỗi backend container nhận qua `env_file`; phần
  `environment` trong `docker-compose.yml` ghi đè các địa chỉ cho mạng Docker.
- Trong container dùng hostname `postgres`, `mysql`, `redis`, `rabbitmq`, `user-service`...; không dùng `localhost`
  để gọi container khác. Chạy service trực tiếp trên máy thì dùng `localhost` và cổng publish.
- `ai-service/app/.env` là file `.env` duy nhất của AI service:

```env
REDIS_URL=redis://redis:6379/0
LLM_PRIMARY_BASE_URL=http://<vllm-host>:<port>
LLM_PRIMARY_MODEL=Qwen3.5-9B
LLM_PRIMARY_API_KEY=<khoá máy vLLM>
GEMINI_API_KEY=<khoá Gemini>
IMAGE_GEN_API_BASE_URL=http://<flux-host>:<port>
```

  Mọi thông số khác (thời gian chờ, ngưỡng chất lượng...) là hằng số trong `ai-service/app/core/config.py`.
- FE mặc định dùng hostname hiện tại và cổng `8080`; chỉ đặt `VITE_API_BASE_URL` khi Gateway ở URL khác.

### Chạy backend không cần AI

```bash
docker compose up -d --build postgres mysql redis rabbitmq user-service subscription-service payment-service \
  document-service template-service notification-service statistic-service api-gateway
```

Đăng nhập, quản trị, gói, thanh toán, thống kê vẫn chạy; chỉ các chức năng tạo nội dung bằng AI không hoạt động.
`ai-service` và `ai-worker` là hai image riêng: sửa `ai-service/` thì build lại cả hai.

### Cơ sở dữ liệu

Lần khởi tạo volume đầu tiên, PostgreSQL tạo `user_service_db`, `subscription_service_db`; MySQL tạo
`document_service_db`, `template_service_db`. Script trong `docker/*/init` chỉ chạy khi volume còn mới.
`docker compose down` giữ dữ liệu; `docker compose down -v` xoá volume và toàn bộ dữ liệu local.

## 6. Luồng chính

**Tạo slide**

1. FE tải tài liệu lên nếu có, rồi gọi `POST /api/document/projects` với yêu cầu và metadata file.
2. FE hỏi định kỳ `GET /api/document/projects/{projectId}/progress`; dàn ý và bản nháp hiện mờ trong lúc chờ.
3. Người dùng xem, sửa và duyệt dàn ý; hệ thống viết bài theo dàn ý đã khoá.
4. Khi `projectStatus=1` và `aiStatus=completed`, FE lấy `/pages` và hiển thị deck; thay đổi tay được lưu qua `pages/sync`.

**Sửa bằng AI**

1. FE gọi `POST /api/document/projects/{projectId}/revise` với `revisionScope="auto"`; `contextSlideNumber` chỉ là
   slide đang mở, không khoá phạm vi sửa.
2. AI tự xác định sửa một slide, nhiều slide, thêm/xoá slide hay cả bài; slide ngoài phạm vi giữ nguyên theo `slide_id`.
3. FE tải lại toàn bộ `/pages`. Sửa thất bại thì BE khôi phục `aiTaskId` của bản thành công gần nhất.

## 7. Gói và giới hạn

Giới hạn của từng gói (số slide, số ký tự, số ảnh, quyền tải mẫu PowerPoint) do Subscription Service quản lý trong
bảng `package_features` và được xác định từ tài khoản đăng nhập; FE không tự gửi gói. AI Service đọc các giới hạn này
qua `GET /packages`; số trong `config.py` chỉ là dự phòng khi chạy một mình.

## 8. Tài liệu

| Tài liệu | Nội dung |
|---|---|
| [ai-service/README.md](ai-service/README.md) | Pipeline AI, mô hình, thứ tự dự phòng, chất lượng |
| [ai-service/api_specification.md](ai-service/api_specification.md) | Hợp đồng API Java BE → AI Service |
| [back-end/*/README.md](back-end/) | Từng service: nhiệm vụ, API, cấu hình |
| [front-end/README.md](front-end/README.md) | Cấu trúc giao diện, quy tắc tích hợp |
| [deploy/gpu-host/README.md](deploy/gpu-host/README.md) | Cài vLLM trên máy GPU, số đo hiệu năng |
| [ai-service/scripts/README.md](ai-service/scripts/README.md) | Máy chủ ảnh FLUX |
| [docker/AZURE.md](docker/AZURE.md) | Triển khai backend và ghi chú vận hành |
| [docs/bao-cao/](docs/bao-cao/) | Mã nguồn sơ đồ của báo cáo |

## 9. Bảo mật

Không commit `.env`, `ai-service/app/.env`, `service-account.json` hay `scripts/flux-server.env`; `.env.example` chỉ
chứa tên biến. Các secret PayOS, Stripe, Google, AWS và JWT đã từng được chia sẻ ra ngoài nên cần rotate trước khi
dùng cho môi trường thật.
