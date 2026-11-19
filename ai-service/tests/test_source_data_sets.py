"""Bộ số trong nguồn được đọc ra dù câu đó không nói "biểu đồ"; một bộ số chỉ vẽ một lần."""

from services.visuals.charts import _listed_series_candidates, _pair_chart_from_lines
from services.visuals.data_review import _remove_duplicate_specs


def _sets(text):
    return [(c["heading"], c["spec"]["labels"], c["spec"]["series"][0]["values"], c["spec"]["is_percent"])
            for c in _listed_series_candidates(text)]


def test_two_sets_in_one_request_are_both_read_with_their_own_scale():
    text = ("Doanh thu: 2021: 1.250 tỷ đồng; 2022: 1.480 tỷ đồng; 2023: 1.720 tỷ đồng. "
            "Tăng trưởng lợi nhuận: 2021: −2,1%; 2022: 3,4%; 2023: 5,8%; 2024: −0,7%.")
    sets = _sets(text)
    assert sets[0][:3] == ("Doanh thu", ["2021", "2022", "2023"], [1250.0, 1480.0, 1720.0])
    heading, labels, values, percent = sets[1]
    assert heading == "Tăng trưởng lợi nhuận" and percent
    assert [round(v, 4) for v in values] == [-0.021, 0.034, 0.058, -0.007]


def test_label_space_value_lists_in_english():
    sets = _sets("Market share: Samsung 20%, Apple 19%, Xiaomi 13%, Others 48%. Quarterly shipments: Q1 296, Q2 295, Q3 322, Q4 331.")
    assert sets[0][1] == ["Samsung", "Apple", "Xiaomi", "Others"]
    assert sets[1][1:3] == (["Q1", "Q2", "Q3", "Q4"], [296.0, 295.0, 322.0, 331.0])


def test_one_item_per_line_is_named_by_the_line_above():
    text = "Mức độ hài lòng theo khoa:\nKinh tế: 3,85\nNgoại ngữ: 3,96\nCơ khí: 3,41\n\nKhó khăn:\nMạng yếu: 46%\nỞ nhà khó tập trung: 52%\nThiết bị: 17%"
    sets = _sets(text)
    assert sets[0][0] == "Mức độ hài lòng theo khoa" and sets[0][2] == [3.85, 3.96, 3.41]
    assert sets[1][0] == "Khó khăn" and sets[1][3] is True


def test_prose_with_scattered_numbers_is_not_a_data_set():
    assert _sets("Năm 2025 chuỗi mở thêm 6 cửa hàng, doanh thu cả năm đạt 47,8 tỷ đồng, tăng mạnh so với năm trước.") == []


def test_a_pair_chart_never_mixes_percentages_with_plain_numbers():
    lines = ["Kinh tế: 3,85", "Cơ khí: 3,41", "Mạng yếu: 46%", "Thiết bị: 17%"]
    assert _pair_chart_from_lines("Khảo sát", lines, "bar") is None


def test_a_pair_chart_does_not_read_a_year_as_the_value():
    lines = ["Doanh thu: 2021: 1.250 tỷ", "Doanh thu: 2022: 1.480 tỷ", "Ghi chú: 3 khu vực"]
    assert _pair_chart_from_lines("Doanh thu", lines, "bar") is None


def _chart(labels, values):
    return {"labels": labels, "series": [{"name": "A", "values": values}], "values": values}


def test_the_same_numbers_in_another_order_or_a_part_of_them_are_not_drawn_again():
    specs = {
        1: _chart(["CNTT", "Kinh tế", "Ngoại ngữ"], [4.12, 3.85, 3.96]),
        2: _chart(["CNTT", "Ngoại ngữ", "Kinh tế"], [4.12, 3.96, 3.85]),                 # same set, sorted
        3: _chart([f"T{i}" for i in range(1, 7)], [3.6, 2.9, 3.7, 3.9, 4.2, 4.6]),       # months 1-6
        4: _chart([f"T{i}" for i in range(1, 9)], [3.6, 2.9, 3.7, 3.9, 4.2, 4.6, 4.8, 4.7]),  # months 1-8
    }
    records = [{"slide_index": i} for i in specs]
    kept = _remove_duplicate_specs(specs, records)
    assert sorted(kept) == [1, 4]
    assert records[1]["duplicate_of_slide_index"] == 1 and records[2]["duplicate_of_slide_index"] == 4
