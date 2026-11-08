"""Kiểm tra thu nhỏ bài chỉ dựng lại phần thân, giữ nguyên bìa và slide kết."""

import asyncio

from services.content.slide_normalizer import SlideNormalizerMixin


class Resizer(SlideNormalizerMixin):
    """Stands in for the AI: merges whatever body slides it is given down to the requested count."""

    def __init__(self):
        self.asked = []

    async def _request_json_dict(self, messages, *, target_slides, **_kwargs):
        self.asked.append(target_slides)
        return {"title": "Bài", "slides": [
            {"title": f"Gộp {i}", "bullets": [f"ý {i}"], "notes": "n"} for i in range(target_slides)
        ]}


def _deck(count):
    slides = [{"title": f"Nội dung {i}", "bullets": [f"ý {i}"], "layout": "text_only"} for i in range(count)]
    slides[0] = {"title": "Bìa", "bullets": ["Phạm vi bài"], "layout": "intro"}
    slides[-1] = {"title": "Tổng kết", "bullets": ["Chốt ý"], "layout": "thankyou"}
    return {"title": "Bài", "slides": slides}


def test_shrinking_a_deck_recomposes_only_the_body_and_keeps_cover_and_closing():
    resizer = Resizer()
    result = asyncio.run(resizer._force_slide_count_exact(_deck(12), 8))
    titles = [slide["title"] for slide in result["slides"]]
    assert len(titles) == 8
    assert titles[0] == "Bìa" and titles[-1] == "Tổng kết"
    assert resizer.asked == [6]      # the AI only sees the body and is asked for 8 - 2 slides
    assert result["slides"][-1]["layout"] == "thankyou"
