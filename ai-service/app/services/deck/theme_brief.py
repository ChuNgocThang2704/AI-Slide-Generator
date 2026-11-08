"""AI chọn phong cách cho mẫu slide (màu chủ đạo, sáng hay tối, kiểu chữ, hoạ tiết) từ chủ đề của bài.

plan_theme_brief hỏi AI một lần và trả bản mô tả đã kiểm tra; clean_theme_brief thay mọi trường ngoài danh sách
cho phép bằng giá trị mặc định, để front-end (utils/generatedTheme.js) luôn dựng được mẫu từ kết quả.
"""
import asyncio
import re
from typing import Any, Dict, List, Optional

_BRIEF_TYPEFACES = {"friendly": 0, "elegant-serif": 1, "tech": 2, "classic-serif": 3, "modern-sans": 4, "bold-rounded": 5, "futuristic": 6, "sci-fi": 7}
_BRIEF_DECOR = [
    "orbs", "frame", "waves", "dots", "rings", "stripe",
    "blob", "arcs", "grid", "mountains", "leaves", "confetti", "circuit", "sunburst",
]
_BRIEF_BACKGROUNDS = ["soft", "spotlight", "diagonal", "flat", "corner-glow"]
_BRIEF_COVERS = ["centered", "left", "split", "hero"]
_BRIEF_ACCENTS = ["analogous", "analogous-alt", "contrast"]
_BRIEF_SATURATION = ["soft", "medium", "vivid"]


def clean_theme_brief(raw: Any) -> Optional[Dict[str, Any]]:
    """Kiểm tra bản mô tả thiết kế do AI trả về; trường nào ngoài danh sách cho phép thì thay bằng giá trị mặc định."""
    if not isinstance(raw, dict):
        return None
    try:
        hue = int(round(float(raw.get("hue")))) % 360
    except (TypeError, ValueError):
        return None

    def pick(key: str, allowed: List[str], default: str) -> str:
        """Lấy giá trị chữ nếu nằm trong danh sách cho phép, không thì dùng giá trị mặc định."""
        value = str(raw.get(key) or "").strip().lower()
        return value if value in allowed else default

    mood = "dark" if str(raw.get("mood") or "").strip().lower() == "dark" else "light"
    label = re.sub(r"\s+", " ", str(raw.get("label") or "")).strip()[:60]
    return {
        "hue": hue,
        "mood": mood,
        "saturation": pick("saturation", _BRIEF_SATURATION, "medium"),
        "typeface": pick("typeface", list(_BRIEF_TYPEFACES), "modern-sans"),
        "decor": pick("decor", _BRIEF_DECOR, "orbs"),
        "background": pick("background", _BRIEF_BACKGROUNDS, "soft"),
        "cover": pick("cover", _BRIEF_COVERS, "left"),
        "accent": pick("accent", _BRIEF_ACCENTS, "analogous"),
        "label": label,
    }



async def plan_theme_brief(extractor, subject: str) -> Optional[Dict[str, Any]]:
    """Hỏi AI phong cách cho chủ đề `subject` (tối đa 30 giây); trả bản mô tả đã kiểm tra, lỗi hay quá giờ thì trả None."""
    text = (subject or "").strip()[:1500]

    system = (
        "You are an art director designing the visual identity of a slide template for one presentation. "
        "Read the subject, decide what it feels like, and answer with ONE JSON object and nothing else.\n"
        "Fields:\n"
        '- "hue": integer 0-359 on the colour wheel (0 red, 25 orange, 45 gold, 75 lime, 140 green, 170 teal, '
        "190 cyan, 215 blue, 250 indigo, 275 purple, 330 pink). Pick the colour people associate with the subject.\n"
        '- "mood": "dark" (technology, space, luxury, finance, night, cinema) or "light" (education, health, food, kids, nature, daily life).\n'
        '- "saturation": one of ' + ", ".join(_BRIEF_SATURATION) + ".\n"
        '- "typeface": one of ' + ", ".join(_BRIEF_TYPEFACES) + " (serif for history, law, luxury; tech/futuristic for technology; friendly/bold-rounded for kids, food).\n"
        '- "decor": one of ' + ", ".join(_BRIEF_DECOR) + " (an ornament that fits the subject: leaves or mountains for "
        "nature and travel, circuit or grid for technology and engineering, confetti for kids and celebrations, "
        "sunburst for history, energy and culture, blob for food, health and arts, frame or arcs for formal topics).\n"
        '- "background": one of ' + ", ".join(_BRIEF_BACKGROUNDS) + " (flat = calm and plain, spotlight/corner-glow = a soft glow).\n"
        '- "cover": one of ' + ", ".join(_BRIEF_COVERS) + ".\n"
        '- "accent": one of ' + ", ".join(_BRIEF_ACCENTS) + " (contrast = a second colour opposite the main one).\n"
        '- "label": at most 8 Vietnamese words describing the look, for example "Ấm áp như hạt cà phê rang".\n'
        "No markdown, no explanation."
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": "Subject: " + text},
    ]
    try:
        raw_brief = await asyncio.wait_for(
            extractor._request_json_dict(
                messages,
                target_slides=1,
                fast_mode=True,
                compose_mode=False,
                structured_output=None,
                call_purpose="theme_brief",
            ),
            timeout=30,
        )
    except Exception as exc:
        print(f"[theme_brief] failed: {exc}")
        return None
    return clean_theme_brief(raw_brief)
