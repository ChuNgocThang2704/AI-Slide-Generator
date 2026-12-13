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
| `test_bullet_text_kept.py` | Kiểm tra chữ người dùng hay AI đã viết không bị cắt đuôi hay bỏ vì ngắn. |
| `test_chart_shapes.py` | Kiểm tra biểu đồ dựng từ tài liệu: đúng loại theo hình dạng số liệu, đúng giá trị, nhãn không bị cắt giữa chữ. |
| `test_chosen_mode.py` | Kiểm tra chế độ người dùng chọn trên form (bài giảng hay thuyết trình) được giữ tới hết bài; trước đây một lần cập nhật ngữ cảnh xoá mất lựa chọn và bài giảng thành thuyết trình. |
| `test_chart_rescue.py` | Kiểm tra slide được lên kế hoạch có biểu đồ vẫn nhận được biểu đồ từ AI khi không luật nào đọc được số liệu. |
| `test_chart_source_values.py` | Kiểm tra biểu đồ khi tạo bài chỉ vẽ số có trong lời nhắn hoặc tài liệu (kể cả phần trăm lưu dạng phân số, số có dấu phân cách nghìn); số AI tự đặt làm biểu đồ bị bỏ, còn lúc sửa bài thì không áp quy tắc này. |
| `test_charted_series_bullets.py` | Kiểm tra các ý chỉ là số liệu đã vẽ thành biểu đồ được bỏ khỏi slide, còn ý có giải thích thì giữ lại. |
| `test_compute_by_code.py` | Kiểm tra kết quả tính toán trên slide được kiểm bằng chương trình chạy thật: sửa kết quả sai, bổ sung kết quả bị bỏ trống, và quay về cách giải lại hai lần khi không viết được code Python chạy được. |
| `test_compute_runner.py` | Kiểm tra code tính toán do AI viết chỉ được chạy khi an toàn (chỉ module toán học, không file, không mạng, có giới hạn thời gian) và kết quả là những gì nó thật sự in ra. |
| `test_condense.py` | Kiểm tra đọc tài liệu dài: lượng đọc theo số slide, mục lục cả tài liệu, tóm tắt từng phần giữ dấu trang. |
| `test_config.py` | Kiểm tra cấu hình nằm ở một nơi: chỉ `core/config.py` đọc biến môi trường, và chỉ những khoá đã liệt kê. |
| `test_content_plan.py` | Kiểm tra kế hoạch nội dung cho tài liệu dài: chia số slide theo độ quan trọng, giữ tham chiếu nguồn. |
| `test_cover_quality.py` | Kiểm tra trang bìa: định nghĩa dài thành dòng phụ nêu phạm vi, bìa ngắn giữ nguyên, không bịa dòng phụ. |
| `test_deck_coherence.py` | Kiểm tra lượt soát mạch lạc cả bài: số vòng sửa có giới hạn, sửa nội dung sai vai trò, đáp án bị hẹn "sau". |
| `test_deck_contract.py` | Kiểm tra hợp đồng của một bài: id slide ổn định, khoá cấu trúc, đóng gói spec và soát bản sửa bài. |
| `test_deck_planner.py` | Kiểm tra quy trình lập dàn ý trước rồi viết: khoá đúng số slide, truyền kế hoạch nội dung, sửa số liệu bịa. |
| `test_deck_resize.py` | Kiểm tra thu nhỏ bài chỉ dựng lại phần thân, giữ nguyên bìa và slide kết. |
| `test_deck_review.py` | Kiểm tra lượt soát độc lập cả bài: chỉ đổi đúng câu được trích, giải lại bài toán mà không xem đáp án của slide. |
| `test_docx_reader.py` | Kiểm tra đọc DOCX: công thức Word thành LaTeX, bảng đúng chỗ, tiêu đề và danh sách giữ nguyên. |
| `test_duplicate_content.py` | Kiểm tra phát hiện slide trùng: trùng chính xác, trùng ý theo vector, ngưỡng theo mô hình nhúng, lỗi mô hình. |
| `test_final_duplicates.py` | Kiểm tra lượt tìm slide trùng lần cuối: cặp được AI xác nhận thì viết lại, cặp AI nói khác nhau thì giữ. |
| `test_final_spec_consistency.py` | Kiểm tra bản spec cuối nhất quán: bỏ câu nhắc tới biểu đồ không có, bảng ở slide kết thành câu hỏi và ghi chú. |
| `test_foreign_script.py` | Kiểm tra chữ thuộc hệ chữ khác (ví dụ chữ Hán) lọt giữa câu được phát hiện và sửa. |
| `test_gemini_only_pipeline.py` | Kiểm tra khi chỉ có Gemini (không có máy tự host), bài làm từ tài liệu vẫn đi đúng luồng lập dàn ý rồi viết. |
| `test_generation_context.py` | Kiểm tra ngữ cảnh tạo bài không bị sửa ngầm và không lộ nội dung nguồn khi in ra. |
| `test_generation_workflow.py` | Kiểm tra bước chung trước khi dựng hình: chốt bài rồi khoá cấu trúc. |
| `test_grounding_policy.py` | Kiểm tra chính sách bám nguồn cho bài có tài liệu và bài chỉ có lời nhắn, và việc giảm số slide khi tài liệu ít. |
| `test_image_routing.py` | Kiểm tra chọn ảnh: bỏ ảnh trùng trong bài, mức nhạy cảm theo ngữ nghĩa, phong cách theo bối cảnh và vùng miền. |
| `test_json_latex.py` | Kiểm tra công thức LaTeX không bị hỏng khi đọc JSON do AI trả về. |
| `test_lecture_quality.py` | Kiểm tra chất lượng bài giảng: thứ tự giảng rồi kiểm tra, trang nguồn của slide, bố cục bảng và biểu đồ hợp lệ. |
| `test_lecture_script.py` | Kiểm tra viết kịch bản giảng: lời nói không còn ký hiệu định dạng, cảnh mở đầu, thời lượng theo tốc độ nói, xuất Excel. |
| `test_lecture_script_pptx.py` | Kiểm tra ghi kịch bản giảng vào phần ghi chú của chính bộ slide gốc. |
| `test_llm_flag.py` | Kiểm tra đọc câu trả lời có/không mà mô hình viết ở nhiều dạng. |
| `test_llm_health.py` | Kiểm tra cơ chế ngắt mạch: chỉ lỗi kết nối mới tạm bỏ máy tự host, trả lời chậm hay lỗi thì không. |
| `test_llm_primary_timeout.py` | Kiểm tra lời gọi tới máy AI tự host chờ đúng `LLM_PRIMARY_TIMEOUT_SEC` trong cấu hình, không phải 120 giây cứng trong code. |
| `test_llm_telemetry.py` | Kiểm tra nhật ký lời gọi AI chỉ có thông tin mô tả, không có nội dung, và có giới hạn kích thước. |
| `test_math_text.py` | Kiểm tra đổi công thức LaTeX sang ký hiệu Unicode trong chữ, còn code thì giữ nguyên (chuỗi `
` trong code không thành dấu ≠). |
| `test_long_document_planning.py` | Kiểm tra lập dàn ý có một lần thử lại: lần đầu lỗi thì Gemini lập và viết lại, Gemini cũng lỗi thì báo lỗi. |
| `test_outline_closing.py` | Kiểm tra slide kết của dàn ý: bài giảng luôn kết bằng tổng kết, không dạy nội dung mới. |
| `test_outline_message.py` | Kiểm tra tin nhắn kèm dàn ý: giới hạn của nguồn lấy từ dấu hiệu đo được, AI lỗi thì không có tin nhắn. |
| `test_outline_review.py` | Kiểm tra duyệt dàn ý: giữ vai trò slide khi người dùng sửa, giữ tiêu đề đã duyệt, dàn ý phải có bìa và slide kết. |
| `test_outline_revision.py` | Kiểm tra AI sửa dàn ý: dàn ý mới được lưu để viết bài, câu trả lời hỏng được trả lại sửa một lần, vượt hạn mức thì từ chối và giữ dàn ý cũ, giới hạn số lần sửa (tính cả lần thất bại), không thêm hay bớt slide mà yêu cầu không nhắc tới. |
| `test_outline_schema.py` | Kiểm tra lược đồ ép cấu trúc: đúng số slide, giới hạn ý theo vai trò. |
| `test_own_subject.py` | Kiểm tra chặn kết quả bịa trong bài về chính dự án của người dùng; chủ đề chung không bị đụng tới. |
| `test_pdf_bracket_pieces.py` | Kiểm tra mảnh ngoặc lớn của ma trận trong PDF bị bỏ khỏi văn bản trích ra. |
| `test_plan_catalog.py` | Kiểm tra hạn mức theo gói đọc từ subscription-service, có số dự phòng trong config. |
| `test_plan_limits.py` | Kiểm tra giới hạn theo gói và đọc số slide từ lời nhắn; yêu cầu vượt giới hạn hay quá chung chung bị từ chối. |
| `test_presentation_mode.py` | Kiểm tra phân loại bài giảng hay thuyết trình: Qwen chắc chắn thì dùng, không chắc thì hỏi Gemini, không rõ thì trung tính. |
| `test_preview.py` | Kiểm tra bản xem trước (dàn ý, bản nháp): giữ tiêu đề và vài ý ngắn, chỉ đi kèm trạng thái khi đang xử lý. |
| `test_primary_host.py` | Kiểm tra gọi máy tự host: tắt chế độ suy nghĩ, chuyển dự phòng khi lỗi, bỏ qua máy không với tới được. |
| `test_provider_fallback.py` | Kiểm tra thứ tự gọi AI: máy tự host trước, không trả lời thì Gemini; ảnh trong tin nhắn đến Gemini dưới dạng ảnh thật. |
| `test_quality_issues.py` | Kiểm tra định dạng chung của lỗi chất lượng: chuẩn hoá lỗi kiểu cũ, từ chối dữ liệu sai, sửa đúng trường. |
| `test_quality_pass_report.py` | Kiểm tra công cụ tổng hợp nhật ký lượt soát bỏ qua các dòng không liên quan hoặc sai định dạng. |
| `test_quality_pass_telemetry.py` | Kiểm tra đo các lượt soát ghi được trường bị đổi mà không ghi nội dung, và lý do bỏ qua lượt. |
| `test_reference_lookup.py` | Kiểm tra tra Wikipedia cho bài không kèm tài liệu. |
| `test_request_isolation.py` | Kiểm tra mỗi task có ContentExtractor riêng, không lẫn trạng thái giữa các bài chạy cùng lúc. |
| `test_request_reading.py` | Kiểm tra AI đọc yêu cầu (ngôn ngữ, lời nhờ hay tài liệu) và cách đoán dự phòng khi AI không trả lời. |
| `test_review_pass_scope.py` | Kiểm tra lượt soát chỉ sửa đúng phần được giao: không xoá bảng, biểu đồ, tiêu đề. |
| `test_revision_chart_request.py` | Kiểm tra lời nhắn sửa bài xin thêm biểu đồ hay bảng: slide đó không bị thao tác "làm lại ảnh" đi kèm ghi đè thành ảnh. |
| `test_revision_intent.py` | Kiểm tra đọc ý định sửa bài: trường hợp lệ, dữ liệu rác, vị trí slide mới, dịch chữ trong bảng và biểu đồ. |
| `test_revision_planner.py` | Kiểm tra lập kế hoạch sửa bài: slide đang mở là ngữ cảnh chứ không bắt buộc là slide bị sửa. |
| `test_revision_reading.py` | Kiểm tra lời nhắn sửa bài chỉ do AI đọc; khi AI lỗi thì không đoán từ từ khoá. |
| `test_revision_rules.py` | Kiểm tra các quy tắc dùng khi sửa bài: đọc trường slide từ form, đọc số liệu biểu đồ, không gộp hay mất slide. |
| `test_role_contracts.py` | Kiểm tra slide đúng vai trò: ví dụ thiếu kết quả và bài tập thiếu dữ kiện được sửa, đáp án ghi vào ghi chú. |
| `test_role_contract_recheck.py` | Kiểm tra lượt kiểm vai trò cuối chỉ hỏi lại câu "hứa kết quả, ghi chú mâu thuẫn" cho slide bước ghi chú đã đổi, còn slide bài tập, câu hỏi vẫn được kiểm đáp án như cũ. |
| `test_role_fields.py` | Kiểm tra trường bắt buộc theo vai trò slide: slide ví dụ phải có kết quả, slide câu hỏi hoặc luyện tập phải có đáp án; code nêu slide thiếu, hỏi bổ sung riêng slide đó, rồi đưa kết quả lên slide và đáp án vào ghi chú (không lặp lại khi đã có). |
| `test_routes.py` | Kiểm tra lớp HTTP: route nhận các đối tượng dùng chung qua dependency của FastAPI và chỉ giao việc cho service. |
| `test_slide_count_quote.py` | Kiểm tra số slide chỉ được nhận khi yêu cầu nói rõ đó là số slide ("3 cửa hàng" không phải 3 slide). |
| `test_slide_density.py` | Kiểm tra viết gọn ý quá dài: chỉ ý dài bị chọn, bản viết lại phải giữ nhãn và không thêm số liệu. |
| `test_slide_symbols.py` | Kiểm tra ký hiệu toán học, logic và mã chương trình không bị mất khi làm sạch chữ AI viết trên slide. |
| `test_slide_tables_single_row.py` | Kiểm tra bảng chỉ có một dòng bị bỏ, slide giữ gạch đầu dòng. |
| `test_source_data_sets.py` | Kiểm tra bộ số trong nguồn được đọc ra dù câu không nói "biểu đồ" (cùng dòng hay mỗi mục một dòng, số âm, phần trăm cùng một thang), biểu đồ cặp "nhãn: số" không trộn % với số thường, và một bộ số chỉ vẽ một lần (kể cả khi đảo thứ tự hay chỉ là một phần). |
| `test_source_faithfulness.py` | Kiểm tra lượt bám nguồn: sửa khẳng định không có trong tài liệu, tối đa hai vòng, sửa riêng slide bị sót. |
| `test_source_retrieval.py` | Kiểm tra tìm đoạn tài liệu: chia phần cho DOCX, trích đều cả tài liệu, dùng chung một mô hình nhúng, BM25. |
| `test_source_visuals.py` | Kiểm tra lấy hình trong tài liệu PDF theo trang và chú thích, kể cả chú thích khác ngôn ngữ. |
| `test_speaker_notes.py` | Kiểm tra độ dài ghi chú: slide có đáp án được viết dài hơn để không cắt mất đáp án. |
| `test_speaker_notes_quality.py` | Kiểm tra phát hiện ghi chú yếu (quá ngắn, còn chỗ trống chưa điền) và soát chúng theo lô. |
| `test_stock_photo_judging.py` | Kiểm tra chọn ảnh kho: ảnh đạt đầu tiên theo thứ tự tìm kiếm thắng, các ảnh được chấm song song. |
| `test_table_bullets.py` | Kiểm tra bảng không lặp lại các ý đã ghi trên slide, và hai bảng không lặp nhau. |
| `test_table_repair_numbers.py` | Kiểm tra bảng được AI sửa lại sau khi bị loại không được điền số mà slide, bảng gốc hay lời nhắn không có (ô ví dụ như "10 / 0" không tính là số liệu). |
| `test_task_progress.py` | Kiểm tra thanh tiến độ theo chặng: tăng theo từng lời gọi AI, không lùi, không vượt quá cuối chặng. |
| `test_technical_quality.py` | Kiểm tra làm sạch nội dung kỹ thuật: mã Python không có dấu chấm câu thừa, phát hiện hàm viết dở. |
| `test_title_case.py` | Kiểm tra viết hoa tiêu đề tiếng Việt kiểu câu, giữ từ viết tắt, tên riêng và chữ hoa sau dấu hai chấm. |
| `test_translation_bullets.py` | Kiểm tra dịch bài: mỗi ý được dịch đúng chỗ, sai số lượng thì giữ nguyên slide. |
| `test_visual_data_review.py` | Kiểm tra soát số liệu của bảng và biểu đồ: bỏ bảng không khớp chủ đề slide, bỏ hình trùng. |
| `test_vlm_judge_primary.py` | Kiểm tra bước chấm ảnh gọi được máy tự host (Qwen); trước đây lời gọi truyền sai tham số nên luôn lỗi và chỉ Gemini chấm được. |
| `test_worker.py` | Kiểm tra worker chạy nhiều bài cùng lúc (tối đa WORKER_CONCURRENCY) và làm xong các bài đang chạy khi dừng. |
