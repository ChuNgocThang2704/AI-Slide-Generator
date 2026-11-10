# tests/ — kiểm thử tự động

Chạy từ thư mục `ai-service`:

```bash
.venv/Scripts/python -m pytest tests -q          # Windows
.venv/bin/python -m pytest tests -q              # Linux
```

Test không gọi AI thật hay Redis thật: lời gọi AI được thay bằng hàm giả trả câu trả lời cố định, hàng đợi dùng
bản trong bộ nhớ. Route được kiểm bằng `TestClient` với `app.dependency_overrides` (xem `test_routes.py`).
Mỗi file kiểm một phần của hệ thống; khi sửa một lỗi, thêm test mô tả loại lỗi đó (không mô tả một đề cụ thể).

## Các file

| File | Dùng để làm gì |
|---|---|
| `test_ai_first_quality.py` | Kiểm tra các quyết định do AI đưa ra trước (số slide, ý định vẽ hình, chuẩn hoá bài) và luật từ khoá chỉ là dự phòng. |
| `test_benchmark_runner.py` | Kiểm tra công cụ chạy bộ đề gửi đúng dữ liệu (lời nhắn dạng form, tài liệu tải lên dạng file UTF-8). |
| `test_chart_rescue.py` | Kiểm tra slide được lên kế hoạch có biểu đồ vẫn nhận được biểu đồ từ AI khi không luật nào đọc được số liệu. |
| `test_charted_series_bullets.py` | Kiểm tra các ý chỉ là số liệu đã vẽ thành biểu đồ được bỏ khỏi slide, còn ý có giải thích thì giữ lại. |
| `test_content_plan.py` | Kiểm tra kế hoạch nội dung cho tài liệu dài: chia số slide theo độ quan trọng, giữ tham chiếu nguồn. |
| `test_cover_quality.py` | Kiểm tra trang bìa: định nghĩa dài thành dòng phụ nêu phạm vi, bìa ngắn giữ nguyên, không bịa dòng phụ. |
| `test_deck_coherence.py` | Kiểm tra lượt soát mạch lạc cả bài: số vòng sửa có giới hạn, sửa nội dung sai vai trò, đáp án bị hẹn "sau". |
| `test_deck_contract.py` | Kiểm tra hợp đồng của một bài: id slide ổn định, khoá cấu trúc, đóng gói spec và soát bản sửa bài. |
| `test_deck_planner.py` | Kiểm tra quy trình lập dàn ý trước rồi viết: khoá đúng số slide, truyền kế hoạch nội dung, sửa số liệu bịa. |
| `test_deck_resize.py` | Kiểm tra thu nhỏ bài chỉ dựng lại phần thân, giữ nguyên bìa và slide kết. |
| `test_deck_review.py` | Kiểm tra lượt soát độc lập cả bài: chỉ đổi đúng câu được trích, giải lại bài toán mà không xem đáp án của slide. |
| `test_design_profile.py` | Kiểm tra ý đồ thiết kế chỉ áp lên bài đã khoá cấu trúc và có id slide ổn định. |
| `test_duplicate_content.py` | Kiểm tra phát hiện slide trùng: trùng chính xác, trùng ý theo vector, ngưỡng theo mô hình nhúng, lỗi mô hình. |
| `test_final_duplicates.py` | Kiểm tra lượt tìm slide trùng lần cuối: cặp được AI xác nhận thì viết lại, cặp AI nói khác nhau thì giữ. |
| `test_final_spec_consistency.py` | Kiểm tra bản spec cuối nhất quán: bỏ câu nhắc tới biểu đồ không có, bảng ở slide kết thành câu hỏi và ghi chú. |
| `test_gemini_only_pipeline.py` | Kiểm tra khi chỉ có Gemini (không có máy tự host), bài làm từ tài liệu vẫn đi đúng luồng lập dàn ý rồi viết. |
| `test_generation_context.py` | Kiểm tra ngữ cảnh tạo bài không bị sửa ngầm và không lộ nội dung nguồn khi in ra. |
| `test_generation_workflow.py` | Kiểm tra thứ tự các bước: dàn ý đã khoá thì bỏ bước bám nguồn, bài theo quy trình cũ thì bám nguồn trước khi chốt. |
| `test_grounding_policy.py` | Kiểm tra chính sách bám nguồn cho bài có tài liệu và bài chỉ có lời nhắn, và việc giảm số slide khi tài liệu ít. |
| `test_image_routing.py` | Kiểm tra chọn ảnh: bỏ ảnh trùng trong bài, mức nhạy cảm theo ngữ nghĩa, phong cách theo bối cảnh và vùng miền. |
| `test_json_latex.py` | Kiểm tra công thức LaTeX không bị hỏng khi đọc JSON do AI trả về. |
| `test_lecture_quality.py` | Kiểm tra chất lượng bài giảng: thứ tự giảng rồi kiểm tra, trang nguồn của slide, bố cục bảng và biểu đồ hợp lệ. |
| `test_lecture_script.py` | Kiểm tra viết kịch bản giảng: lời nói không còn ký hiệu định dạng, cảnh mở đầu, thời lượng theo tốc độ nói, xuất Excel. |
| `test_lecture_script_pptx.py` | Kiểm tra ghi kịch bản giảng vào phần ghi chú của chính bộ slide gốc. |
| `test_llm_health.py` | Kiểm tra cơ chế ngắt mạch: chỉ lỗi kết nối mới tạm bỏ máy tự host, trả lời chậm hay lỗi thì không. |
| `test_llm_telemetry.py` | Kiểm tra nhật ký lời gọi AI chỉ có thông tin mô tả, không có nội dung, và có giới hạn kích thước. |
| `test_long_document_planning.py` | Kiểm tra lập dàn ý có một lần thử lại: lần đầu lỗi thì Gemini lập và viết lại, Gemini cũng lỗi thì báo lỗi. |
| `test_outline_review.py` | Kiểm tra duyệt dàn ý: giữ vai trò slide khi người dùng sửa, giữ tiêu đề đã duyệt, dàn ý phải có bìa và slide kết. |
| `test_own_subject.py` | Kiểm tra chặn kết quả bịa trong bài về chính dự án của người dùng; chủ đề chung không bị đụng tới. |
| `test_plan_limits.py` | Kiểm tra giới hạn theo gói và đọc số slide từ lời nhắn; yêu cầu vượt giới hạn hay quá chung chung bị từ chối. |
| `test_presentation_mode.py` | Kiểm tra phân loại bài giảng hay thuyết trình: Qwen chắc chắn thì dùng, không chắc thì hỏi Gemini, không rõ thì trung tính. |
| `test_preview.py` | Kiểm tra bản xem trước (dàn ý, bản nháp): giữ tiêu đề và vài ý ngắn, chỉ đi kèm trạng thái khi đang xử lý. |
| `test_primary_host.py` | Kiểm tra gọi máy tự host: tắt chế độ suy nghĩ, chuyển dự phòng khi lỗi, bỏ qua máy không với tới được. |
| `test_provider_fallback.py` | Kiểm tra thứ tự gọi AI: máy tự host trước, không trả lời thì Gemini; ảnh trong tin nhắn đến Gemini dưới dạng ảnh thật. |
| `test_quality_issues.py` | Kiểm tra định dạng chung của lỗi chất lượng: chuẩn hoá lỗi kiểu cũ, từ chối dữ liệu sai, sửa đúng trường. |
| `test_quality_pass_report.py` | Kiểm tra công cụ tổng hợp nhật ký lượt soát bỏ qua các dòng không liên quan hoặc sai định dạng. |
| `test_quality_pass_telemetry.py` | Kiểm tra đo các lượt soát ghi được trường bị đổi mà không ghi nội dung, và lý do bỏ qua lượt. |
| `test_request_isolation.py` | Kiểm tra mỗi task có ContentExtractor riêng, không lẫn trạng thái giữa các bài chạy cùng lúc. |
| `test_revision_intent.py` | Kiểm tra đọc ý định sửa bài: trường hợp lệ, dữ liệu rác, vị trí slide mới, dịch chữ trong bảng và biểu đồ. |
| `test_revision_planner.py` | Kiểm tra lập kế hoạch sửa bài: slide đang mở là ngữ cảnh chứ không bắt buộc là slide bị sửa. |
| `test_revision_reading.py` | Kiểm tra lời nhắn sửa bài chỉ do AI đọc; khi AI lỗi thì không đoán từ từ khoá. |
| `test_revision_rules.py` | Kiểm tra các quy tắc dùng khi sửa bài: đọc trường slide từ form, đọc số liệu biểu đồ, không gộp hay mất slide. |
| `test_role_contracts.py` | Kiểm tra slide đúng vai trò: ví dụ thiếu kết quả và bài tập thiếu dữ kiện được sửa, đáp án ghi vào ghi chú. |
| `test_routes.py` | Kiểm tra lớp HTTP: route nhận các đối tượng dùng chung qua dependency của FastAPI và chỉ giao việc cho service. |
| `test_slide_density.py` | Kiểm tra viết gọn ý quá dài: chỉ ý dài bị chọn, bản viết lại phải giữ nhãn và không thêm số liệu. |
| `test_slide_symbols.py` | Kiểm tra ký hiệu toán học, logic và mã chương trình không bị mất khi làm sạch chữ AI viết trên slide. |
| `test_source_faithfulness.py` | Kiểm tra lượt bám nguồn: sửa khẳng định không có trong tài liệu, tối đa hai vòng, sửa riêng slide bị sót. |
| `test_source_retrieval.py` | Kiểm tra tìm đoạn tài liệu: chia phần cho DOCX/TXT, trích đều cả tài liệu, dùng chung một mô hình nhúng, BM25. |
| `test_source_visuals.py` | Kiểm tra lấy hình trong tài liệu PDF theo trang và chú thích, kể cả chú thích khác ngôn ngữ. |
| `test_speaker_notes.py` | Kiểm tra độ dài ghi chú: slide có đáp án được viết dài hơn để không cắt mất đáp án. |
| `test_speaker_notes_quality.py` | Kiểm tra phát hiện ghi chú yếu (quá ngắn, còn chỗ trống chưa điền) và soát chúng theo lô. |
| `test_stock_photo_judging.py` | Kiểm tra chọn ảnh kho: ảnh đạt đầu tiên theo thứ tự tìm kiếm thắng, các ảnh được chấm song song. |
| `test_table_bullets.py` | Kiểm tra bảng không lặp lại các ý đã ghi trên slide, và hai bảng không lặp nhau. |
| `test_task_progress.py` | Kiểm tra thanh tiến độ theo chặng: tăng theo từng lời gọi AI, không lùi, không vượt quá cuối chặng. |
| `test_technical_quality.py` | Kiểm tra làm sạch nội dung kỹ thuật: mã Python không có dấu chấm câu thừa, phát hiện hàm viết dở. |
| `test_title_case.py` | Kiểm tra viết hoa tiêu đề tiếng Việt kiểu câu, giữ từ viết tắt, tên riêng và chữ hoa sau dấu hai chấm. |
| `test_translation_bullets.py` | Kiểm tra dịch bài: mỗi ý được dịch đúng chỗ, sai số lượng thì giữ nguyên slide. |
| `test_visual_data_review.py` | Kiểm tra soát số liệu của bảng và biểu đồ: bỏ bảng không khớp chủ đề slide, bỏ hình trùng. |
| `test_worker.py` | Kiểm tra worker chạy nhiều bài cùng lúc (tối đa WORKER_CONCURRENCY) và làm xong các bài đang chạy khi dừng. |
