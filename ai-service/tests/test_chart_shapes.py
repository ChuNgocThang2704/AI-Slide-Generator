"""Biểu đồ dựng thẳng từ tài liệu: đúng loại theo hình dạng số liệu, đúng giá trị, nhãn không bị cắt giữa chữ."""
from services.visuals.charts import _parse_float_cell, _raw_chart_candidates, _short_label, normalize_chart_spec


def test_a_number_is_kept_as_is_not_reread_as_thousands():
    assert _parse_float_cell(0.732) == 0.732
    assert _parse_float_cell("1.432,0") == 1432.0


def test_normalizing_a_percent_chart_twice_keeps_its_values():
    once = normalize_chart_spec({"chart_type": "bar", "labels": ["a", "b"], "values": [73.2, 26.8], "is_percent": True})
    twice = normalize_chart_spec({**once, "chart_type": "pie"})
    assert twice["values"] == once["values"] == [0.732, 0.268]


def test_shares_adding_to_100_become_a_pie_and_years_a_line():
    source = "\n".join([
        "# Cơ cấu phát thải",
        "- Năng lượng: 73,2%",
        "- Nông nghiệp: 18,4%",
        "- Công nghiệp: 5,2%",
        "- Chất thải: 3,2%",
        "# Nồng độ CO2 theo năm (biểu đồ)",
        "| Năm | ppm |",
        "| --- | --- |",
        "| 1960 | 316,9 |",
        "| 1980 | 338,8 |",
        "| 2000 | 369,7 |",
        "| 2020 | 414,2 |",
    ])
    kinds = {tuple(c["spec"]["labels"][:1]): (c["spec"]["chart_type"], c["spec"]["values"]) for c in _raw_chart_candidates(source)}
    assert kinds[("Năng lượng",)][0] == "pie"
    assert abs(kinds[("Năng lượng",)][1][0] - 0.732) < 1e-9
    assert kinds[("1960",)][0] == "line"


def test_a_long_label_drops_its_note_then_cuts_at_a_word():
    assert _short_label("Quá trình công nghiệp (xi măng, hóa chất, luyện kim)") == "Quá trình công nghiệp"
    short = _short_label("Một nhãn rất dài không có ngoặc nào cả để thử cắt ở ranh giới từ")
    assert short.endswith("…") and len(short) <= 38 and not short[:-1].endswith(" ")


def test_a_chart_title_drops_the_documents_section_number():
    source = "\n".join([
        "## 7.2. Nồng độ CO2 trong khí quyển tăng liên tục (biểu đồ)",
        "| Năm | ppm |",
        "| --- | --- |",
        "| 1960 | 316,9 |",
        "| 1980 | 338,8 |",
        "| 2000 | 369,7 |",
    ])
    titles = [c["spec"]["title"] for c in _raw_chart_candidates(source)]
    assert titles and all(not t.startswith("7.2") for t in titles)
