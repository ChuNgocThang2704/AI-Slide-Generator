# Báo cáo kiểm tra và sửa Admin Dashboard

Ngày kiểm tra: 2026-10-13  
Phạm vi: quản lý thành viên, dashboard hoạt động/project, dashboard doanh thu và trạng thái thanh toán.

## Kết luận

- FE trước đây hiển thị trực tiếp mã số trạng thái user. Đã map đúng: `0 Mới tạo`, `1 Đã xác thực`, `2 Hoạt động`, `3 Dừng sử dụng`.
- Nhãn gói cước trong bảng thành viên trước đây suy ra từ role nên hầu hết bị hiển thị là Free. Đã lấy theo subscription đang có hiệu lực (`FREE`, `PRO`, `ULTRA`); gói đã hủy nhưng chưa hết hạn vẫn giữ đúng quyền lợi hiện tại.
- Bảng thành viên đã hiển thị `lastLoginAt` theo định dạng ngày giờ Việt Nam; tài khoản chưa từng đăng nhập hiển thị `Chưa đăng nhập`.
- Chỉ số "Slide AI đã tạo" được xác định là số lượng `Project`: một project được tính là một slide/bài trình chiếu; không đếm page và không phân loại cách tạo.
- API trước đây loại gần như toàn bộ ngày `endDate` vì chuyển ngày kết thúc thành `00:00:00`. Đã đổi sang khoảng nửa mở `[startDate, endDate + 1 ngày)`.
- Kỳ trước trước đây là toàn bộ dữ liệu trước `startDate`. Đã đổi thành một khoảng có độ dài bằng đúng khoảng đang chọn.
- Bộ lọc dashboard mặc định gửi khoảng từ ngày đầu tháng hiện tại đến hôm nay. Biểu đồ xu hướng chỉ trình bày 10 ngày gần nhất trong khoảng đã lọc bằng area chart responsive, có trục và tooltip; không kéo ngang toàn bộ tháng.
- Statistic-service trước đây nuốt lỗi document-service và trả số 0 giả. Đã đổi sang trả lỗi để FE thông báo service không khả dụng.
- Môi trường đang chạy trả `OutOfMemoryError: Metaspace` từ document-service. Cấu hình local đã tăng giới hạn metaspace từ 128 MB lên 256 MB; chưa deploy theo yêu cầu.
- Doanh thu trước đây cộng đồng thời `priceVnd` và `priceUsd` của cùng một subscription. Đã lưu snapshot `paymentProvider`, `paymentAmount`, `paymentCurrency`, `paymentStatus`, `paidAt` và chỉ cộng số tiền của giao dịch `SUCCESS` theo đúng currency.
- Trạng thái giao dịch trước đây dùng nhầm trạng thái subscription (`ACTIVE`, `EXPIRED`, ...). Đã tách trạng thái thanh toán (`PENDING`, `SUCCESS`, `CANCELLED`, `FAILED`).

## Lưu ý dữ liệu cũ

Các bản ghi cũ không có provider/currency/số tiền đã thanh toán, vì vậy không thể xác định chính xác là PayOS/VND hay Stripe/USD. Bản sửa không tự suy đoán và không cộng các bản ghi đó vào doanh thu. Dashboard trả thêm `unclassified_payment_records` và FE hiện cảnh báo số giao dịch cũ chưa phân loại. Muốn đưa các giao dịch cũ vào doanh thu cần đối soát với PayOS/Stripe rồi backfill các cột mới.

Hibernate đang dùng `ddl-auto: update`, nên khi service khởi động lại local sẽ tự thêm các cột mới vào bảng `user_subscriptions`.

## Kết quả xác minh

| Hạng mục | Lệnh | Kết quả |
|---|---|---|
| FE production build | `cd front-end; npm run build` | PASS |
| document-service compile | `cd back-end/document-service; mvn.cmd -DskipTests compile` | PASS |
| subscription-service compile | `cd back-end/subscription-service; mvn.cmd -DskipTests compile` | PASS |
| statistic-service compile | `cd back-end/statistic-service; mvn.cmd -DskipTests compile` | PASS |
| user-service compile | `cd back-end/user-service; mvn.cmd -DskipTests compile` | PASS |
| Statistic unit tests | `cd back-end/statistic-service; mvn.cmd -Dtest=StatisticServiceTest test` | PASS — 3/3 |

Unit tests kiểm tra:

1. Project được dùng làm số slide và dữ liệu của toàn bộ `endDate` được bao gồm.
2. Lỗi document-service không còn bị biến thành dashboard toàn số 0.
3. Dashboard doanh thu gửi khoảng ngày kết thúc dạng exclusive (`2026-10-13` thành `2026-10-14T00:00:00Z`).

## Cách nhận biết pass/fail

- Maven: pass khi cuối log có `BUILD SUCCESS`, `Failures: 0`, `Errors: 0`; fail khi có `BUILD FAILURE`, failure hoặc error lớn hơn 0.
- FE: pass khi Vite kết thúc bằng `built in ...`; fail khi tiến trình trả mã khác 0 hoặc có lỗi compile.
- API sau khi chạy local: nếu document-service lỗi, API dashboard phải trả lỗi rõ ràng và FE hiện toast; không được hiển thị số 0 như dữ liệu thật.

Không có thao tác deploy nào được thực hiện.
