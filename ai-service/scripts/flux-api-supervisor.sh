#!/bin/bash
# Script khởi động máy chủ ảnh, do supervisor gọi (flux-api-supervisor.conf). Chạy được trên cả máy thuê có sẵn
# supervisor kiểu vast.ai (/opt/supervisor-scripts, /venv/main) lẫn máy Ubuntu thường đã chạy setup-flux.sh.

# Dừng ngay khi một lệnh lỗi; supervisor thấy tiến trình thoát bất thường sẽ tự chạy lại.
set -e

# Tiện ích ghi log và nạp biến môi trường có sẵn trên máy vast.ai; máy khác không có thư mục này thì bỏ qua.
utils=/opt/supervisor-scripts/utils
# -d: đúng khi thư mục tồn tại.
if [ -d "$utils" ]; then
    # "." (giống source) chạy file trong chính tiến trình này, để các hàm và biến của nó dùng được tiếp.
    . "${utils}/logging.sh"
    . "${utils}/environment.sh"
fi

# Thư mục chứa script này, dạng đường dẫn tuyệt đối (cd vào thư mục của $0 rồi pwd in ra đường dẫn đầy đủ).
here="$(cd "$(dirname "$0")" && pwd)"
# Thư mục có flux_api_server.py: cạnh script này (máy thường) hoặc /root (máy vast.ai chép script sang /opt).
if [ -f "$here/flux_api_server.py" ]; then FLUX_DIR="$here"; else FLUX_DIR=/root; fi

# Biến môi trường (HF_TOKEN, CLIP_DEVICE...): flux-server.env cạnh server, không có thì /root/flux-server.env.
# Duyệt lần lượt hai chỗ, gặp file đầu tiên thì nạp rồi dừng vòng lặp (break).
for envfile in "$FLUX_DIR/flux-server.env" /root/flux-server.env; do
    if [ -f "$envfile" ]; then
        # set -a: mọi biến gán khi nạp file đều tự export, để chương trình Python bên dưới đọc được.
        set -a
        . "$envfile"
        # Tắt chế độ tự export.
        set +a
        break
    fi
done

# Môi trường Python: .venv do setup-flux.sh tạo, không có thì môi trường sẵn của máy vast.ai.
if [ -f "$FLUX_DIR/.venv/bin/activate" ]; then
    source "$FLUX_DIR/.venv/bin/activate"
else
    source /venv/main/bin/activate
fi
# Chạy từ thư mục của server, để tên tiến trình là "python flux_api_server.py" (lệnh dừng trong README tìm theo tên này).
cd "$FLUX_DIR"

# Giá trị mặc định khi file env không đặt (cú pháp ${X:-mặc định}): nghe mọi địa chỉ, cổng 8080, mô hình FLUX.1-schnell,
# và thư mục lưu mô hình đã tải của Hugging Face (chạy lại không phải tải lại khoảng 32 GB).
export FLUX_HOST="${FLUX_HOST:-0.0.0.0}"
export FLUX_PORT="${FLUX_PORT:-8080}"
export FLUX_MODEL_ID="${FLUX_MODEL_ID:-black-forest-labs/FLUX.1-schnell}"
export HF_HOME="${HF_HOME:-/root/.cache/huggingface}"

# exec thay tiến trình bash bằng Python: supervisor dừng hay khởi động lại thì tín hiệu tới thẳng máy chủ ảnh.
exec python flux_api_server.py
