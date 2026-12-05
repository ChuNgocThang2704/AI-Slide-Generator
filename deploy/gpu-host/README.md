# Máy chủ mô hình tự host (vLLM + Qwen3.5-9B)

Hệ thống gọi máy này trước cho mọi lời gọi AI (viết slide, đọc JSON, chấm ảnh). Khi máy tắt hoặc không nối được,
AI service tự chuyển thẳng sang Gemini API, nên máy chỉ cần bật khi demo hoặc khi đo.

## Chọn máy

- Phải là **máy ảo Ubuntu đầy đủ** (có `sudo`, cài được Docker). Nhiều chợ GPU (vast.ai, RunPod) mặc định giao một
  *container*, trong container không chạy được Docker; khi đó chọn loại "VM" hoặc xem mục "Không có Docker" bên dưới.
- GPU NVIDIA từ **16 GB** VRAM (đã chạy: RTX 5060 Ti 16 GB và RTX 5070 Ti 16 GB, bản FP8). GPU 24 GB trở lên chạy được bản BF16 gốc.
- Tốc độ phụ thuộc chủ yếu vào băng thông bộ nhớ của GPU: 5070 Ti (~896 GB/s) và 4090 (~1008 GB/s) sinh chữ nhanh gần gấp
  đôi 5060 Ti (~448 GB/s); hai máy đầu gần như bằng nhau.
- Máy chạy FLUX cần thêm **RAM hệ thống từ 48 GB**: FLUX khoảng 33 GB, lớn hơn VRAM, nên trọng số nằm trong RAM và được
  nạp dần lên GPU. Một máy RTX 4090 thuê trước đó chỉ có 24 GB RAM nên không chạy được FLUX dù VRAM 24 GB; số đo FLUX
  trên 4090 trong bảng dưới lấy từ một máy 4090 khác có 62 GB RAM.
- Không chạy vLLM và FLUX trên cùng một GPU: dùng hai máy, đặt `LLM_PRIMARY_BASE_URL` và `IMAGE_GEN_API_BASE_URL` trỏ tới từng máy.
- RAM từ 32 GB, ổ trống từ 50 GB, mở được một cổng TCP ra ngoài.

## Cài đặt

```bash
git clone <repo> && cd <repo>/deploy/gpu-host
sed -i 's/\r$//' *.sh vllm.env.example  # bỏ xuống dòng kiểu Windows nếu chép file từ Windows
apt-mark hold $(dpkg -l | awk '/^ii  (nvidia|libnvidia)/{print $2}')  # giữ nguyên driver, tránh tự nâng giữa chừng
bash setup.sh                      # kiểm driver, cài Docker, NVIDIA Container Toolkit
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

## Đo tốc độ cho báo cáo

```bash
pip install httpx
python bench.py --base http://<IP>:<cổng> --model Qwen3.5-9B --key $API_KEY --label "Qwen3.5-9B FP8" --image anh.png
```

Chạy thêm một lần với Gemini API (cùng lệnh, đổi `--base`, `--model`, `--key`) nếu cần cột so sánh.

Kết quả đã đo (Qwen3.5-9B FP8, vLLM 0.34.0, cùng tham số `vllm.env.example`):

| Chỉ số | RTX 5060 Ti 16 GB | RTX 5070 Ti 16 GB | RTX 4090 24 GB |
|---|---|---|---|
| Thời gian ra token đầu (trung vị) | 0,37 s | 0,16 s | 0,24 s |
| Tốc độ sinh (trung bình) | 38,2 token/s | 71,7 token/s | 72,1 token/s |
| 1 lời gọi: độ trễ p50 | 6,3 s | 3,2 s | 3,3 s |
| 5 lời gọi cùng lúc: p50 / p95 | 8,4 / 13,0 s | 3,9 / 7,3 s | 4,3 / 7,5 s |
| 10 lời gọi cùng lúc: p50 / p95 | 14,2 / 23,1 s | 7,5 / 12,0 s | 7,4 / 12,0 s |
| JSON không hợp lệ (không ràng buộc / có lược đồ) | 0% / 0% | 0% / 0% | 0% / 0% |
| Chấm một ảnh (trung vị) | 5,89 s | 3,15 s | 2,40 s |
| Tạo bài giảng 7 slide, 2 bài chạy cùng lúc (lập lịch CPU / RSA) | 751 s / 856 s | 586 s / 451 s | 436 s / 406 s |
| Vẽ một ảnh FLUX.1-schnell, 4 bước | ~21,4 s (1024×1024, ảnh đầu 31,3 s) | ~15,4 s (1024×1024, ảnh đầu 22,7 s) | ~13,9 s (1024×1024, ảnh đầu 27,1 s) |

## Không có Docker (máy dạng container)

```bash
python3 -m venv ~/vllm && source ~/vllm/bin/activate
pip install -U vllm
vllm serve RedHatAI/Qwen3.5-9B-FP8-dynamic --served-model-name Qwen3.5-9B --max-model-len 32768 \
  --gpu-memory-utilization 0.90 --enable-prefix-caching --limit-mm-per-prompt '{"image": 2, "video": 0}' \
  --reasoning-parser qwen3 --api-key "$API_KEY" --port 8000
```

Để tự chạy lại khi lỗi, dùng `supervisord` (thường có sẵn trên các máy này) với lệnh trên.

## Lỗi hay gặp khi thuê máy mới

| Hiện tượng | Nguyên nhân | Cách xử lý |
|---|---|---|
| `apt` báo "Could not get lock ... unattended-upgr" khi chạy `setup.sh` | Ubuntu đang tự cập nhật lúc mới bật máy | Chờ vài phút rồi chạy lại, không tắt tiến trình đó |
| `nvidia-smi` báo "Driver/library version mismatch", vLLM dừng | Hệ thống tự nâng driver NVIDIA giữa chừng, module nhân còn bản cũ | Chờ cập nhật xong, rồi `rmmod nvidia_uvm nvidia_drm nvidia_modeset nvidia && modprobe nvidia` (hoặc khởi động lại máy). Để khỏi lặp lại: `apt-mark hold` các gói `nvidia-*` |
| `set: pipefail: invalid option name` | Script chép từ Windows có xuống dòng CRLF | `sed -i 's/\r$//' *.sh vllm.env` |
| vLLM báo "KV cache ... max seq len" | GPU 16 GB sát giới hạn | Hạ `MAX_MODEL_LEN`, nâng `GPU_MEMORY_UTILIZATION` (xem `vllm.env.example`) |
| RTX 5070 Ti: vLLM báo thiếu KV cache (0,51 GB) dù còn trống ~2 GB | Bước FlashInfer autotune giữ lại ~0,7 GB khi KV cache cấp kiểu mở rộng dần | Đặt `EXTRA_ARGS=--kv-cache-memory=2041214976` trong `vllm.env`, giữ `GPU_MEMORY_UTILIZATION=0.98` |
| Gọi API từ máy chạy Docker bị 404 | Đường hầm SSH chiếm cổng 8000, trùng cổng AI service | Mở đường hầm vào cổng khác: `-L 18000:localhost:8000`, rồi đặt `LLM_PRIMARY_BASE_URL=http://host.docker.internal:18000` |
| Lệnh `ssh ... 'pkill -f flux_api_server.py; ...'` dừng giữa chừng, các lệnh sau không chạy | `pkill -f` khớp luôn dòng lệnh của chính phiên SSH đang chạy nó | Dừng bằng PID: `kill $(pgrep -f '^python flux_api_server.py')`, hoặc chạy `pkill` trong một lệnh `ssh` riêng |

Một GPU 16 GB không chạy cùng lúc vLLM (khoảng 14 GB) và server ảnh. Chạy lần lượt: dừng vLLM
(`docker update --restart=no vllm && docker stop vllm`) trước khi bật server ảnh trong `ai-service/scripts/`.
