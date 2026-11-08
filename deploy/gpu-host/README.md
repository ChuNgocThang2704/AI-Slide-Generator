# Máy chủ mô hình tự host (vLLM + Qwen3.5-9B)

Hệ thống gọi máy này trước cho mọi lời gọi AI (viết slide, đọc JSON, chấm ảnh). Khi máy tắt hoặc không nối được,
AI service tự chuyển sang cổng 9Router rồi Gemini, nên máy chỉ cần bật khi demo hoặc khi đo.

## Chọn máy

- Phải là **máy ảo Ubuntu đầy đủ** (có `sudo`, cài được Docker). Nhiều chợ GPU (vast.ai, RunPod) mặc định giao một
  *container*, trong container không chạy được Docker; khi đó chọn loại "VM" hoặc xem mục "Không có Docker" bên dưới.
- GPU NVIDIA từ **16 GB** VRAM (ví dụ RTX 5060 Ti 16 GB dùng bản FP8). GPU 24 GB trở lên chạy được bản BF16 gốc.
- RAM từ 32 GB, ổ trống từ 50 GB, mở được một cổng TCP ra ngoài.

## Cài đặt

```bash
git clone <repo> && cd <repo>/deploy/gpu-host
bash setup.sh                      # driver, Docker, NVIDIA Container Toolkit
cp vllm.env.example vllm.env       # điền API_KEY (openssl rand -hex 24), chỉnh MODEL nếu GPU từ 24 GB
bash run-vllm.sh                   # chạy vLLM, tự khởi động lại khi lỗi hoặc khi máy khởi động lại
sudo docker logs -f vllm           # chờ dòng "Application startup complete"
curl -s -H "Authorization: Bearer $API_KEY" http://localhost:8000/v1/models
nvidia-smi                         # ghi lại VRAM đã dùng cho báo cáo
```

## Nối hệ thống với máy này

Trong `.env` ở thư mục gốc của dự án (máy chạy Docker Compose):

```
LLM_PRIMARY_BASE_URL=http://<IP máy GPU>:<cổng>
LLM_PRIMARY_MODEL=Qwen3.5-9B        # trùng SERVED_MODEL_NAME
LLM_PRIMARY_API_KEY=<API_KEY>
```

Rồi khởi động lại `ai-service` và `ai-worker`. Trong log worker, các dòng `[llm_telemetry]` có `"provider": "primary"`
là lời gọi đã đi tới máy này.

## Đo cho báo cáo (Bảng 3.8)

```bash
pip install httpx
python bench.py --base http://<IP>:<cổng> --model Qwen3.5-9B --key $API_KEY --label "Qwen3.5-9B FP8" --image anh.png
```

Chạy thêm một lần với cổng 9Router/Gemini (cùng lệnh, đổi `--base`, `--model`, `--key`) để có cột so sánh.

## Không có Docker (máy dạng container)

```bash
python3 -m venv ~/vllm && source ~/vllm/bin/activate
pip install -U vllm
vllm serve RedHatAI/Qwen3.5-9B-FP8-dynamic --served-model-name Qwen3.5-9B --max-model-len 32768 \
  --gpu-memory-utilization 0.90 --enable-prefix-caching --limit-mm-per-prompt '{"image": 2, "video": 0}' \
  --reasoning-parser qwen3 --api-key "$API_KEY" --port 8000
```

Để tự chạy lại khi lỗi, dùng `supervisord` (thường có sẵn trên các máy này) với lệnh trên.
