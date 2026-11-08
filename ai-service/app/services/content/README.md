# services/content/ — điều phối việc biến nguồn thành bài

`ContentExtractor` (trong `extractor.py`) là lớp trung tâm: đọc văn bản nguồn, chọn luồng xử lý, gọi AI lập dàn ý
và viết slide. Luồng chính là lập dàn ý trước (`../deck/outline_first.py`); `slide_pipeline.py` và
`slide_normalizer.py` là luồng dự phòng cũ, chỉ chạy khi bước lập dàn ý lỗi.

Mỗi task phải có `ContentExtractor` riêng vì nó giữ trạng thái của bài đang làm: luôn tạo bằng
`factory.new_task_extractor(task_id)`. Việc gọi AI nằm ở `../llm/`.

## Các file

| File | Dùng để làm gì |
|---|---|
| `chunking.py` | Các hàm bổ trợ để phân mảnh (chunking), tóm tắt (summarization) và xử lý ở giai đoạn gộp (reduce-stage). |
| `errors.py` | Các ngoại lệ dùng chung cho quá trình trích xuất nội dung. |
| `extractor.py` | Trích xuất và cấu trúc hóa nội dung sử dụng LLM |
| `factory.py` | Tạo ContentExtractor cho từng bài. |
| `image_extraction.py` | Trích xuất bối cảnh ảnh / ngữ nghĩa / biểu đồ / bảng biểu từ slide. |
| `input_processing.py` | Chuẩn hóa dữ liệu đầu vào và các hàm hỗ trợ cấu trúc dự phòng (fallback). |
| `prompts.py` | Các mẫu prompt và schema JSON có cấu trúc phục vụ cho việc trích xuất nội dung. |
| `slide_normalizer.py` | Làm sạch, chuẩn hóa và cân bằng danh sách bullet của slide deck. |
| `slide_pipeline.py` | Luồng dự phòng cũ của ContentExtractor: mở rộng ý, nhóm ý, viết, rồi tinh chỉnh từng bước bằng nhiều lần gọi AI nhỏ. Luồng chính (deck/outline_first.py: lập dàn ý rồi viết) không đi qua đây; file này chủ yếu chạy khi bước lập dàn ý lỗi. |
