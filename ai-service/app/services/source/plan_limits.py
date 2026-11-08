"""Giới hạn theo gói (Free, Pro, Ultra): số ký tự, số slide, số ảnh. Kiểm tra yêu cầu đầu vào và cắt bớt khi vượt.
"""
import re
import unicodedata
from typing import Any, Dict, Optional, Tuple

from config import (
    IMAGE_GEN_API_BASE_URL,
    GEMINI_API_KEY, STOCK_PHOTO_ENABLE, PEXELS_API_KEY,
    FREE_IMAGE_LIMIT, PRO_IMAGE_LIMIT_MAX, ULTRA_IMAGE_LIMIT_MAX,
    FREE_SLIDE_LIMIT, PRO_SLIDE_LIMIT_MAX, ULTRA_SLIDE_LIMIT_MAX,
    FREE_CHAR_LIMIT, PRO_CHAR_LIMIT, ULTRA_CHAR_LIMIT,
)



class InvalidRequest(ValueError):
    """Yêu cầu tạo hoặc sửa bài không hợp lệ (vượt giới hạn gói, yêu cầu quá chung chung...).

    Không phụ thuộc HTTP: main.py đổi lỗi này thành phản hồi 400 với `detail` là câu báo cho người dùng.
    """

    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail

def form_wants_slide_images(generate_images: Optional[str]) -> bool:
    """Đọc ô "tạo ảnh" của form: tắt thì không tạo, bật thì chỉ tạo khi có nơi tạo ảnh nào dùng được."""
    s = (generate_images or "true").strip().lower()
    if s in ("0", "false", "no", "off"):
        return False
    has_flux = bool((IMAGE_GEN_API_BASE_URL or "").strip())
    has_gemini = bool(GEMINI_API_KEY)
    has_stock = bool(STOCK_PHOTO_ENABLE and PEXELS_API_KEY)
    if not has_flux:
        print("[main] IMAGE_GEN_API_BASE_URL is empty, FLUX skipped.")
    if not (has_flux or has_gemini or has_stock):
        print("[main] No image source available (no FLUX, no Gemini key, no Pexels key). Skip image generation.")
        return False
    return True

def resolve_plan_image_limit(
    plan: Optional[str],
    slide_count: Optional[int],
    image_limit: Optional[int] = None,
) -> int:
    """Số ảnh tối đa của bài: theo tỉ lệ trên số slide, giới hạn theo gói và theo yêu cầu của người dùng."""
    plan_norm = (plan or "pro").strip().lower()
    if plan_norm == "free":
        max_limit = max(0, int(FREE_IMAGE_LIMIT))
        ratio = 0.4
    elif plan_norm == "ultra":
        max_limit = max(0, int(ULTRA_IMAGE_LIMIT_MAX))
        ratio = 0.8
    else:
        max_limit = max(0, int(PRO_IMAGE_LIMIT_MAX))
        ratio = 0.6

    total = int(slide_count or 10)
    calculated_limit = max(1, round(total * ratio))

    requested = None
    if image_limit is not None:
        try:
            requested = int(image_limit)
        except Exception:
            requested = None

    if requested is not None:
        return max(0, min(requested, calculated_limit, max_limit))
    return max(0, min(calculated_limit, max_limit))

def detect_requested_slide_count(text: str) -> Optional[int]:
    """Tìm số slide người dùng yêu cầu rõ trong lời dặn ("làm 12 slide"); không có thì trả None."""
    if not text:
        return None
    # Allow natural modifiers between count and unit, e.g.
    # "10 English lecture slides" or "12 slide bài giảng".
    # Horizontal whitespace is intentional: never join a number from a
    # previous line with a later "Slide N" label. The hyphen alternative reads
    # the English compound "an 8-slide presentation".
    direct_matches = re.findall(
        r"\b(\d{1,3})(?:-|(?:[ \t]+[\wÀ-ỹ-]+){0,4}[ \t]+)"
        r"(?:slides?|trang|pages?)\b",
        text.lower(),
        flags=re.UNICODE,
    )
    if direct_matches:
        try:
            # "slide 9" is normally a reference, not the requested deck size.
            # Prefer the explicit count-before-unit construction.
            return int(direct_matches[0])
        except ValueError:
            return None

    labelled_match = re.search(
        r"\b(?:total[ \t]+(?:number[ \t]+of[ \t]+)?|number[ \t]+of[ \t]+|"
        r"slide[ \t]+count|tổng[ \t]+số[ \t]+|số[ \t]+lượng[ \t]+)"
        r"(?:slides?|trang|pages?)[ \t]*(?::|=)?[ \t]*(\d{1,3})\b",
        text.lower(),
        flags=re.UNICODE,
    )
    if labelled_match:
        try:
            return int(labelled_match.group(1))
        except ValueError:
            return None
    return None

def validate_plan_limits(
    plan: str,
    slide_count: Optional[int],
    raw_content: Optional[str] = None,
    count_detection_content: Optional[str] = None,
) -> Tuple[Optional[int], Optional[int]]:
    """Kiểm tra giới hạn của gói (số ký tự, số slide); vượt thì báo lỗi 400. Chỉ tính số slide khi người dùng yêu cầu rõ."""
    plan_norm = (plan or "pro").strip().lower()
    if plan_norm == "free":
        char_limit, slide_limit_max = FREE_CHAR_LIMIT, FREE_SLIDE_LIMIT
    elif plan_norm == "ultra":
        char_limit, slide_limit_max = ULTRA_CHAR_LIMIT, ULTRA_SLIDE_LIMIT_MAX
    else:
        char_limit, slide_limit_max = PRO_CHAR_LIMIT, PRO_SLIDE_LIMIT_MAX

    if raw_content and len(raw_content) > char_limit:
        raise InvalidRequest((
                f"Do dai noi dung vuot qua gioi han cua goi {plan_norm.upper()} "
                f"({len(raw_content)} > {char_limit} ky tu)."
            ),
        )

    actual_slide_count = slide_count
    detection_content = (
        count_detection_content
        if count_detection_content is not None
        else raw_content
    )
    if (actual_slide_count is None or actual_slide_count <= 0) and detection_content:
        actual_slide_count = detect_requested_slide_count(detection_content)

    if actual_slide_count and actual_slide_count > 0:
        if actual_slide_count > slide_limit_max:
            raise InvalidRequest((
                    f"So slide yeu cau vuot qua gioi han toi da cua goi {plan_norm.upper()} "
                    f"({actual_slide_count} > {slide_limit_max} slides)."
                ),
            )
        print(f"[api] Detected requested slide count in prompt: {actual_slide_count}")
        return actual_slide_count, actual_slide_count
    return None, None


def plan_slide_maximum(plan: str) -> int:
    """Số slide tối đa một bài của gói được có."""
    plan_norm = (plan or "pro").strip().lower()
    if plan_norm == "free":
        return FREE_SLIDE_LIMIT
    if plan_norm == "ultra":
        return ULTRA_SLIDE_LIMIT_MAX
    return PRO_SLIDE_LIMIT_MAX


def enforce_plan_slide_limit(content: Dict[str, Any], plan: str) -> Dict[str, Any]:
    """Cắt bài xuống mức tối đa của gói, không thêm slide cho bài có số slide tự động."""
    maximum = plan_slide_maximum(plan)
    slides = content.get("slides") if isinstance(content, dict) else None
    if isinstance(slides, list) and len(slides) > maximum:
        content["slides"] = slides[:maximum]
    return content


def validate_generation_instruction(text: Optional[str], *, has_file: bool) -> str:
    """Kiểm tra lời dặn đủ rõ để làm bài (không quá ngắn); có file đính kèm thì được ngắn hơn."""
    instruction = str(text or "").strip()
    words = [
        token
        for token in re.findall(r"[\wÀ-ỹ]+", instruction, flags=re.UNICODE)
        if len(token) >= 2
    ]
    if len(instruction) < 10 or len(words) < 3:
        detail = (
            "Vui lòng mô tả mục đích và phạm vi nội dung cần tạo từ tài liệu."
            if has_file
            else "Vui lòng mô tả rõ chủ đề hoặc mục tiêu của bài trình chiếu."
        )
        raise InvalidRequest(detail)

    folded = re.sub(r"\s+", " ", instruction.lower()).strip()
    if has_file and re.fullmatch(
        r"(?:hãy\s+)?(?:tạo|tao|làm|lam|create|make)\s+"
        r"(?:slide|slides|presentation)"
        r"(?:\s+(?:từ|tu|from)\s+(?:file|tệp|tep|tài liệu|tai lieu).*)?",
        folded,
    ):
        raise InvalidRequest((
                "Yêu cầu còn quá chung chung. Hãy nêu mục đích và phạm vi "
                "như toàn bộ tài liệu hoặc chương cụ thể."
            ),
        )
    return instruction


def text_asks_for_images(text: str) -> bool:
    """Tự động phát hiện xem người dùng có yêu cầu sinh ảnh trong câu lệnh không (ví dụ: 'kèm ảnh', 'có hình', 'sinh ảnh')"""
    if not text:
        return False
    folded = unicodedata.normalize("NFD", str(text).lower())
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn").replace("đ", "d")
    if re.search(
        r"\b(?:khong|dung|bo|tat)\s+(?:can\s+|muon\s+|duoc\s+)?(?:sinh\s+|tao\s+|kem\s+|co\s+)?(?:anh|hinh)\b"
        r"|\b(?:no|without|disable|do\s+not)\s+(?:generated?\s+|create\s+|with\s+)?(?:images?|pictures?|photos?)\b",
        folded,
    ):
        return False
    t = text.lower()
    return any(key in t for key in ("kem anh", "kèm ảnh", "co hinh", "có hình", "sinh anh", "sinh ảnh", "generate image", "with image"))


