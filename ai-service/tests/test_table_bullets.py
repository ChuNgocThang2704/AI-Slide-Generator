"""Bước cuối của bảng: AI quyết bảng nào lặp và ý nào chỉ nhắc lại bảng; code chỉ làm theo câu trả lời đó."""
import asyncio
import json

from services.visuals.tables import _finish_tables


class Answers:
    def __init__(self, answer):
        self.answer = answer
        self.seen = None

    async def _llm_completion_plain_text(self, messages, **_):
        self.seen = json.loads(messages[-1]["content"])
        return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)


def finish(answer, slides, tables):
    ai = Answers(answer)
    asyncio.run(_finish_tables(ai, slides, tables))
    return ai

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


def test_a_table_the_ai_calls_a_repeat_is_dropped_and_its_slide_keeps_its_text():
    slides = _slides()
    tables = {7: dict(T8), 8: dict(T9)}
    ai = finish({"repeats": [[7, 8]], "drop_bullets": {}}, slides, tables)
    assert [item["slide_index"] for item in ai.seen] == [7, 8]
    assert list(tables) == [8]
    assert "table" not in slides[7] and slides[7]["layout"] == "text_only"
    assert slides[7]["bullets"]


def test_bullets_the_ai_names_go_and_the_rest_stay():
    slides = [{"bullets": ["Q1: 1.2 triệu USD", "Q2: 1.8 triệu USD", "Nhận xét: tăng nhờ khách doanh nghiệp"]}]
    tables = {0: {"headers": ["Quý", "Doanh thu"], "rows": [["Q1", "1.2"], ["Q2", "1.8"]]}}
    finish({"repeats": [], "drop_bullets": {"0": [0, 1, 9]}}, slides, tables)
    assert slides[0]["bullets"] == ["Nhận xét: tăng nhờ khách doanh nghiệp"]


def test_the_copy_on_the_comparison_slide_stays_even_when_it_comes_later():
    """Bài ngăn xếp 12/12: model giữ bảng ở slide đầu, slide "So sánh" sau đó chỉ còn "Bảng dưới đây tóm tắt...";
    code giữ bảng ở slide có tiêu đề nêu được nhiều thứ đang so sánh hơn."""
    table = {"headers": ["Tiêu chí", "Ngăn xếp", "Hàng đợi"], "rows": [["Nguyên tắc", "LIFO", "FIFO"]]}
    slides = [{"title": "Ngăn xếp: khái niệm và thao tác", "table": dict(table), "bullets": []},
              {"title": "So sánh ngăn xếp và hàng đợi", "table": dict(table), "bullets": []}]
    tables = {0: dict(table), 1: dict(table)}
    finish({"repeats": [[0, 1]]}, slides, tables)
    assert list(tables) == [1]


def test_an_unreadable_answer_changes_nothing():
    slides = _slides()
    tables = {7: dict(T8), 8: dict(T9)}
    finish("not json", slides, tables)
    assert list(tables) == [7, 8] and len(slides[8]["bullets"]) == 2


def test_table_drops_mostly_empty_columns_and_marks_gaps():
    from services.visuals.tables import normalize_table_spec
    spec = normalize_table_spec({"headers": ["Sự kiện", "Người", "Năm", "Ghi chú"], "rows": [
        ["A", "Gauss", "1801", ""], ["B", "", "1850", ""], ["C", "Cayley", "", "x"], ["D", "", "", ""]]})
    assert spec["headers"] == ["Sự kiện", "Người", "Năm"]
    assert spec["rows"] == [["A", "Gauss", "1801"], ["B", "—", "1850"], ["C", "Cayley", "—"]]


def test_tasks_on_an_exercise_slide_are_never_dropped_as_table_repeats():
    slides = [{"title": "Bài tập", "pedagogical_role": "practice",
               "bullets": ["Tính tổng các số trong [3, 5, 7]?", "In các số lẻ từ 1 đến 9?"]}]
    tables = {0: {"headers": ["Bài", "Yêu cầu"], "rows": [["1", "Tính tổng"], ["2", "In số lẻ"]]}}
    finish({"repeats": [], "drop_bullets": {"0": [0, 1]}}, slides, tables)
    assert len(slides[0]["bullets"]) == 2


def test_a_row_of_printed_nested_lists_is_dropped_but_a_matrix_cell_stays():
    from services.visuals.tables import normalize_table_spec

    spec = normalize_table_spec({
        "headers": ["Vế trái", "Vế phải", "Phương trình"],
        "rows": [
            ["[[3, 3], [4, 6]]", "[[x, y], [x, y]]", "x + z = 3"],
            ["['[[3, 3], [4, 6]]', '[[x, y]]']", "[['[[3, 3]]']]", "—"],
            [["3", "3"], "a", "b"],
            ["['a', 'b']", "list", "Python"],
        ],
    })
    assert [row[0] for row in spec["rows"]] == ["[[3, 3], [4, 6]]", "['a', 'b']"]
