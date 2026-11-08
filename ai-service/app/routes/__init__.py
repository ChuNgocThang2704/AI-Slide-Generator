"""Các nhóm endpoint HTTP của AI service; main.py gắn tất cả vào ứng dụng theo thứ tự trong ALL_ROUTERS."""
from routes.generation import router as generation_router
from routes.health import router as health_router
from routes.lecture_script import router as lecture_script_router
from routes.revision import router as revision_router
from routes.tasks import router as tasks_router
from routes.theme import router as theme_router

ALL_ROUTERS = [
    health_router,
    generation_router,
    revision_router,
    tasks_router,
    theme_router,
    lecture_script_router,
]
