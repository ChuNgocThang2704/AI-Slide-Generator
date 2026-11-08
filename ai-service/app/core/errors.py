"""Lỗi nghiệp vụ dùng chung, không phụ thuộc HTTP; main.py đổi chúng thành mã HTTP tương ứng."""


class InvalidRequest(ValueError):
    """Yêu cầu tạo hoặc sửa bài không hợp lệ (vượt giới hạn gói, yêu cầu quá chung chung...).

    Không phụ thuộc HTTP: main.py đổi lỗi này thành phản hồi 400 với `detail` là câu báo cho người dùng.
    """

    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail
