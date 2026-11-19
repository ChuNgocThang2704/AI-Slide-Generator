# Deploy FLUX image server

From Windows PowerShell:

```powershell
cd E:\DemoDoan\ai-service
ssh -p 43794 root@185.62.108.226 "mkdir -p /root/ai-service/scripts"
scp -P 43794 scripts\flux_api_server.py root@185.62.108.226:/root/ai-service/scripts/
scp -P 43794 scripts\requirements-flux-server.txt root@185.62.108.226:/root/ai-service/scripts/
scp -P 43794 -r scripts\flux_static root@185.62.108.226:/root/ai-service/scripts/
```

On the GPU server:

```bash
cd /root/ai-service/scripts
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements-flux-server.txt
hf auth login

export FLUX_HOST=127.0.0.1
export FLUX_PORT=8080
export FLUX_MODEL_ID=black-forest-labs/FLUX.1-schnell
python flux_api_server.py
```

Keep the local tunnel open:

```powershell
ssh -N -p 43794 -L 8080:127.0.0.1:8080 root@185.62.108.226
```

## Lưu ý khi dùng GPU 16 GB

- `black-forest-labs/FLUX.1-schnell` là repo **có giới hạn truy cập** trên Hugging Face: cần tài khoản đã chấp nhận điều
  khoản và `HF_TOKEN`. Tải model một lần (`snapshot_download`, bỏ `flux1-schnell.safetensors` và `ae.safetensors`
  vì định dạng diffusers đã có đủ, khoảng 32 GB), rồi chạy server với `HF_HUB_OFFLINE=1` để không cần giữ token trên máy thuê.
- `requirements-flux-server.txt` không có PyTorch. Cài riêng bản khớp GPU, ví dụ RTX 50xx (Blackwell):
  `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128`.
- Server tự chọn cách chuyển trọng số theo VRAM: dưới 32 GB dùng `sequential` (từng lớp, chạy được trên 16 GB, cần RAM
  hệ thống từ 32 GB), từ 32 GB dùng `model`. Ghi đè bằng `FLUX_OFFLOAD=model|sequential|none`. Đo trên RTX 5060 Ti 16 GB,
  ảnh 1024x576, 4 bước: khoảng 26 giây mỗi ảnh (ảnh đầu 42 giây vì phải nạp model). Trên RTX 5070 Ti 16 GB, ảnh 1024x1024 (cấu hình
  của hệ thống), 4 bước: khoảng 15,4 giây mỗi ảnh (ảnh đầu 22,7 giây).
- Chỉ có một GPU 16 GB thì chạy lần lượt với vLLM, không chạy cùng lúc.
