"""Kiểm tra ký hiệu toán học, logic và mã chương trình không bị mất khi làm sạch chữ AI viết trên slide."""
import pytest

from services.content.slide_normalizer import SlideNormalizerMixin
from services.quality.text_review import _sanitize_inline_markup
from services.quality.slide_text import plain_slide_text

CLEANERS = [SlideNormalizerMixin()._sanitize_inline_markup, _sanitize_inline_markup, plain_slide_text]


@pytest.mark.parametrize("clean", CLEANERS)
@pytest.mark.parametrize("text", [
    "KHACHHANG = KHACHHANG_BAC ∪ KHACHHANG_TRUNG ∪ KHACHHANG_NAM",
    "σ KhuVuc='Bac'(KHACHHANG) ⋈ DONHANG",
    "Phụ thuộc hàm: MaSV → HoTen, Lop",
    "∀x ∈ A: x ≥ 0 ⇒ √x xác định",
    "Tổng ∑ xᵢ, π ≈ 3.14, Δt ≠ 0",
    "Độ phức tạp O(n²) và O(log₂ n)",
    "Điều kiện: x < 5 và y > 3",
    "Khai báo List<Integer> trong Java",
    "Giá 1.000.000₫, tăng 25%, 37°C",
])
def test_notation_is_kept(clean, text):
    assert clean(text) == text


@pytest.mark.parametrize("clean", CLEANERS)
def test_markup_and_decoration_still_go(clean):
    assert clean("dữ liệu <b>phân tán</b> trên <span class=\"x\">nhiều</span> trạm<br/>") == "dữ liệu phân tán trên nhiều trạm"
    assert clean("• ✅ Ưu điểm ★ nhanh 🚀") == "Ưu điểm nhanh"
    assert clean("→ Ý chính có mũi tên đầu dòng") == "Ý chính có mũi tên đầu dòng"


@pytest.mark.parametrize("clean", CLEANERS)
def test_compatibility_forms_are_folded(clean):
    assert clean("ＡＢＣ：ﬁ") == "ABC:fi"
