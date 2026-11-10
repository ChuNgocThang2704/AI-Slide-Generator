# services/revision/ — sửa bài theo lời nhắn

AI đọc lời nhắn thành ý định có cấu trúc (`intent.py`: slide nào, thêm hay xoá, số slide mới, dịch sang ngôn ngữ
nào), `revise_deck.py` viết lại đúng các slide đó và giữ nguyên phần còn lại, `rules.py` là các quy tắc phụ (đọc
trường slide của form, số liệu biểu đồ). Chạy trong job `../tasks/revision_job.py`.

## Các file

| File | Dùng để làm gì |
|---|---|
| `intent.py` | Ý nghĩa có cấu trúc của một lời nhắn sửa bài, do bộ lập kế hoạch sửa bài (AI) đọc ra. |
| `revise_deck.py` | Sửa một bài đã hoàn thành theo lời nhắn của người dùng. |
| `rules.py` | Công cụ nhỏ cho việc sửa bài. Việc hiểu lời nhắn (slide nào, thêm hay xoá, đổi hình gì, dịch sang đâu) do AI làm ở revision/intent.py; ở đây không đoán ý bằng từ khoá, chỉ có: - đọc các trường slide mà form gửi lên thẳng; - cắt phần lời nhắn nói riêng về một slide (để làm mô tả ảnh); - đổi loại biểu đồ trong đặc tả và đổi slide nội bộ sang dòng của kết quả JSON. |
