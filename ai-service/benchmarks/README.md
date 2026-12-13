# benchmarks/ — đo chất lượng AI sinh slide

Công cụ chạy ngoài hệ thống để đo chất lượng bài, không chạy trong API hay worker.

- `cases.json`: bộ đề cố định (lời nhắn, tài liệu, yêu cầu riêng). Không chứa khoá API.
- `evaluate.py`: chấm một bài đã sinh theo đề, không gọi AI.
- `run_live_case.py`: gửi một đề tới AI service đang chạy (tắt tạo ảnh) và lưu bài kết quả; có gọi AI, tốn hạn mức.
- `evaluate_review.py` + `review_defects.json`: đo lượt soát lỗi kiến thức (`services/quality/deck_review.py`) trên
  các lỗi được cài sẵn. Chỉ chỉnh tiêu chí trên bộ `dev`; bộ `heldout` dùng để đo trung thực.
- `summarize_quality_passes.py`: tổng hợp nhật ký các lượt soát thành bảng số liệu.

```powershell
.\.venv\Scripts\python.exe benchmarks/evaluate.py vi_short_topic outputs\benchmark\vi_short_topic.json
python benchmarks/run_live_case.py vi_short_topic --base-url http://127.0.0.1:8000
python benchmarks/evaluate_review.py --set heldout --runs 1 --out result.json
```

Bài sinh ra được lưu dưới `~/pslide-benchmark`. Nếu bài đã sinh xong mà lưu lỗi, lấy lại bằng `--task-id TASK_ID`
mà không gọi AI lần nữa.

## Các file

| File | Dùng để làm gì |
|---|---|
| `evaluate.py` | Chấm một bài đã sinh theo bộ đề trong cases.json; không gọi AI. |
| `evaluate_review.py` | Đo services/quality/deck_review.py tìm được lỗi thật đến đâu và có để yên phần viết đúng không. |
| `provider_smoke.py` | Kiểm tra kết nối tới Gemini bằng một lời gọi một token, không in khoá hay nội dung. |
| `run_live_case.py` | Chạy một đề trong bộ đề (có phiên bản) trên AI API đang chạy, tắt tạo ảnh, và lưu bài kết quả để chấm. |
| `web_cases.json` | Bộ đề chạy qua web thật: 13 đề nhiều loại (bài giảng có và không có tài liệu, code, công thức, báo cáo, sản phẩm, đề xuất, tiếng Anh). |
| `run_web_cases.py` | Chạy bộ đề web qua API thật (đăng nhập bằng biến môi trường PSLIDE_API_BASE, PSLIDE_EMAIL, PSLIDE_PASSWORD) và lưu từng bài. |
| `score_web_decks.py` | Chấm các bài web chỉ bằng code: số slide, ngôn ngữ, chủ đề, slide mỏng/dày, ý lặp, ý chép bảng, thiếu code/câu hỏi/biểu đồ, chữ hỏng, phép tính sai; so với một lần chạy trước. |
| `summarize_quality_passes.py` | Tổng hợp các sự kiện JSON `[quality_pass]` (không chứa nội dung) trong nhật ký ứng dụng thành bảng số liệu. |
