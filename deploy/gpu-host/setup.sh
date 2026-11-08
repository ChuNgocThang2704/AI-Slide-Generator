#!/usr/bin/env bash
# Chuẩn bị một máy Ubuntu có GPU NVIDIA để chạy vLLM bằng Docker.
# Chạy với quyền sudo trên máy GPU vừa thuê (dạng máy ảo có Ubuntu đầy đủ, không phải container).
#   bash setup.sh
set -euo pipefail

echo "== 1. GPU và driver"
if ! command -v nvidia-smi >/dev/null; then
  echo "Chưa có driver NVIDIA. Cài driver theo hướng dẫn của nơi thuê máy (thường đã có sẵn), rồi chạy lại." >&2
  exit 1
fi
nvidia-smi

echo "== 2. Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo docker --version

echo "== 3. NVIDIA Container Toolkit (cho container dùng GPU)"
if ! command -v nvidia-ctk >/dev/null; then
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
    | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null
  sudo apt-get update
  sudo apt-get install -y nvidia-container-toolkit
fi
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

echo "== 4. Kiểm tra container thấy GPU"
sudo docker run --rm --gpus all ubuntu nvidia-smi -L

echo "Xong. Tiếp theo: cp vllm.env.example vllm.env, điền khoá, rồi bash run-vllm.sh"
