"""Bảng được AI sửa lại sau khi bị loại không được đưa vào con số mà slide, bảng gốc hay lời nhắn không có."""

import asyncio

from services.visuals.data_review import _numbers_in, _repair_rejected_table

CANDIDATE = {
    "title": "Phân tích thứ tự thực thi",
    "slide_text": "Phân tích thứ tự thực thi\nP1=24ms, P2=3ms, P3=3ms, cùng đến tại t=0\nFCFS: P1 chạy 0-24, P2 24-27, P3 27-30",
    "spec": {"title": "So sánh", "headers": ["Thuật toán", "Thứ tự", "Thời gian chờ trung bình (ms)"],
             "rows": [["FCFS", "P1, P2, P3", ""], ["SJF", "P2, P3, P1", ""]]},
}


class Repairer:
    def __init__(self, rows):
        self.rows = rows

    async def extract_table_spec(self, _payload):
        return {"title": "So sánh", "headers": ["Thuật toán", "Thứ tự", "Thời gian chờ trung bình (ms)"], "rows": self.rows}


def test_a_repair_that_fills_cells_with_made_up_numbers_is_dropped():
    made_up = Repairer([["FCFS", "P1, P2, P3", "10"], ["SJF", "P2, P3, P1", "4"]])
    assert asyncio.run(_repair_rejected_table(made_up, CANDIDATE, {"reason": "empty cell"}, "")) is None


def test_a_repair_that_only_reuses_numbers_from_the_slide_is_kept():
    grounded = Repairer([["FCFS", "P1, P2, P3", "24"], ["SJF", "P2, P3, P1", "3"]])
    repaired = asyncio.run(_repair_rejected_table(grounded, CANDIDATE, {"reason": "empty cell"}, ""))
    assert repaired and repaired["rows"][0][2] == "24"


def test_number_forms_are_compared_as_numbers():
    assert _numbers_in("7,50 và 1.200") >= {"7.5", "1200"}


def test_example_cells_are_not_treated_as_data():
    examples = Repairer([["Lỗi chia", "10 / 0", "ZeroDivisionError"], ["Gán sai", "1 = x", "SyntaxError"]])
    candidate = {
        "title": "Các loại lỗi khi chạy chương trình",
        "slide_text": (
            "Các loại lỗi khi chạy chương trình\n"
            "Lỗi chia: chia cho 0 khi chạy\n"
            "Gán sai: sai cú pháp\n"
            "Thông báo lỗi giúp tìm nguyên nhân"
        ),
        "spec": {"title": "Các loại lỗi", "headers": ["Loại lỗi", "Ví dụ", "Thông báo lỗi"], "rows": [["Lỗi chia", "", ""]]},
    }
    repaired = asyncio.run(_repair_rejected_table(examples, candidate, {"reason": "empty cell"}, ""))
    assert repaired is not None
