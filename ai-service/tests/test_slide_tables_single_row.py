"""Bảng AI dựng chỉ có một dòng thì bị bỏ, slide giữ gạch đầu dòng."""

import asyncio

from services.visuals.tables import build_table_specs_for_slides


class TableWriter:
    def __init__(self, spec):
        self.spec = spec

    async def extract_table_spec(self, _slide):
        return self.spec


def _build(spec):
    # Only the single-row shape check is under test here, not the data review that follows table building.
    slide = {"title": "Thách thức", "bullets": ["Công cụ cũ: sổ tay, Excel", "Hậu quả: trùng lịch, quên nhắc"]}
    deck = {"slides": [slide]}
    tables = asyncio.run(build_table_specs_for_slides(TableWriter(spec), deck, visual_plan={0: "table"}))
    return tables, slide


def test_a_single_row_table_is_dropped_and_the_bullets_stay(monkeypatch):
    monkeypatch.setattr("services.visuals.data_review.VISUAL_DATA_REVIEW_ENABLE", False)
    tables, slide = _build({"title": "T", "headers": ["Công cụ cũ", "Hậu quả"],
                            "rows": [["sổ tay, Excel", "trùng lịch, quên nhắc"]]})
    assert tables == {} and len(slide["bullets"]) == 2


def test_a_table_with_rows_to_compare_is_kept(monkeypatch):
    monkeypatch.setattr("services.visuals.data_review.VISUAL_DATA_REVIEW_ENABLE", False)
    tables, _ = _build({"title": "T", "headers": ["Công cụ", "Hậu quả"],
                        "rows": [["sổ tay", "trùng lịch"], ["Excel", "quên nhắc"]]})
    assert 0 in tables
