# services/visuals/ — bảng, biểu đồ và hình ngoài ảnh minh hoạ

AI chọn hình cho từng slide (`visual_plan.py`: không có, ảnh, bảng hay biểu đồ). Bảng và biểu đồ chỉ dựng từ số
liệu có trong bài (`tables.py`, `charts.py`) và được soát lại cho khớp chủ đề slide (`data_review.py`). Ảnh kho
lấy từ Pexels và Wikimedia (`stock_photos.py`); khi dịch bài, chữ trong bảng và biểu đồ được dịch theo
(`translate.py`).

## Các file

| File | Dùng để làm gì |
|---|---|
| `charts.py` | Xây dựng các đặc tả biểu đồ có thể chỉnh sửa cho các slide chứa nhiều số liệu. Khi tạo bài mới, mọi giá trị của biểu đồ phải có trong lời nhắn hoặc tài liệu của người dùng (`chart_values_in_source`); biểu đồ có số do AI tự đặt bị bỏ. Phần trăm được lưu dạng phân số (0,45) với `is_percent: true`; giao diện hiển thị thành 45%. |
| `data_review.py` | Đánh giá được hỗ trợ bởi Gemini cho các đặc tả biểu đồ/bảng trước khi kết xuất hoặc trả về. |
| `stock_photos.py` | Tải hình ảnh tham chiếu/kho ảnh làm phương án dự phòng khi FLUX thất bại. |
| `tables.py` | Normalize và build table specs cho slide (PPTX + JSON spec). |
| `translate.py` | Dịch chữ trong bảng và biểu đồ khi cả bài được dịch sang ngôn ngữ khác. |
| `visual_plan.py` | Chọn hình cho từng slide (không có, ảnh, biểu đồ hay bảng) bằng AI, có cách chọn dự phòng khi AI lỗi; kèm bố cục chia cột cho slide có hình. |
