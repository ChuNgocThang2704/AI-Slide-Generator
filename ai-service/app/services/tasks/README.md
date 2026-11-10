# services/tasks/ — task chạy nền

Tạo hay sửa một bài mất vài phút nên chạy ở nền. Route dựng `task_data` rồi gọi `runner.submit_task`:

```
submit_task ──có worker──> queue.add_task  ──Redis──> worker.py ──> runner.run_task ──> job
            └─không có worker─> queue.save_task + BackgroundTasks ──> runner.run_task ──> job
```

Cả hai đường chạy cùng một job, nên không còn hai bản quy trình khác nhau. Job ghi tiến độ theo chặng
(`progress.py`), bản xem trước và kết quả vào hàng đợi (`queue.py`); giao diện hỏi `/api/status/{task_id}`.

## Các file

| File | Dùng để làm gì |
|---|---|
| `generation_job.py` | Job tạo bài: chạy một task "generate_slide_spec" từ đầu đến cuối. |
| `progress.py` | Tiến độ của một task sinh bài, chia theo chặng. |
| `queue.py` | Hàng đợi task trên Redis: lưu task, trạng thái, tiến độ, bản xem trước và cờ huỷ của từng bài. |
| `revision_job.py` | Job sửa bài: chạy một task "revise_slide_spec" (sửa một bài đã hoàn thành theo lời nhắn). |
| `runner.py` | Chạy một task trong hàng đợi: đọc dữ liệu task, chọn job theo `action` rồi giao cho job đó. |
