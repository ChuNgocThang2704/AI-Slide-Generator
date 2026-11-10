"""Model Pydantic của dữ liệu đi vào và đi ra các endpoint (request, response).

Request gửi dạng form (multipart) như Document Service (Java) đang gửi: mỗi model request có `as_form` đọc từng ô
form rồi dựng model, route nhận model qua `Depends(Model.as_form)`. Response khai báo bằng `response_model`, nên
trang /docs mô tả đúng từng endpoint trả gì.
"""
