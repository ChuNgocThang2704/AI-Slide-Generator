# api/ — lớp HTTP

| Mục | Dùng để làm gì |
|---|---|
| `deps.py` | Dependency injection: tạo các đối tượng dùng chung một lần lúc khởi động (`build_app_services`) và đưa cho route qua `Depends` (`QueueDep`, `FileProcessorDep`, `ExtractorFactoryDep`). Worker dựng các đối tượng này bằng cùng hàm. |
| `routes/` | Các endpoint, mỗi file một nhóm (xem `routes/README.md`). |

Route chỉ đọc request (qua schema trong `../schemas/`), gọi service và trả response; không chứa logic nghiệp vụ.
