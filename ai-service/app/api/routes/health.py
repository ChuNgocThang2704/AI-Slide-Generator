"""Endpoint kiểm tra dịch vụ: AI service còn sống không (Docker và máy chủ dùng để kiểm tra tiến trình)."""
from fastapi import APIRouter

from schemas.common import ServiceInfo
from schemas.response import ApiResponse, ok

router = APIRouter(tags=["health"])


@router.get("/", response_model=ApiResponse[ServiceInfo])
async def root():
    """Trang chủ, dùng để kiểm tra dịch vụ còn sống."""
    return ok({"message": "PSlide AI API", "version": "1.0.0"})
