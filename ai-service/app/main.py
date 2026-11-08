"""Điểm vào của AI service (FastAPI).

Dựng ứng dụng: tạo các đối tượng dùng chung một lần khi khởi động (dependencies.py) để route nhận qua Depends,
gắn các nhóm endpoint trong routes/, mở thư mục outputs để front-end tải ảnh đã tạo, và đổi lỗi nghiệp vụ
(yêu cầu không hợp lệ) thành phản hồi HTTP 400. Việc viết bài chạy ở worker.py; không có worker thì chạy ở nền
trong chính tiến trình này (services/tasks/runner.py).
"""
import sys
from contextlib import asynccontextmanager
# Configure console encoding to UTF-8 to prevent charmap/UnicodeEncodeError on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from dependencies import build_app_services
from routes import ALL_ROUTERS
from services.source.plan_limits import InvalidRequest


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Tạo các đối tượng dùng chung (hàng đợi Redis, bộ đọc file) một lần khi ứng dụng bắt đầu chạy."""
    if getattr(app.state, "services", None) is None:
        app.state.services = build_app_services()
    yield


async def _invalid_request(_request: Request, error: InvalidRequest) -> JSONResponse:
    """Yêu cầu không hợp lệ (vượt giới hạn gói, quá chung chung...) trả 400 với câu báo cho người dùng."""
    return JSONResponse(status_code=400, content={"detail": error.detail})


async def _unexpected_error(_request: Request, error: Exception) -> JSONResponse:
    """Lỗi ngoài dự kiến trả 500 kèm nội dung lỗi, như các route vẫn trả trước đây (Document Service đọc `detail`)."""
    return JSONResponse(status_code=500, content={"detail": str(error)})



def create_app() -> FastAPI:
    """Dựng ứng dụng FastAPI: CORS, thư mục outputs (ảnh đã tạo), các nhóm endpoint và cách trả lỗi."""
    app = FastAPI(title="LecGen AI API", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    base_dir = Path(__file__).resolve().parent.parent
    output_dir = base_dir / "outputs"
    output_dir.mkdir(exist_ok=True)

    app.mount("/outputs", StaticFiles(directory=str(output_dir)), name="outputs")

    for router in ALL_ROUTERS:
        app.include_router(router)
    app.add_exception_handler(InvalidRequest, _invalid_request)
    app.add_exception_handler(Exception, _unexpected_error)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
