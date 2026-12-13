"""Kiểm tra công thức LaTeX không bị hỏng khi đọc JSON do AI trả về."""

from services.llm.json_utils import parse_json_response


def test_unescaped_latex_survives_json_parsing():
    raw = '{"notes": "Tính $\\text{\\Delta} = b^2 - 4ac$, x = \\frac{5}{2}, Mg \\rightarrow MgO, x \\neq 0"}'
    assert parse_json_response(raw)["notes"] == (
        "Tính $\\text{\\Delta} = b^2 - 4ac$, x = \\frac{5}{2}, Mg \\rightarrow MgO, x \\neq 0"
    )


def test_real_escapes_and_escaped_latex_are_unchanged():
    raw = '{"a": "line one\\nline two\\ttab", "b": "already \\\\text{ok}", "c": "\\nnext"}'
    parsed = parse_json_response(raw)
    assert parsed["a"] == "line one\nline two\ttab"
    assert parsed["b"] == "already \\text{ok}"
    assert parsed["c"] == "\nnext"


def test_a_latex_command_outside_the_list_is_not_read_as_a_tab():
    """"32,3 \textperthousand" hiện trên slide thành "32,3 <tab>extperthousand" (12/12)."""
    from services.llm.json_utils import parse_json_response

    parsed = parse_json_response(r'{"a": "32,3 \text{\textperthousand} and \textstyle x"}')
    assert parsed == {"a": r"32,3 \text{\textperthousand} and \textstyle x"}

