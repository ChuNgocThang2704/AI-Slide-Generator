# services/content/ — điều phối việc biến nguồn thành bài

`ContentExtractor` (trong `extractor.py`) là lớp trung tâm: đọc văn bản nguồn, đoán chế độ, rồi gọi AI lập dàn ý
và viết slide (`../deck/outline_first.py`). Nếu AI trả dàn ý hoặc bài sai khuôn đến mức sửa vẫn không được, Gemini lập
và viết lại một lần (`_write_outline_first`); vẫn lỗi thì task báo lỗi. Không còn luồng tạo bài thứ hai.

Mỗi task phải có `ContentExtractor` riêng vì nó giữ trạng thái của bài đang làm: luôn tạo bằng
`factory.new_task_extractor(task_id)`. Việc gọi AI nằm ở `../llm/`.

## Các file

| File | Dùng để làm gì |
|---|---|
| `chunking.py` | Các hàm bổ trợ để phân mảnh (chunking), tóm tắt (summarization) và xử lý ở giai đoạn gộp (reduce-stage). |
| `extractor.py` | Trích xuất và cấu trúc hóa nội dung sử dụng LLM |
| `factory.py` | Tạo ContentExtractor cho từng bài. |
| `image_extraction.py` | Trích xuất bối cảnh ảnh / ngữ nghĩa / biểu đồ / bảng biểu từ slide. |
| `input_processing.py` | Chuẩn hóa dữ liệu đầu vào và các hàm hỗ trợ cấu trúc dự phòng (fallback). |
| `prompts.py` | Các mẫu prompt và schema JSON có cấu trúc phục vụ cho việc trích xuất nội dung. |
| `request_reading.py` | AI đọc yêu cầu: ngôn ngữ của bài, lời nhờ hay tài liệu, xin mấy slide, chỗ nào cấm biểu đồ. |
| `slide_normalizer.py` | Làm sạch, chuẩn hóa và cân bằng danh sách bullet của slide deck. |
| `slide_edits.py` | Các lời gọi AI sửa những slide đã có, dùng chung cho sửa bài và chốt bài. |
