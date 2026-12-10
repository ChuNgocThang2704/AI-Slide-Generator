#!/usr/bin/env bash
# Chạy máy chủ vLLM (API chuẩn OpenAI) trong Docker, tự khởi động lại khi lỗi hoặc khi máy khởi động lại.
#   bash run-vllm.sh          # chạy / chạy lại (đổi vllm.env xong thì chạy lại lệnh này)
#   sudo docker logs -f vllm  # xem log; nạp xong khi thấy "Application startup complete"

# -e: dừng ngay khi có lệnh lỗi; -u: dừng khi dùng biến chưa đặt; -o pipefail: một vế của "a | b" lỗi thì cả chuỗi lỗi.
set -euo pipefail
# Chuyển vào thư mục chứa script ($0 là đường dẫn script, dirname lấy phần thư mục), để đọc đúng file vllm.env nằm cạnh
# nó dù gọi script từ đâu.
cd "$(dirname "$0")"
# Đọc mọi biến trong vllm.env (MODEL, MAX_MODEL_LEN, API_KEY...) và xuất ra cho các lệnh bên dưới dùng:
# set -a bật chế độ tự export mọi biến được gán, source nạp file, set +a tắt lại.
set -a; source vllm.env; set +a

# Không có khoá thì không chạy: máy thuê có địa chỉ công khai, ai biết địa chỉ cũng gọi được mô hình.
# -z: đúng khi chuỗi rỗng; ${API_KEY:-} cho chuỗi rỗng khi biến chưa đặt (tránh set -u dừng với lỗi khó hiểu).
if [ -z "${API_KEY:-}" ]; then
  # >&2 in ra luồng lỗi; exit 1 = thoát với mã thất bại.
  echo "Chưa đặt API_KEY trong vllm.env (máy có địa chỉ công khai, không được mở không khoá)." >&2
  exit 1
fi

# Ảnh lớn nhất dùng khi vLLM chạy thử lúc khởi động; ảnh gửi chấm đã được thu nhỏ trước, nên 1024x1024 là đủ
# và để dành VRAM cho ngữ cảnh. Mỗi lời gọi nhận tối đa 2 ảnh, không nhận video.
DEFAULT_LIMIT_MM='{"image": {"count": 2, "width": 1024, "height": 1024}, "video": 0}'

# Xoá container vLLM cũ (nếu có) để chạy lại với cấu hình mới. -f: dừng rồi xoá kể cả khi đang chạy;
# >/dev/null 2>&1 giấu mọi thông báo; "|| true": chưa có container thì lệnh lỗi nhưng không làm set -e dừng script.
sudo docker rm -f vllm >/dev/null 2>&1 || true
# Chạy container mới. Từng dòng:
#   -d --name vllm                 chạy nền, đặt tên "vllm" (để xem log: docker logs vllm)
#   --restart unless-stopped       tự chạy lại khi vLLM lỗi hoặc khi máy khởi động lại
#   --gpus all --ipc=host          cho container dùng GPU và bộ nhớ chia sẻ của máy (PyTorch cần)
#   -p BIND_ADDR:PORT:8000         mở cổng API; BIND_ADDR=127.0.0.1 thì chỉ vào được qua đường hầm SSH
#   -v ~/.cache/huggingface:...    giữ mô hình đã tải trên ổ của máy, chạy lại không phải tải lại
#   --model                        mô hình trên Hugging Face (bản FP8, khoảng 12,7 GB VRAM)
#   --served-model-name            tên hệ thống gửi trong lời gọi (trùng LLM_PRIMARY_MODEL của AI service)
#   --max-model-len                độ dài ngữ cảnh tối đa (token) của một lời gọi
#   --gpu-memory-utilization       tỉ lệ VRAM vLLM được dùng (trọng số + KV cache)
#   --enable-prefix-caching        giữ KV cache của phần chỉ dẫn chung, các lời gọi sau không phải tính lại
#   --limit-mm-per-prompt          giới hạn ảnh mỗi lời gọi (xem DEFAULT_LIMIT_MM ở trên)
#   --reasoning-parser qwen3       tách phần "suy nghĩ" của Qwen (nếu có) khỏi câu trả lời
#   --max-num-seqs                 số lời gọi xử lý cùng lúc
#   --max-num-batched-tokens       số token tối đa mỗi lượt tính (giới hạn bộ nhớ lúc đọc đầu vào dài)
#   --api-key                      mọi lời gọi phải kèm "Authorization: Bearer <khoá>"
#   EXTRA_ARGS                     tham số thêm tuỳ máy, đặt trong vllm.env (ví dụ --kv-cache-memory cho RTX 5070 Ti)
sudo docker run -d --name vllm \
  --restart unless-stopped \
  --gpus all --ipc=host \
  -p "${BIND_ADDR:-0.0.0.0}:${PORT}:8000" \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  "${VLLM_IMAGE}" \
  --model "${MODEL}" \
  --served-model-name "${SERVED_MODEL_NAME}" \
  --max-model-len "${MAX_MODEL_LEN}" \
  --gpu-memory-utilization "${GPU_MEMORY_UTILIZATION}" \
  --enable-prefix-caching \
  --limit-mm-per-prompt "${LIMIT_MM:-$DEFAULT_LIMIT_MM}" \
  --reasoning-parser qwen3 \
  --max-num-seqs "${MAX_NUM_SEQS:-16}" \
  --max-num-batched-tokens "${MAX_NUM_BATCHED_TOKENS:-8192}" \
  --api-key "${API_KEY}" \
  ${EXTRA_ARGS:-}

echo "Đang nạp model (lần đầu phải tải về, mất vài phút). Theo dõi: sudo docker logs -f vllm"
echo "Kiểm tra khi xong: curl -s -H \"Authorization: Bearer \$API_KEY\" http://localhost:${PORT}/v1/models"
