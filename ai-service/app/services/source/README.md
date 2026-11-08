# services/source/ — tài liệu nguồn và giới hạn đầu vào

Đọc file tải lên thành văn bản (`file_processor.py`), kiểm tra giới hạn của gói và độ rõ của yêu cầu
(`plan_limits.py`, lỗi đầu vào là `InvalidRequest` → HTTP 400), tìm đoạn liên quan trong tài liệu dài
(`retrieval.py`), lấy hình có sẵn trong PDF (`figures.py`).

## Các file

| File | Dùng để làm gì |
|---|---|
| `content_plan.py` | Định dạng kế hoạch nội dung theo cấp (phần, mục, số slide dành cho mỗi phần) dùng khi lập dàn ý từ tài liệu dài, không phụ thuộc mô hình hay nhà cung cấp AI nào. |
| `figures.py` | Lấy hình và bảng có sẵn trong file PDF của giảng viên rồi ghép vào slide phù hợp nhất (AI so khớp), để ưu tiên hình thật hơn hình do AI vẽ. |
| `file_processor.py` | Xử lý file: docx, pdf, txt |
| `plan_limits.py` | Giới hạn theo gói (Free, Pro, Ultra): số ký tự, số slide, số ảnh. Kiểm tra yêu cầu đầu vào và cắt bớt khi vượt. |
| `retrieval.py` | Tìm đoạn tài liệu liên quan cho từng slide trong tài liệu dài: kết hợp BM25 (từ khoá) với vector của mô hình nhúng đa ngôn ngữ BGE-M3, gộp bằng RRF. |
