"""Chữ người dùng/AI đã viết không bị cắt đuôi hay bỏ vì ngắn."""

import unittest

from services.content.extractor import ContentExtractor


class BulletTextKeptTests(unittest.TestCase):
    def setUp(self):
        self.extractor = ContentExtractor.__new__(ContentExtractor)

    def test_complete_sentences_keep_their_last_words(self):
        for text in [
            "Nhóm cần phân công rõ để dự án sớm hoàn thành.",
            "Dữ liệu được lưu ở bộ nhớ trong.",
            "Thuật toán này cho kết quả tốt hơn trước.",
            "Mô hình giúp doanh nghiệp tiết kiệm chi phí, thời gian.",
        ]:
            self.assertEqual(self.extractor._repair_incomplete_tail(text), text)

    def test_only_loose_punctuation_is_removed(self):
        self.assertEqual(self.extractor._repair_incomplete_tail("Chi phí thấp ,"), "Chi phí thấp.")

    def test_short_bullets_stay_on_the_slide(self):
        bullets = ["Giá rẻ.", "Dễ dùng.", "Đạt 95%.", "Hệ thống chạy ổn định cả ngày."]
        deck = self.extractor._normalize_structured_content(
            {"title": "T", "slides": [{"title": "Ưu điểm", "bullets": bullets}]})
        self.assertEqual(deck["slides"][0]["bullets"], bullets)
