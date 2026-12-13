import asyncio

from services.source import reference_lookup


class _Extractor:
    def __init__(self, reply):
        self.reply = reply

    async def _llm_completion_plain_text(self, messages, **kwargs):
        return self.reply


def test_a_request_about_the_users_own_subject_is_not_looked_up(monkeypatch):
    async def never(*args, **kwargs):
        raise AssertionError("no lookup expected")

    monkeypatch.setattr(reference_lookup, "_article", never)
    extractor = _Extractor('{"needs_lookup": false, "articles": []}')
    assert asyncio.run(reference_lookup.wikipedia_reference(extractor, "Báo cáo khảo sát ký túc xá", "vi")) == ""


def test_a_general_topic_brings_the_article_and_falls_back_to_english(monkeypatch):
    async def article(client, language, query, limit):
        return {"title": query, "text": "Khởi nghĩa ngày 19 tháng 8"} if language == "en" else {}

    monkeypatch.setattr(reference_lookup, "_article", article)
    extractor = _Extractor('{"needs_lookup": true, "articles": [{"title": "Cách mạng Tháng Tám", "english": "August Revolution"}]}')
    text = asyncio.run(reference_lookup.wikipedia_reference(extractor, "Bài giảng Cách mạng tháng Tám", "vi"))
    assert text == "## Wikipedia (en): August Revolution\nKhởi nghĩa ngày 19 tháng 8"


def test_only_an_article_whose_title_matches_is_taken():
    from services.source.reference_lookup import _matching_title

    assert _matching_title("Cách mạng Tháng Tám", ["Xung đột đảng phái tại Việt Nam (1945–1949)", "Cách mạng Tháng Tám"]) == "Cách mạng Tháng Tám"
    assert _matching_title("Water cycle", ["Trái Đất", "Hiệu ứng nhà kính"]) == ""


def test_one_failing_article_is_retried_and_does_not_drop_the_others(monkeypatch):
    calls = {}

    async def article(client, language, query, limit):
        calls[query] = calls.get(query, 0) + 1
        if query == "Mặt Trời":
            raise ValueError("not json")
        return {"title": query, "text": "Nước bốc hơi rồi ngưng tụ"}

    async def no_wait(seconds):
        return None

    monkeypatch.setattr(reference_lookup, "_article", article)
    monkeypatch.setattr(reference_lookup.asyncio, "sleep", no_wait)
    extractor = _Extractor('{"needs_lookup": true, "articles": [{"title": "Mặt Trời", "english": ""},'
                           ' {"title": "Chu trình nước", "english": ""}]}')
    text = asyncio.run(reference_lookup.wikipedia_reference(extractor, "Bài giảng vòng tuần hoàn nước", "vi"))
    assert calls["Mặt Trời"] == 2
    assert text == "## Wikipedia (vi): Chu trình nước\nNước bốc hơi rồi ngưng tụ"
