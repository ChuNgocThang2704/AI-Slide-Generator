import asyncio
import json

from services.quality.foreign_script import fix_foreign_script, foreign_runs, foreign_script_slots


class _Fake:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        self.calls.append(messages)
        return json.dumps({"text": self.replies.pop(0)}, ensure_ascii=False)


def _deck(bullet):
    return {"title": "Vòng tuần hoàn nước", "slides": [{"title": "Dòng chảy", "bullets": [bullet], "notes": "Ghi chú."}]}


def test_finds_only_scripts_missing_from_the_source():
    assert foreign_runs("Dòng chảy là phần vật liệu để汇入 các biển.") == ["汇入"]
    assert foreign_runs("Ký hiệu $\\Delta$ và α, β là chữ Hy Lạp.") == []
    assert foreign_runs("Chữ 水 nghĩa là nước.", allowed="Bài học chữ Hán: 水 là nước") == []


def test_rewrites_only_the_text_with_foreign_characters():
    deck = _deck("Dòng chảy là phần vật liệu để汇入 các biển.")
    fake = _Fake(["Dòng chảy là phần vật liệu để đổ vào các biển."])
    out = asyncio.run(fix_foreign_script(fake, deck, allowed="", language="vi"))
    assert out["slides"][0]["bullets"] == ["Dòng chảy là phần vật liệu để đổ vào các biển."]
    assert len(fake.calls) == 1
    assert "汇入" in fake.calls[0][0]["content"]


def test_keeps_text_when_the_fix_still_has_foreign_characters():
    deck = _deck("Nước để汇入 biển.")
    out = asyncio.run(fix_foreign_script(_Fake(["Nước 流入 biển."]), deck, allowed="", language="vi"))
    assert out["slides"][0]["bullets"] == ["Nước để汇入 biển."]


def test_clean_deck_makes_no_call():
    fake = _Fake([])
    deck = _deck("Dòng chảy đổ vào các biển.")
    assert not foreign_script_slots(deck, "")
    asyncio.run(fix_foreign_script(fake, deck, allowed="", language="vi"))
    assert fake.calls == []


def test_whole_sentences_in_the_other_language_are_found_but_names_and_code_are_not():
    from services.quality.foreign_script import off_language_sentences

    assert off_language_sentences("Class SinhVien definition with private fields: maSinhVien (String).", "vi")
    assert off_language_sentences("Step 1: Execute $result = a / b$ inside try block", "vi")
    assert off_language_sentences("Nhiệt độ Trái Đất tăng làm tốc độ bay hơi nhanh hơn.", "en")
    for fine in ("Sử dụng ArrayList để lưu danh sách sinh viên có thứ tự.",
                 "TaiKhoanNganHang tk = new TaiKhoanNganHang(\"123\", 2000);",
                 "FileReader, FileWriter, BufferedReader, InputStream, OutputStream",
                 "Phương thức getInstance() kiểm tra null trước khi khởi tạo instance",
                 "for i in range(5):\n    print(i)"):
        assert off_language_sentences(fine, "vi") == [], fine
    assert off_language_sentences("The range(n) function generates a sequence from 0 to n.", "en") == []
