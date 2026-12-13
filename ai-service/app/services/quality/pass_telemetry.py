"""Đo các lượt soát và sửa bài mà không ghi nội dung: lượt nào chạy, đổi bao nhiêu slide và trường nào, mất bao lâu,
bị bỏ qua vì lý do gì.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Awaitable, Callable, Dict, List

from core.config import DISABLED_QUALITY_PASSES


_TRACKED_FIELDS = (
    "title", "bullets", "notes", "pedagogical_role", "layout", "table", "chart", "source_pages"
)


def _digest(value: Any) -> str:
    """Băm nội dung để so hai phiên bản có giống nhau không."""
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8", errors="ignore")).hexdigest()


def _slide_changes(before: Dict[str, Any], after: Dict[str, Any]) -> tuple[list[int], list[str]]:
    """So bài trước và sau một lượt để biết slide nào, trường nào đã đổi."""
    previous = before.get("slides") or []
    current = after.get("slides") or []
    changed_indices = []
    changed_fields = set()
    for index in range(max(len(previous), len(current))):
        left = previous[index] if index < len(previous) and isinstance(previous[index], dict) else {}
        right = current[index] if index < len(current) and isinstance(current[index], dict) else {}
        fields = [field for field in _TRACKED_FIELDS if _digest(left.get(field)) != _digest(right.get(field))]
        if fields:
            changed_indices.append(index)
            changed_fields.update(fields)
    return changed_indices, sorted(changed_fields)


async def run_measured_deck_pass(
    owner: Any,
    name: str,
    deck: Dict[str, Any],
    operation: Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]],
    *,
    skip_reason: str = "",
) -> Dict[str, Any]:
    """Chạy một lượt xử lý như cũ và chỉ ghi lại số đo (thời gian, số lần gọi AI, slide nào đổi), không ghi nội dung."""
    if not skip_reason and str(name) in DISABLED_QUALITY_PASSES:
        skip_reason = "disabled by DISABLED_QUALITY_PASSES"
    started = time.perf_counter()
    llm_before = len(getattr(owner, "_llm_call_ledger", []) or [])
    result = deck if skip_reason else await operation(deck)
    llm_after = len(getattr(owner, "_llm_call_ledger", []) or [])
    changed_indices, changed_fields = _slide_changes(deck, result)
    event = {
        "pass": str(name),
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        "llm_calls": max(0, llm_after - llm_before),
        "input_slides": len(deck.get("slides") or []),
        "output_slides": len(result.get("slides") or []),
        "changed_slide_count": len(changed_indices),
        "changed_slide_indices": changed_indices,
        "changed_fields": changed_fields,
        "no_effect": not changed_indices and len(deck.get("slides") or []) == len(result.get("slides") or []),
        "skipped": bool(skip_reason),
    }
    if skip_reason:
        event["skip_reason"] = str(skip_reason)[:120]
    ledger = getattr(owner, "_quality_pass_ledger", None)
    if not isinstance(ledger, list):
        ledger = []
        setattr(owner, "_quality_pass_ledger", ledger)
    ledger.append(event)
    if len(ledger) > 200:
        del ledger[:-200]
    print("[quality_pass] " + json.dumps(event, ensure_ascii=False, sort_keys=True))
    if changed_indices:
        _write_pass_debug(str(name), deck, result, changed_indices)
    return result


def _write_pass_debug(name: str, before: Dict[str, Any], after: Dict[str, Any], indices: List[int]) -> None:
    """Ghi chữ trước và sau của các slide một lượt đã đổi ra outputs/debug, để đánh giá lượt đó làm tốt hay tệ đi."""
    try:
        from pathlib import Path
        folder = Path("outputs") / "debug"
        folder.mkdir(parents=True, exist_ok=True)
        old = before.get("slides") or []
        new = after.get("slides") or []
        keep = ("title", "bullets", "notes", "table", "pedagogical_role")
        record = {"pass": name, "slides": [
            {"index": i,
             "before": {k: (old[i] or {}).get(k) for k in keep} if i < len(old) and isinstance(old[i], dict) else None,
             "after": {k: (new[i] or {}).get(k) for k in keep} if i < len(new) and isinstance(new[i], dict) else None}
            for i in indices]}
        (folder / f"pass_{int(time.time() * 1000)}_{name}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as error:   # debug only: never break a pass
        print(f"[quality_pass] debug not written: {error}")
