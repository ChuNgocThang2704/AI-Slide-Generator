


def test_code_is_left_as_written():
    from services.quality.math_text import plain_math
    code = r'def keys(p, q, e): n = p * q  p = 5 q = 11\ne = 3 print(f"n = {n}")'
    assert plain_math(code) == code
    assert plain_math(r'print("a\nb")') == r'print("a\nb")'


def test_math_in_prose_is_still_converted():
    from services.quality.math_text import plain_math
    out = plain_math(r"Điều kiện $a \ne 0$ và $\Delta = b^2 - 4ac$")
    assert "a ≠ 0" in out and "Δ" in out and "b²" in out and "$" not in out


def test_plain_numbers_wrapped_in_dollars_become_text_but_formulas_stay():
    from services.quality.math_text import latex_math, plain_math
    assert latex_math("Đường kính: $142.984$ km") == "Đường kính: 142.984 km"
    assert latex_math("độ cao $2000\\text{m}$") == "độ cao 2000 m"
    assert latex_math("$419,3 - 280 = 139,3$ ppm") == "$419,3 - 280 = 139,3$ ppm"
    assert latex_math("từ $5 và $10") == "từ $5 và $10"
    assert plain_math("lên $2000\\text{m}$, $25^{\\circ}\\text{C}$") == "lên 2000m, 25°C"


def test_source_page_citations_never_reach_the_slide():
    from services.deck.finalize import strip_source_refs
    deck = {"slides": [{"title": "Ma trận", "bullets": ["Ma trận vuông cấp n (Source Page 26).", "Xem [Trang 12–13] nhé"],
                        "notes": "[[SOURCE_PAGE:3]] Giải thích", "table": {"headers": ["A"], "rows": [["x (p. 4)"]]}}]}
    slide = strip_source_refs(deck)["slides"][0]
    assert slide["bullets"] == ["Ma trận vuông cấp n.", "Xem nhé"]
    assert slide["notes"] == "Giải thích" and slide["table"]["rows"] == [["x"]]


def test_a_matrix_in_plain_text_reads_as_rows():
    """Ghi chú hiện "beginbmatrix 7 & 1 8 & 2 endbmatrix" (bài ma trận 12/12)."""
    from services.quality.math_text import plain_math

    assert plain_math(r"AB = $\begin{bmatrix} 7 & 1 \\ 8 & 0 \end{bmatrix}$") == "AB = [7 1; 8 0]"
    assert plain_math(r"AB = \begin{pmatrix} 7 & 1 \\ 8 & 0 \end{pmatrix}.") == "AB = [7 1; 8 0]."


def test_code_lines_written_as_formulas_are_unwrapped():
    """Code bị viết từng dòng trong $...$ như công thức (bài Python 12/12)."""
    from services.quality.math_text import unwrap_code_lines

    block = "Code:\n$total = 0$\n$for score in scores:$\n  $total += score$\n$else:$\nKết quả: $\\Delta = 64$"
    assert unwrap_code_lines(block) == "Code:\ntotal = 0\nfor score in scores:\n  total += score\nelse:\nKết quả: $\\Delta = 64$"
    assert unwrap_code_lines("$x = 1$") == "$x = 1$"   # one line: a formula, not code


def test_equation_lines_are_not_unwrapped():
    from services.quality.math_text import unwrap_code_lines

    steps = "Kết luận:\n$x_1 = 3$\n$x_2 = -1$"
    assert unwrap_code_lines(steps) == steps


def test_literal_backslash_n_in_notes_becomes_a_line_break_but_code_keeps_it():
    from services.quality.math_text import plain_math_in_deck

    deck = {"slides": [{
        "title": "Bài tập", "notes": "Giải Bài 3.2: xong.\\n\\nGiải Bài 3.3: tiếp.",
        "bullets": ["print('a\\nb')"],
    }]}
    out = plain_math_in_deck(deck)["slides"][0]
    assert out["notes"] == "Giải Bài 3.2: xong.\n\nGiải Bài 3.3: tiếp."
    assert out["bullets"] == ["print('a\\nb')"]


def test_words_put_between_dollars_are_shown_as_words():
    from services.quality.math_text import latex_math

    assert latex_math("prints: $Lỗi : Không thể chia cho 0$") == "prints: Lỗi : Không thể chia cho 0"
    assert latex_math("prints: $Tài nguyên đã được giải phóng.") == "prints: Tài nguyên đã được giải phóng."
    assert latex_math("Giá $5 và $10") == "Giá $5 và $10"
    assert latex_math("Ma trận $AB$ và $BA$") == "Ma trận $AB$ và $BA$"
    assert latex_math("Input: $a = 10$, $b = 0$") == "Input: $a = 10$, $b = 0$"


def test_formula_missing_its_opening_dollar_gets_it_back():
    from services.quality.math_text import latex_math

    # Bài quang hợp 13/12: the model forgot the first $, so every later $ paired wrongly and all showed raw.
    line = r"H_2O \xrightarrow{ánh\ sáng} 2H^+ + 2e^-$, $ADP + P_i \xrightarrow{ATP\ synthase} ATP$"
    assert latex_math(line) == "$" + line
    single = r"CO_2 + RuBP \xrightarrow{RuBisCO} 2×\text{hợp\ chất\ 3C}$"
    assert latex_math(single) == "$" + single
    labelled = r"Phương trình: E = mc^2$ cho vật đứng yên"
    assert latex_math(labelled) == r"Phương trình: $E = mc^2$ cho vật đứng yên"
    # A lone price stays as it is: nothing around it reads as a formula.
    assert latex_math("Giá vé chỉ 5$ cho mỗi người") == "Giá vé chỉ 5$ cho mỗi người"


def test_matrix_rows_and_end_written_with_one_backslash_are_repaired():
    from services.quality.math_text import latex_math

    # Giáo trình ma trận 13/12: rows lost their "\\", "\end" became a line break plus "end", the $ was missing.
    assert latex_math(r"Với $B = \begin{bmatrix}1&0\0&1\end{bmatrix}$.") == r"Với $B = \begin{bmatrix}1&0\\0&1\end{bmatrix}$."
    broken = "Ví dụ 3.11: Ma trận A = \\begin{bmatrix} 3 & 1 \\ 2 & 4\nend{bmatrix}$ có $r(A) = 2$."
    assert latex_math(broken) == r"Ví dụ 3.11: Ma trận $A = \begin{bmatrix} 3 & 1 \\ 2 & 4\end{bmatrix}$ có $r(A) = 2$."
    cut = r"Bài 4.13: Tính định thức D(x) = \begin{vmatrix} 1 & 2 \ x & 4"
    assert latex_math(cut) == r"Bài 4.13: Tính định thức $D(x) = \begin{vmatrix} 1 & 2 \\ x & 4 \end{vmatrix}$"


def test_a_matrix_written_over_two_lines_stays_one_formula():
    from services.quality.math_text import latex_math

    # Giáo trình đại số 13/12: "\\" then a real line break before "\end" left the whole matrix as raw code.
    text = "xét $\\begin{bmatrix} a & b \\\\ c & d \\\\\n\\end{bmatrix}$."
    assert latex_math(text) == "xét $\\begin{bmatrix} a & b \\\\ c & d \\\\ \\end{bmatrix}$."
