# services/quality/ — soát và sửa chất lượng bài

Mỗi file là một loại lỗi được soát độc lập: mạch lạc cả bài, đúng kiến thức, bám nguồn, kết quả bịa về dự án của
người dùng, slide trùng, chữ quá dài, ghi chú, kỹ thuật (mã, công thức), viết hoa tiêu đề. Nguyên tắc chung: lỗi
có quy tắc rõ thì sửa bằng mã; lỗi cần hiểu nội dung thì hỏi AI bằng câu hỏi hẹp có/không, còn quyết định sửa slide
nào do mã. Thứ tự các lượt soát nằm trong `../deck/finalize.py`.

## Các file

| File | Dùng để làm gì |
|---|---|
| `deck_coherence.py` | AI soát cả mạch bài (trùng ý, lạc đề, thiếu tiền đề, ví dụ chưa đủ) và kiểm tra bài đã đáp ứng từng yêu cầu của người dùng chưa; sửa slide có lỗi. `improve_locked_outline_deck` là lượt dùng cho đường chính: không đổi số slide. |
| `deck_review.py` | Soát độc lập một bài đã hoàn thành: những gì bài nói có đúng không. Phép tính (kể cả phép tính slide đặt ra mà chưa ghi kết quả) được kiểm bằng chương trình chạy thật qua `compute_runner.py`, không bằng lời giải của mô hình. |
| `compute_runner.py` | Chạy đoạn Python ngắn do AI viết để tính kết quả một bài toán, trong môi trường cách ly (chỉ module toán học, tiến trình riêng, giới hạn thời gian, bộ nhớ và không ghi file). Kết quả chạy là kết quả tin cậy cho bước kiểm phép tính. |
| `density.py` | Giữ chữ trên slide đủ ngắn để đọc được: ý quá dài được viết gọn lại, không bao giờ bị cắt cụt. |
| `duplicate_content.py` | Phát hiện các slide trùng nội dung: so khớp chính xác trước, sau đó dùng độ tương đồng vector (mô hình nhúng) để tìm cặp trùng ý; slide đứng sau trong cặp là slide cần sửa. |
| `final_duplicates.py` | Dò và sửa slide trùng ý lần cuối, sau mọi lượt sửa chữ. |
| `foreign_script.py` | Phát hiện và sửa chữ thuộc hệ chữ khác lọt giữa câu (ví dụ chữ Hán). |
| `grounding_policy.py` | Chính sách bám nguồn dùng chung cho lập dàn ý, viết bài và soát lỗi: khi có tài liệu thì tài liệu là căn cứ (giữ nguyên số liệu), khi chỉ có lời nhắn thì được dùng kiến thức nền nhưng không được nói là lấy từ tài liệu. |
| `issues.py` | Định dạng chung của một lỗi chất lượng (slide nào, trường nào, loại lỗi, mức độ) mà cả bộ kiểm tra bằng mã lẫn bộ kiểm tra bằng AI đều trả về, để các lượt sửa đọc cùng một kiểu dữ liệu. |
| `math_text.py` | Đổi công thức LaTeX mà AI lỡ viết ($x^2 - 4ac$, \Delta, \frac{a}{b}) thành chữ và ký hiệu Unicode (x² − 4ac, Δ, a/b), vì slide, trình chiếu và file PPTX đều hiển thị chữ thuần, không dựng công thức. |
| `own_subject.py` | Bài về chính dự án, sản phẩm, nhóm hay lớp của người viết yêu cầu: kết quả chỉ được lấy từ yêu cầu. |
| `pass_telemetry.py` | Đo các lượt soát và sửa bài mà không ghi nội dung: lượt nào chạy, đổi bao nhiêu slide và trường nào, mất bao lâu, bị bỏ qua vì lý do gì. |
| `repair_target.py` | Kiểm bằng nội dung xem bản sửa của AI thuộc slide nào, không tin hẳn vào số thứ tự AI ghi. |
| `slide_text.py` | Lấy chữ hiển thị của slide (bỏ Markdown, thẻ HTML, ký hiệu trang trí) và so khớp chữ không dấu. |
| `source_faithfulness.py` | Kiểm tra sau khi viết xong rằng bài làm từ tài liệu không nói điều tài liệu không có, và sửa các khẳng định đó. |
| `technical.py` | Slide chứa code: nhận diện khối code, kiểm tra, và nhờ AI sửa cho đúng theo nguồn. |
| `text_review.py` | Kiểm tra chất lượng và tinh chỉnh giới hạn cho văn bản slide đã được tạo. |
| `title_case.py` | Viết hoa tiêu đề tiếng Việt theo kiểu tiếng Việt (chỉ chữ đầu câu và tên riêng). |
