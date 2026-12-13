"""Tin nhắn kèm dàn ý: giới hạn của nguồn lấy từ dấu hiệu đo được, AI lỗi thì không có tin nhắn."""
import asyncio
import json

from services.deck.outline_message import outline_message, source_signals

PLAN = {"deck_title": "Ma trận", "outline": [{"title": "Khái niệm", "purpose": "p"}, {"title": "Tổng kết", "purpose": "p"}]}


class Fake:
    def __init__(self, reply):
        self.reply = reply
        self.payload = None

    async def _llm_completion_plain_text(self, messages, **kwargs):
        self.payload = json.loads(messages[1]["content"])
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_signals_come_from_measurements():
    broken = "Ma trận " + "⎡⎤⎣⎦" * 10
    signals = source_signals(broken, raw_chars=len(broken) * 4, reduced_from=10, slide_count=6,
                             is_document=True, language="vi")
    assert len(signals) == 3
    assert "khoảng 25%" in signals[0] and "Công thức" in signals[1] and "10 slide" in signals[2]
    assert source_signals("chữ sạch", raw_chars=8, reduced_from=None, slide_count=6, is_document=True) == []


def test_message_is_read_and_measured_limits_reach_the_user():
    reply = json.dumps({"intro": "Mình đã dựng 3 slide.", "overview": ["Mở đầu", "Khái niệm"], "source_notes": [],
                        "suggestions": ["Thêm slide bài tập"]})
    fake = Fake(reply)
    context = {"source": "⎡⎤" * 15, "language": "vi", "is_document_mode": True, "user_instruction": "x"}
    message = asyncio.run(outline_message(fake, PLAN, context))
    assert message["intro"] == "Mình đã dựng 3 slide." and message["suggestions"] == ["Thêm slide bài tập"]
    assert fake.payload["measured_source_limits"] and message["source_notes"] == fake.payload["measured_source_limits"]


def test_failure_gives_no_message():
    context = {"source": "", "language": "vi", "is_document_mode": False}
    assert asyncio.run(outline_message(Fake(RuntimeError("down")), PLAN, context)) is None
    assert asyncio.run(outline_message(Fake("không phải json"), PLAN, context)) is None
