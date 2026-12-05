# services/lecture_script/ — kịch bản thuyết trình

Tính năng riêng, không đi qua quy trình tạo bài: người dùng tải lên một bộ slide có sẵn (PPTX hoặc PDF), AI nhận ra
đó là bài giảng hay bài thuyết trình rồi viết lời thoại cho từng slide theo giọng phù hợp, có thể viết lại theo lời
nhắn, dịch, xuất Excel hoặc ghi thẳng vào phần ghi chú của file PPTX. Route ở `../../api/routes/lecture_script.py`; việc chạy nền ở `jobs.py`.

## Các file

| File | Dùng để làm gì |
|---|---|
| `jobs.py` | Job nền của tính năng kịch bản thuyết trình: viết (hoặc viết lại) kịch bản cho một bộ slide, và dịch lời thoại. |
| `pptx_export.py` | Ghi kịch bản thuyết trình vào phần ghi chú (speaker notes) của chính bộ slide gốc. |
| `writer.py` | Speaking script for an uploaded slide deck. |
| `xlsx_export.py` | Xuất kịch bản thuyết trình thành bảng Excel. |
