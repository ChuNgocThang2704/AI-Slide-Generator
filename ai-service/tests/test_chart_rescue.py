"""Kiểm tra slide được lên kế hoạch có biểu đồ vẫn nhận được biểu đồ từ AI khi không luật nào đọc được số liệu."""

import asyncio

from services.visuals.charts import build_chart_specs_for_slides

REQUEST = (
    "Một biểu đồ đường thời gian chạy theo kích thước mảng 10, 100, 1000, 10000 phần tử: "
    "nổi bọt 0.01, 0.9, 85, 8500 ms; sắp xếp nhanh 0.01, 0.1, 1.2, 15 ms."
)


class ChartReader:
    """Stands in for the AI: reads the series out of the request it is given."""

    def __init__(self):
        self.asked = []

    async def extract_chart_spec(self, payload):
        self.asked.append(payload["slide"]["title"])
        assert "8500" in payload["context"]  # the request's data reaches the AI
        return {
            "title": "Thời gian chạy theo kích thước mảng",
            "chart_type": "line",
            "labels": ["10", "100", "1000", "10000"],
            "series": [
                {"name": "Nổi bọt", "values": [0.01, 0.9, 85, 8500]},
                {"name": "Sắp xếp nhanh", "values": [0.01, 0.1, 1.2, 15]},
            ],
            "unit": "number",
        }


def test_a_slide_planned_as_chart_gets_one_from_the_ai_when_no_rule_could_read_the_data():
    deck = {"slides": [
        {"title": "Bìa", "layout": "intro", "bullets": []},
        {"title": "Đánh giá thực nghiệm thời gian chạy", "layout": "text_only",
         "bullets": ["Nổi bọt tăng rất nhanh khi mảng lớn", "Sắp xếp nhanh tăng chậm"]},
        {"title": "Tổng kết", "layout": "thankyou", "bullets": []},
    ]}
    reader = ChartReader()
    charts = asyncio.run(build_chart_specs_for_slides(
        reader, deck, raw_content=REQUEST, visual_plan={0: "none", 1: "chart", 2: "none"},
    ))
    assert reader.asked == ["Đánh giá thực nghiệm thời gian chạy"]
    assert charts[1]["chart_type"] == "line"
    assert len(charts[1]["labels"]) == 4


def test_a_rescued_chart_with_the_same_data_as_another_slide_is_not_drawn_twice():
    deck = {"slides": [
        {"title": "Bìa", "layout": "intro", "bullets": []},
        {"title": "Thời gian chạy", "layout": "text_chart", "bullets": ["Nổi bọt chậm hơn hẳn khi mảng lớn"],
         "chart": {"title": "Thời gian chạy (ms)", "chart_type": "bar", "labels": ["10", "100", "1000", "10000"],
                   "series": [{"name": "Nổi bọt", "values": [0.01, 0.9, 85, 8500]},
                              {"name": "Sắp xếp nhanh", "values": [0.01, 0.1, 1.2, 15]}]}},
        {"title": "Đánh giá thực nghiệm thời gian chạy", "layout": "text_only",
         "bullets": ["Nổi bọt tăng rất nhanh khi mảng lớn", "Sắp xếp nhanh tăng chậm"]},
        {"title": "Tổng kết", "layout": "thankyou", "bullets": []},
    ]}
    charts = asyncio.run(build_chart_specs_for_slides(
        ChartReader(), deck, raw_content=REQUEST, visual_plan={0: "none", 1: "chart", 2: "chart", 3: "none"},
    ))
    assert 1 in charts and 2 not in charts
