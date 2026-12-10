# scripts/ — máy chủ sinh ảnh FLUX

Các file chạy trên **máy GPU riêng** để sinh ảnh minh hoạ bằng FLUX.1-schnell, không chạy trong AI service. AI
service gọi máy này qua `IMAGE_GEN_API_BASE_URL`; máy không phản hồi thì ảnh lấy từ Imagen 4 hoặc ảnh kho.

| File | Dùng để làm gì |
|---|---|
| `flux_api_server.py` | Máy chủ HTTP sinh ảnh bằng FLUX.1-schnell và chấm ảnh bằng CLIP |
| `requirements-flux-server.txt` | Thư viện Python cần cài trên máy GPU (không gồm PyTorch) |
| `flux-server.env.example` | Mẫu biến môi trường của máy chủ ảnh (chép thành `/root/flux-server.env`, không commit file thật) |
| `flux-api-supervisor.conf`, `flux-api-supervisor.sh` | Chạy máy chủ ảnh bằng supervisor, tự khởi động lại khi lỗi |
| `flux_static/` | Tệp tĩnh của trang kiểm tra máy chủ ảnh |

## Yêu cầu máy

Máy ảo Ubuntu, GPU NVIDIA từ 24 GB VRAM, **RAM từ 48 GB** (FLUX khoảng 33 GB, lớn hơn VRAM nên trọng số nằm trong RAM
và được nạp dần lên GPU), ổ trống từ 50 GB. Không chạy chung GPU với vLLM.

## Cài đặt

Chép `flux_api_server.py`, `requirements-flux-server.txt` và `flux_static/` lên máy GPU, rồi trên máy đó:

```bash
cd /root/ai-service/scripts
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements-flux-server.txt
# PyTorch cài riêng cho khớp GPU, ví dụ RTX 50xx (Blackwell). Máy có sẵn PyTorch từ CUDA 12.8 thì bỏ qua.
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
```

`black-forest-labs/FLUX.1-schnell` là repo có giới hạn truy cập trên Hugging Face: cần tài khoản đã chấp nhận điều
khoản và `HF_TOKEN`. Tải model một lần (`snapshot_download`, bỏ `flux1-schnell.safetensors` và `ae.safetensors` vì định
dạng diffusers đã đủ, khoảng 32 GB), rồi chạy với `HF_HUB_OFFLINE=1` để không phải giữ token trên máy thuê.

## Chạy

Chạy lâu dài bằng supervisor (`flux-api-supervisor.conf`; script khởi động nạp `/root/flux-server.env`). Chạy tay:
`export` các biến trong `flux-server.env.example` rồi `python flux_api_server.py`. Đặt `CLIP_DEVICE=cpu` để CLIP không
chiếm VRAM của FLUX. Dừng bằng PID (`kill $(pgrep -f '^python flux_api_server.py')`): `pkill -f` trong một lệnh `ssh`
sẽ khớp luôn dòng lệnh của chính phiên SSH đó.

Server tự chọn cách chuyển trọng số theo VRAM: dưới 32 GB dùng `sequential` (từng lớp), từ 32 GB dùng `model`; ghi đè
bằng `FLUX_OFFLOAD=model|sequential|none`.

| GPU | Ảnh, 4 bước | Thời gian mỗi ảnh |
|---|---|---|
| RTX 3090 24 GB | 1024×1024 | 22,6 s (ảnh đầu 110,8 s vì nạp model) |
| RTX 4090 24 GB | 1024×1024 | 13,9 s (ảnh đầu 27,1 s) |
| RTX 5090 32 GB | 1024×1024 | 14,8 s (ảnh đầu 41,8 s) |
