"""Đọc DOCX: công thức Word thành LaTeX, bảng đúng chỗ và mỗi hàng một dòng, tiêu đề và danh sách giữ nguyên."""
from docx import Document
from docx.oxml import parse_xml

from services.source.docx_reader import read_docx

NS = ('xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
      'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"')


def r(text):
    return f"<m:r><m:t>{text}</m:t></m:r>"


def math(inner, display=False):
    body = f"<m:oMath {NS}>{inner}</m:oMath>"
    return parse_xml(f"<m:oMathPara {NS}>{body}</m:oMathPara>" if display else body)


def build(tmp_path, fill):
    d = Document()
    fill(d)
    path = tmp_path / "x.docx"
    d.save(path)
    return read_docx(path)


def test_word_equations_become_latex(tmp_path):
    def fill(d):
        p = d.add_paragraph("Nghiệm: ")
        p._p.append(math(
            r("x=") + "<m:f><m:num>" + r("-b±") + "<m:rad><m:radPr><m:degHide m:val=\"1\"/></m:radPr><m:deg/><m:e>"
            + r("Δ") + "</m:e></m:rad></m:num><m:den>" + r("2a") + "</m:den></m:f>"))
        p2 = d.add_paragraph()
        p2._p.append(math(
            r("A=") + "<m:d><m:dPr><m:begChr m:val=\"[\"/><m:endChr m:val=\"]\"/></m:dPr><m:e><m:m>"
            "<m:mr><m:e>" + r("1") + "</m:e><m:e>" + r("2") + "</m:e></m:mr>"
            "<m:mr><m:e>" + r("3") + "</m:e><m:e>" + r("4") + "</m:e></m:mr></m:m></m:e></m:d>", display=True))
        p3 = d.add_paragraph("Tổng ")
        p3._p.append(math(
            "<m:nary><m:naryPr><m:chr m:val=\"∑\"/></m:naryPr><m:sub>" + r("i=1") + "</m:sub><m:sup>" + r("n")
            + "</m:sup><m:e><m:sSup><m:e>" + r("i") + "</m:e><m:sup>" + r("2") + "</m:sup></m:sSup></m:e></m:nary>"))
    text = build(tmp_path, fill)
    assert r"$x=\frac{-b\pm \sqrt{\Delta}}{2a}$" in text
    assert r"$$A=\left[ \begin{matrix} 1 & 2 \\ 3 & 4 \end{matrix} \right]$$" in text
    assert r"$\sum_{i=1}^n i^2$" in text


def test_table_stays_in_place_with_one_row_per_line(tmp_path):
    def fill(d):
        d.add_heading("Bài 1", 1)
        d.add_paragraph("Trước bảng.")
        t = d.add_table(rows=2, cols=3)
        merged = t.cell(0, 0).merge(t.cell(0, 2))
        merged.text = "Gộp"
        for c, v in enumerate("xyz"):
            t.cell(1, c).text = v
        d.add_paragraph("Sau bảng.")
    lines = build(tmp_path, fill).split("\n")
    assert lines[0] == "# Bài 1"
    start = lines.index("| Gộp |  |  |")
    assert lines[start - 2] == "Trước bảng."
    assert lines[start + 2] == "| x | y | z |"
    assert lines[start + 4] == "Sau bảng."


def test_list_items_keep_their_markers(tmp_path):
    def fill(d):
        d.add_paragraph("Bước một", style="List Number")
        d.add_paragraph("Bước hai", style="List Number")
        d.add_paragraph("Ý phụ", style="List Bullet")
    text = build(tmp_path, fill)
    assert "1. Bước một" in text and "2. Bước hai" in text and "- Ý phụ" in text
