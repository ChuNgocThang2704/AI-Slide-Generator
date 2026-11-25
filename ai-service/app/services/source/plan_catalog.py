"""Hạn mức của từng gói, đọc từ subscription-service (bảng package_features), để chỉ có một nơi giữ các con số.

Mỗi bài dùng ba hạn mức: số slide tối đa (MAX_SLIDES_PER_DECK), số ký tự đầu vào (MAX_CHARS_PER_DECK) và số ảnh
(MAX_IMAGES_PER_SLIDE, tên khoá cũ nhưng tính theo bài). Danh sách gói được đọc qua GET /packages (công khai) rồi
giữ trong bộ nhớ một lúc. Không đọc được (chưa cấu hình địa chỉ, dịch vụ tắt, gói thiếu khoá) thì dùng số trong
core/config.py, nên ai-service vẫn chạy được một mình khi phát triển và khi chạy test.
"""
import threading
import time
from typing import Any, Callable, Dict, Optional

import httpx

from core.config import PLAN_LIMITS_TTL_SECONDS, SUBSCRIPTION_SERVICE_URL

FEATURE_KEYS = {
    "max_slides": "MAX_SLIDES_PER_DECK",
    "max_chars": "MAX_CHARS_PER_DECK",
    "max_images": "MAX_IMAGES_PER_SLIDE",
}
_RETRY_AFTER_FAILURE_SECONDS = 60.0
_TIMEOUT_SECONDS = 2.0

_lock = threading.Lock()
_state: Dict[str, Any] = {"fetched_at": None, "next_fetch": 0.0, "plans": {}}


def plans_from_packages(packages: Any) -> Dict[str, Dict[str, int]]:
    """Đổi danh sách gói của subscription-service thành {"free": {"max_slides": 10, ...}, ...}.

    Gói theo tháng thắng gói theo năm cùng mã; khoá không phải số nguyên dương bị bỏ qua.
    """
    plans: Dict[str, Dict[str, int]] = {}
    monthly_seen = set()
    for package in packages if isinstance(packages, list) else []:
        if not isinstance(package, dict):
            continue
        code = str(package.get("code") or "").strip().lower()
        if not code:
            continue
        monthly = package.get("billingCycle") in (0, None)
        if code in plans and (code in monthly_seen or not monthly):
            continue
        values = {}
        for feature in package.get("features") or []:
            if not isinstance(feature, dict):
                continue
            for name, key in FEATURE_KEYS.items():
                value = feature.get("featureValue")
                if feature.get("featureKey") == key and isinstance(value, int) and value > 0:
                    values[name] = value
        plans[code] = values
        if monthly:
            monthly_seen.add(code)
    return plans


def _fetch_packages() -> Any:
    """GET {SUBSCRIPTION_SERVICE_URL}/packages và trả phần `data`."""
    url = SUBSCRIPTION_SERVICE_URL.rstrip("/") + "/packages"
    response = httpx.get(url, timeout=_TIMEOUT_SECONDS)
    response.raise_for_status()
    return (response.json() or {}).get("data")


def _plans(fetch: Callable[[], Any] = _fetch_packages, now: Optional[float] = None) -> Dict[str, Dict[str, int]]:
    """Danh sách hạn mức đã đọc; đọc lại khi quá hạn. Lỗi thì giữ bản cũ và chờ một phút mới thử lại."""
    if not SUBSCRIPTION_SERVICE_URL and fetch is _fetch_packages:
        return {}
    current = time.monotonic() if now is None else now
    with _lock:
        if current < _state["next_fetch"]:
            return _state["plans"]
        try:
            _state["plans"] = plans_from_packages(fetch())
            _state["fetched_at"] = current
            _state["next_fetch"] = current + PLAN_LIMITS_TTL_SECONDS
        except Exception as error:  # dịch vụ tắt hoặc trả dữ liệu lạ: dùng bản cũ, hoặc số trong config
            print(f"[plan_catalog] cannot read plan limits from subscription-service: {error}")
            _state["next_fetch"] = current + _RETRY_AFTER_FAILURE_SECONDS
        return _state["plans"]


def plan_limit(plan: Optional[str], name: str, default: int) -> int:
    """Hạn mức `name` (max_slides, max_chars, max_images) của gói; không có thì trả `default`."""
    plan_norm = (plan or "pro").strip().lower()
    value = _plans().get(plan_norm, {}).get(name)
    return int(value) if value else int(default)


def reset_cache() -> None:
    """Xoá bản đã đọc (dùng trong test)."""
    with _lock:
        _state.update({"fetched_at": None, "next_fetch": 0.0, "plans": {}})
