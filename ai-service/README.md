# LecGen AI Service

Dịch vụ AI sinh slide của LecGen: nhận prompt hoặc tài liệu (PDF, DOCX, TXT) và trả về đặc tả
slide dạng JSON (tiêu đề, gạch đầu dòng, ghi chú thuyết trình, layout, bảng, biểu đồ, ảnh). Đây là
API nội bộ cho Document Service (Java); front-end không gọi trực tiếp.

## Chức năng

- Sinh bài từ prompt hoặc từ tài liệu; với tài liệu dài, chọn đúng các trang liên quan tới yêu cầu.
- Tự nhận diện chế độ `lecture` (bài giảng) hay `presentation` (thuyết trình), vẫn ưu tiên yêu cầu của người dùng.
- Lập dàn ý đúng số slide trước, khoá dàn ý rồi mới viết nội dung; nhiều lượt kiểm tra chất lượng
  (bám nguồn, mạch lạc, trùng lặp, độ dài chữ, ghi chú thuyết trình).
- Sinh bảng và biểu đồ chỉnh sửa được, chỉ khi có số liệu làm bằng chứng.
- Ảnh minh hoạ: ảnh trong PDF, FLUX tự host, ảnh AI dự phòng, ảnh kho; có kiểm duyệt trước khi dùng.
- Sửa bài bằng ngôn ngữ tự nhiên; chỉ các slide được nhắm tới bị thay đổi.
- Kịch bản bài giảng cho một bộ slide có sẵn, xuất Excel (`/api/lecture-script/*`).

## Kiến trúc

```
Document Service ──HTTP──> API (FastAPI, app/main.py) ──Redis──> Worker (app/worker.py)
                              │  /api/status/{task_id}               │
                              └─────────────── Redis ────────────────┘
```

Cấu trúc theo kiểu một dự án FastAPI thông thường; phụ thuộc đi một chiều: `api` → `schemas`, `services` → `core`.

| Lớp | Thư mục | Việc |
|---|---|---|
| HTTP | `app/api/routes/` | Đọc request theo schema (`app/schemas/`), gọi service, trả response. Không có logic nghiệp vụ. |
| Dependency injection | `app/api/deps.py` | Tạo các đối tượng dùng chung (hàng đợi, bộ đọc file) một lần lúc khởi động; route nhận qua `Depends`. |
| Schema | `app/schemas/` | Model Pydantic của request và response; trang `/docs` đọc từ đây. |
| Nghiệp vụ | `app/services/` | Toàn bộ việc tạo, sửa bài, gọi AI, soát lỗi. Không import FastAPI hay `api`. |
| Cấu hình, lỗi | `app/core/` | `config.py` đọc biến môi trường và `.env`; `errors.py` chứa lỗi nghiệp vụ dùng chung. |
| Task nền | `app/services/tasks/` | Hàng đợi Redis, thanh tiến độ, job tạo bài và sửa bài. API và worker chạy cùng một job. |

- `app/main.py`: dựng ứng dụng, gắn các route, đổi lỗi nghiệp vụ thành mã HTTP.
- `app/worker.py`: lấy task bằng `BLPOP`, chạy tối đa `WORKER_CONCURRENCY` bài cùng lúc.
- Không có worker (chạy thử trên máy cá nhân) thì API tự chạy task ở nền, qua đúng job đó.

Mỗi thư mục có README riêng mô tả từng file: bắt đầu từ `app/README.md`.

| Thư mục | Nội dung |
|---|---|
| `app/` | Mã của dịch vụ (xem `app/README.md`) |
| `tests/` | Kiểm thử tự động: `cd ai-service && .venv/Scripts/python -m pytest tests -q` (xem `tests/README.md`) |
| `benchmarks/` | Bộ đề và công cụ chấm chất lượng AI (xem `benchmarks/README.md`) |
| `scripts/` | Máy chủ sinh ảnh FLUX chạy trên máy GPU riêng (xem `scripts/README.md`) |

## Mô hình và thứ tự dự phòng

### Văn bản

| Thứ tự | Nguồn | Biến môi trường |
|---|---|---|
| 1 | Qwen3.5-9B (FP8) tự host bằng vLLM trên máy GPU thuê | `LLM_PRIMARY_BASE_URL`, `LLM_PRIMARY_MODEL`, `LLM_PRIMARY_API_KEY` |
| 2 | Gemini gọi trực tiếp qua Gemini API (mặc định `gemini-3.5-flash-lite`) | `GEMINI_API_KEY`, `GEMINI_MODEL` |
| 3 | Dựng cấu trúc bằng luật, không dùng AI (khi mọi nguồn đều lỗi) | — |

Cổng AI trung gian 9Router đã bỏ: mọi lời gọi thử máy tự host trước rồi sang thẳng Gemini.

Chỉ lỗi kết nối mới làm máy tự host bị bỏ qua: 3 phút, gấp đôi sau mỗi lần lỗi tiếp theo, tối đa 30 phút
(`LLM_PRIMARY_COOLDOWN_SEC`), nên một máy đang tắt chỉ tốn một lần thử kết nối ngắn. Một lời gọi chậm hoặc trả lỗi
thì chỉ riêng lời gọi đó chuyển sang Gemini.

Dựng máy chủ vLLM trên máy GPU: xem `deploy/gpu-host/README.md` ở thư mục gốc của repo (tập lệnh `setup.sh`,
`run-vllm.sh`, cấu hình `vllm.env.example`). Không thêm `/v1` vào các URL; client tự nối đường dẫn chuẩn OpenAI.

### Ảnh

1. Ảnh có sẵn trong PDF người dùng tải lên.
2. Nội dung thực tế hoặc nhạy cảm (bản đồ, lịch sử, người thật…): ưu tiên ảnh kho.
3. FLUX.1-schnell tự host (`IMAGE_GEN_API_BASE_URL`).
4. Ảnh AI dự phòng: Imagen 4 qua Gemini API (`IMAGE_FALLBACK_MODEL`).
5. Ảnh kho: Pexels (`PEXELS_API_KEY`) và Wikimedia; nội dung lịch sử, nhạy cảm thì Wikimedia trước.

Mỗi ảnh qua ba lớp kiểm tra: chỉ số điểm ảnh (tương phản, entropy, cạnh), CLIP score so với mô tả,
và một mô hình thị giác chấm độ liên quan, lỗi hình, phong cách. Ảnh trùng trong cùng bài bị loại.

Máy chủ FLUX nằm ở `scripts/` (hướng dẫn chép lên máy GPU: `scripts/COPY_TO_SERVER.md`). Biến môi
trường liệt kê trong `scripts/flux-server.env.example`: khi chạy bằng supervisor
(`flux-api-supervisor.conf`), script khởi động nạp file `/root/flux-server.env`; khi chạy tay thì
`export` các biến đó rồi:

```bash
cd scripts
python flux_api_server.py
```

`CLIP_DEVICE=cpu` giữ CLIP ngoài VRAM để FLUX không bị thiếu bộ nhớ. Prompt được tự cắt cho vừa
giới hạn 77 token của CLIP.

### Tìm trang liên quan trong tài liệu dài

Chỉ chạy với tài liệu dài hơn 30.000 ký tự. PDF chia theo trang; DOCX và TXT không có số trang nên được chia thành
các phần khoảng 400 từ. Đoạn liên quan được tìm bằng BM25 kết hợp vector của `BAAI/bge-m3` (bản int8 chạy trên
CPU, nạp một lần cho mỗi tiến trình), gộp thứ hạng bằng Reciprocal Rank Fusion. Kết quả có độ tin cậy dưới
`SOURCE_RETRIEVAL_MIN_CONFIDENCE` thì không dùng, hệ thống quay về bộ chọn bằng AI. Model được tải ở lần chạy đầu
và lưu trong volume `ai-embedding-cache`; worker cần khoảng 2 GB RAM cho nó. Nếu môi trường không tải được model,
đặt `SOURCE_EMBEDDING_ENABLED = False` trong `app/core/config.py`; khi đó chỉ dùng BM25.

## Cấu hình

Chép `app/.env.example` thành `app/.env` (file `.env` duy nhất) rồi điền khoá, địa chỉ máy chủ và tên model. Mọi thông số
khác là hằng số cố định trong `app/core/config.py`, không chỉnh bằng `.env`. Không commit `.env`,
`service-account.json` hay `scripts/flux-server.env`.

## Chạy bằng Docker

Từ thư mục gốc của repo:

```bash
docker compose up -d --build ai-service ai-worker redis
docker compose logs -f ai-worker
```

Trên máy chủ Azure (thêm giới hạn bộ nhớ: ai-service 3 GB, ai-worker 4 GB):

```bash
docker compose -f docker-compose.yml -f docker-compose.azure.yml up -d --build ai-service ai-worker
```

- API: `http://localhost:8000`, Swagger: `http://localhost:8000/docs`
- `ai-service` và `ai-worker` phải dùng cùng `.env`, cùng Redis và cùng volume `uploads/outputs`.

## Chạy trực tiếp

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
```

Windows PowerShell:

```powershell
$env:PYTHONPATH="app"
.venv\Scripts\python.exe app\main.py      # API ở http://localhost:8000
.venv\Scripts\python.exe app\worker.py    # worker (tuỳ chọn: không có thì API tự chạy task)
```

## API

Xem `api_specification.md`.
