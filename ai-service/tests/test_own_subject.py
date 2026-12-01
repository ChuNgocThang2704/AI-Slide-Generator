"""Kiểm tra chặn kết quả bịa trong bài về chính dự án của người dùng; chủ đề chung không bị đụng tới."""

import asyncio
import json

from services.quality.own_subject import enforce_request_only_outcomes

REQUEST = "Slide bảo vệ đồ án: hệ thống quản lý thư viện, gồm bài toán, kiến trúc, kết quả và hướng phát triển."


class Scripted:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = 0

    async def _llm_completion_plain_text(self, *_args, **_kwargs):
        self.calls += 1
        return json.dumps(next(self.replies))


def deck():
    return {"slides": [
        {"title": "Bìa", "bullets": ["Quản lý thư viện"], "notes": "Xin chào."},
        {"title": "Kết quả kiểm thử", "bullets": ["Vượt qua mọi kịch bản kiểm thử"],
         "notes": "Hệ thống phản hồi dưới 500 ms."},
    ]}


def test_invented_outcomes_are_rewritten_into_what_will_be_reported():
    extractor = Scripted([
        {"unsupported": [{"index": 1, "reason": "invented test outcome and a 500 ms figure"}]},
        {"slides": [{"index": 1, "title": "Kết quả kiểm thử", "bullets": ["Kịch bản kiểm thử chức năng và tải"],
                     "notes": "Phần này trình bày các kịch bản đã kiểm thử và tiêu chí đánh giá."}]},
        {"unsupported": []},
    ])
    result = asyncio.run(enforce_request_only_outcomes(extractor, deck(), REQUEST))
    assert result["slides"][1]["bullets"] == ["Kịch bản kiểm thử chức năng và tải"]
    assert "500" not in result["slides"][1]["notes"]
    assert result["slides"][0] == deck()["slides"][0]
    assert extractor.calls == 3


def test_a_general_topic_is_left_alone():
    extractor = Scripted([{"unsupported": []}])
    result = asyncio.run(enforce_request_only_outcomes(extractor, deck(), "Bài giảng định luật Ôm"))
    assert result == deck() and extractor.calls == 1


def test_a_slide_still_flagged_after_two_repairs_keeps_its_repaired_text():
    again = {"unsupported": [{"index": 1, "reason": "still an outcome"}]}
    fixed = {"slides": [{"index": 1, "title": "Kết quả", "bullets": ["Sẽ báo cáo kết quả kiểm thử"], "notes": "Ghi chú."}]}
    extractor = Scripted([again, fixed, again, fixed, again])
    result = asyncio.run(enforce_request_only_outcomes(extractor, deck(), REQUEST))
    assert result["slides"][1]["bullets"] == ["Sẽ báo cáo kết quả kiểm thử"]


def test_a_failed_check_never_blocks_the_deck():
    class Broken:
        async def _llm_completion_plain_text(self, *_a, **_k):
            raise RuntimeError("down")

    assert asyncio.run(enforce_request_only_outcomes(Broken(), deck(), REQUEST)) == deck()


def test_a_lecture_is_not_audited_so_its_worked_examples_stay():
    extractor = Scripted([])
    lecture = {"presentation_mode": "lecture", **deck()}
    assert asyncio.run(enforce_request_only_outcomes(extractor, lecture, "Bài giảng vòng lặp for")) == lecture
    assert extractor.calls == 0


def test_issues_on_a_general_topic_are_ignored():
    extractor = Scripted([{"own_subject": False, "unsupported": [{"index": 1, "reason": "vague claim"}]}])
    result = asyncio.run(enforce_request_only_outcomes(extractor, deck(), "Tổng quan về chuyển đổi số"))
    assert result == deck() and extractor.calls == 1
