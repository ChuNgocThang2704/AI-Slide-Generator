# Máy chủ mô hình tự host (vLLM + Qwen3.5-9B)

Hệ thống gọi máy này trước cho mọi lời gọi AI (viết slide, đọc JSON, chấm ảnh). Khi máy tắt hoặc không nối được,
AI service tự chuyển thẳng sang Gemini API, nên máy chỉ cần bật khi demo hoặc khi đo.

## Chọn máy

- Phải là **máy ảo Ubuntu đầy đủ** (có `sudo`, cài được Docker). Nhiều chợ GPU (vast.ai, RunPod) mặc định giao một
  *container*, trong container không chạy được Docker; khi đó chọn loại "VM" hoặc xem mục "Không có Docker" bên dưới.
- GPU NVIDIA từ **24 GB** VRAM (đã đo: RTX 3090, RTX 4090, RTX 5090, bản FP8). GPU 16 GB (RTX 5060 Ti, RTX 5070 Ti) cũng chạy
  được với cấu hình giảm, xem cuối khối tham số trong `vllm.env.example`.
- Tốc độ phụ thuộc chủ yếu vào băng thông bộ nhớ của GPU: RTX 5090 (~1792 GB/s) sinh chữ nhanh gần gấp đôi RTX 4090
  (~1008 GB/s) và RTX 3090 (~936 GB/s); hai máy sau gần như bằng nhau.
- Máy chạy FLUX cần thêm **RAM hệ thống từ 48 GB**: FLUX khoảng 33 GB, lớn hơn VRAM, nên trọng số nằm trong RAM và được
  nạp dần lên GPU. Máy có VRAM lớn mà RAM ít (ví dụ 24 GB RAM) không chạy được FLUX.
- Không chạy vLLM và FLUX trên cùng một GPU: dùng hai máy, đặt `LLM_PRIMARY_BASE_URL` và `IMAGE_GEN_API_BASE_URL` trỏ tới từng máy.
- RAM từ 32 GB, ổ trống từ 50 GB, mở được một cổng TCP ra ngoài.

## Cài đặt

```bash
git clone <repo> && cd <repo>/deploy/gpu-host
sed -i 's/\r$//' *.sh vllm.env.example  # bỏ xuống dòng kiểu Windows nếu chép file từ Windows
apt-mark hold $(dpkg -l | awk '/^ii  (nvidia|libnvidia)/{print $2}')  # giữ nguyên driver, tránh tự nâng giữa chừng
bash setup.sh                      # cài driver nếu chưa có, Docker, NVIDIA Container Toolkit
cp vllm.env.example vllm.env       # điền API_KEY (openssl rand -hex 24), chỉnh MODEL nếu GPU từ 24 GB
bash run-vllm.sh                   # chạy vLLM, tự khởi động lại khi lỗi hoặc khi máy khởi động lại
sudo docker logs -f vllm           # chờ dòng "Application startup complete"
curl -s -H "Authorization: Bearer $API_KEY" http://localhost:8000/v1/models
nvidia-smi                         # ghi lại VRAM đã dùng cho báo cáo
```

Máy Ubuntu 22.04 trắng (chưa có driver NVIDIA): lần chạy `setup.sh` đầu tiên cài driver khuyến nghị rồi dừng; khởi động
lại máy (`sudo reboot`) và chạy lại `bash setup.sh` để cài tiếp. GPU RTX 50xx cần driver từ 570 trở lên; nếu bản
khuyến nghị cũ hơn thì chỉ định: `NVIDIA_DRIVER=nvidia-driver-570-open bash setup.sh`. Không cần cài sẵn Python,
PyTorch hay CUDA: vLLM chạy trong image Docker đã có đủ.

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

Kết quả đã đo (Qwen3.5-9B FP8, Bảng 3.10 trong báo cáo). RTX 4090 và RTX 5090 chạy đúng `vllm.env.example` với vLLM 0.32.0
(RTX 5090 dùng `GPU_MEMORY_UTILIZATION=0.90`); RTX 3090 chạy với cấu hình có sẵn của máy thuê. FLUX đo trên máy riêng
cùng loại GPU, đủ RAM để giữ trọng số.

| Chỉ số | RTX 3090 24 GB | RTX 4090 24 GB | RTX 5090 32 GB |
|---|---|---|---|
| Thời gian ra token đầu (trung vị) | 0,32 s | 0,41 s | 0,10 s |
| Tốc độ sinh (trung bình) | 65,8 token/s | 69,3 token/s | 129,7 token/s |
| 1 lời gọi: độ trễ p50 | 3,6 s | 3,3 s | 1,7 s |
| 5 lời gọi cùng lúc: p50 / p95 | 4,7 / 5,6 s | 5,1 / 5,5 s | 2,5 / 2,6 s |
| 10 lời gọi cùng lúc: p50 / p95 | 5,5 / 6,0 s | 5,2 / 5,7 s | 2,5 / 2,9 s |
| JSON không hợp lệ (không ràng buộc / có lược đồ) | 0% / 0% | 0% / 0% | 0% / 0% |
| Chấm một ảnh (trung vị) | 1,82 s | 2,16 s | 1,16 s |
| Tạo bộ 7 slide (chế độ giảng dạy), 2 bộ chạy cùng lúc | 242 / 262 s | 233 / 278 s | 151 / 156 s |
| Vẽ một ảnh FLUX.1-schnell, 4 bước, 1024×1024 | 22,6 s (ảnh đầu 110,8 s) | 13,9 s (ảnh đầu 27,1 s) | 14,8 s (ảnh đầu 41,8 s) |

## Không có Docker (máy dạng container)

```bash
cp vllm.env.example vllm.env       # điền API_KEY như trên
bash run-vllm-venv.sh              # lần đầu tự cài uv, Python 3.12, vLLM 0.32.0 và PyTorch, rồi chạy vLLM
```

Script dùng chung `vllm.env` và cùng tham số với `run-vllm.sh`, chỉ cần driver NVIDIA (máy không cần có sẵn Python hay
PyTorch). Lệnh chạy ở tiền cảnh; để chạy nền dùng `nohup bash run-vllm-venv.sh > vllm.log 2>&1 &`, để tự chạy lại khi
lỗi thì gọi script này từ `supervisord` (thường có sẵn trên các máy container). Ổ nhỏ thì đặt `UV_NO_CACHE=1`.

## Lỗi hay gặp khi thuê máy mới

| Hiện tượng | Nguyên nhân | Cách xử lý |
|---|---|---|
| `apt` báo "Could not get lock ... unattended-upgr" khi chạy `setup.sh` | Ubuntu đang tự cập nhật lúc mới bật máy | Chờ vài phút rồi chạy lại, không tắt tiến trình đó |
| `nvidia-smi` báo "Driver/library version mismatch", vLLM dừng | Hệ thống tự nâng driver NVIDIA giữa chừng, module nhân còn bản cũ | Chờ cập nhật xong, rồi `rmmod nvidia_uvm nvidia_drm nvidia_modeset nvidia && modprobe nvidia` (hoặc khởi động lại máy). Để khỏi lặp lại: `apt-mark hold` các gói `nvidia-*` |
| `set: pipefail: invalid option name` | Script chép từ Windows có xuống dòng CRLF | `sed -i 's/\r$//' *.sh vllm.env` |
| vLLM báo "KV cache ... max seq len" | VRAM còn lại không đủ KV cache cho `MAX_MODEL_LEN` | Hạ `MAX_MODEL_LEN` hoặc `MAX_NUM_SEQS`, nâng `GPU_MEMORY_UTILIZATION` (xem `vllm.env.example`) |
| Gọi API từ máy chạy Docker bị 404 | Đường hầm SSH chiếm cổng 8000, trùng cổng AI service | Mở đường hầm vào cổng khác: `-L 18000:localhost:8000`, rồi đặt `LLM_PRIMARY_BASE_URL=http://host.docker.internal:18000` |
| Lệnh `ssh ... 'pkill -f flux_api_server.py; ...'` dừng giữa chừng, các lệnh sau không chạy | `pkill -f` khớp luôn dòng lệnh của chính phiên SSH đang chạy nó | Dừng bằng PID: `kill $(pgrep -f '^python flux_api_server.py')`, hoặc chạy `pkill` trong một lệnh `ssh` riêng |

Không chạy cùng lúc vLLM và server ảnh trên một GPU. Chạy lần lượt: dừng vLLM
(`docker update --restart=no vllm && docker stop vllm`) trước khi bật server ảnh trong `ai-service/scripts/`.
