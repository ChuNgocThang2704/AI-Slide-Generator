"""Endpoint chọn phong cách mẫu slide: AI đọc chủ đề của bài và đề xuất màu, kiểu chữ, hoạ tiết."""
from typing import Annotated

from fastapi import APIRouter, Depends

from api.deps import ExtractorFactoryDep
from core.errors import AppError, ErrorCode
from schemas.response import ApiResponse, ok
from schemas.theme import ThemeBriefRequest, ThemeBriefResult
from services.deck.theme_brief import plan_theme_brief

router = APIRouter(prefix="/api", tags=["theme"])


@router.post("/theme-brief", response_model=ApiResponse[ThemeBriefResult], response_model_exclude_none=True)
async def theme_brief(
    new_extractor: ExtractorFactoryDep,
    form: Annotated[ThemeBriefRequest, Depends(ThemeBriefRequest.as_form)],
):
    """AI chọn phong cách (màu, sáng hay tối, kiểu chữ, hoạ tiết) cho mẫu slide từ chủ đề của bài."""
    text = (form.subject or "").strip()[:1500]
    if len(text) < 3:
        raise AppError(ErrorCode.MISSING_FIELD, "Hãy nhập chủ đề của bài.")
    brief = await plan_theme_brief(new_extractor("theme-brief"), text)
    return ok({"ok": True, "brief": brief} if brief else {"ok": False})
