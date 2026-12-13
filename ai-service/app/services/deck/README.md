# services/deck/ — cấu trúc và vòng đời của một bài

Từ dàn ý đến bài đã khoá và đóng gói: lập dàn ý đúng số slide (`outline_first.py`), duyệt dàn ý
(`outline_review.py`), bám nguồn rồi khoá cấu trúc (`ground_and_lock.py`, `finalize.py`), đóng gói thành slide spec
JSON (`spec_payload.py`). Sau khi khoá, không bước nào được thêm, bớt hay đổi thứ tự slide.

## Các file

| File | Dùng để làm gì |
|---|---|
| `cover_quality.py` | Giữ trang bìa đúng là trang bìa sau khi các lượt soát lỗi cuối đã sửa câu chữ: tiêu đề ngắn gọn, dòng phụ nêu phạm vi bài thay vì một định nghĩa dài. |
| `finalize.py` | Chốt bài trước khi dựng bảng, biểu đồ và ảnh. |
| `generation_context.py` | Ngữ cảnh của một yêu cầu tạo bài (nguồn, lời dặn, chế độ, ngôn ngữ) được truyền rõ ràng qua các bước sinh slide, thay cho các thuộc tính rải rác trên ContentExtractor. |
| `ground_and_lock.py` | Bước chung trước khi dựng bảng, biểu đồ, ảnh: đối chiếu nguồn, chốt bài, khoá cấu trúc. |
| `lecture_mode.py` | Phần riêng của bài giảng: gợi ý lập dàn ý theo vai trò sư phạm, đánh dấu trang nguồn của từng slide, và chia tài liệu không có số trang (DOCX) thành các phần để tìm kiếm và trích đều cả tài liệu. |
| `outline_first.py` | Luồng chính tạo bài: AI lập dàn ý trước, khoá dàn ý, rồi mới viết nội dung từng slide. Slide ví dụ phải trả kèm kết quả (`result`), slide câu hỏi và luyện tập phải trả kèm đáp án (`answers`); code kiểm, hỏi bổ sung slide còn thiếu, rồi đưa kết quả lên slide và đáp án vào ghi chú (bật tắt bằng `ROLE_FIELDS_ENABLE`). |
| `outline_message.py` | Tin nhắn của AI gửi kèm dàn ý: mạch của bài, giới hạn của tài liệu nguồn, vài yêu cầu sửa gợi ý. |
| `outline_review.py` | Duyệt dàn ý trước khi viết bài. |
| `outline_revision.py` | AI sửa dàn ý đang duyệt theo yêu cầu của người dùng ("thêm hai slide bài tập", "bỏ phần lịch sử"): giữ bìa ở đầu và slide kết ở cuối, không tự thêm lại slide người dùng đã xoá, không tự cắt slide khi vượt hạn mức của gói (báo lỗi và giữ dàn ý cũ), mỗi dàn ý chỉ được nhờ AI sửa một số lần giới hạn. |
| `outline_schema.py` | Lược đồ JSON ép cấu trúc bài ngay lúc mô hình sinh chữ (đúng số slide, giới hạn ý theo vai trò). |
| `presentation_mode.py` | Phân loại bài là bài giảng (lecture) hay thuyết trình (presentation), và khoá lựa chọn đó để các bước sau không tự đổi. |
| `preview.py` | Bản xem trước của bài đang sinh: dàn ý rồi bản nháp, để giao diện hiện mờ trong lúc chờ bản cuối. |
| `spec_payload.py` | Đóng gói kết quả của một bài thành "slide spec" JSON mà front-end và Document Service đọc, và làm ngược lại. |
| `theme_brief.py` | AI chọn phong cách cho mẫu slide (màu chủ đạo, sáng hay tối, kiểu chữ, hoạ tiết) từ chủ đề của bài. |
| `theme_palette.py` | Tên kiểu giao diện (preset) gửi kèm kết quả. |
| `writing_style.py` | Quy định cách viết chữ trên slide (ngắn, rõ, không văn nói), được nối vào quy tắc ngôn ngữ đầu ra của các lời nhắn gửi AI khi viết bài. |
