# services/lecture_script/ — kịch bản giảng

Tính năng riêng, không đi qua quy trình tạo bài: giảng viên tải lên một bộ slide có sẵn (PPTX hoặc PDF), AI viết
lời thoại cho từng slide, có thể viết lại theo lời nhắn, dịch làm phụ đề, xuất Excel cho đội quay video hoặc ghi
thẳng vào phần ghi chú của file PPTX. Route ở `../../api/routes/lecture_script.py`; việc chạy nền ở `jobs.py`.

## Các file

| File | Dùng để làm gì |
|---|---|
| `jobs.py` | Job nền của tính năng kịch bản giảng: viết (hoặc viết lại) kịch bản cho một bộ slide, và dịch lời thoại. |
| `pptx_export.py` | Ghi kịch bản giảng vào phần ghi chú (speaker notes) của chính bộ slide gốc. |
| `writer.py` | Lecture script ("kịch bản dựng") for an uploaded slide deck. |
| `xlsx_export.py` | Xuất kịch bản giảng thành bảng Excel mà đội quay video làm việc theo. |
