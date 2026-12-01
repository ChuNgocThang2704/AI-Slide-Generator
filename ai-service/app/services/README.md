# services/ — logic nghiệp vụ của AI service

Mọi việc tạo bài, sửa bài, gọi AI và soát lỗi nằm ở đây. Thư mục này không import FastAPI hay `api/`: route gọi
vào service, không bao giờ ngược lại. Mỗi thư mục con có README mô tả từng file của nó.

## Một yêu cầu tạo bài đi qua đâu

```
POST /api/generate-slide-spec                     api/routes/generation.py   đọc form, kiểm tra gói, dựng task_data
        │
        ▼
tasks/runner.submit_task                          có worker → Redis → worker.py; không có → chạy nền tại chỗ
        │
        ▼
tasks/generation_job.run_slide_spec               cùng một job cho cả hai đường
        │
        ├─ 1. Đọc nguồn            source/     file → văn bản, tài liệu dài: tìm đoạn liên quan (BM25 + BGE-M3)
        ├─ 2. Lập dàn ý và viết    deck/       outline_first: dàn ý đúng số slide → (duyệt dàn ý) → viết cả bài
        │      (điều phối bởi      content/    ContentExtractor, mỗi task một bản)
        │      (gọi AI qua         llm/        Qwen3.5-9B tự host → Gemini)
        ├─ 3. Soát và khoá bài     quality/    các lượt soát theo loại lỗi
        │                          deck/       ground_and_lock, finalize: khoá số slide và thứ tự
        ├─ 4. Bảng, biểu đồ        visuals/    visual_plan chọn hình; tables, charts dựng từ số liệu trong bài
        ├─ 5. Ảnh minh hoạ         images/     hiểu slide → lấy hoặc sinh ảnh → AI chấm ảnh
        └─ 6. Đóng gói             deck/       spec_payload: slide spec JSON cho front-end
        │
        ▼
tasks/queue (Redis)                               trạng thái, tiến độ theo chặng, bản xem trước, kết quả
        ▲
GET /api/status/{task_id}                         api/routes/tasks.py — giao diện hỏi tiến độ

POST /api/revise-outline      → deck/outline_revision                       AI sửa dàn ý đang duyệt
POST /api/revise-slide-spec   → tasks/revision_job → revision/revise_deck     sửa bài theo lời nhắn
POST /api/lecture-script/*    → lecture_script/jobs                             kịch bản thuyết trình (tính năng riêng)
```

## Các thư mục

| Thư mục | Việc |
|---|---|
| `tasks/` | Hàng đợi Redis, thanh tiến độ theo chặng, job tạo bài và sửa bài, chọn chạy ở worker hay tại chỗ |
| `source/` | Đọc file, giới hạn theo gói (`InvalidRequest` → HTTP 400), tìm đoạn liên quan, lấy hình trong PDF |
| `llm/` | Gọi AI có dự phòng và ngắt mạch, đọc JSON do AI trả về, nhật ký lời gọi không chứa nội dung |
| `content/` | `ContentExtractor`: điều phối đọc nguồn → dựng bài; `factory.py` tạo bản riêng cho mỗi task |
| `deck/` | Dàn ý, duyệt dàn ý, chế độ bài giảng hay thuyết trình, khoá cấu trúc, đóng gói slide spec, chọn phong cách mẫu |
| `quality/` | Các lượt soát và sửa: mạch lạc, đúng kiến thức, bám nguồn, kết quả bịa, trùng lặp, độ dài chữ, ghi chú |
| `visuals/` | Chọn loại hình cho slide, dựng bảng và biểu đồ, ảnh kho, dịch chữ trong bảng và biểu đồ |
| `images/` | Toàn bộ quy trình ảnh minh hoạ |
| `revision/` | Đọc ý định của lời nhắn sửa bài và viết lại đúng các slide được nhắc tới |
| `lecture_script/` | Kịch bản thuyết trình cho một bộ slide có sẵn: viết, dịch, xuất Excel, ghi vào PPTX |

## Nên đọc theo thứ tự này

1. `../api/routes/generation.py`: điểm vào của yêu cầu tạo bài.
2. `tasks/runner.py` rồi `tasks/generation_job.py`: các bước của một bài, theo đúng thứ tự.
3. `content/extractor.py` và `deck/outline_first.py`: lập dàn ý rồi viết.
4. `deck/ground_and_lock.py` rồi `deck/finalize.py`: các lượt soát và chốt bài.
5. `quality/deck_review.py` và `quality/deck_coherence.py`: AI soát lỗi.
6. `images/pipeline.py`: quy trình ảnh.

## Quy ước

- Lỗi có quy tắc rõ ràng thì sửa bằng mã; lỗi cần hiểu nội dung thì hỏi AI bằng câu hỏi hẹp, còn quyết định sửa
  slide nào do mã. Sửa theo loại lỗi, không vá riêng cho một đề.
- `ContentExtractor` giữ trạng thái của một bài: luôn tạo bằng `content.factory.new_task_extractor(task_id)`, không
  dùng chung giữa các task.
- Thêm hoặc bỏ một lượt soát: sửa danh sách trong `deck/finalize.py`.
