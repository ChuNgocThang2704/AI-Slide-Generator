#!/usr/bin/env bash
# Chuẩn bị một máy Ubuntu có GPU NVIDIA để chạy vLLM bằng Docker.
# Chạy với quyền sudo trên máy GPU vừa thuê (dạng máy ảo có Ubuntu đầy đủ, không phải container).
#   bash setup.sh
# Chạy lại nhiều lần vẫn an toàn: bước nào đã xong (đã có Docker, đã có toolkit) thì bỏ qua.

# -e: dừng ngay khi một lệnh lỗi; -u: dừng khi dùng biến chưa đặt; -o pipefail: lỗi ở giữa một chuỗi "a | b" cũng tính là lỗi.
set -euo pipefail

echo "== 1. GPU và driver"
# Máy thuê thường đã cài sẵn driver NVIDIA. Không có lệnh nvidia-smi nghĩa là chưa có driver: dừng lại, vì script này
# không tự cài driver (cách cài khác nhau theo nơi thuê máy).
if ! command -v nvidia-smi >/dev/null; then
  echo "Chưa có driver NVIDIA. Cài driver theo hướng dẫn của nơi thuê máy (thường đã có sẵn), rồi chạy lại." >&2
  exit 1
fi
# In tên GPU, dung lượng VRAM, phiên bản driver và CUDA (chụp màn hình này cho Hình 3.3 của báo cáo).
nvidia-smi

echo "== 2. Docker"
# Chưa có Docker thì cài bằng script chính thức của Docker.
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi
# In phiên bản Docker để chắc chắn đã cài được.
sudo docker --version

echo "== 3. NVIDIA Container Toolkit (cho container dùng GPU)"
# Docker mặc định không thấy GPU. NVIDIA Container Toolkit là cầu nối để container (vLLM) dùng được GPU của máy.
if ! command -v nvidia-ctk >/dev/null; then
  # Tải khoá ký của kho phần mềm NVIDIA, để apt tin các gói tải từ kho này.
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
    | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  # Thêm kho phần mềm của NVIDIA vào danh sách nguồn của apt, gắn với khoá vừa tải.
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null
  # Đọc lại danh sách gói (có thêm kho NVIDIA) rồi cài toolkit.
  sudo apt-get update
  sudo apt-get install -y nvidia-container-toolkit
fi
# Ghi cấu hình để Docker dùng runtime của NVIDIA (cho phép cờ --gpus all), rồi khởi động lại Docker cho cấu hình có hiệu lực.
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

echo "== 4. Kiểm tra container thấy GPU"
# Chạy thử một container Ubuntu rỗng với --gpus all và liệt kê GPU bên trong; in ra tên GPU là thành công.
sudo docker run --rm --gpus all ubuntu nvidia-smi -L

echo "Xong. Tiếp theo: cp vllm.env.example vllm.env, điền khoá, rồi bash run-vllm.sh"
