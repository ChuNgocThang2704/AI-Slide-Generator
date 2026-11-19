"""Biểu đồ khi tạo bài chỉ được vẽ số người dùng đưa (trong lời nhắn hoặc tài liệu), không vẽ số AI tự đặt."""

import asyncio

from services.visuals.charts import build_chart_specs_for_slides, chart_values_in_source


def _spec(values, is_percent=False):
    return {"labels": [f"Mục {i}" for i in range(len(values))], "series": [{"name": "A", "values": values}],
            "values": values, "is_percent": is_percent}


def test_percent_fractions_match_the_percentages_the_user_typed():
    request = "Tốc độ tăng GDP: 2019: 7,02%; 2020: 2,91%; 2021: 2,58%; 2022: 8,02%; 2023: 5,05%."
    assert chart_values_in_source(_spec([0.0702, 0.0291, 0.0258, 0.0802, 0.050499999999999996], True), request)
    assert chart_values_in_source(_spec([7.02, 2.91, 2.58, 8.02, 5.05]), request)


def test_numbers_from_a_table_with_thousands_separators_match():
    source = "Khu vực | 2024 | 2025\nMiền Bắc | 1.200 | 1.500\nMiền Nam | 2,000 | 2,300"
    assert chart_values_in_source(_spec([1200, 1500, 2000, 2300]), source)


def test_a_value_the_user_never_gave_fails_the_chart():
    request = "Tạo 6 slide giới thiệu xu hướng ứng dụng trí tuệ nhân tạo trong giáo dục đại học, có biểu đồ minh hoạ."
    assert not chart_values_in_source(_spec([25, 60, 90]), request)
    # one invented point among real ones is still an invented chart
    assert not chart_values_in_source(_spec([45, 58, 72, 99]), "Q1 45%, Q2 58%, Q3 72%, Q4 81%")


class Reader:
    """Stands in for the AI: returns the numbers the writer put on the slide."""

    async def extract_chart_spec(self, payload):
        return {"title": "Mức độ áp dụng AI", "chart_type": "bar",
                "labels": ["Thử nghiệm", "Một phần", "Toàn diện"], "values": [25, 60, 90], "unit": "number"}


def _deck():
    return {"slides": [
        {"title": "Bìa", "layout": "intro", "bullets": []},
        {"title": "Mức độ áp dụng AI", "layout": "text_only",
         "bullets": ["Thử nghiệm: 25", "Một phần: 60", "Toàn diện: 90"]},
        {"title": "Tổng kết", "layout": "thankyou", "bullets": []},
    ]}


def test_generation_drops_a_chart_whose_numbers_only_the_ai_wrote():
    request = "USER REQUEST:\nTạo 3 slide về ứng dụng AI trong giáo dục, có biểu đồ minh hoạ."
    charts = asyncio.run(build_chart_specs_for_slides(
        Reader(), _deck(), raw_content=request, visual_plan={0: "none", 1: "chart", 2: "none"},
        values_from_source=True,
    ))
    assert charts == {}


def test_revision_keeps_charts_built_from_the_deck_it_is_editing():
    # Khi sửa bài, raw_content chỉ là lời yêu cầu sửa; số liệu nằm sẵn trong bài cũ.
    charts = asyncio.run(build_chart_specs_for_slides(
        Reader(), _deck(), raw_content="thêm biểu đồ cho slide 2", visual_plan={0: "none", 1: "chart", 2: "none"},
    ))
    assert charts[1]["values"] == [25.0, 60.0, 90.0]


def test_a_chart_whose_labels_repeat_is_not_drawn():
    deck = {"slides": [
        {"title": "Bìa", "layout": "intro", "bullets": []},
        {"title": "Doanh thu", "layout": "text_chart", "bullets": ["Miền Nam cao nhất"],
         "chart": {"title": "Doanh thu", "chart_type": "bar", "labels": ["So sánh 20", "So sánh 20", "So sánh 20"],
                   "values": [120, 80, 200]}},
        {"title": "Tổng kết", "layout": "thankyou", "bullets": []},
    ]}

    class NoReader:
        pass

    charts = asyncio.run(build_chart_specs_for_slides(
        NoReader(), deck, raw_content="120 80 200", visual_plan={0: "none", 1: "chart", 2: "none"},
    ))
    assert charts == {}


def test_the_same_numbers_under_other_labels_count_as_the_same_chart():
    from services.visuals.data_review import _spec_fingerprint
    a = {"title": "GDP", "chart_type": "line", "labels": ["2019", "2020"], "series": [{"name": "GDP", "values": [7.02, 2.91]}]}
    b = {"title": "Xu hướng", "chart_type": "bar", "labels": ["Năm 2019", "Năm 2020"], "series": [{"name": "Tăng", "values": [7.02, 2.91]}]}
    assert _spec_fingerprint(a) == _spec_fingerprint(b)


def test_negative_values_match_however_the_source_writes_the_minus_sign():
    request = "Tăng trưởng lợi nhuận: 2021: −2,1%; 2022: 3,4%; 2023: 5,8%; 2024: giảm 0,7%."
    assert chart_values_in_source(_spec([-0.021, 0.034, 0.058, -0.007], True), request)
    assert chart_values_in_source(_spec([-2.1, 3.4, 5.8, -0.7]), request)
