"""Request và response của việc chọn phong cách mẫu slide (/api/theme-brief)."""
from typing import List, Optional

from fastapi import Form
from pydantic import BaseModel


class ThemeBriefRequest(BaseModel):
    """Chủ đề của bài, để AI chọn phong cách mẫu slide."""

    subject: str

    @classmethod
    def as_form(cls, subject: str = Form(...)) -> "ThemeBriefRequest":
        """Đọc các ô form của request."""
        return cls(subject=subject)


class ThemeBrief(BaseModel):
    """Phong cách AI chọn cho mẫu slide; front-end (utils/generatedTheme.js) dựng mẫu từ đây."""

    hue: int                 # màu chủ đạo trên vòng màu, 0-359
    mood: str                # dark hoặc light
    saturation: str
    typeface: str
    decor: str               # hoạ tiết
    background: str
    cover: str               # bố cục trang bìa
    accent: str
    label: str               # vài chữ tiếng Việt mô tả phong cách
    motifs: List[str] = []   # hình trang trí AI chọn (front-end utils/decorMotifs.js)
    wash: str = ''           # hình vẽ lớn, mờ ở góc
    placement: str = ''      # vị trí các hình nhỏ
    density: str = ''
    scale: str = ''


class ThemeBriefResult(BaseModel):
    """`ok=false` (không có `brief`) khi AI không trả lời được; front-end khi đó dùng mẫu theo từ khoá."""

    ok: bool
    brief: Optional[ThemeBrief] = None
