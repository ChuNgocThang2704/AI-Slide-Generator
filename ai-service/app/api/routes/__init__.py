"""Các nhóm endpoint HTTP của AI service; main.py gắn tất cả vào ứng dụng theo thứ tự trong ALL_ROUTERS."""
from api.routes.generation import router as generation_router
from api.routes.health import router as health_router
from api.routes.lecture_script import router as lecture_script_router
from api.routes.revision import router as revision_router
from api.routes.tasks import router as tasks_router
from api.routes.theme import router as theme_router

ALL_ROUTERS = [
    health_router,
    generation_router,
    revision_router,
    tasks_router,
    theme_router,
    lecture_script_router,
]
