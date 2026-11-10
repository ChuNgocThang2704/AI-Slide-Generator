#!/usr/bin/env bash
# Chạy máy chủ vLLM (API chuẩn OpenAI) trong Docker, tự khởi động lại khi lỗi hoặc khi máy khởi động lại.
#   bash run-vllm.sh          # chạy / chạy lại
#   sudo docker logs -f vllm  # xem log
set -euo pipefail
cd "$(dirname "$0")"
set -a; source vllm.env; set +a

if [ -z "${API_KEY:-}" ]; then
  echo "Chưa đặt API_KEY trong vllm.env (máy có địa chỉ công khai, không được mở không khoá)." >&2
  exit 1
fi

# Ảnh lớn nhất dùng khi vLLM chạy thử lúc khởi động; ảnh gửi chấm đã được thu nhỏ trước, nên 1024x1024 là đủ
# và để dành VRAM cho ngữ cảnh.
DEFAULT_LIMIT_MM='{"image": {"count": 2, "width": 1024, "height": 1024}, "video": 0}'

sudo docker rm -f vllm >/dev/null 2>&1 || true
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
  --api-key "${API_KEY}"

echo "Đang nạp model (lần đầu phải tải về, mất vài phút). Theo dõi: sudo docker logs -f vllm"
echo "Kiểm tra khi xong: curl -s -H \"Authorization: Bearer \$API_KEY\" http://localhost:${PORT}/v1/models"
