"""The slide count is taken only when the request states it as a number of slides."""

import asyncio
import json

from services.content.request_reading import read_requested_slide_count


class _Model:
    def __init__(self, reply):
        self.reply = reply

    async def _llm_completion_plain_text(self, messages, **kwargs):
        return json.dumps(self.reply, ensure_ascii=False)


def _count(request, reply):
    return asyncio.run(read_requested_slide_count(_Model(reply), request))


def test_a_number_of_shops_is_not_a_slide_count():
    request = "Thuyết trình kế hoạch mở chuỗi 3 cửa hàng trà sữa tại Hà Nội cho nhà đầu tư"
    assert _count(request, {"slide_count": 3, "quote": "chuỗi 3 cửa hàng"}) is None
    assert _count(request, {"slide_count": 3, "quote": None}) is None


def test_a_stated_slide_count_is_kept():
    assert _count("Bài giảng 8 slide về định luật Ôm", {"slide_count": 8, "quote": "8 slide"}) == 8
    assert _count("Làm bài thuyết trình tám trang về cà phê", {"slide_count": 8, "quote": "tám trang"}) == 8
    assert _count("A 7-slide lecture on vaccines", {"slide_count": 7, "quote": "7-slide"}) == 7


def test_a_quote_that_is_not_in_the_request_or_has_another_number_is_dropped():
    assert _count("Bài giảng 8 slide về Ôm", {"slide_count": 8, "quote": "10 slide"}) is None
    assert _count("Bài giảng về Ôm", {"slide_count": 8, "quote": "8 slide"}) is None
