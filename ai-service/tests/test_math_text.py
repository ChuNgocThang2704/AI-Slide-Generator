


def test_code_is_left_as_written():
    from services.quality.math_text import plain_math
    code = r'def keys(p, q, e): n = p * q  p = 5 q = 11\ne = 3 print(f"n = {n}")'
    assert plain_math(code) == code
    assert plain_math(r'print("a\nb")') == r'print("a\nb")'


def test_math_in_prose_is_still_converted():
    from services.quality.math_text import plain_math
    out = plain_math(r"Điều kiện $a \ne 0$ và $\Delta = b^2 - 4ac$")
    assert "a ≠ 0" in out and "Δ" in out and "b²" in out and "$" not in out
