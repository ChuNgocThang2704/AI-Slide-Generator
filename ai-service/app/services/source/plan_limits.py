"""Giới hạn theo gói (Free, Pro, Ultra): số ký tự, số slide, số ảnh. Kiểm tra yêu cầu đầu vào và cắt bớt khi vượt.
"""
import re
from typing import Any, Dict, Optional, Tuple

from core.errors import InvalidRequest
from core.config import (
    IMAGE_GEN_API_BASE_URL,
    GEMINI_API_KEY, STOCK_PHOTO_ENABLE, PEXELS_API_KEY,
    FREE_IMAGE_LIMIT, PRO_IMAGE_LIMIT_MAX, ULTRA_IMAGE_LIMIT_MAX,
    FREE_SLIDE_LIMIT, PRO_SLIDE_LIMIT_MAX, ULTRA_SLIDE_LIMIT_MAX,
    FREE_CHAR_LIMIT, PRO_CHAR_LIMIT, ULTRA_CHAR_LIMIT,
)
from services.source.plan_catalog import plan_limit

# Số trong core/config.py chỉ là dự phòng; số thật của mỗi gói nằm trong package_features của subscription-service.
_DEFAULTS = {
    "free": {"max_slides": FREE_SLIDE_LIMIT, "max_chars": FREE_CHAR_LIMIT, "max_images": FREE_IMAGE_LIMIT},
    "pro": {"max_slides": PRO_SLIDE_LIMIT_MAX, "max_chars": PRO_CHAR_LIMIT, "max_images": PRO_IMAGE_LIMIT_MAX},
    "ultra": {"max_slides": ULTRA_SLIDE_LIMIT_MAX, "max_chars": ULTRA_CHAR_LIMIT, "max_images": ULTRA_IMAGE_LIMIT_MAX},
}


def _plan_name(plan: Optional[str]) -> str:
    """Tên gói (form đã kiểm là free, pro hoặc ultra); không có thì tính như Pro."""
    return plan if plan in _DEFAULTS else "pro"


def plan_value(plan: Optional[str], name: str) -> int:
    """Hạn mức `name` (max_slides, max_chars, max_images) của gói, đọc từ subscription-service hoặc lấy số dự phòng."""
    plan_norm = _plan_name(plan)
    return plan_limit(plan_norm, name, _DEFAULTS[plan_norm][name])



def form_wants_slide_images(generate_images: bool = True) -> bool:
    """Ô "tạo ảnh" của form: tắt thì không tạo, bật thì chỉ tạo khi có nơi tạo ảnh nào dùng được."""
    if not generate_images:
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
    plan_norm = _plan_name(plan)
    max_limit = max(0, plan_value(plan_norm, "max_images"))
    ratio = {"free": 0.4, "ultra": 0.8}.get(plan_norm, 0.6)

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

def validate_plan_limits(
    plan: str,
    slide_count: Optional[int],
    raw_content: Optional[str] = None,
) -> Tuple[Optional[int], Optional[int]]:
    """Kiểm tra giới hạn của gói (số ký tự, số slide); vượt thì báo lỗi 400.

    slide_count: số slide người dùng xin (ô trên form, hoặc AI đọc từ lời dặn: content/request_reading.py).
    """
    plan_norm = _plan_name(plan)
    char_limit, slide_limit_max = plan_value(plan_norm, "max_chars"), plan_value(plan_norm, "max_slides")

    if raw_content and len(raw_content) > char_limit:
        raise InvalidRequest((
                f"Do dai noi dung vuot qua gioi han cua goi {plan_norm.upper()} "
                f"({len(raw_content)} > {char_limit} ky tu)."
            ),
        )

    actual_slide_count = slide_count
    if actual_slide_count and actual_slide_count > 0:
        if actual_slide_count > slide_limit_max:
            raise InvalidRequest((
                    f"So slide yeu cau vuot qua gioi han toi da cua goi {plan_norm.upper()} "
                    f"({actual_slide_count} > {slide_limit_max} slides)."
                ),
            )
        print(f"[api] Requested slide count: {actual_slide_count}")
        return actual_slide_count, actual_slide_count
    return None, None


def plan_slide_maximum(plan: str) -> int:
    """Số slide tối đa một bài của gói được có."""
    return plan_value(plan, "max_slides")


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

    return instruction
