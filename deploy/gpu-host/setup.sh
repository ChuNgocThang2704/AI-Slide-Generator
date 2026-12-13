#!/usr/bin/env bash
# Chuẩn bị một máy Ubuntu (22.04 trở lên) có GPU NVIDIA để chạy vLLM bằng Docker, kể cả máy trắng chưa có driver.
# Chạy với quyền sudo trên máy GPU vừa thuê (dạng máy ảo có Ubuntu đầy đủ, không phải container).
#   bash setup.sh
# Chạy lại nhiều lần vẫn an toàn: bước nào đã xong (đã có driver, Docker, toolkit) thì bỏ qua.

# -e: dừng ngay khi một lệnh lỗi; -u: dừng khi dùng biến chưa đặt; -o pipefail: lỗi ở giữa một chuỗi "a | b" cũng tính là lỗi.
set -euo pipefail

echo "== 0. Gói nền"
# Đọc lại danh sách gói mới nhất từ kho của Ubuntu (máy mới bật thường có danh sách cũ, cài sẽ lỗi 404).
sudo apt-get update
# Máy Ubuntu 22.04 trắng có thể thiếu các gói này: curl tải script và khoá, ca-certificates để tin chứng chỉ HTTPS,
# gnupg (lệnh gpg) để chuyển khoá ký của kho NVIDIA ở bước 3. -y: tự đồng ý, không hỏi.
sudo apt-get install -y curl ca-certificates gnupg

echo "== 1. GPU và driver"
# Máy thuê thường đã cài sẵn driver NVIDIA. Máy trắng (chưa có nvidia-smi) thì cài driver Ubuntu khuyến nghị cho GPU,
# rồi phải khởi động lại máy để nạp module nhân, sau đó chạy lại script này.
# Muốn chọn bản cụ thể (GPU RTX 50xx cần driver 570 trở lên, bản "open"): NVIDIA_DRIVER=nvidia-driver-570-open bash setup.sh
# nvidia-smi đi kèm driver: command -v không tìm thấy lệnh này (">/dev/null" bỏ phần in ra) nghĩa là chưa có driver.
if ! command -v nvidia-smi >/dev/null; then
  # -n: đúng khi chuỗi khác rỗng. Người chạy đã chỉ định gói driver qua biến NVIDIA_DRIVER thì cài đúng gói đó.
  if [ -n "${NVIDIA_DRIVER:-}" ]; then
    sudo apt-get install -y "$NVIDIA_DRIVER"
  else
    # Công cụ của Ubuntu tự nhận GPU và chọn gói driver khuyến nghị.
    sudo apt-get install -y ubuntu-drivers-common
    # Cài driver khuyến nghị; bản ubuntu-drivers cũ chưa có lệnh "install" thì dùng lệnh cũ "autoinstall" (vế sau ||).
    sudo ubuntu-drivers install || sudo ubuntu-drivers autoinstall
  fi
  # Driver mới chỉ chạy sau khi khởi động lại (nạp module nhân), nên dừng ở đây; mã 0 vì đây là bước bình thường.
  echo "Đã cài driver NVIDIA. Khởi động lại máy (sudo reboot), rồi chạy lại: bash setup.sh"
  exit 0
fi
# In tên GPU, dung lượng VRAM, phiên bản driver và CUDA (chụp màn hình này cho Hình 3.3 của báo cáo).
nvidia-smi

echo "== 2. Docker"
# Chưa có Docker thì tải script cài chính thức của Docker và chạy bằng quyền root (curl -f coi lỗi HTTP là lỗi,
# -s im lặng, -S vẫn báo lỗi, -L theo chuyển hướng; "| sudo sh" đưa nội dung tải về cho shell chạy).
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi
# In phiên bản Docker để chắc chắn đã cài được.
sudo docker --version

echo "== 3. NVIDIA Container Toolkit (cho container dùng GPU)"
# Docker mặc định không thấy GPU. Driver NVIDIA nằm trên máy thật, còn container bị cô lập: image vLLM có sẵn CUDA và
# PyTorch nhưng không thể chứa driver (driver phải khớp nhân Linux của từng máy). NVIDIA Container Toolkit là cầu nối:
# khi chạy "docker run --gpus all", nó gắn thiết bị GPU và thư viện driver (libcuda.so...) của máy vào container.
# Thiếu toolkit thì --gpus all báo lỗi "could not select device driver ... [[gpu]]".
if ! command -v nvidia-ctk >/dev/null; then
  # Tải khoá ký của kho phần mềm NVIDIA, để apt tin các gói tải từ kho này. gpg --dearmor đổi khoá từ dạng chữ sang dạng
  # nhị phân apt đọc được (--batch --yes: không hỏi, ghi đè nếu đã có), -o ghi vào thư mục khoá của hệ thống.
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
    | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  # Thêm kho phần mềm của NVIDIA vào danh sách nguồn của apt. sed chèn "[signed-by=...]" vào mỗi dòng "deb", nghĩa là
  # chỉ tin kho này khi gói được ký bằng đúng khoá vừa tải; sudo tee ghi kết quả vào /etc/apt/sources.list.d/.
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null
  # Đọc lại danh sách gói (có thêm kho NVIDIA) rồi cài toolkit.
  sudo apt-get update
  sudo apt-get install -y nvidia-container-toolkit
fi
# Ghi cấu hình (vào /etc/docker/daemon.json) để Docker dùng runtime của NVIDIA (cho phép cờ --gpus all), rồi khởi động lại Docker cho cấu hình có hiệu lực.
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

echo "== 4. Kiểm tra container thấy GPU"
# Chạy thử một container Ubuntu rỗng với --gpus all và liệt kê GPU bên trong (nvidia-smi -L); in ra tên GPU là thành công.
# --rm: tự xoá container thử sau khi chạy xong.
sudo docker run --rm --gpus all ubuntu nvidia-smi -L

echo "Xong. Tiếp theo: cp vllm.env.example vllm.env, điền khoá, rồi bash run-vllm.sh"
