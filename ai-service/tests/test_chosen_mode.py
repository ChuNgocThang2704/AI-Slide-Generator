"""Chế độ người dùng chọn trên form (bài giảng hay thuyết trình) được giữ tới hết bài, không bị ghi đè thành mặc định.

Test đi qua đúng các bước thật của `extract_and_structure`; chỉ bước thu hẹp tài liệu và bước lập dàn ý, viết bài (hai
chỗ gọi AI) được thay bằng bản giả ghi lại chế độ mà chúng nhìn thấy.
"""

import asyncio

import pytest

from services.content.factory import new_task_extractor

SOURCE = "Phương trình bậc hai có dạng ax² + bx + c = 0 với a khác 0. Biệt thức Δ = b² − 4ac quyết định số nghiệm. " * 6


def _run(chosen):
    extractor = new_task_extractor("t-mode")
    extractor._chosen_mode = chosen
    seen = {}

    async def focus(raw, instruction, max_chars=0):
        return raw[: len(raw) // 2]  # narrows the source, so the steps store an updated context

    async def write_outline_first(**_):
        seen["mode"] = extractor._presentation_mode
        seen["provider"] = extractor._mode_decision.get("provider")
        seen["language"] = extractor._slide_lang_hint
        return {"title": "Phương trình bậc hai", "slides": [{"title": "Biệt thức", "bullets": ["Δ = b² − 4ac"]}]}

    extractor._focus_document_scope = focus
    extractor._write_outline_first = write_outline_first
    deck = asyncio.run(extractor.extract_and_structure(
        SOURCE, target_slides_override=6, source_is_document=True, user_instruction="Soạn bài 6 slide",
    ))
    return seen, deck


@pytest.mark.parametrize("chosen", ["lecture", "presentation"])
def test_the_mode_the_user_chose_survives_the_real_steps(chosen):
    seen, deck = _run(chosen)
    assert seen["mode"] == chosen
    assert seen["provider"] == "user"
    assert deck.get("presentation_mode") == chosen


def test_the_language_found_at_the_start_is_kept():
    seen, _ = _run("lecture")
    assert seen["language"] == "vi"
