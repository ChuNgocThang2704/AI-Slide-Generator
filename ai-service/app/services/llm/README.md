# services/llm/ — gọi mô hình ngôn ngữ

Mọi lời gọi AI trong hệ thống đi qua `client.py`: thử Qwen3.5-9B tự host (vLLM) trước, lỗi thì sang thẳng Gemini.
Chỉ lỗi kết nối mới làm máy tự host bị tạm bỏ qua (`health.py` phân biệt loại lỗi). Tin nhắn có ảnh được gửi cho
cả hai nơi dưới dạng ảnh thật. Câu trả lời JSON được đọc và sửa
lỗi nhỏ bằng `json_utils.py`; mỗi lời gọi được ghi nhật ký không chứa nội dung (`telemetry.py`).

## Các file

| File | Dùng để làm gì |
|---|---|
| `client.py` | Lớp gọi mô hình ngôn ngữ dùng chung cho mọi bước: thử Qwen3.5-9B tự host (vLLM) trước, lỗi thì sang Gemini. |
| `health.py` | Phân biệt lỗi "không nối được tới máy AI" với lỗi của riêng một lời gọi, để chỉ tạm bỏ qua máy khi máy thật sự vắng mặt (máy GPU chưa thuê hoặc đã tắt). |
| `json_utils.py` | Các hàm hỗ trợ phân tích và sửa lỗi JSON từ phản hồi của LLM. |
| `telemetry.py` | Ghi nhật ký các lời gọi AI với chi phí thấp và không chứa nội dung. |
| `vertex_auth.py` | Lấy token truy cập Google Vertex AI từ file service-account.json (chỉ dùng khi bật GCP_VERTEX_AI_ENABLE). |
