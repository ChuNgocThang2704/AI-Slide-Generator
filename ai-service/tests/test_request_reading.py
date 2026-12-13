"""AI đọc yêu cầu (ngôn ngữ của bài, lời nhờ hay tài liệu) và cách đoán dự phòng khi AI không trả lời."""

import asyncio
import json

from services.content.extractor import ContentExtractor
from services.content.request_reading import read_request


def _read(answer, text, instruction="", source_is_document=False):
    extractor = ContentExtractor()

    async def completion(_messages, **_kwargs):
        if isinstance(answer, Exception):
            raise answer
        return answer

    extractor._llm_completion_plain_text = completion
    return asyncio.run(read_request(extractor, text, instruction, source_is_document))


def test_a_stated_wish_wins_over_the_instruction_language():
    answer = '{"stated_language": "vi", "instruction_language": "en", "input_is_request": false}'
    assert _read(answer, "Short notes.", "Don't write in English") == {"language": "vi", "is_request": False}


def test_an_english_instruction_beats_a_vietnamese_document():
    """"Make a 7-slide presentation from this document" trên tài liệu tiếng Việt ra bài tiếng Việt (12/12)."""
    answer = '{"stated_language": "none", "instruction_language": "en", "input_is_request": false}'
    document = "Hệ thống quan sát gồm số liệu, nhật ký và vết truy vết. " * 30
    result = _read(answer, document, "Make a 7-slide presentation from this document", source_is_document=True)
    assert result["language"] == "en"


def test_uploaded_file_is_never_a_request():
    answer = '{"output_language": "en", "input_is_request": true}'
    assert _read(answer, "Chapter 1", source_is_document=True)["is_request"] is False


def test_without_a_model_diacritics_and_length_decide():
    short = _read(RuntimeError("no model"), "Làm slide về biến đổi khí hậu cho học sinh")
    assert short == {"language": "vi", "is_request": True}
    long_text = "A hash table maps keys to values using a hash function. " * 20
    assert _read("not json", long_text) == {"language": "en", "is_request": False}


def test_ai_title_is_kept_and_file_name_only_fills_a_gap():
    title = ContentExtractor()._resolve_deck_title
    assert title("Tổng quan về mạng máy tính", "chuong_1.pdf") == "Tổng quan về mạng máy tính"
    assert title("", "phan_lop_du_lieu.pdf") == "phan lop du lieu"
    assert title("Bài thuyết trình", "") == "Bài thuyết trình"


class _Points:
    """Lists the given points for the document-points question."""

    def __init__(self, points, fail=False):
        self.points, self.fail, self.calls = points, fail, 0

    async def _llm_completion_plain_text(self, messages, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("down")
        return json.dumps({"points": self.points})


def test_a_thin_document_supports_fewer_slides_than_asked():
    from services.content.request_reading import read_supported_slide_count

    doc = "Remote work review. Lease ended; 70% wanted flexibility. Two office days. Commute saved. Isolation."
    model = _Points(["lease ended", "70% wanted flexibility", "two office days", "commute saved", "isolation"])
    assert asyncio.run(read_supported_slide_count(model, doc, 12)) == 5  # 5 points -> 3 body slides + cover + closing
    assert asyncio.run(read_supported_slide_count(model, doc, 4)) == 4   # never more than asked


def test_a_long_document_or_no_answer_keeps_the_requested_count():
    from services.content.request_reading import read_supported_slide_count

    model = _Points(["one point"])
    assert asyncio.run(read_supported_slide_count(model, "word " * 1000, 8)) == 8
    assert model.calls == 0
    assert asyncio.run(read_supported_slide_count(_Points([], fail=True), "short text here", 8)) == 8
    assert asyncio.run(read_supported_slide_count(_Points([]), "short text here", 8)) == 8
