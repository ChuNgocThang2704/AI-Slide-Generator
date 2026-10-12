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
Document Service ──HTTP──> API (FastAPI)  ──Redis queue──>  Worker
                              │  /api/status/{task_id}         │
                              └──────────── Redis ─────────────┘
```

- `backend/main.py`: API. Nhận yêu cầu, tạo `task_id`, đẩy vào Redis và trả ngay.
- `backend/worker.py`: tiến trình xử lý, lấy task bằng `BLPOP`, ghi tiến độ và kết quả vào Redis.
- `backend/routes/`: các endpoint (`api.py` sinh/sửa slide, `lecture_script.py` kịch bản bài giảng).
- `backend/services/`: toàn bộ xử lý; `content/` (đọc nguồn, gọi LLM, dựng slide), `images/` (ảnh minh hoạ).
- `scripts/`: máy chủ sinh ảnh FLUX chạy trên máy GPU riêng.
- `tests/`: kiểm thử tự động (`python -m pytest tests -q`).
- `benchmarks/`: bộ tình huống chấm chất lượng (xem `benchmarks/README.md`).
- `docs/`: ghi chép khảo sát và kết quả đo.

## Mô hình và thứ tự dự phòng

### Văn bản

| Thứ tự | Nguồn | Biến môi trường |
|---|---|---|
| 1 | LLM tự host (Qwen3-VL-8B qua vLLM) | `LLM_PRIMARY_BASE_URL`, `LLM_PRIMARY_MODEL` |
| 2 | Cổng AI tương thích OpenAI (9Router) | `VLLM_API_BASE_URL`, `VLLM_API_KEY`, `LLM_MODEL` |
| 3 | Gemini gọi trực tiếp, hoặc Vertex AI | `GEMINI_API_KEY`, `GEMINI_MODEL`, `GCP_*` |
| 4 | Dựng cấu trúc bằng luật, không dùng AI | — |

Máy tự host bị lỗi sẽ được bỏ qua 3 phút, gấp đôi sau mỗi lần lỗi tiếp theo, tối đa 30 phút
(`LLM_PRIMARY_COOLDOWN_SEC`), nên một máy đang tắt chỉ tốn một lần thử kết nối ngắn.

Khởi chạy LLM tự host trên máy GPU:

```bash
vllm serve Qwen/Qwen3-VL-8B-Instruct \
  --host 0.0.0.0 \
  --port 8000 \
  --dtype auto \
  --gpu-memory-utilization 0.90 \
  --max-model-len 16384 \
  --served-model-name Qwen3-VL-8B \
  --enable-prefix-caching \
  --limit-mm-per-prompt '{"image":1}'
```

Không thêm `/v1` vào các URL; client tự nối đường dẫn chuẩn OpenAI.

### Ảnh

1. Ảnh có sẵn trong PDF người dùng tải lên.
2. Nội dung thực tế hoặc nhạy cảm (bản đồ, lịch sử, người thật…): ưu tiên ảnh kho.
3. FLUX.1-schnell tự host (`IMAGE_GEN_API_BASE_URL`).
4. Ảnh AI dự phòng: model ảnh của cổng AI, rồi Gemini Imagen.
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

Kết hợp BM25 với embedding đa ngôn ngữ `paraphrase-multilingual-MiniLM-L12-v2` (chỉ chạy suy luận,
không cần huấn luyện), gộp thứ hạng bằng Reciprocal Rank Fusion. Kết quả có độ tin cậy dưới
`SOURCE_RETRIEVAL_MIN_CONFIDENCE` thì không dùng, hệ thống quay về bộ chọn bằng LLM. Model được tải
ở lần chạy đầu và lưu trong volume `ai-embedding-cache`. Đặt `SOURCE_EMBEDDING_ENABLED=false` nếu môi
trường không tải được model; khi đó chỉ dùng BM25.

## Cấu hình

Chép `backend/.env.example` thành `backend/.env` rồi điền khoá. Không commit `.env`,
`service-account.json` hay `scripts/flux-server.env`.

## Chạy bằng Docker

Từ thư mục gốc của repo:

```bash
docker compose up -d --build ai-service ai-worker redis
docker compose logs -f ai-worker
```

Trên máy chủ Azure (thêm cổng AI 9Router và các giới hạn bộ nhớ):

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
$env:PYTHONPATH="backend"
.venv\Scripts\python.exe backend\main.py
.venv\Scripts\python.exe backend\worker.py
```

## API

Xem `api_specification.md`.
