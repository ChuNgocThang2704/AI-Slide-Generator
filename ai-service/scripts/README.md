# scripts/ — máy chủ sinh ảnh FLUX

Các file chạy trên **máy GPU riêng** để sinh ảnh minh hoạ bằng FLUX.1-schnell, không chạy trong AI service. AI
service gọi máy này qua `IMAGE_GEN_API_BASE_URL`; máy tắt thì ảnh lấy từ Imagen 4 hoặc ảnh kho.

| File | Dùng để làm gì |
|---|---|
| `flux_api_server.py` | Máy chủ HTTP sinh ảnh bằng FLUX.1-schnell và chấm ảnh bằng CLIP |
| `requirements-flux-server.txt` | Thư viện Python cần cài trên máy GPU |
| `flux-server.env.example` | Mẫu biến môi trường của máy chủ ảnh (chép thành `/root/flux-server.env`, không commit file thật) |
| `flux-api-supervisor.conf`, `flux-api-supervisor.sh` | Chạy máy chủ ảnh bằng supervisor, tự khởi động lại khi lỗi |
| `flux_static/` | Tệp tĩnh của trang kiểm tra máy chủ ảnh |
| `COPY_TO_SERVER.md` | Hướng dẫn từng bước chép và chạy trên máy GPU |

Chạy tay: `export` các biến trong `flux-server.env.example` rồi `python flux_api_server.py`. Đặt `CLIP_DEVICE=cpu`
để CLIP không chiếm VRAM của FLUX.
