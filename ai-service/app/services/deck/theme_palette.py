"""Tên kiểu giao diện (preset) gửi kèm kết quả.

Màu và kiểu chữ thật do frontend quyết: theo mẫu người dùng chọn, hoặc theo gợi ý thiết kế mà AI đọc từ chủ đề
(`/api/theme-brief`). Ở đây chỉ kiểm tra tên preset người gọi API gửi lên.
"""

from __future__ import annotations

from typing import Optional

# Preset giao diện do client chọn (vd từ demo/API).
VALID_SLIDE_PRESETS = frozenset({"corporate", "modern", "minimal"})


def normalize_slide_preset(preset: Optional[str]) -> Optional[str]:
    """Trả về corporate|modern|minimal, hoặc None nếu không có hay không hợp lệ."""
    if preset is None:
        return None
    p = str(preset).strip().lower()
    return p if p in VALID_SLIDE_PRESETS else None
