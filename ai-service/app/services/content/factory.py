"""Tạo ContentExtractor cho từng bài.

ContentExtractor giữ trạng thái của bài đang làm (ngôn ngữ, chế độ bài giảng hay thuyết trình, tiến độ, dàn ý
đã duyệt), nên mỗi task phải có một bản riêng: dùng chung một bản cho hai bài chạy cùng lúc sẽ làm lẫn trạng thái.
"""
from core.config import GEMINI_MODEL
from services.content.extractor import ContentExtractor


def new_task_extractor(task_id: str = "") -> ContentExtractor:
    """Tạo ContentExtractor mới cho một task; `task_id` được gắn vào nhật ký các lời gọi AI của task đó."""
    extractor = ContentExtractor(model_name=GEMINI_MODEL)
    extractor._telemetry_task_id = str(task_id or "")
    return extractor
