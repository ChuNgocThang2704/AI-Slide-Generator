"""Endpoint chọn phong cách mẫu slide: AI đọc chủ đề của bài và đề xuất màu, kiểu chữ, hoạ tiết."""
from fastapi import APIRouter, Form, HTTPException

from api.deps import ExtractorFactoryDep
from schemas.theme import ThemeBriefResult
from services.deck.theme_brief import plan_theme_brief

router = APIRouter(prefix="/api", tags=["theme"])


@router.post("/theme-brief", response_model=ThemeBriefResult, response_model_exclude_none=True)
async def theme_brief(new_extractor: ExtractorFactoryDep, subject: str = Form(...)):
    """AI chọn phong cách (màu, sáng hay tối, kiểu chữ, hoạ tiết) cho mẫu slide từ chủ đề của bài."""
    text = (subject or "").strip()[:1500]
    if len(text) < 3:
        raise HTTPException(status_code=400, detail="subject is required")
    brief = await plan_theme_brief(new_extractor("theme-brief"), text)
    return {"ok": True, "brief": brief} if brief else {"ok": False}
