"""Cấu hình của AI service: MỘT nơi duy nhất.

Quy tắc:
- Chỉ những thứ khác nhau giữa các môi trường mới đọc từ biến môi trường / `app/.env`: khoá bí mật, địa chỉ máy chủ
  và tên model. Danh sách đầy đủ nằm ở phần "TỪ MÔI TRƯỜNG" và ở `app/.env.example`.
- Mọi thông số còn lại (thời gian chờ, ngưỡng chất lượng, giới hạn gói, số luồng...) là hằng số cố định ở dưới, đã chọn
  theo giá trị đang chạy ở môi trường thật. Muốn đổi thì sửa ở đây và commit, không chỉnh bằng `.env`.
- Không file nào khác đọc `os.getenv`; chỉ `from core.config import ...` (tests/test_config.py kiểm tra điều này).

Bố cục file: Thư mục → TỪ MÔI TRƯỜNG → CỐ ĐỊNH (worker, máy AI tự host, tài liệu dài, giới hạn gói, tạo ảnh, kiểm tra
ảnh, các lượt soát chất lượng). Mỗi hằng số có một dòng giải thích nó điều khiển gì và đổi thì ảnh hưởng thế nào.
"""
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


# ============================== Thư mục ==============================
# Thư mục gốc của AI service (chứa app/, tests/, uploads/, outputs/). Trong Docker là /app.
BASE_DIR = Path(__file__).resolve().parents[2]
# File người dùng tải lên (tài liệu nguồn) được lưu tạm ở đây theo task_id.
UPLOAD_DIR = BASE_DIR / "uploads"
# Mọi thứ AI sinh ra (ảnh, nhật ký gỡ lỗi); /outputs được main.py mở ra cho front-end tải ảnh.
OUTPUT_DIR = BASE_DIR / "outputs"
# Ảnh minh hoạ đã tạo cho slide.
IMAGE_DIR = OUTPUT_DIR / "images"

# File .env duy nhất của AI service (không commit); biến đã có trong môi trường (Docker) được ưu tiên.
_load_env_file(BASE_DIR / "app" / ".env")

UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
IMAGE_DIR.mkdir(exist_ok=True)


def _env(name: str, default: str = "") -> str:
    """Đọc một biến môi trường dạng chuỗi (đã cắt khoảng trắng)."""
    return os.getenv(name, default).strip()


# ============================== TỪ MÔI TRƯỜNG ==============================
# Địa chỉ Redis lưu hàng đợi task, trạng thái, tiến độ và kết quả. Không có Redis thì AI chạy bằng bộ nhớ trong tiến
# trình (chỉ để thử nghiệm: mất hết khi khởi động lại, và worker riêng không dùng được).
REDIS_URL = _env("REDIS_URL", "redis://localhost:6379/0")


# Máy AI tự host (vLLM, chạy Qwen): chạy trước; không nối được thì gọi thẳng Gemini. Để trống = chỉ dùng Gemini.
# Đọc mỗi lần gọi (không cố định lúc import) để test và việc đổi máy không cần khởi động lại.
def llm_primary_base_url() -> str:
    """Địa chỉ máy AI tự host (không có `/v1` ở cuối); rỗng nghĩa là không dùng máy tự host, chỉ gọi Gemini."""
    return _env("LLM_PRIMARY_BASE_URL").rstrip("/")


def llm_primary_model() -> str:
    """Tên model trên máy AI tự host, khớp `--served-model-name` của vLLM."""
    return _env("LLM_PRIMARY_MODEL")


def llm_primary_api_key() -> str:
    """Khoá gọi máy AI tự host; rỗng nếu máy không đòi khoá."""
    return _env("LLM_PRIMARY_API_KEY")


# Khoá Gemini API: dự phòng khi máy tự host không trả lời (chữ, JSON, chấm ảnh, đọc hình). Không có khoá và không bật
# Vertex thì mọi lời gọi dự phòng đều không chạy được.
GEMINI_API_KEY = _env("GEMINI_API_KEY")
# Model Gemini dùng cho mọi việc: viết bài, soát chất lượng, chấm ảnh. Cũng là tên ghi vào nhật ký lời gọi AI.
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Vertex AI: gọi Gemini qua Google Cloud thay cho khoá API. Chỉ bật khi có đủ GCP_PROJECT_ID và file tài khoản dịch vụ.
GCP_VERTEX_AI_ENABLE = _env("GCP_VERTEX_AI_ENABLE", "false").lower() in ("1", "true", "yes")
# Mã dự án Google Cloud dùng cho Vertex AI.
GCP_PROJECT_ID = _env("GCP_PROJECT_ID")
# Vùng của Vertex AI.
GCP_REGION = _env("GCP_REGION", "us-central1")
# Đường dẫn file JSON của tài khoản dịch vụ (Docker gắn vào /app/service-account.json; không commit).
GCP_SERVICE_ACCOUNT_JSON_PATH = _env("GCP_SERVICE_ACCOUNT_JSON_PATH", "service-account.json")

# Địa chỉ máy tạo ảnh FLUX (host khác với API này; xem scripts/flux_api_server.py). Để trống = tắt ảnh FLUX, hệ thống
# dùng ảnh Imagen dự phòng rồi ảnh kho.
IMAGE_GEN_API_BASE_URL = _env("IMAGE_GEN_API_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
# Khoá gọi máy FLUX; rỗng nếu máy không đòi khoá.
IMAGE_GEN_API_KEY = _env("IMAGE_GEN_API_KEY")

# Khoá Pexels: thêm nguồn ảnh kho bên cạnh Wikimedia (Wikimedia không cần khoá). Rỗng = chỉ Wikimedia.
PEXELS_API_KEY = _env("PEXELS_API_KEY")

# Thư mục lưu model nhúng đã tải (BGE-M3, ~570 MB). Rỗng = thư mục mặc định của fastembed. Đổi nơi lưu sẽ làm server
# tải lại model một lần.
SOURCE_EMBEDDING_CACHE_DIR = _env("SOURCE_EMBEDDING_CACHE_DIR") or None


# ============================== CỐ ĐỊNH ==============================
# --- Worker và hàng đợi
# Số bài một worker viết cùng lúc. Giảng viên bắt đầu cùng lúc không phải xếp hàng sau một bài dài; tăng thì tốn RAM
# và tải máy AI hơn (mỗi bài gọi AI nhiều lần).
WORKER_CONCURRENCY = max(1, int(os.getenv("WORKER_CONCURRENCY", "3")))
# Bài đã xong giữ trong Redis bao lâu (giây): 30 ngày, để người dùng mở lại bài cũ vẫn nhờ AI sửa được.
REDIS_TASK_TTL_SECONDS = 30 * 24 * 60 * 60
# True: có worker đang sống thì mọi yêu cầu tạo bài đi qua worker (API không bị chậm). False: luôn chạy ngay trong tiến
# trình API bằng BackgroundTasks.
REDIS_OFFLOAD_WHEN_WORKER_ALIVE = True

# --- Máy AI tự host (Qwen qua vLLM)
# Chờ một lời gọi trả lời tối đa bao lâu (giây). Bài dài và JSON dài tốn thời gian; gặp ReadTimeout thì tăng.
LLM_PRIMARY_TIMEOUT_SEC = 300.0
# Khi không nối được, tạm bỏ qua máy tự host (giây) và gọi thẳng Gemini; lần sau lỗi nữa thì gấp đôi, tối đa 30 phút.
# Chỉ lỗi KẾT NỐI mới tính; trả lời chậm hay lỗi HTTP thì lượt sau vẫn thử lại máy tự host.
LLM_PRIMARY_COOLDOWN_SEC = 180.0
# Ép đầu ra của máy tự host theo JSON schema (guided_json). Máy từ chối (HTTP 400/422) thì tự thử lại không ép.
LLM_PRIMARY_GUIDED_JSON = True
# Kích thước ngữ cảnh (token) yêu cầu ở máy tự host; nhỏ hơn bài dài thì bị cắt.
LLM_NUM_CTX = 8192
# Phạt lặp từ khi sinh chữ: cao hơn thì ít lặp ý hơn nhưng câu dễ gượng. (Code trừ nhẹ 0.02 ở một số lượt.)
LLM_REPEAT_PENALTY = 1.08
# Chờ Gemini trả lời tối đa bao lâu (giây) cho một lời gọi.
GEMINI_TIMEOUT_SEC = 120.0

# --- Tài liệu dài: tóm từng đoạn rồi mới lập dàn ý
# Nguồn dài hơn số ký tự này thì chia đoạn và tóm từng đoạn trước khi lập dàn ý; ngắn hơn thì đưa thẳng cho AI.
LLM_CHUNK_THRESHOLD = 25000
# Chờ tóm một đoạn tối đa bao lâu (giây) ở lần thử đầu.
LLM_CHUNK_TIMEOUT_SEC = 240.0
# Chờ tóm một đoạn ở lần thử lại nhanh (giây); vẫn quá hạn thì chia đoạn nhỏ hơn.
LLM_CHUNK_FAST_TIMEOUT_SEC = 200.0
# Chờ tóm một đoạn con (sau khi chia nhỏ) tối đa bao lâu (giây).
LLM_SUBCHUNK_TIMEOUT_SEC = 120.0
# Số đoạn tóm song song. Khớp `--max-num-seqs` của vLLM; vượt thì các lời gọi xếp hàng ở máy AI và dễ quá hạn.
LLM_CHUNK_PARALLEL = 2

# --- Lấy đoạn liên quan của tài liệu dài bằng mô hình nhúng (chỉ suy luận, không huấn luyện)
# Bật việc chọn trang liên quan bằng BM25 + vector. Tắt thì quay về bộ chọn bằng AI (chậm và kém chính xác hơn).
SOURCE_RETRIEVAL_ENABLED = True
# Bật phần vector (cần tải model nhúng). Tắt thì chỉ dùng BM25 theo từ khoá; dùng khi môi trường không tải được model.
SOURCE_EMBEDDING_ENABLED = True
# Model nhúng đa ngôn ngữ BGE-M3 (int8 ONNX, ~570 MB, xem services/source/retrieval.py): trên 19 câu hỏi qua bốn tài
# liệu dài, nó đưa đúng đoạn vào 8 ứng viên ở 18 câu, so với 15 câu của paraphrase-multilingual-MiniLM-L12-v2.
SOURCE_EMBEDDING_MODEL = "BAAI/bge-m3"
# Số đoạn nhúng cùng lúc. Lớn hơn từng làm container 4 GB hết bộ nhớ với một tài liệu dài; nhỏ hơn thì chậm.
SOURCE_EMBEDDING_BATCH = 8
# Độ tin cậy tối thiểu của kết quả tìm trang. Dưới ngưỡng này thì bỏ kết quả và quay về bộ chọn bằng AI.
SOURCE_RETRIEVAL_MIN_CONFIDENCE = 0.62
# Số trang tối đa lấy ra làm nguồn cho một lần viết. Nhiều trang thì đủ ý hơn nhưng prompt dài và chậm.
SOURCE_RETRIEVAL_MAX_PAGES = 8

# --- Giới hạn theo gói (free / pro / ultra)
# Số slide tối đa của một bài ở từng gói. Yêu cầu vượt thì báo lỗi, hoặc dàn ý AI sửa vượt thì báo OUTLINE_TOO_LONG.
FREE_SLIDE_LIMIT = 10
PRO_SLIDE_LIMIT_MAX = 30
ULTRA_SLIDE_LIMIT_MAX = 50
# Số ảnh minh hoạ AI tạo tối đa cho một bài ở từng gói (mỗi ảnh là một lần gọi máy FLUX nên tốn thời gian và GPU).
FREE_IMAGE_LIMIT = 5
PRO_IMAGE_LIMIT_MAX = 15
ULTRA_IMAGE_LIMIT_MAX = 35
# Số ký tự đầu vào tối đa ở từng gói (lời nhắn, hoặc nội dung đọc từ file). Vượt thì từ chối với lỗi 400.
FREE_CHAR_LIMIT = 10_000
PRO_CHAR_LIMIT = 100_000
ULTRA_CHAR_LIMIT = 700_000
# Các số trên chỉ là dự phòng: số thật của mỗi gói đọc từ subscription-service (GET /packages, bảng package_features)
# và giữ trong bộ nhớ PLAN_LIMITS_TTL_SECONDS giây. Để trống địa chỉ thì chỉ dùng số trên (chạy một mình, chạy test).
SUBSCRIPTION_SERVICE_URL = _env("SUBSCRIPTION_SERVICE_URL", "")
PLAN_LIMITS_TTL_SECONDS = 300.0

# --- Tạo ảnh bằng FLUX
# Loại máy tạo ảnh; chỉ dùng làm nhãn trong nhật ký và gói gửi đi.
IMAGE_MODEL_TYPE = "flux"
# Chờ máy FLUX tạo một ảnh tối đa bao lâu (giây).
IMAGE_GEN_TIMEOUT_SEC = 600.0
# Số ảnh tạo song song. Tăng thì nhanh hơn nhưng máy GPU dễ quá tải.
IMAGE_GEN_CONCURRENCY = 3
# Trần số slide có ảnh trong một bài, bất kể gói.
IMAGE_MAX_SLIDES_WITH_IMAGES = 35
# Cho phép tạo ảnh bằng AI cho chủ đề nhạy cảm (người thật, sự kiện...). False thì chủ đề đó chỉ dùng ảnh kho thật.
IMAGE_SENSITIVE_ALLOW_FLUX = True
# Kích thước ảnh (px). 1024x1024 giữ chi tiết và ổn định bố cục khi cắt vào khung slide.
IMAGE_WIDTH = 1024
IMAGE_HEIGHT = 1024
# Số bước khử nhiễu của FLUX.1-schnell (bản nhanh, 4 bước là đủ; thêm bước ít cải thiện).
IMAGE_STEPS = 4
# Độ bám prompt (guidance). FLUX.1-schnell dùng 0.
IMAGE_GUIDANCE_SCALE = 0.0

# --- Ảnh dự phòng khi máy FLUX không sẵn sàng: Imagen qua Gemini API (hoặc Vertex AI), rồi ảnh kho
# Model Imagen dự phòng ("imagen-4.0-generate-001" đẹp hơn nhưng chậm và đắt hơn bản fast).
# The Imagen models are no longer served on the Gemini API key (404, 12/2026); the Gemini image models are.
# gemini-3.1-flash-lite-image: ~$0.034 per 1K image, the cheapest of them.
# IMAGE_FALLBACK_MODEL=off in .env turns this paid fallback off (the stock-photo step still runs).
IMAGE_FALLBACK_MODEL = _env("IMAGE_FALLBACK_MODEL", "gemini-3.1-flash-lite-image")
# Chờ Imagen tạo một ảnh tối đa bao lâu (giây).
IMAGE_FALLBACK_TIMEOUT_SEC = 180.0
# Bật ảnh kho thật (Wikimedia, Pexels) làm phương án cuối khi ảnh AI không đạt. Tắt thì slide đó không có ảnh.
STOCK_PHOTO_ENABLE = True
# Số ảnh kho tối đa được AI chấm cho một slide. Ảnh thứ 25 hiếm khi khá hơn ảnh thứ 6, nên dừng sớm để tiết kiệm.
STOCK_MAX_JUDGED_PER_SLIDE = 6

# --- Kiểm tra ảnh đã tạo
# Bật chấm độ khớp giữa ảnh và prompt bằng CLIP (cần máy ảnh có endpoint /clip-score). Tắt thì bỏ bước này.
IMAGE_CLIP_VALIDATE_ENABLE = True
# Điểm CLIP tối thiểu (cosine). Thấp hơn thì ảnh bị loại và thử prompt khác; tăng thì khắt khe hơn nhưng loại nhiều ảnh.
IMAGE_CLIP_MIN_SCORE = 0.19
# Chờ máy ảnh trả điểm CLIP tối đa bao lâu (giây).
IMAGE_CLIP_SCORE_TIMEOUT_SEC = 12.0
# Bật AI nhìn ảnh để chấm (máy tự host trước, Gemini sau; model chấm là GEMINI_MODEL). Tắt thì chỉ còn cổng kiểm tra nhẹ.
IMAGE_VLM_JUDGE_ENABLE = True
# Điểm "ảnh đúng nội dung slide" tối thiểu (0-1). Tăng thì chọn ảnh sát nội dung hơn nhưng dễ bỏ trống slide.
IMAGE_VLM_JUDGE_MIN_RELEVANCE = 0.60
# Điểm "ảnh có lỗi vẽ" tối đa chấp nhận được (0-1: méo, chữ lạ, tay chân sai). Giảm thì khắt khe hơn.
IMAGE_VLM_JUDGE_MAX_ARTIFACT = 0.45
# Điểm "hợp phong cách chung của cả bài" tối thiểu (0-1). Tăng thì các ảnh đồng điệu hơn nhưng loại nhiều ảnh hơn.
IMAGE_VLM_JUDGE_MIN_STYLE = 0.65
# Chờ AI chấm một ảnh tối đa bao lâu (giây).
IMAGE_VLM_JUDGE_TIMEOUT_SEC = 120.0
# Cổng kiểm tra nhẹ (chạy trước khi gọi AI chấm, rất rẻ), loại ảnh hỏng thấy rõ. Mỗi ngưỡng một dấu hiệu:
IMAGE_VALIDATION_MIN_ENTROPY = 2.2                  # độ đa dạng chi tiết; thấp hơn là ảnh trống, một màu
IMAGE_VALIDATION_MIN_CONTRAST = 18.0                # độ tương phản; thấp hơn là ảnh nhạt, phẳng
IMAGE_VALIDATION_MIN_EDGE_MEAN = 6.0                # mật độ nét cạnh trung bình; thấp hơn là ảnh nhoè
IMAGE_VALIDATION_MIN_EDGE_STDDEV = 15.0             # độ biến thiên của nét cạnh; thấp hơn là ảnh đơn điệu
IMAGE_VALIDATION_MAX_NEAR_WHITE_RATIO = 0.82        # tỉ lệ điểm gần trắng tối đa; cao hơn là ảnh cháy sáng/nền trắng
IMAGE_VALIDATION_MAX_NEAR_BLACK_RATIO = 0.82        # tỉ lệ điểm gần đen tối đa; cao hơn là ảnh tối đen
IMAGE_VALIDATION_MIN_SYMMETRY_ERROR = 7.0           # sai khác trái-phải tối thiểu; thấp hơn là ảnh đối xứng giả (hay là hoạ tiết lặp)

# --- Các lượt soát chất lượng bài
# Lượt soát mạch lạc cả bài: AI đọc cả bài, tìm slide sai vai trò, nội dung hứa "sau" mà không có, đáp án lạc chỗ.
DECK_COHERENCE_JUDGE_ENABLE = True
# Số slide tối đa được viết lại sau một lượt soát mạch lạc. Nhiều hơn thì sửa kỹ hơn nhưng chậm và có thể làm lệch ý.
DECK_COHERENCE_MAX_REFINES = 3
# Soát lại các slide vừa viết lại để chắc chúng không tệ hơn bản cũ.
DECK_COHERENCE_VALIDATE_REFINES = False
# Số token tối đa cho một lượt soát từng slide (AI suy luận tự do rồi trả khối JSON sửa). Ít hơn thì nhanh hơn
# nhưng AI có thể dừng trước khi ra khối sửa.
DECK_REVIEW_MAX_TOKENS = 2000
# Names of measured quality passes to skip, comma separated in .env (deck_review, locked_coherence_review,
# locked_speaker_notes_quality, role_contracts, source_faithfulness, request_only_outcomes): to measure what a pass adds by running
# the benchmark with and without it before removing it from the code.
DISABLED_QUALITY_PASSES = frozenset(
    name.strip() for name in _env("DISABLED_QUALITY_PASSES").split(",") if name.strip()
)
# Lời nhờ ngắn (chỉ có đề tài) thì cho AI viết một tài liệu nháp trước khi lập dàn ý.
PREDRAFT_FROM_PROMPT = True
# Bài không kèm tài liệu về kiến thức phổ thông: tra Wikipedia làm căn cứ cho tên, ngày, số liệu (source/reference_lookup.py).
REFERENCE_LOOKUP_ENABLE = _env("REFERENCE_LOOKUP_ENABLE", "true").lower() not in ("0", "false", "no")
# Số ký tự tối đa của nguồn đưa cho AI làm bằng chứng khi soát mạch lạc (cắt bớt nếu nguồn dài hơn).
DECK_COHERENCE_SOURCE_MAX_CHARS = 30_000
# Lượt soát văn bản bằng Gemini (chữ trong slide: lỗi diễn đạt, ghi chú, chính tả).
TEXT_GEMINI_REVIEW_ENABLE = True
# Số slide tối đa được soát chữ bằng Gemini trong một bài (chọn các slide đáng ngờ nhất trước).
TEXT_GEMINI_REVIEW_MAX_SLIDES = 8
# Số slide soát ghi chú diễn giả trong một lời gọi AI; lớn hơn thì ít lời gọi hơn nhưng AI dễ sót.
SPEAKER_NOTES_REVIEW_BATCH_SIZE = 4
# Độ dài ghi chú diễn giả mong muốn (số từ). Ngoài khoảng này thì bị viết lại; slide kiểm tra/bài tập được dài hơn.
SPEAKER_NOTES_MIN_WORDS = 85
SPEAKER_NOTES_MAX_WORDS = 140
# Lượt soát bảng và biểu đồ: AI đối chiếu số liệu với nguồn, loại số bịa.
VISUAL_DATA_REVIEW_ENABLE = True
# Số bảng/biểu đồ tối đa được soát trong một bài.
VISUAL_DATA_REVIEW_MAX_CANDIDATES = 12


# --- Trường bắt buộc theo vai trò slide (deck/outline_first.py)
# True: slide ví dụ (worked_example, demonstration) phải trả kèm "result" là kết quả cụ thể nó đạt tới, slide câu hỏi
# và luyện tập (knowledge_check, practice) phải trả kèm "answers", mỗi câu một đáp án. Code kiểm các trường này, hỏi bổ
# sung riêng slide còn thiếu, rồi đưa kết quả lên slide và đáp án vào ghi chú. False: viết tự do như trước.
ROLE_FIELDS_ENABLE = True
