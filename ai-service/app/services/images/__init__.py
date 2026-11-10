"""Ảnh minh hoạ cho slide: chọn chủ đề, lấy từ tài liệu hoặc kho ảnh, sinh bằng AI và chấm ảnh."""

async def build_image_paths_for_slides(*args, **kwargs):
    """Cửa vào của quy trình ảnh. Nạp pipeline.py khi gọi để việc import gói này không kéo theo cả quy trình."""
    from .pipeline import build_image_paths_for_slides as _impl
    return await _impl(*args, **kwargs)

__all__ = ['build_image_paths_for_slides']
