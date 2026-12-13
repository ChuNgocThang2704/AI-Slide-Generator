"""Kiểm tra lượt soát độc lập cả bài: chỉ đổi đúng câu được trích, giải lại bài toán mà không xem đáp án của slide."""

import asyncio
import json

from services.quality.deck_review import apply_edit, review_deck


class FakeExtractor:
    """Answers by what is being asked, so the checks can run in any order."""

    def __init__(self, *, edits=None, wrong=None, fail=False):
        self.edits = edits or []
        self.wrong = wrong or []
        self.fail = fail
        self.solved = []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        if self.fail:
            raise RuntimeError("provider down")
        system = messages[0]["content"]
        if system.startswith("You are a subject-matter expert"):
            return "Xem từng slide.\n```json\n" + json.dumps({"edits": self.edits}) + "\n```"
        if system.startswith("Find every result"):
            return json.dumps({"items": [{"index": 1, "problem": "Tính 2 + 2"}] if self.wrong else []})
        if system.startswith("Each problem below was solved once"):
            self.screened = getattr(self, "screened", 0) + 1
            return json.dumps({"differs": [0] if self.wrong else []})
        if system.startswith("Solve the problem"):
            self.solved.append(messages[1]["content"])
            return "2 + 2 = 4\nRESULT: 4"
        return "So sánh xong.\n```json\n" + json.dumps({"edits": self.wrong}) + "\n```"


def _deck(layout="text_only"):
    return {"slides": [
        {"title": "Mở đầu", "layout": "intro", "bullets": ["Số học"], "notes": ""},
        {"title": "Ý nghĩa phép cộng", "layout": layout, "bullets": ["Ý nghĩa: gộp hai nhóm", "Kết quả: 2 + 2 = 5"], "notes": "Vậy bằng 5."},
    ]}


def _run(extractor, deck, **kwargs):
    return asyncio.run(review_deck(extractor, deck, **kwargs))


def test_an_edit_changes_only_the_quoted_text_and_leaves_the_input_alone():
    deck = _deck()
    edits = [{"index": 1, "field": "bullets", "quote": "gộp hai nhóm", "replacement": "gộp hai tập hợp"}]
    out = _run(FakeExtractor(edits=edits), deck)
    assert out["slides"][1]["bullets"] == ["Ý nghĩa: gộp hai tập hợp", "Kết quả: 2 + 2 = 5"]
    assert out["slides"][1]["title"] == deck["slides"][1]["title"]
    assert out["slides"][0] == deck["slides"][0]
    assert deck["slides"][1]["bullets"][0] == "Ý nghĩa: gộp hai nhóm"


def test_a_title_edit_does_not_touch_the_same_words_in_a_bullet():
    edits = [{"index": 1, "field": "title", "quote": "Ý nghĩa", "replacement": "ý nghĩa"}]
    out = _run(FakeExtractor(edits=edits), _deck())
    assert out["slides"][1]["title"] == "ý nghĩa phép cộng"
    assert out["slides"][1]["bullets"][0] == "Ý nghĩa: gộp hai nhóm"


def test_the_solver_sees_the_problem_but_never_the_slide_answer():
    wrong = [{"index": 1, "field": "bullets", "quote": "2 + 2 = 5", "replacement": "2 + 2 = 4"}]
    extractor = FakeExtractor(wrong=wrong)
    out = _run(extractor, _deck())
    assert out["slides"][1]["bullets"][1] == "Kết quả: 2 + 2 = 4"
    assert extractor.solved == ["Tính 2 + 2", "Tính 2 + 2"]


def test_nothing_to_correct_returns_the_same_deck():
    deck = _deck()
    assert _run(FakeExtractor(), deck) is deck


def test_a_failing_provider_never_blocks_the_deck():
    deck = _deck()
    assert _run(FakeExtractor(fail=True), deck) is deck


def test_a_quote_the_slide_does_not_contain_changes_nothing():
    deck = _deck()
    edits = [{"index": 1, "field": "bullets", "quote": "không có ở đây", "replacement": "x"}]
    assert _run(FakeExtractor(edits=edits), deck) is deck


def test_an_edit_that_loses_a_column_heading_is_rejected():
    deck = _deck("split_columns")
    deck["slides"][1]["bullets"] = ["Bài 1 - Bài 1: Tính tổng", "Bài 2 - Đoán số"]
    edits = [{"index": 1, "field": "bullets", "quote": "Bài 1 - Bài 1:", "replacement": "Bài 1:"}]
    assert _run(FakeExtractor(edits=edits), deck) is deck


def test_a_rewrite_or_markup_is_not_an_edit():
    deck = _deck()
    edits = [
        {"index": 1, "field": "bullets", "quote": "5", "replacement": "x" * 200},
        {"index": 1, "field": "bullets", "quote": "2 + 2 = 5", "replacement": r"2 + 2 = \sqrt{16}"},
        {"index": 0, "field": "title", "quote": "Mở đầu", "replacement": "Ngoài phạm vi"},
    ]
    assert _run(FakeExtractor(edits=edits), deck, only_indices=[1]) is deck


def test_reasoning_with_line_breaks_keeps_the_findings_and_a_bad_reply_is_retried():
    good = {"edits": [{"index": 1, "field": "bullets", "quote": "gộp hai nhóm", "replacement": "gộp hai tập hợp"}]}
    replies = ["không có khối json nào", "Slide 2 sai.\nCó xuống dòng.\n```json\n" + json.dumps(good) + "\n```"]

    class Flaky(FakeExtractor):
        async def _llm_completion_plain_text(self, messages, **kwargs):
            if messages[0]["content"].startswith("You are a subject-matter expert"):
                return replies.pop(0)
            return await super()._llm_completion_plain_text(messages, **kwargs)

    assert _run(Flaky(), _deck())["slides"][1]["bullets"][0] == "Ý nghĩa: gộp hai tập hợp"


def test_table_text_can_be_corrected():
    slide = {"title": "T", "bullets": [], "table": {"title": "Bảng", "headers": ["Cột A"], "rows": [["sai"]]}}
    assert apply_edit(slide, "sai", "đúng", "table")
    assert slide["table"]["rows"] == [["đúng"]]


def test_a_lecture_is_not_asked_about_or_edited_for_invented_project_outcomes():
    class Recorder(FakeExtractor):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.rubrics = []

        async def _llm_completion_plain_text(self, messages, **kwargs):
            if messages[0]["content"].startswith("You are a subject-matter expert"):
                self.rubrics.append(messages[0]["content"])
            return await super()._llm_completion_plain_text(messages, **kwargs)

    edit = {"index": 1, "field": "bullets", "kind": "unsupported_claim", "quote": "gộp hai nhóm", "replacement": "bài tập"}
    lecture = dict(_deck(), presentation_mode="lecture")
    extractor = Recorder(edits=[edit])
    assert _run(extractor, lecture) is lecture
    assert all("unsupported_claim" not in rubric for rubric in extractor.rubrics)

    presentation = dict(_deck(), presentation_mode="presentation")
    reviewed = _run(Recorder(edits=[edit]), presentation)
    assert reviewed["slides"][1]["bullets"][0] == "Ý nghĩa: bài tập"


def test_a_result_the_first_solution_confirms_is_not_solved_again():
    class Agrees(FakeExtractor):
        async def _llm_completion_plain_text(self, messages, **kwargs):
            if messages[0]["content"].startswith("Find every result"):
                return json.dumps({"items": [{"index": 1, "problem": "Tính 2 + 2"}]})
            if messages[0]["content"].startswith("Each problem below was solved once"):
                return json.dumps({"differs": []})
            return await super()._llm_completion_plain_text(messages, **kwargs)

    extractor = Agrees()
    deck = _deck()
    assert _run(extractor, deck) is deck
    assert len(extractor.solved) == 1


def test_a_problem_without_its_givens_is_not_computed():
    from services.quality.deck_review import _INCOMPLETE, _computed_by_code

    class Says:
        def __init__(self, reply):
            self.reply = reply

        async def _llm_completion_plain_text(self, *_args, **_kwargs):
            return self.reply

    async def ask(reply):
        problem = {"problem": "What does the sample program print?"}
        return await _computed_by_code(Says(reply), problem, asyncio.Semaphore(1))

    fence = chr(96) * 3
    assert asyncio.run(ask("INCOMPLETE")) == _INCOMPLETE
    assert asyncio.run(ask(chr(10).join([fence + "python", "INCOMPLETE", fence]))) == _INCOMPLETE


def test_a_problem_the_program_writer_calls_incomplete_is_still_solved_by_the_model():
    class CallsItIncomplete(FakeExtractor):
        async def _llm_completion_plain_text(self, messages, **kwargs):
            if messages[0]["content"].startswith("Write a short Python 3 program"):
                return "INCOMPLETE"
            return await super()._llm_completion_plain_text(messages, **kwargs)

    wrong = [{"index": 1, "field": "bullets", "quote": "2 + 2 = 5", "replacement": "2 + 2 = 4"}]
    extractor = CallsItIncomplete(wrong=wrong)
    out = _run(extractor, _deck())
    assert out["slides"][1]["bullets"][1] == "Kết quả: 2 + 2 = 4"
    assert extractor.solved == ["Tính 2 + 2", "Tính 2 + 2"]


def test_a_thin_slide_is_topped_up_without_new_figures(monkeypatch):
    import asyncio

    from services.quality import deck_review

    async def fake_ask(extractor, system, payload, *, max_tokens):
        return {"bullets": ["38% sinh viên chưa hài lòng về giá", "Giảm 90% phàn nàn", "Đề xuất khảo sát lại"]}

    monkeypatch.setattr(deck_review, "_ask", fake_ask)
    deck = {"slides": [{"title": "Bìa"}, {"title": "Giá", "bullets": ["62% hài lòng về giá"]}, {"title": "Hết"}]}

    after = asyncio.run(deck_review.top_up_thin_slides(None, deck, request="62% hài lòng về giá", source=""))

    assert after["slides"][1]["bullets"] == [
        "62% hài lòng về giá",
        "38% sinh viên chưa hài lòng về giá",
        "Đề xuất khảo sát lại",
    ]


def test_a_fact_correction_must_cite_the_reference_it_was_given():
    from services.quality.deck_review import _grounded

    reference = ("Sáng ngày 19 tháng 8, hàng chục vạn người dân ở Hà Nội kéo về quảng trường Nhà hát Lớn. "
                 "Ngày 25 tháng 8, hàng ngàn người tụ tập trước cửa Ngọ Môn.")
    against = {"kind": "wrong_fact", "field": "bullets", "quote": "Sáng 19/8 mít tinh tại Nhà hát Lớn.",
               "replacement": "Chiều tối 19/8 mít tinh tại Nhà hát Lớn.", "evidence": "Cuộc mít tinh diễn ra buổi tối."}
    assert not _grounded(against, reference)
    assert not _grounded({**against, "evidence": ""}, reference)
    cited = {"kind": "wrong_fact", "field": "bullets", "quote": "Ngày 30 tháng 8, người dân tụ tập trước Ngọ Môn.",
             "replacement": "Ngày 25 tháng 8, người dân tụ tập trước Ngọ Môn.",
             "evidence": "Ngày 25 tháng 8, hàng ngàn người  tụ tập trước cửa Ngọ Môn."}
    assert _grounded(cited, reference)
    assert not _grounded({**cited, "replacement": "Ngày 26 tháng 8, người dân tụ tập trước Ngọ Môn."}, reference)
    # Without a source or reference, and for titles or other kinds, nothing has to be cited.
    assert _grounded(against, "")
    assert _grounded({**against, "field": "title"}, reference)
    assert _grounded({**against, "kind": "language"}, reference)


def test_a_cited_sentence_about_something_else_does_not_ground_a_correction():
    from services.quality.deck_review import _grounded

    reference = ("Ngày 23 tháng 8, khởi nghĩa giành chính quyền ở Huế thắng lợi. "
                 "Ngày 24 tháng 8, quân Đồng minh tiến vào Đông Dương. "
                 "Năm 1941, Mặt trận Việt Nam Độc lập Đồng minh được thành lập. "
                 "Huỳnh Phú Sổ kết hợp các tổ chức Cao Đài, Hoà Hảo, Việt Nam Quốc dân đảng thành Mặt trận Quốc gia "
                 "Việt Nam Thống nhất.")
    date = {"kind": "wrong_fact", "field": "bullets",
            "quote": "Cuộc khởi nghĩa ở Huế giành thắng lợi ngày 23 tháng 8.",
            "replacement": "Cuộc khởi nghĩa ở Huế giành thắng lợi ngày 24 tháng 8.",
            "evidence": "Ngày 24 tháng 8, quân Đồng minh tiến vào Đông Dương."}
    assert not _grounded(date, reference)
    front = {"kind": "wrong_fact", "field": "bullets",
             "quote": "Cao Đài, Hoà Hảo, Việt Nam Quốc dân đảng kết hợp thành Mặt trận Quốc gia Việt Nam Thống nhất.",
             "replacement": "Cao Đài, Hoà Hảo, Việt Nam Quốc dân đảng kết hợp thành Mặt trận Việt Nam Độc lập Đồng minh.",
             "evidence": "Năm 1941, Mặt trận Việt Nam Độc lập Đồng minh được thành lập."}
    assert not _grounded(front, reference)
    # The right correction, the other way round, is grounded by the sentence that states it.
    back = {**front, "quote": front["replacement"], "replacement": front["quote"],
            "evidence": "Huỳnh Phú Sổ kết hợp các tổ chức Cao Đài, Hoà Hảo, Việt Nam Quốc dân đảng thành Mặt trận Quốc gia Việt Nam Thống nhất."}
    assert _grounded(back, reference)
