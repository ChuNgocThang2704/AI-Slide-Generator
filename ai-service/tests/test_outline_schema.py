"""Lược đồ ép cấu trúc: đúng số slide, giới hạn ý theo vai trò, vai trò dàn ý thuộc tập cho phép."""
import asyncio

from services.deck.outline_schema import author_schema, plan_schema


def _outline(*roles):
    return [{"title": f"S{i}", "pedagogical_role": role} for i, role in enumerate(roles)]


def test_the_author_schema_forces_one_slide_per_outline_item_with_role_limits():
    schema = author_schema(_outline("concept", "concept", "worked_example", "learning_objectives", "summary"))
    slides = schema["properties"]["slides"]
    assert slides["minItems"] == slides["maxItems"] == 5 and slides["items"] is False
    limits = [item["properties"]["bullets"]["maxItems"] for item in slides["prefixItems"]]
    assert limits == [3, 6, 8, 6, 8]          # cover, body, example, body, closing
    assert schema["required"] == ["title", "slides"]


def test_the_plan_schema_forces_the_body_count_and_the_role_set():
    schema = plan_schema(9, {"concept", "summary", "practice"})
    outline = schema["properties"]["outline"]
    assert outline["minItems"] == outline["maxItems"] == 9
    assert outline["items"]["properties"]["pedagogical_role"]["enum"] == ["concept", "practice", "summary"]


def test_a_schema_reaches_the_self_hosted_server_and_gemini_does_not_need_it(monkeypatch):
    from services.content.extractor import ContentExtractor
    from services.llm import client

    seen = {}

    async def primary(payload, **_kwargs):
        seen.update(payload)
        return "{}"

    monkeypatch.setattr(client, "_primary_host_completion", primary)
    extractor = ContentExtractor()
    schema = {"type": "object", "properties": {}}
    asyncio.run(extractor._llm_completion_plain_text([{"role": "user", "content": "x"}], json_mode=True, json_schema=schema))
    assert seen["response_format"] == {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}}
    seen.clear()
    asyncio.run(extractor._llm_completion_plain_text([{"role": "user", "content": "x"}], json_mode=True))
    assert seen["response_format"] == {"type": "json_object"}


def test_a_long_deck_part_that_adds_its_own_opening_keeps_one_slide_per_outline_item():
    """Bài 30 slide 13/12: nhóm thứ hai tự thêm slide giới thiệu và "Mục tiêu bài học" rồi bỏ hai mục cuối của nó.
    Mỗi nhóm giờ chỉ nhận mục của mình, được viết thừa và slide thừa bị bỏ theo dàn ý."""
    import json as _json
    from services.deck.outline_first import _author_in_batches

    outline = [{"title": f"Chủ đề số {n}", "purpose": f"Dạy chủ đề {n}", "pedagogical_role": "concept"} for n in range(1, 21)]
    outline[0]["pedagogical_role"] = "concept"
    outline[-1]["pedagogical_role"] = "summary"
    seen = []

    class Fake:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            payload = _json.loads(messages[-1]["content"])
            items = payload["locked_outline"]
            seen.append((payload["part_position"], len(items), kwargs["json_schema"]["properties"]["slides"]["maxItems"]))
            slides = [{"title": item["title"], "bullets": ["x"], "notes": "n"} for item in items]
            if payload["part_position"]["from_slide"] > 1:   # the second part opens with slides of its own
                slides = [{"title": "Giới thiệu bài học", "bullets": ["x"], "notes": "n"},
                          {"title": "Mục tiêu bài học", "bullets": ["x"], "notes": "n"}] + slides
            return _json.dumps({"title": "Bài", "slides": slides}, ensure_ascii=False)

    deck = asyncio.run(_author_in_batches(Fake(), [{"role": "system", "content": "s"}, {"role": "user", "content": "{}"}],
                                          {"source": ""}, {"outline": outline}))
    assert [slide["title"] for slide in deck["slides"]] == [item["title"] for item in outline]
    assert seen[0][0] == {"from_slide": 1, "to_slide": 10, "deck_slides": 20} and seen[0][1] == 10
    assert all(limit == count + 3 for _, count, limit in seen)


def test_a_group_the_model_cannot_write_whole_is_written_as_two_halves():
    import json as _json
    from services.deck.outline_first import _author_in_batches

    outline = [{"title": f"Chủ đề số {n}", "purpose": f"Dạy chủ đề {n}", "pedagogical_role": "concept"} for n in range(1, 21)]
    outline[-1]["pedagogical_role"] = "summary"

    class Fake:
        async def _llm_completion_plain_text(self, messages, **kwargs):
            items = _json.loads(messages[-1]["content"])["locked_outline"]
            # Ten items in one reply never come back complete; five do.
            slides = [{"title": item["title"], "bullets": ["x"], "notes": "n"} for item in items]
            return _json.dumps({"title": "Bài", "slides": slides[:4] if len(items) > 5 else slides}, ensure_ascii=False)

    deck = asyncio.run(_author_in_batches(Fake(), [{"role": "system", "content": "s"}, {"role": "user", "content": "{}"}],
                                          {"source": ""}, {"outline": outline}))
    assert [slide["title"] for slide in deck["slides"]] == [item["title"] for item in outline]


def test_program_in_the_code_field_becomes_one_multi_line_bullet():
    """Model viết code thành một câu liền khi để lẫn trong ý; trường `code` cho nó viết từng dòng thật."""
    from services.deck.outline_first import _fold_code

    deck = {"slides": [
        {"title": "Cài đặt", "bullets": ["Ngăn xếp cài bằng mảng."], "notes": "n",
         "code": "```python\nclass Stack:\n    def __init__(self):\n        self.items = []\n```"},
        {"title": "Khác", "bullets": ["Không có code."], "notes": "n", "code": ""},
    ]}
    out = _fold_code(deck)
    assert out["slides"][0]["bullets"] == ["Ngăn xếp cài bằng mảng.", "class Stack:\n    def __init__(self):\n        self.items = []"]
    assert "code" not in out["slides"][0] and out["slides"][1]["bullets"] == ["Không có code."]


def test_author_schema_has_a_code_field_without_a_length_cap():
    from services.deck.outline_schema import author_schema

    slide = author_schema([{"pedagogical_role": "concept"}] * 3)["properties"]["slides"]["prefixItems"][1]
    assert slide["properties"]["code"] == {"type": "string"}


def test_density_counts_the_lines_a_slide_shows_but_not_its_program():
    from services.deck.outline_first import _authored_deck_problems

    trace = "Trace:\n" + "\n".join(f"{i}. step" for i in range(1, 12))
    program = "for x in xs:\n    if x < 0:\n        count += 1"
    body = {"title": "Ví dụ", "bullets": [program, trace], "pedagogical_role": "worked_example"}
    deck = {"slides": [{"title": "Bìa", "bullets": ["a"]}, body, {"title": "Kết", "bullets": ["b"], "pedagogical_role": "summary"}]}
    assert any("shows 12 lines" in p for p in _authored_deck_problems(deck, 3))
    body["bullets"] = [program, "Trace: two steps"]
    assert _authored_deck_problems(deck, 3) == []
