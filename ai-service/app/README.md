# app/ — mã nguồn của AI service

Cấu trúc theo kiểu một dự án FastAPI thông thường. Phụ thuộc đi một chiều: `api → schemas, services → core`.

```
app/
├── main.py            dựng ứng dụng: gắn route, tạo đối tượng dùng chung lúc khởi động, đổi lỗi thành mã HTTP
├── worker.py          tiến trình worker: lấy task từ Redis và chạy job (không chạy FastAPI)
├── core/              cấu hình (config.py) và lỗi nghiệp vụ dùng chung (errors.py)
├── api/
│   ├── deps.py        dependency injection: hàng đợi, bộ đọc file, hàm tạo extractor cho mỗi task
│   └── routes/        các endpoint: đọc request, gọi service, trả response; không có logic nghiệp vụ
├── schemas/           model Pydantic của request và response (trang /docs đọc từ đây)
└── services/          toàn bộ nghiệp vụ: tạo bài, sửa bài, gọi AI, soát lỗi, ảnh, task nền
```

AI service không có cơ sở dữ liệu (chỉ có hàng đợi Redis, nằm ở `services/tasks/queue.py`), nên không có các thư
mục `models/` hay `crud/` của dự án FastAPI có database.

## Một request đi qua đâu

```
POST /api/generate-slide-spec (form)
   │
   ▼
api/routes/generation.py    GenerateSlideSpecRequest.as_form đọc form thành schema; nhận hàng đợi qua Depends
   │                        kiểm tra gói (services/source/plan_limits.py), dựng task_data
   ▼
services/tasks/runner.py    có worker thì đẩy vào Redis, không thì chạy nền tại chỗ (cùng một job)
   │
   ▼
services/tasks/generation_job.py   các bước tạo bài
   │
   ▼
response TaskAccepted (schemas/common.py); giao diện hỏi GET /api/status/{task_id} → TaskStatus
```

## Dependency injection

`api/deps.py` tạo các đối tượng dùng chung **một lần** khi ứng dụng khởi động (`lifespan` trong `main.py`) và cất
trong `app.state.services`. Route khai báo thứ mình cần bằng kiểu viết tắt:

```python
@router.get("/status/{task_id}", response_model=TaskStatus, response_model_exclude_unset=True)
async def get_status(task_id: str, queue: QueueDep):        # QueueDep = Annotated[RedisQueue, Depends(get_queue)]
    return await queue.get_task_status(task_id)
```

Request dạng form cũng đi qua `Depends`: `form: Annotated[GenerateSlideSpecRequest, Depends(GenerateSlideSpecRequest.as_form)]`.
Test thay bất kỳ phần nào bằng `app.dependency_overrides[get_queue] = lambda: FakeQueue()` (xem `tests/test_routes.py`).

Trong `services/`, đối tượng được truyền vào qua tham số hoặc hàm khởi tạo, vì `Depends` chỉ chạy trong hàm xử lý
request và worker không chạy FastAPI. `ContentExtractor` không dùng chung (nó giữ trạng thái của một bài): mỗi task
tạo bản riêng bằng `services/content/factory.py`.

## Lỗi

- Lỗi đầu vào do service phát hiện (vượt giới hạn gói, yêu cầu quá chung chung) là `InvalidRequest` (`core/errors.py`);
  `main.py` đổi thành HTTP 400 kèm `detail`.
- Lỗi khác trong lúc xử lý request trả 500 kèm `detail`. Lỗi trong job nền không làm sập gì: job ghi trạng thái
  `error` cho task.

## Thêm một endpoint mới

1. Viết logic trong `services/<nhóm>/` (hàm thường, nhận đối tượng cần dùng làm tham số).
2. Khai báo request và response trong `schemas/` (request dạng form thì thêm `as_form`).
3. Tạo hoặc mở file trong `api/routes/`, khai báo `response_model`, nhận đối tượng dùng chung bằng `QueueDep`,
   `FileProcessorDep`, `ExtractorFactoryDep`.
4. Việc lâu thì dựng `task_data` và giao cho `services.tasks.runner.submit_task`, thêm job vào `services/tasks/runner.py`.
5. Router mới thì thêm vào `ALL_ROUTERS` trong `api/routes/__init__.py`.

## Các file ở thư mục này

| File | Dùng để làm gì |
|---|---|
| `main.py` | Điểm vào của AI service (FastAPI). |
| `worker.py` | Tiến trình worker: lấy task tạo bài và sửa bài từ hàng đợi Redis rồi chạy chúng. |
| `.env.example` | Mẫu file `.env` duy nhất của AI service: khoá bí mật, địa chỉ máy chủ mô hình và tên model. Chép thành `.env` rồi điền. |
