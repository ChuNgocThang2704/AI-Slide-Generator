# services/images/ — ảnh minh hoạ

Trước tiên cả bài được ghép với hình có sẵn trong tài liệu nguồn (`services/source/figures.py`); slide đã nhận hình
tài liệu thì không cần làm ảnh. Quy trình cho mỗi slide còn lại (`pipeline.py`): AI hiểu nội dung slide
(`semantics.py`) → viết mô tả ảnh (`prompts.py`) → lấy ảnh theo thứ tự: FLUX tự host, Imagen 4 qua Gemini API, ảnh kho
Pexels/Wikimedia (`providers.py`) → AI chấm ảnh về độ liên quan, lỗi hình, phong cách (`validation.py`). Gói Free chỉ
dùng ảnh kho; chủ đề cần ảnh thật (lịch sử, bản đồ, người thật...) thử ảnh kho trước FLUX.

Bước ảnh kho: ảnh kho qua AI chấm; không có thì ảnh đã chấm khá nhất (không lỗi nặng, liên quan từ 0,30); không có
nữa thì tìm thêm tối đa 3 ảnh theo từ khoá tiếng Anh của slide và 2 ảnh theo từ khoá chung của lĩnh vực, AI chấm cùng
lúc rồi lấy ảnh điểm cao nhất mà vẫn liên quan từ 0,30. Không ảnh nào đủ liên quan thì slide để chữ: ảnh lạc đề (nhà
thờ cho slide khởi nghĩa Hà Nội 1945) là nói sai về slide.

## Các file

| File | Dùng để làm gì |
|---|---|
| `pipeline.py` | Quy trình ảnh minh hoạ. Chọn slide nào cần ảnh (theo kế hoạch hình và điểm ưu tiên), nhờ AI hiểu nội dung slide (semantics.py), viết prompt (prompts.py), tạo ảnh qua các nhà cung cấp theo thứ tự dự phòng (providers.py), rồi kiểm tra ảnh (validation.py). Ảnh không đạt thì thử nguồn khác: ảnh stock hoặc hình có sẵn trong tài liệu. |
| `prompts.py` | Viết prompt tạo ảnh từ cách AI hiểu slide (semantics.py): cảnh cần vẽ, phong cách chung của cả bài, và các điều cấm như chữ hay biểu đồ trong ảnh. |
| `providers.py` | Gọi từng nơi tạo ảnh (máy FLUX tự host, cổng AI, Imagen/Vertex). Chọn nơi nào và khi nào chuyển sang nơi khác do pipeline.py quyết định. |
| `semantics.py` | AI đọc từng slide để hiểu ảnh cần minh hoạ gì: loại nội dung, cảnh, độ nhạy cảm, vùng và thời kỳ, tâm trạng. Kết quả (semantic) quyết định prompt, phong cách và cách kiểm tra ảnh; code ở đây không đoán nghĩa bằng từ khoá. |
| `validation.py` | Kiểm tra ảnh đã tạo: số đo của ảnh (độ tương phản, mảng trắng hoặc đen, đối xứng), điểm CLIP nếu có, và AI nhìn ảnh để chấm có đúng slide không, có chữ lạ hay méo hình không. |
