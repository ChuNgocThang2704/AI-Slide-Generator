"""Kiểm tra viết hoa tiêu đề tiếng Việt kiểu câu, giữ từ viết tắt, tên riêng và chữ hoa sau dấu hai chấm."""

import unittest

from services.quality.title_case import sentence_case_deck_titles


class TitleCaseTests(unittest.TestCase):
    def _deck(self, *titles, notes=""):
        return {"title": titles[0], "slides": [
            {"title": t, "layout": "text_only", "bullets": ["Dịch vụ trên Google Cloud và Amazon EC2."], "notes": notes}
            for t in titles
        ]}

    def test_vietnamese_title_case_becomes_sentence_case(self):
        deck = self._deck("Tổng Quan Về Các Mô Hình Dịch Vụ Điện Toán Đám Mây", "Mục Tiêu Bài Học")
        sentence_case_deck_titles(deck)
        self.assertEqual(deck["slides"][0]["title"], "Tổng quan về các mô hình dịch vụ điện toán đám mây")
        self.assertEqual(deck["slides"][1]["title"], "Mục tiêu bài học")
        self.assertEqual(deck["title"], "Tổng quan về các mô hình dịch vụ điện toán đám mây")

    def test_keeps_acronyms_names_glosses_and_capital_after_colon(self):
        deck = self._deck(
            "Giao Thức TCP Và UDP Trong Mạng Internet",
            "Ứng Dụng Google Cloud Trong Giáo Dục",
            "Mô Hình Trách Nhiệm Chia Sẻ (Shared Responsibility)",
            "Phân Tích Tình Huống: Lựa Chọn Mô Hình Phù Hợp",
            "Lịch Sử Triều Nguyễn Và Kinh Đô Huế",
            notes="Triều Nguyễn đóng đô ở Huế.",
        )
        sentence_case_deck_titles(deck)
        self.assertEqual([s["title"] for s in deck["slides"]], [
            "Giao thức TCP và UDP trong mạng Internet",
            "Ứng dụng Google Cloud trong giáo dục",
            "Mô hình trách nhiệm chia sẻ (Shared Responsibility)",
            "Phân tích tình huống: Lựa chọn mô hình phù hợp",
            "Lịch sử triều Nguyễn và kinh đô Huế",
        ])

    def test_stray_capitals_the_deck_writes_in_lower_case_are_lowered(self):
        deck = self._deck(
            "Mô hình Trách nhiệm Chia sẻ (Shared Responsibility Model)",
            "Mô hình IaaS: Hạ tầng như một Dịch vụ",
            "Lịch sử Việt Nam và Điện toán",
            notes="Đây là trách nhiệm chia sẻ giữa các bên; dịch vụ điện toán; miền nam và nước Việt Nam.",
        )
        sentence_case_deck_titles(deck)
        self.assertEqual([s["title"] for s in deck["slides"]], [
            "Mô hình trách nhiệm chia sẻ (Shared Responsibility Model)",
            "Mô hình IaaS: Hạ tầng như một dịch vụ",
            "Lịch sử Việt Nam và điện toán",
        ])

    def test_leaves_sentence_case_and_english_titles_alone(self):
        deck = self._deck("Tổng kết và định hướng", "Overview Of Cloud Models", "Vai Trò AI")
        sentence_case_deck_titles(deck)
        self.assertEqual([s["title"] for s in deck["slides"]],
                         ["Tổng kết và định hướng", "Overview Of Cloud Models", "Vai Trò AI"])

    def test_cover_agenda_is_fixed_per_item(self):
        deck = {"title": "Đám mây", "slides": [{
            "title": "Đám mây", "layout": "intro",
            "bullets": ["Khái Niệm Và Bản Chất · Hạ Tầng Dưới Dạng Dịch Vụ (IaaS)"],
        }]}
        sentence_case_deck_titles(deck)
        self.assertEqual(deck["slides"][0]["bullets"], ["Khái niệm và bản chất · Hạ tầng dưới dạng dịch vụ (IaaS)"])

    def test_a_list_of_titles_in_the_notes_is_no_evidence_of_names(self):
        agenda = "Áp Lực Đô Thị Hóa Và Nhu Cầu Quy Hoạch · Lợi Ích Về Sức Khỏe Thể Chất · Tổng Kết Và Định Hướng"
        deck = {"title": "Bối cảnh giáo dục Và không gian sống xanh", "slides": [
            {"title": "Bối cảnh giáo dục Và không gian sống xanh", "layout": "intro", "bullets": [],
             "notes": f"Hôm nay chúng ta bàn về vấn đề này. {agenda}"},
            {"title": "Áp Lực Đô Thị Hóa Và Nhu Cầu Quy Hoạch", "layout": "text_only",
             "bullets": ["Đô thị hóa làm giảm diện tích cây xanh và sân chơi."], "notes": ""},
            {"title": "Tổng kết Và định hướng tương lai", "layout": "text_only",
             "bullets": ["Trường học cần kế hoạch trồng và chăm sóc cây ở Hà Nội."], "notes": "Tại Hà Nội, nhiều trường đã làm."},
        ]}
        sentence_case_deck_titles(deck)
        self.assertEqual([s["title"] for s in deck["slides"]], [
            "Bối cảnh giáo dục và không gian sống xanh",
            "Áp lực đô thị hóa và nhu cầu quy hoạch",
            "Tổng kết và định hướng tương lai",
        ])
        self.assertEqual(deck["title"], "Bối cảnh giáo dục và không gian sống xanh")


if __name__ == "__main__":
    unittest.main()


class HomographNameTests(unittest.TestCase):
    """Vietnamese names that are also ordinary words keep their capital in titles."""

    def _deck(self, title, body):
        return {"title": "Bài học", "slides": [
            {"title": "Bài học", "layout": "intro", "bullets": []},
            {"title": title, "layout": "text_only", "bullets": [body], "notes": ""},
        ]}

    def test_name_also_written_as_a_common_word_keeps_its_capital(self):
        cases = [
            ("Chính Sách Đối Ngoại Giữa Pháp Và Đức",
             "Sau năm 1871 quan hệ giữa Pháp và Đức căng thẳng, mỗi bên tìm biện pháp liên minh.",
             "Chính sách đối ngoại giữa Pháp và Đức"),
            ("Nội Dung Và Hệ Thức Của Định Luật Ôm",
             "Theo định luật Ôm, dây dẫn 24 ôm nối nguồn 12 vôn cho dòng 0,5 ampe.",
             "Nội dung và hệ thức của định luật Ôm"),
            ("Cấu Trúc Vòng Lặp Trong Lập Trình Python",
             "Trong ngôn ngữ Python, chạy tệp bằng lệnh python main.py.",
             "Cấu trúc vòng lặp trong lập trình Python"),
        ]
        for title, body, expected in cases:
            deck = self._deck(title, body)
            sentence_case_deck_titles(deck)
            self.assertEqual(deck["slides"][1]["title"], expected)
