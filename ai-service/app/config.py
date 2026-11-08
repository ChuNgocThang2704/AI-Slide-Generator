"""Cấu hình cho ứng dụng"""
import os
from pathlib import Path

def _load_env_file(path: Path) -> None:
    """Đọc các dòng KEY=VALUE trong file .env vào biến môi trường, không ghi đè biến đã có."""
    if not path.exists():
        return
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            raw = line.strip()
            if not raw or raw.startswith("#") or "=" not in raw:
                continue
            key, value = raw.split("=", 1)
            key = key.strip()
            if not key:
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            os.environ.setdefault(key, value)
    except Exception:
        # Keep startup robust even with malformed .env content.
        pass

# Base directories
BASE_DIR = Path(__file__).parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"
IMAGE_DIR = OUTPUT_DIR / "images"

# Load root/.env and app/.env (if present) before reading config values.
_load_env_file(BASE_DIR / ".env")
_load_env_file(Path(__file__).resolve().parent / ".env")

# Tạo thư mục nếu chưa có
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
IMAGE_DIR.mkdir(exist_ok=True)

# Redis config
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
# true = every generation request goes to the queue worker while its heartbeat is alive.
REDIS_OFFLOAD_WHEN_WORKER_ALIVE = os.getenv(
    "REDIS_OFFLOAD_WHEN_WORKER_ALIVE", "true"
).lower() in ("1", "true", "yes")

# Tên model ghi vào nhật ký lời gọi. Máy tự host nhận tên của nó từ LLM_PRIMARY_MODEL (khớp --served-model-name
# của vLLM), Gemini từ GEMINI_MODEL; địa chỉ và khoá của máy tự host là LLM_PRIMARY_BASE_URL, LLM_PRIMARY_API_KEY.
LLM_MODEL = os.getenv("LLM_MODEL", "Qwen3.5-9B")
# Structured output: guided_json (cần vLLM + backend outlines/lm-format-enforcer...). Lỗ HTTP 400 → client tự thử lại không guided.
VLLM_USE_GUIDED_JSON = os.getenv("VLLM_USE_GUIDED_JSON", "true").lower() in ("1", "true", "yes")
VLLM_GUIDED_DECODING_BACKEND = os.getenv("VLLM_GUIDED_DECODING_BACKEND", "outlines").strip() or "outlines"
# 8B nhanh hơn 14B; pipeline vẫn nhiều bước — nếu ReadTimeout thì tăng (vd. 450–600).
VLLM_TIMEOUT_SEC = float(os.getenv("VLLM_TIMEOUT_SEC", "300"))
# Gemini: dự phòng khi máy tự host không trả lời (chữ, JSON, chấm ảnh, đọc hình).
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite-preview").strip()
GEMINI_TIMEOUT_SEC = float(os.getenv("GEMINI_TIMEOUT_SEC", "120"))

# Retrieval for long, document-backed requests. The embedding model is
# pretrained and runs inference only; no project-specific training is needed.
SOURCE_RETRIEVAL_ENABLED = os.getenv(
    "SOURCE_RETRIEVAL_ENABLED", "true"
).lower() in ("1", "true", "yes")
SOURCE_EMBEDDING_ENABLED = os.getenv(
    "SOURCE_EMBEDDING_ENABLED", "true"
).lower() in ("1", "true", "yes")
SOURCE_EMBEDDING_MODEL = os.getenv(
    # BGE-M3 (int8 ONNX, about 570 MB, see services/source/retrieval.py): on 19 questions over four long documents it put
    # the right passage among the 8 candidates for 18, against 15 for paraphrase-multilingual-MiniLM-L12-v2.
    "SOURCE_EMBEDDING_MODEL", "BAAI/bge-m3"
).strip()
SOURCE_RETRIEVAL_MIN_CONFIDENCE = float(
    os.getenv("SOURCE_RETRIEVAL_MIN_CONFIDENCE", "0.62")
)
SOURCE_RETRIEVAL_MAX_PAGES = max(
    2, int(os.getenv("SOURCE_RETRIEVAL_MAX_PAGES", "8"))
)
SOURCE_EMBEDDING_CACHE_DIR = os.getenv(
    "SOURCE_EMBEDDING_CACHE_DIR", str(BASE_DIR / ".cache" / "fastembed")
).strip()
# Sampling for the self-hosted model.
LLM_NUM_CTX = int(os.getenv("LLM_NUM_CTX", "8192"))
LLM_REPEAT_PENALTY = float(os.getenv("LLM_REPEAT_PENALTY", "1.08"))
# A source longer than this is summarized chunk by chunk before planning.
LLM_CHUNK_THRESHOLD = int(os.getenv("LLM_CHUNK_THRESHOLD", "8000"))

# Timeout (giây) cho bước tóm từng chunk — 8B thường đủ; tăng nếu GPU tải cao / nội dung rất dài
LLM_CHUNK_TIMEOUT_SEC = float(os.getenv("LLM_CHUNK_TIMEOUT_SEC", "240"))
LLM_CHUNK_FAST_TIMEOUT_SEC = float(os.getenv("LLM_CHUNK_FAST_TIMEOUT_SEC", "200"))
LLM_SUBCHUNK_TIMEOUT_SEC = float(os.getenv("LLM_SUBCHUNK_TIMEOUT_SEC", "120"))
# Số chunk “map/summary” gọi LLM song song (khớp `--max-num-seqs` trên vLLM; Ollama thường 1). 1 = tuần tự.
LLM_CHUNK_PARALLEL = max(1, int(os.getenv("LLM_CHUNK_PARALLEL", "2")))
# Bounds on the fallback pipeline's last repair passes, which keep its run time steady.
LLM_FINAL_QUALITY_GATE_MAX_FIXES = int(os.getenv("LLM_FINAL_QUALITY_GATE_MAX_FIXES", "12"))
LLM_FINAL_DENSITY_MIN_BULLETS = int(os.getenv("LLM_FINAL_DENSITY_MIN_BULLETS", "3"))
LLM_FINAL_DENSITY_MAX_REWRITES = int(os.getenv("LLM_FINAL_DENSITY_MAX_REWRITES", "10"))

# Image generation (FLUX) — máy/host KHÁC với API tạo slide (FastAPI /generate).
# Chỉ set khi đã có service sinh ảnh (vd. scripts/flux_api_server.py trên GPU).
# Ví dụ map: ngoài :26229 -> trong :8080 thì URL đầy đủ là http://IP:26229 (không phải port API slide).
# Để trống = tắt ảnh. Mặc định trỏ server FLUX (đổi bằng env khi deploy khác).
IMAGE_GEN_API_BASE_URL = os.getenv(
    "IMAGE_GEN_API_BASE_URL", "http://127.0.0.1:8080"
).strip().rstrip("/")
IMAGE_GEN_API_KEY = os.getenv("IMAGE_GEN_API_KEY", "").strip()
IMAGE_GEN_TIMEOUT_SEC = float(os.getenv("IMAGE_GEN_TIMEOUT_SEC", "600"))

# Ảnh AI dự phòng khi máy FLUX không sẵn sàng: Imagen 4 qua Gemini API (hoặc Vertex AI).
# IMAGE_FALLBACK_MODEL: set to "imagen-4.0-generate-001" (default) or "imagen-4.0-fast-generate-001".
IMAGE_FALLBACK_TIMEOUT_SEC = float(os.getenv("IMAGE_FALLBACK_TIMEOUT_SEC", "60"))
IMAGE_FALLBACK_MODEL = os.getenv(
    "IMAGE_FALLBACK_MODEL", "imagen-4.0-generate-001"
).strip()
# Giới hạn số slide có ảnh (mỗi ảnh một gọi FLUX — có thể lâu).
IMAGE_MAX_SLIDES_WITH_IMAGES = int(os.getenv("IMAGE_MAX_SLIDES_WITH_IMAGES", "35"))

# Giới hạn Slide
FREE_SLIDE_LIMIT = int(os.getenv("FREE_SLIDE_LIMIT", "10"))
PRO_SLIDE_LIMIT_MAX = int(os.getenv("PRO_SLIDE_LIMIT_MAX", "30"))
ULTRA_SLIDE_LIMIT_MAX = int(os.getenv("ULTRA_SLIDE_LIMIT_MAX", "50"))

# Giới hạn số ảnh minh họa tối đa
FREE_IMAGE_LIMIT = int(os.getenv("FREE_IMAGE_LIMIT", "5"))
PRO_IMAGE_LIMIT_MAX = int(os.getenv("PRO_IMAGE_LIMIT_MAX", "15"))
ULTRA_IMAGE_LIMIT_MAX = int(os.getenv("ULTRA_IMAGE_LIMIT_MAX", "35"))

# Giới hạn ký tự đầu vào (được trích xuất từ text hoặc file)
FREE_CHAR_LIMIT = int(os.getenv("FREE_CHAR_LIMIT", "10000"))
PRO_CHAR_LIMIT = int(os.getenv("PRO_CHAR_LIMIT", "50000"))
ULTRA_CHAR_LIMIT = int(os.getenv("ULTRA_CHAR_LIMIT", "100000"))

# Số lượng luồng sinh ảnh song song đồng thời.
IMAGE_GEN_CONCURRENCY = int(os.getenv("IMAGE_GEN_CONCURRENCY", "3"))

# Negative: cấm chữ/diagram/infographic + style không phù hợp (cartoon/horror/isometric)
IMAGE_NEGATIVE_PROMPT = os.getenv(
    "IMAGE_NEGATIVE_PROMPT",
    "text, typography, letters, words, writing, caption, label, watermark, logo, signature, "
    "infographic, chart, graph, bar chart, pie chart, line chart, flowchart, flowchart boxes, "
    "diagram, decision tree, mindmap, UI, user interface, dashboard, "
    "screenshot, mockup, powerpoint, slide, slide layout, split panels, grid layout, "
    "whiteboard, chalkboard, blackboard, sign with text, poster with text, banner, billboard, "
    "sticky notes, notebook with writing, paper with text, screen showing text, document, "
    "cartoon, anime, isometric art, flat icon collage, logo collage, game art, "
    "monster, creature, zombie, horror, dark fantasy, robot, mecha, "
    "chaotic clutter, overwhelming mess, too many objects, "
    "blurry, low quality, distorted, ugly, bad anatomy, nsfw",
)

# Style khóa chung cả deck — dùng STOCK PHOTO để thoát prior infographic của model.
IMAGE_STYLE_LOCKED = os.getenv(
    "IMAGE_STYLE_LOCKED",
    "professional stock photography, shallow depth of field, soft natural light, "
    "clean commercial look, sharp focus on subject, high quality",
)

# Hậu tố ngắn — chỉ cấm chữ/biển (không nhồi thêm style, tránh loãng token)
IMAGE_PROMPT_SUFFIX = os.getenv(
    "IMAGE_PROMPT_SUFFIX",
    ", no text, no signs, no screens with writing, no whiteboard, no diagrams",
)

IMAGE_MODEL_TYPE = "flux"
IMAGE_SENSITIVE_ALLOW_FLUX = os.getenv("IMAGE_SENSITIVE_ALLOW_FLUX", "true").lower() in ("1", "true", "yes")
# 1024² giữ chi tiết và ổn định layout khi cắt vào slide.
IMAGE_WIDTH = int(os.getenv("IMAGE_WIDTH", "1024"))
IMAGE_HEIGHT = int(os.getenv("IMAGE_HEIGHT", "1024"))
IMAGE_STEPS = int(os.getenv("IMAGE_STEPS", "4"))
# FLUX.1-schnell thường dùng guidance 0.
IMAGE_GUIDANCE_SCALE = float(os.getenv("IMAGE_GUIDANCE_SCALE", "0.0"))

# External image fallback. Wikimedia works without key; Pexels is optional.
STOCK_PHOTO_ENABLE = os.getenv("STOCK_PHOTO_ENABLE", "true").lower() in ("1", "true", "yes")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()

# Optional CLIP alignment validation (requires image server to expose /clip-score).
# When enabled, backend will reject generated images whose CLIP cosine score vs the
# final prompt is below the threshold, then retry alternate/simplified prompts.
IMAGE_CLIP_VALIDATE_ENABLE = os.getenv("IMAGE_CLIP_VALIDATE_ENABLE", "true").lower() in ("1", "true", "yes")
IMAGE_CLIP_MIN_SCORE = float(os.getenv("IMAGE_CLIP_MIN_SCORE", "0.22"))
IMAGE_CLIP_SCORE_TIMEOUT_SEC = float(os.getenv("IMAGE_CLIP_SCORE_TIMEOUT_SEC", "12"))

# Multimodal quality/fidelity judge (Gemini vision).
IMAGE_VLM_JUDGE_ENABLE = os.getenv("IMAGE_VLM_JUDGE_ENABLE", "true").lower() in ("1", "true", "yes")
# Model Gemini chấm ảnh khi máy tự host không chấm được; không phải tên Gemini thì dùng GEMINI_MODEL.
IMAGE_VLM_JUDGE_MODEL = os.getenv("IMAGE_VLM_JUDGE_MODEL", "").strip()
IMAGE_VLM_JUDGE_MIN_RELEVANCE = float(os.getenv("IMAGE_VLM_JUDGE_MIN_RELEVANCE", "0.60"))
IMAGE_VLM_JUDGE_MAX_ARTIFACT = float(os.getenv("IMAGE_VLM_JUDGE_MAX_ARTIFACT", "0.45"))
IMAGE_VLM_JUDGE_MIN_STYLE = float(os.getenv("IMAGE_VLM_JUDGE_MIN_STYLE", "0.75"))
IMAGE_VLM_JUDGE_TIMEOUT_SEC = float(os.getenv("IMAGE_VLM_JUDGE_TIMEOUT_SEC", "25"))

# Lightweight image quality gate thresholds (tunable without code edits).
IMAGE_VALIDATION_MIN_ENTROPY = float(os.getenv("IMAGE_VALIDATION_MIN_ENTROPY", "2.2"))
IMAGE_VALIDATION_MIN_CONTRAST = float(os.getenv("IMAGE_VALIDATION_MIN_CONTRAST", "18.0"))
IMAGE_VALIDATION_MIN_EDGE_MEAN = float(os.getenv("IMAGE_VALIDATION_MIN_EDGE_MEAN", "6.0"))
IMAGE_VALIDATION_MIN_EDGE_STDDEV = float(os.getenv("IMAGE_VALIDATION_MIN_EDGE_STDDEV", "15.0"))
IMAGE_VALIDATION_MAX_NEAR_WHITE_RATIO = float(os.getenv("IMAGE_VALIDATION_MAX_NEAR_WHITE_RATIO", "0.82"))
IMAGE_VALIDATION_MAX_NEAR_BLACK_RATIO = float(os.getenv("IMAGE_VALIDATION_MAX_NEAR_BLACK_RATIO", "0.82"))
IMAGE_VALIDATION_MIN_SYMMETRY_ERROR = float(os.getenv("IMAGE_VALIDATION_MIN_SYMMETRY_ERROR", "7.0"))
IMAGE_VALIDATION_HUMAN_MIN_EDGE_MEAN = float(os.getenv("IMAGE_VALIDATION_HUMAN_MIN_EDGE_MEAN", "7.5"))

# Google Cloud Vertex AI Config
GCP_VERTEX_AI_ENABLE = os.getenv("GCP_VERTEX_AI_ENABLE", "false").lower() in ("1", "true", "yes")
GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID", "").strip()
GCP_REGION = os.getenv("GCP_REGION", "us-central1").strip()
GCP_SERVICE_ACCOUNT_JSON_PATH = os.getenv("GCP_SERVICE_ACCOUNT_JSON_PATH", "service-account.json").strip()

