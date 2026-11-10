"""Dependency injection của AI service theo cách của FastAPI.

Các đối tượng dùng chung cho mọi request (hàng đợi Redis, bộ đọc file tải lên) được tạo một lần khi ứng dụng khởi
động (lifespan trong main.py), cất trong `app.state.services`, và route nhận chúng qua `Depends`, không qua biến
toàn cục. Nhờ vậy test có thể thay bất kỳ phần nào bằng `app.dependency_overrides`.

ContentExtractor thì không dùng chung: nó giữ trạng thái của một bài, nên route nhận một hàm tạo extractor mới
cho mỗi task (TaskExtractorFactory).

worker.py không chạy FastAPI nhưng dựng các đối tượng dùng chung bằng cùng hàm build_app_services.
"""
from dataclasses import dataclass
from typing import Annotated, Callable, Optional

from fastapi import Depends, Request

from services.content.extractor import ContentExtractor
from services.content.factory import new_task_extractor
from services.source.file_processor import FileProcessor
from services.tasks.queue import RedisQueue


@dataclass
class AppServices:
    """Các đối tượng dùng chung của một tiến trình (API hoặc worker)."""

    queue: RedisQueue
    file_processor: FileProcessor


def build_app_services(queue: Optional[RedisQueue] = None) -> AppServices:
    """Tạo các đối tượng dùng chung; truyền `queue` để dùng một hàng đợi có sẵn (worker, test)."""
    return AppServices(queue=queue or RedisQueue(), file_processor=FileProcessor())


def get_services(request: Request) -> AppServices:
    """Các đối tượng dùng chung đã tạo lúc khởi động (main.py, lifespan)."""
    return request.app.state.services


def get_queue(services: Annotated[AppServices, Depends(get_services)]) -> RedisQueue:
    """Hàng đợi task: lưu task, trạng thái, tiến độ và kết quả."""
    return services.queue


def get_file_processor(services: Annotated[AppServices, Depends(get_services)]) -> FileProcessor:
    """Bộ đọc file tải lên (PDF, DOCX, TXT) thành văn bản."""
    return services.file_processor


TaskExtractorFactory = Callable[[str], ContentExtractor]


def get_extractor_factory() -> TaskExtractorFactory:
    """Hàm tạo ContentExtractor mới cho mỗi task (không dùng chung giữa các bài)."""
    return new_task_extractor


# Kiểu viết tắt cho tham số của route: `queue: QueueDep` thay cho `queue: RedisQueue = Depends(get_queue)`.
QueueDep = Annotated[RedisQueue, Depends(get_queue)]
FileProcessorDep = Annotated[FileProcessor, Depends(get_file_processor)]
ExtractorFactoryDep = Annotated[TaskExtractorFactory, Depends(get_extractor_factory)]
