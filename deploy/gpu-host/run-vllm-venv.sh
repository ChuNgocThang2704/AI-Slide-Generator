#!/usr/bin/env bash
# Chạy vLLM không cần Docker (máy thuê dạng container, hoặc máy không muốn cài Docker). Dùng chung vllm.env với
# run-vllm.sh. Lần đầu tự cài uv, Python 3.12 và vLLM (kèm PyTorch) vào một môi trường riêng; máy không cần có sẵn
# Python, PyTorch hay CUDA toolkit, chỉ cần driver NVIDIA (nvidia-smi chạy được).
#   bash run-vllm-venv.sh                          # chạy ở tiền cảnh, Ctrl+C để dừng
#   nohup bash run-vllm-venv.sh > vllm.log 2>&1 &  # chạy nền; muốn tự chạy lại khi lỗi thì gọi script này từ supervisor

# -e: dừng ngay khi một lệnh lỗi; -u: dừng khi dùng biến chưa đặt; -o pipefail: lỗi ở giữa chuỗi "a | b" cũng tính là lỗi.
set -euo pipefail
# Chuyển vào thư mục chứa script ($0 là đường dẫn script, dirname lấy phần thư mục), để đọc đúng vllm.env nằm cạnh nó
# dù gọi script từ thư mục nào.
cd "$(dirname "$0")"
# set -a: mọi biến gán sau đó tự được export cho các chương trình con; source đọc vllm.env (MODEL, API_KEY, PORT...);
# set +a: tắt lại chế độ tự export.
set -a; source vllm.env; set +a

# Không có khoá thì không chạy: máy thuê có địa chỉ công khai, ai biết địa chỉ cũng gọi được mô hình.
# -z kiểm tra chuỗi rỗng; ${API_KEY:-} trả chuỗi rỗng khi biến chưa đặt (tránh set -u dừng script với lỗi khó hiểu).
if [ -z "${API_KEY:-}" ]; then
  # >&2: in ra luồng lỗi (stderr) để phân biệt với đầu ra thường.
  echo "Chưa đặt API_KEY trong vllm.env (máy có địa chỉ công khai, không được mở không khoá)." >&2
  # Mã thoát 1 = thất bại.
  exit 1
fi
# nvidia-smi đi kèm driver NVIDIA; command -v không tìm thấy lệnh này nghĩa là máy chưa có driver, vLLM không dùng được
# GPU. Dừng sớm thay vì tải vài GB thư viện rồi mới lỗi.
if ! command -v nvidia-smi >/dev/null; then
  echo "Chưa có driver NVIDIA. Máy ảo Ubuntu: chạy bash setup.sh (bước 1 cài driver), khởi động lại rồi chạy lại." >&2
  exit 1
fi

# Phiên bản vLLM: lấy từ biến VLLM_VERSION nếu có, không thì cắt từ tên image trong vllm.env
# (${VLLM_IMAGE##*:v} bỏ mọi thứ tới ":v" cuối cùng: vllm/vllm-openai:v0.32.0 -> 0.32.0), để hai cách chạy cùng bản.
VLLM_VERSION="${VLLM_VERSION:-${VLLM_IMAGE##*:v}}"
# Thư mục môi trường Python riêng cho vLLM; mặc định ~/vllm-venv, đổi bằng biến VLLM_VENV.
VENV="${VLLM_VENV:-$HOME/vllm-venv}"

# Trình cài uv đặt lệnh uv vào ~/.local/bin; thêm thư mục này vào PATH để gọi được uv ngay trong script.
export PATH="$HOME/.local/bin:$PATH"
# Chưa có uv thì tải script cài chính thức của uv và chạy (curl -L theo chuyển hướng, -s im lặng, -S vẫn báo lỗi,
# -f coi lỗi HTTP là lỗi). uv cài gói nhanh hơn pip nhiều và tự tải Python 3.12, không phụ thuộc Python của hệ điều hành.
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
# Chưa có thư mục môi trường thì tạo môi trường Python 3.12 (uv tự tải Python 3.12 nếu máy chưa có).
[ -d "$VENV" ] || uv venv -p 3.12 "$VENV"
# Kích hoạt môi trường: từ đây python, pip, vllm đều là bản trong $VENV.
source "$VENV/bin/activate"
# Hỏi phiên bản vLLM đang cài (2>/dev/null giấu lỗi khi chưa cài); khác bản cần thì mới cài, để chạy lại không mất thời
# gian. vLLM tự kéo bản PyTorch khớp với nó (khoảng 10 GB, lần đầu mất vài phút).
# Ổ nhỏ thì đặt UV_NO_CACHE=1 để không giữ thêm một bản sao trong bộ đệm.
if [ "$(python -c 'import vllm; print(vllm.__version__)' 2>/dev/null)" != "$VLLM_VERSION" ]; then
  uv pip install "vllm==$VLLM_VERSION"
fi

# Ảnh lớn nhất vLLM dùng khi chạy thử lúc khởi động; mỗi lời gọi nhận tối đa 2 ảnh, không nhận video
# (cùng giá trị với run-vllm.sh; ghi đè bằng LIMIT_MM trong vllm.env).
DEFAULT_LIMIT_MM='{"image": {"count": 2, "width": 1024, "height": 1024}, "video": 0}'
# exec thay tiến trình bash bằng vLLM: Ctrl+C, supervisor hay kill gửi tín hiệu thẳng tới vLLM để nó dừng gọn.
# Cùng tham số với run-vllm.sh (giải thích từng tham số ở đó); ${X:-mặc định} dùng giá trị mặc định khi vllm.env để trống.
exec vllm serve "${MODEL}" \
  --served-model-name "${SERVED_MODEL_NAME}" \
  --max-model-len "${MAX_MODEL_LEN}" \
  --gpu-memory-utilization "${GPU_MEMORY_UTILIZATION}" \
  --enable-prefix-caching \
  --limit-mm-per-prompt "${LIMIT_MM:-$DEFAULT_LIMIT_MM}" \
  --reasoning-parser qwen3 \
  --max-num-seqs "${MAX_NUM_SEQS:-16}" \
  --max-num-batched-tokens "${MAX_NUM_BATCHED_TOKENS:-8192}" \
  --api-key "${API_KEY}" \
  --host "${BIND_ADDR:-0.0.0.0}" --port "${PORT}" \
  ${EXTRA_ARGS:-}
