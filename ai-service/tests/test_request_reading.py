"""AI đọc yêu cầu (ngôn ngữ của bài, lời nhờ hay tài liệu) và cách đoán dự phòng khi AI không trả lời."""

import asyncio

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


def test_answer_of_the_model_is_used():
    answer = '{"output_language": "vi", "input_is_request": false}'
    assert _read(answer, "Short notes.", "Don't write in English") == {"language": "vi", "is_request": False}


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
