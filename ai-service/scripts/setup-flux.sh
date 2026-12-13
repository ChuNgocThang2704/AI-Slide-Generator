#!/usr/bin/env bash
# Cài máy chủ ảnh FLUX trên máy Ubuntu 22.04 trở lên (kể cả máy trắng), chạy lâu dài bằng supervisor.
# Chạy từ thư mục này (đã chép flux_api_server.py, requirements-flux-server.txt, flux_static/ lên máy GPU):
#   bash setup-flux.sh
# Chạy lại nhiều lần vẫn an toàn. Máy chưa có driver NVIDIA: chạy deploy/gpu-host/setup.sh trước (bước 1 cài driver).

# -e: dừng ngay khi một lệnh lỗi (không cài tiếp trên nền hỏng); -u: dừng khi dùng biến chưa đặt (gõ sai tên biến
# không âm thầm thành chuỗi rỗng); -o pipefail: trong chuỗi "a | b", a lỗi thì cả chuỗi tính là lỗi (mặc định bash
# chỉ xét lệnh cuối b).
set -euo pipefail
# Chuyển vào thư mục chứa script ($0 là đường dẫn script, dirname cắt lấy phần thư mục), để các đường dẫn tương đối
# bên dưới (requirements-flux-server.txt, .venv, flux-server.env) luôn đúng dù gọi script từ thư mục nào.
cd "$(dirname "$0")"
# Lưu đường dẫn tuyệt đối của thư mục này; file cấu hình supervisor ở bước 3 cần đường dẫn đầy đủ tới script khởi động.
DIR="$(pwd)"

# Kiểm tra driver NVIDIA: nvidia-smi đi kèm driver, nên không có lệnh này nghĩa là máy chưa cài driver.
# command -v tìm lệnh trong PATH, trả mã lỗi nếu không thấy; ">/dev/null" bỏ phần in ra, chỉ lấy kết quả có/không.
# Thiếu driver thì PyTorch không dùng được GPU, cài tiếp cũng vô ích: in lệnh cài driver ra stderr (>&2, luồng lỗi)
# rồi dừng với mã 1 (thất bại). Cài driver xong phải khởi động lại máy để nạp module nhân mới chạy được.
if ! command -v nvidia-smi >/dev/null; then
  echo "Chưa có driver NVIDIA: sudo apt-get install -y ubuntu-drivers-common && sudo ubuntu-drivers install && sudo reboot" >&2
  exit 1
fi

echo "== 1. Gói hệ thống"
# Đọc lại danh sách gói mới nhất từ kho của Ubuntu (máy mới bật thường có danh sách cũ, cài sẽ lỗi 404).
sudo apt-get update
# python3-venv: tạo môi trường Python riêng; python3-pip: trình cài gói Python; supervisor: giữ máy chủ ảnh luôn chạy,
# tự bật lại khi lỗi và khi máy khởi động lại; curl: kiểm tra máy chủ bằng lệnh /ping. -y: tự đồng ý, không hỏi.
sudo apt-get install -y python3-venv python3-pip supervisor curl

echo "== 2. Môi trường Python"
# Chưa có thư mục .venv thì tạo môi trường Python riêng, để thư viện của FLUX không lẫn với Python hệ thống.
[ -d .venv ] || python3 -m venv .venv
# Kích hoạt môi trường: từ đây python và pip là bản trong .venv.
source .venv/bin/activate
# Nâng pip lên bản mới; pip cũ của Ubuntu 22.04 có thể không cài được các gói wheel mới.
pip install -U pip
# Cài thư viện của máy chủ ảnh (FastAPI, diffusers, transformers...), danh sách trong requirements-flux-server.txt.
pip install -r requirements-flux-server.txt
# PyTorch cài riêng, bản CUDA 12.8 chạy được cả RTX 30xx/40xx lẫn RTX 50xx (Blackwell); máy không cần có sẵn PyTorch.
# --index-url trỏ tới kho của PyTorch, nơi có bản dựng sẵn cho CUDA 12.8 (kho PyPI mặc định không chọn được bản CUDA).
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
# In phiên bản PyTorch và GPU có dùng được không; "GPU: False" nghĩa là driver hoặc bản PyTorch không khớp.
python -c "import torch; print('torch', torch.__version__, 'GPU:', torch.cuda.is_available())"

echo "== 3. Supervisor"
# Không có file biến môi trường thì chưa đăng ký chạy: thiếu HF_TOKEN sẽ không tải được FLUX.1-schnell.
# [ ! -f file ] đúng khi file không tồn tại; kiểm cả bản cạnh script lẫn bản ở /root (cách cũ trên máy vast.ai).
if [ ! -f flux-server.env ] && [ ! -f /root/flux-server.env ]; then
  echo "Chép flux-server.env.example thành flux-server.env, điền HF_TOKEN, rồi chạy lại: bash setup-flux.sh"
  # Mã 0: không phải lỗi, chỉ là chưa đủ điều kiện làm bước 3.
  exit 0
fi
# Cho phép chạy script khởi động như một chương trình (supervisor gọi thẳng file này).
chmod +x flux-api-supervisor.sh
# Ghi file cấu hình chương trình "flux-api" cho supervisor (sudo tee ghi được vào /etc; >/dev/null không in lại nội dung).
# Từng dòng: command là script khởi động; autostart bật cùng supervisor; autorestart=unexpected bật lại khi tiến trình
# thoát bất thường; startsecs=5 chạy đủ 5 giây mới tính là khởi động thành công; startretries=3 thử lại tối đa 3 lần;
# stdout_logfile và redirect_stderr gom cả đầu ra lẫn lỗi vào /var/log/flux-api.log. Supervisor của Ubuntu chạy nền,
# nên ghi log ra file thay vì /dev/stdout như file .conf mẫu cho máy vast.ai.
sudo tee /etc/supervisor/conf.d/flux-api.conf >/dev/null <<CONF
[program:flux-api]
command=$DIR/flux-api-supervisor.sh
autostart=true
autorestart=unexpected
startsecs=5
startretries=3
stdout_logfile=/var/log/flux-api.log
redirect_stderr=true
CONF
# Bật dịch vụ supervisor ngay và tự chạy mỗi khi máy khởi động lại.
sudo systemctl enable --now supervisor
# Đọc lại các file cấu hình, phát hiện chương trình flux-api mới hoặc đã đổi.
sudo supervisorctl reread
# Áp dụng thay đổi: khởi động flux-api (hoặc khởi động lại nếu cấu hình đổi).
sudo supervisorctl update
# Hướng dẫn xem log và kiểm tra; \${...} giữ nguyên chữ để người đọc tự thay cổng nếu đã đổi FLUX_PORT.
echo "Đã chạy. Xem log: sudo tail -f /var/log/flux-api.log  (lần đầu tải model khoảng 32 GB)"
echo "Kiểm tra: curl -s localhost:\${FLUX_PORT:-8080}/ping"
