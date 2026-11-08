# app/ — mã nguồn của AI service

Ba lớp, phụ thuộc theo một chiều `routes → services`:

```
HTTP request
   │
   ▼
routes/            đọc form, kiểm tra đầu vào, trả JSON          (không có logic nghiệp vụ)
   │  nhận đối tượng dùng chung qua Depends (dependencies.py)
   ▼
services/          tạo bài, sửa bài, gọi AI, soát lỗi            (không import FastAPI, không import routes)
   │
   ▼
services/tasks/    hàng đợi Redis + job chạy nền                 (API và worker.py chạy cùng một job)
```

## Dependency injection

`dependencies.py` tạo các đối tượng dùng chung (hàng đợi Redis, bộ đọc file) **một lần** khi ứng dụng khởi động
(`lifespan` trong `main.py`) và cất trong `app.state.services`. Route khai báo thứ mình cần bằng kiểu viết tắt:

```python
@router.get("/status/{task_id}")
async def get_status(task_id: str, queue: QueueDep):          # QueueDep = Annotated[RedisQueue, Depends(get_queue)]
    return await queue.get_task_status(task_id)
```

Test thay bất kỳ phần nào bằng `app.dependency_overrides[get_queue] = lambda: FakeQueue()` (xem
`tests/test_routes.py`). `ContentExtractor` không dùng chung vì giữ trạng thái của một bài: route nhận
`ExtractorFactoryDep`, một hàm tạo extractor mới cho mỗi task. `worker.py` không chạy FastAPI nhưng tạo các đối
tượng dùng chung bằng cùng hàm `build_app_services`.

## Lỗi

- Lỗi đầu vào do service phát hiện (vượt giới hạn gói, yêu cầu quá chung chung) là `InvalidRequest`
  (`services/source/plan_limits.py`); `main.py` đổi thành HTTP 400 kèm `detail`.
- Lỗi khác trong lúc xử lý request trả 500 kèm `detail`. Lỗi trong job nền không làm sập gì: job ghi trạng thái
  `error` cho task, giao diện đọc ở `/api/status/{task_id}`.

## Thêm một endpoint mới

1. Viết logic trong `services/<nhóm>/` (hàm thường, nhận đối tượng cần dùng làm tham số).
2. Tạo hoặc mở file trong `routes/`, khai báo tham số bằng `QueueDep`, `FileProcessorDep`, `ExtractorFactoryDep`.
3. Việc lâu (gọi AI nhiều lần) thì dựng `task_data` và giao cho `services.tasks.runner.submit_task`, thêm job vào
   `services/tasks/runner.py`.
4. Router mới thì thêm vào `ALL_ROUTERS` trong `routes/__init__.py`.

## Các file ở thư mục này

| File | Dùng để làm gì |
|---|---|
| `config.py` | Cấu hình cho ứng dụng |
| `dependencies.py` | Dependency injection của AI service theo cách của FastAPI. |
| `main.py` | Điểm vào của AI service (FastAPI). |
| `worker.py` | Tiến trình worker: lấy task tạo bài và sửa bài từ hàng đợi Redis rồi chạy chúng. |
