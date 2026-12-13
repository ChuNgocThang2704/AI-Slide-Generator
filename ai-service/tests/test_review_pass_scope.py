"""Lượt soát chỉ sửa đúng phần nó được giao: không xoá bảng, biểu đồ, tiêu đề, không chép bảng thành chữ."""
import asyncio
import json

from services.quality.deck_coherence import _restates_table
from services.quality.source_faithfulness import _repair_once

TABLE = {"headers": ["Đặc điểm", "Hành tinh đất đá", "Hành tinh khí khổng lồ"],
         "rows": [["Gồm", "Thủy, Kim, Trái Đất, Hỏa", "Mộc, Thổ, Thiên Vương, Hải Vương"], ["Kích thước", "Nhỏ", "Rất lớn"]]}


def test_bullets_that_only_restate_the_table_are_recognised():
    assert _restates_table(["Bảng so sánh:", "Đặc điểm: Gồm", "Đặc điểm: Kích thước", "Hành tinh đất đá: Nhỏ"], TABLE)
    assert not _restates_table(["Hành tinh đất đá nhỏ, có bề mặt rắn.", "Khí khổng lồ rất lớn, đều có vành đai."], TABLE)
    assert not _restates_table(["Đặc điểm: Gồm"], None)


def test_a_source_repair_keeps_the_title_table_and_layout():
    class Repairer:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            return json.dumps({"slides": [{"index": 0, "title": "Tiêu đề khác", "bullets": ["Hành tinh đất đá nhỏ."],
                                           "notes": "Ghi chú đã sửa."}]}, ensure_ascii=False)

    deck = {"slides": [{"title": "So sánh hai nhóm hành tinh", "bullets": ["Sao Kim nóng nhất vì gần nhất."],
                        "notes": "Ghi chú cũ.", "table": TABLE, "layout": "text_table"}]}
    repaired = asyncio.run(_repair_once(Repairer(), deck, "nguồn", [{"index": 0, "reason": "sai"}]))
    slide = repaired["slides"][0]
    assert slide["title"] == "So sánh hai nhóm hành tinh" and slide["table"] == TABLE and slide["layout"] == "text_table"
    assert slide["bullets"] == ["Hành tinh đất đá nhỏ."] and slide["notes"] == "Ghi chú đã sửa."


def test_a_source_repair_never_adds_bullets():
    class Filler:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            return json.dumps({"slides": [{"index": 0, "bullets": ["a", "b", "c"], "notes": "Ghi chú."}]})

    deck = {"slides": [{"title": "Phân loại", "bullets": [], "notes": "Cũ.", "table": TABLE, "layout": "text_table"}]}
    slide = asyncio.run(_repair_once(Filler(), deck, "nguồn", [{"index": 0, "reason": "sai"}]))["slides"][0]
    assert slide["bullets"] == [] and slide["notes"] == "Ghi chú."



def test_review_edits_are_read_with_latex_and_without_a_fence():
    from services.quality.deck_review import _edits_block

    fenced = 'Lý do...\n```json\n{"edits": [{"index": 1, "bullets": ["$\\frac{1}{2}$ và \\Delta"]}]}\n```'
    assert _edits_block(fenced)["edits"][0]["bullets"] == ["$\\frac{1}{2}$ và \\Delta"]
    bare = 'Suy luận xong. {"edits": [{"index": 0, "title": "A"}]}'
    assert _edits_block(bare)["edits"] == [{"index": 0, "title": "A"}]
    assert _edits_block("không có gì") is None


def test_the_notes_pass_leaves_multi_line_bullets_alone():
    from services.quality import text_review

    async def no_change(extractor, structured, **kwargs):
        return structured, []

    deck = {"slides": [{"title": "Loop – example", "bullets": ["for i in range(3):\n    print(i)"], "notes": "n"}]}
    original = text_review._review_speaker_notes
    text_review._review_speaker_notes = no_change
    try:
        out = asyncio.run(text_review.improve_speaker_notes_quality(None, deck))
    finally:
        text_review._review_speaker_notes = original
    assert out["slides"][0]["bullets"] == ["for i in range(3):\n    print(i)"]
    assert out["slides"][0]["title"] == "Loop – example"


def test_an_empty_review_replacement_removes_the_bullet():
    from services.quality.deck_review import apply_edit

    slide = {"title": "Metrics", "bullets": ["Counter: tích lũy.", "Pull-based: kéo dữ liệu."], "notes": ""}
    assert apply_edit(slide, "Pull-based: kéo dữ liệu.", "", "bullets")
    assert slide["bullets"] == ["Counter: tích lũy."]


def test_repairs_numbered_one_off_go_to_the_slides_they_edit():
    """Bài khảo sát 12/12: AI đánh số lệch một, nội dung slide sau ghi đè slide trước cả bài."""
    from services.quality.repair_target import targets_in_order

    originals = {
        3: {"bullets": ["Chỉ 28% sinh viên hài lòng với internet.", "Hơn 70% sinh viên gặp sự cố mạng."]},
        4: {"bullets": ["Vệ sinh: tăng nhân lực dọn dẹp.", "Internet: lắp thêm điểm phát sóng."]},
    }
    replies = [
        {"index": 3, "bullets": ["Vệ sinh: tăng nhân lực dọn dẹp.", "Internet: lắp thêm điểm phát sóng (đề xuất)."]},
        {"index": 2, "bullets": ["Chỉ 28% sinh viên hài lòng với internet."]},
        {"index": 4, "bullets": ["Một nội dung hoàn toàn khác về giá thuê phòng."]},
    ]
    placed = targets_in_order(replies, originals)
    assert placed[4]["bullets"][1].endswith("(đề xuất).")
    assert placed[3]["bullets"] == ["Chỉ 28% sinh viên hài lòng với internet."]


def test_a_repair_that_pastes_the_source_in_another_language_is_refused():
    """Bài tiếng Anh 12/12: lượt soát nguồn thay slide bằng đoạn tài liệu tiếng Việt chép nguyên văn."""
    from services.quality.repair_target import is_an_edit

    slide = {"bullets": ["Shift from monitoring to observability.", "Master the three pillars.",
                         "Correlate signals to debug faster."]}
    pasted = ["Monitoring (Giám sát) \"Hệ thống có đang hoạt động không?\" Tập trung vào các chỉ số đã biết."]
    assert not is_an_edit(slide, pasted)
    assert is_an_edit(slide, ["Shift from monitoring to observability.", "Master the three pillars."])


def test_a_section_number_does_not_lower_the_first_word_of_a_title():
    from services.quality.title_case import sentence_case_title

    assert sentence_case_title("5.2. Tám Hành Tinh Và Phân Loại", set(), set()).startswith("5.2. Tám")


def test_a_pass_named_in_the_disabled_list_is_skipped(monkeypatch):
    from services.quality import pass_telemetry

    monkeypatch.setattr(pass_telemetry, "DISABLED_QUALITY_PASSES", frozenset({"deck_review"}))

    async def boom(deck):
        raise AssertionError("a disabled pass must not run")

    class Owner:
        pass

    deck = {"slides": [{"title": "A"}]}
    out = asyncio.run(pass_telemetry.run_measured_deck_pass(Owner(), "deck_review", deck, boom))
    assert out is deck


def test_one_slow_connection_does_not_send_every_call_to_the_backup_model(monkeypatch):
    """Một lần kết nối chậm lúc ba bài chạy cùng lúc đã chuyển mọi lời gọi sang Gemini ba phút (12/12)."""
    import httpx
    from services.llm import client

    attempts = []

    class Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            attempts.append(1)
            if len(attempts) == 1:
                raise httpx.ConnectTimeout("slow")
            return Resp()

    async def no_sleep(_):
        return None

    monkeypatch.setattr(client.httpx, "AsyncClient", Client)
    monkeypatch.setattr(client, "llm_primary_base_url", lambda: "http://host")
    monkeypatch.setattr(client, "primary_host_ready", lambda: True)
    monkeypatch.setattr(client.asyncio, "sleep", no_sleep)
    before = client._PRIMARY_HOST_DOWN_UNTIL[0]
    assert asyncio.run(client._primary_host_completion({"messages": [], "max_tokens": 10})) == "{}"
    assert len(attempts) == 2 and client._PRIMARY_HOST_DOWN_UNTIL[0] == before
