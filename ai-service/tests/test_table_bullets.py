"""A table does not repeat what the slide's bullets say, and two tables do not repeat each other."""
from services.slide_tables import drop_duplicate_tables, drop_tabled_bullets

T8 = {"headers": ["Tiêu chí so sánh", "Dạng chuẩn 3NF", "Dạng chuẩn BCNF"], "rows": [
    ["Điều kiện với X → Y", "X là siêu khóa HOẶC Y là thuộc tính khóa", "Bắt buộc X phải là siêu khóa"],
    ["Ngoại lệ cho thuộc tính khóa", "Cho phép vế phải Y thuộc khóa ứng viên", "Không có ngoại lệ"],
    ["Bảo toàn phụ thuộc hàm", "Luôn đảm bảo bảo toàn phụ thuộc hàm", "Có thể không bảo toàn được phụ thuộc hàm"],
    ["Trùng lặp dữ liệu", "Vẫn có thể còn dư thừa", "Loại bỏ hoàn toàn dư thừa"]]}
T9 = {"headers": ["Tiêu chí", "Dạng chuẩn 3 (3NF)", "Dạng chuẩn Boyce-Codd (BCNF)"], "rows": [
    ["Điều kiện X → Y", "X là siêu khóa HOẶC Y là thuộc tính khóa", "Bắt buộc X phải là siêu khóa"],
    ["Xử lý khóa chồng lấn", "Có thể còn dư thừa dữ liệu", "Triệt tiêu hoàn toàn dư thừa dữ liệu"],
    ["Bảo toàn phụ thuộc hàm", "Luôn luôn bảo toàn được", "Có thể không bảo toàn được"],
    ["Mức độ ứng dụng", "Phổ biến nhất trong thực tế", "Áp dụng cho nghiệp vụ phức tạp"]]}


def _slides():
    s8 = {"title": "Dạng chuẩn Boyce-Codd (BCNF)", "layout": "text_table", "table": T8,
          "bullets": ["Định nghĩa BCNF: Với mọi phụ thuộc hàm không tầm thường X → Y, X phải là siêu khóa"]}
    s9 = {"title": "So sánh 3NF và BCNF & Kiểm tra Nhanh", "layout": "text_table", "table": T9,
          "bullets": ["Câu hỏi 1: Lược đồ quan hệ đạt 3NF thì có bắt buộc đạt BCNF không?",
                      "Câu hỏi 2: Tại sao các hệ thống thực tế thường dừng lại ở mức chuẩn 3NF?"]}
    return [{} for _ in range(7)] + [s8, s9]


def test_of_two_tables_comparing_the_same_criteria_the_comparison_slide_keeps_its_own():
    slides = _slides()
    tables = {7: dict(T8), 8: dict(T9)}
    assert drop_duplicate_tables(slides, tables) == [7]
    assert list(tables) == [8]
    assert "table" not in slides[7] and slides[7]["layout"] == "text_only"
    assert slides[7]["bullets"]          # the definition is still there


def test_tables_on_the_same_criteria_about_different_things_are_both_kept():
    sql = {"headers": ["Tiêu chí", "SQL", "NoSQL"], "rows": [["Ưu điểm", "a", "b"], ["Nhược điểm", "c", "d"], ["Ứng dụng", "e", "f"]]}
    api = {"headers": ["Tiêu chí", "REST", "GraphQL"], "rows": [["Ưu điểm", "a", "b"], ["Nhược điểm", "c", "d"], ["Ứng dụng", "e", "f"]]}
    tables = {7: sql, 8: api}
    assert drop_duplicate_tables(_slides(), tables) == []


def test_different_tables_are_both_kept():
    other = {"headers": ["Bảng", "Khóa chính"], "rows": [["SINHVIEN", "MaSV"], ["MONHOC", "MaMH"], ["KETQUA", "MaSV, MaMH"]]}
    tables = {7: dict(T8), 8: other}
    assert drop_duplicate_tables(_slides(), tables) == []


def test_bullets_the_table_already_holds_go_and_the_rest_stay():
    slide = {"bullets": ["Q1: 1.2 triệu USD", "Q2: 1.8 triệu USD", "Q3: 2.5", "Q4 đạt 3.1, cao nhất năm",
                         "Nhận xét: tăng trưởng nhờ khách hàng doanh nghiệp"]}
    table = {"headers": ["Quý", "Doanh thu (triệu USD)"], "rows": [["Q1", "1.2"], ["Q2", "1.8"], ["Q3", "2.5"], ["Q4", "3.1"]]}
    assert drop_tabled_bullets(slide, table) == 3
    assert slide["bullets"] == ["Q4 đạt 3.1, cao nhất năm", "Nhận xét: tăng trưởng nhờ khách hàng doanh nghiệp"]


def test_questions_and_definitions_beside_a_table_stay():
    slide = _slides()[8]
    assert drop_tabled_bullets(slide, T9) == 0
    assert len(slide["bullets"]) == 2
