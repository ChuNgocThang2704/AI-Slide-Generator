"""Pieces of tall brackets that a PDF draws a matrix with are dropped from the extracted text."""

from services.source.file_processor import FileProcessor


def test_bracket_pieces_are_removed_and_the_numbers_stay():
    text = FileProcessor()._clean_extracted_text("Ví dụ 3.2:\n⎡\n⎢\n⎣\n2 3 0\n⎤\n⎥\n⎦\nlà ma trận cỡ 1 x 3.")
    assert not any("\u239b" <= ch <= "\u23ad" for ch in text)
    assert "2 3 0" in text and "Ví dụ 3.2" in text
