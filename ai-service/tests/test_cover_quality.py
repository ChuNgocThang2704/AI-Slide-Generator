"""Kiểm tra trang bìa: định nghĩa dài thành dòng phụ nêu phạm vi, bìa ngắn giữ nguyên, không bịa dòng phụ."""

from services.deck.cover_quality import normalize_cover


def test_verbose_definition_cover_becomes_scope_preview_without_losing_detail():
    deck = {"slides": [
        {"title": "Trí tuệ nhân tạo", "layout": "intro", "bullets": [
            "Định nghĩa AI: Hệ thống mô phỏng trí tuệ con người.",
            "Tầm quan trọng: AI thay đổi cách học tập.",
        ], "notes": "Chào các bạn."},
        {"title": "Mục tiêu học tập", "layout": "text_only"},
        {"title": "Lịch sử AI", "layout": "text_only"},
        {"title": "Ứng dụng AI", "layout": "text_only"},
        {"title": "Đạo đức AI", "layout": "text_only"},
        {"title": "Kết luận", "layout": "thankyou"},
    ]}

    normalize_cover(deck)

    assert deck["slides"][0]["bullets"][0].startswith("Lịch sử AI · ")
    assert "Từ " not in deck["slides"][0]["bullets"][0]
    assert "Định nghĩa AI:" in deck["slides"][0]["notes"]
    assert "Tầm quan trọng:" in deck["slides"][0]["notes"]


def test_short_cover_is_preserved():
    deck = {"slides": [
        {"title": "AI", "layout": "intro", "bullets": ["Từ lịch sử đến ứng dụng trong đời sống"]},
        {"title": "Body", "layout": "text_only"},
    ]}
    assert normalize_cover(deck)["slides"][0]["bullets"] == ["Từ lịch sử đến ứng dụng trong đời sống"]


def test_no_body_topic_does_not_invent_subtitle():
    deck = {"slides": [
        {"title": "AI", "layout": "intro", "bullets": ["Definition: some fact"]},
        {"title": "Summary", "layout": "thankyou"},
    ]}
    assert normalize_cover(deck)["slides"][0]["bullets"] == ["Definition: some fact"]


def test_preview_skips_framing_slides_and_reads_without_colons():
    deck = {"slides": [
        {"title": "Chuẩn hóa CSDL", "layout": "intro", "bullets": ["Định nghĩa: quá trình tổ chức dữ liệu"]},
        {"title": "Mục tiêu Bài học", "layout": "split_columns"},
        {"title": "Đặt vấn đề: Dị thường trong bảng DANGKY", "layout": "text_only"},
        {"title": "Phụ thuộc hàm", "layout": "text_only"},
        {"title": "Executive Summary: A Year", "layout": "text_only"},
        {"title": "Tổng kết", "layout": "thankyou"},
    ]}
    subtitle = normalize_cover(deck)["slides"][0]["bullets"][0]
    assert subtitle == "Đặt vấn đề – Dị thường trong bảng DANGKY · Phụ thuộc hàm"
    assert ":" not in subtitle
