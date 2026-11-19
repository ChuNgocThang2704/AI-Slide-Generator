"""Đo services/quality/deck_review.py tìm được lỗi thật đến đâu và có để yên phần viết đúng không.

Có gọi AI (tốn hạn mức). Chạy ở nơi có môi trường của AI service:

    python benchmarks/evaluate_review.py [--set dev|heldout|clean] [--runs 1] [--out result.json]

Một lỗi tính là bắt được khi câu sai đã mất và (nếu có) câu sửa chấp nhận được xuất hiện ("a|b" là a hoặc b).
Ca sạch tính là báo nhầm khi có bất kỳ chữ nào bị đổi. Chỉ chỉnh tiêu chí trên bộ `dev`; bộ `heldout` không dùng
để viết lời nhắn, nên con số của nó cho biết lượt soát làm tốt đến đâu với lỗi nó không được viết riêng cho.
Ca mới thêm vào `heldout` trước.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))


def slide_text(slide: dict) -> str:
    return json.dumps(slide, ensure_ascii=False)


def score_case(case: dict, reviewed: dict) -> dict:
    slides = reviewed.get("slides") or []
    if case["set"] == "clean":
        changed = [i for i, (a, b) in enumerate(zip(case["slides"], slides)) if a != b]
        return {"id": case["id"], "set": "clean", "ok": not changed, "after": slides if changed else None}
    scope = slides if case.get("wrong_slide") is None else [slides[case["wrong_slide"]]]
    text = " ".join(slide_text(slide) for slide in scope)
    gone = not any(wrong in text for wrong in case.get("wrong", []))
    fixed = all(any(option in text for option in need.split("|")) for need in case.get("fixed_contains", []))
    return {"id": case["id"], "set": case["set"], "ok": gone and fixed, "gone": gone, "fixed": fixed, "after": slides}


def summarize(results: list[dict]) -> dict:
    summary = {}
    for name in ("dev", "heldout", "clean"):
        rows = [row for row in results if row["set"] == name]
        if rows:
            summary[name] = {"passed": sum(row["ok"] for row in rows), "total": len(rows)}
    return summary


async def run(cases: list[dict], runs: int, concurrency: int = 4) -> list[dict]:
    from services.content.extractor import ContentExtractor
    from services.quality.deck_review import review_deck
    from core.config import GEMINI_MODEL

    gate = asyncio.Semaphore(concurrency)

    async def one(case: dict) -> dict:
        async with gate:
            deck = {"slides": json.loads(json.dumps(case["slides"]))}
            reviewed = await review_deck(
                ContentExtractor(model_name=GEMINI_MODEL), deck, request=case.get("request", ""), source=case.get("source", "")
            )
            return score_case(case, reviewed)

    return await asyncio.gather(*(one(case) for _ in range(runs) for case in cases))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", default="", choices=["", "dev", "heldout", "clean"])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    cases = json.loads((Path(__file__).parent / "review_defects.json").read_text(encoding="utf-8"))
    if args.set:
        cases = [case for case in cases if case["set"] == args.set]
    results = asyncio.run(run(cases, args.runs))
    for row in results:
        print(("OK  " if row["ok"] else "MISS"), row["set"], row["id"], flush=True)
    summary = summarize(results)
    print(json.dumps(summary, ensure_ascii=False))
    if args.out:
        Path(args.out).write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
