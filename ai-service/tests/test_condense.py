"""Đọc tài liệu dài: lượng đọc theo số slide, mục lục cả tài liệu, tóm tắt từng phần giữ dấu trang."""
import asyncio

from services.deck.lecture_mode import SOURCE_PAGE_MARKER
from services.source.condense import condense_document, document_overview, source_budget


def _book(pages: int, chars: int) -> str:
    return "\n\n".join(f"{SOURCE_PAGE_MARKER.format(page=n)}\nChương {n}. " + "chữ " * (chars // 4) for n in range(1, pages + 1))


def test_the_budget_grows_with_the_slide_count_within_limits():
    assert source_budget(10) == 30_000 and source_budget(30) == 45_000 and source_budget(50) == 50_000
    assert source_budget(None) == 30_000


def test_the_overview_reaches_the_end_of_a_long_book():
    """Mục lục cũ dừng ở khoảng trang 145 của sách 406 trang."""
    overview = document_overview(_book(406, 1500))
    assert len(overview) <= 12_500
    assert "PAGE 1:" in overview and int(overview.splitlines()[-1].split(":")[0].split()[1]) > 380


def test_condensing_calls_once_per_part_and_keeps_the_size():
    book = _book(60, 1600)        # about 96,000 characters

    class Fake:
        calls = 0

        async def _llm_completion_plain_text(self, messages, **kwargs):
            Fake.calls += 1
            first = messages[-1]["content"].split("\n", 1)[0]
            return first + "\n" + "tóm tắt " * 300

    result = asyncio.run(condense_document(Fake(), book, max_chars=45_000))
    assert Fake.calls >= 5 and len(result) <= 45_000 * 1.2
    assert result.startswith(SOURCE_PAGE_MARKER.format(page=1))


def test_a_failed_part_falls_back_to_page_openings():
    class Broken:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            raise RuntimeError("host down")

    result = asyncio.run(condense_document(Broken(), _book(40, 1600), max_chars=30_000))
    assert SOURCE_PAGE_MARKER.format(page=40) in result and len(result) <= 36_000


def test_a_summary_without_page_markers_cites_its_parts_first_page():
    book = _book(60, 1600)

    class NoMarkers:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            return "tóm tắt không có dấu trang\n" * 80

    result = asyncio.run(condense_document(NoMarkers(), book, max_chars=30_000))
    assert result.startswith(SOURCE_PAGE_MARKER.format(page=1))
    assert result.count("[[SOURCE_PAGE:") >= 5
