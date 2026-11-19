"""Dò và sửa slide trùng ý lần cuối, sau mọi lượt sửa chữ.

Bộ dò trùng ban đầu chạy trước các lượt soát lỗi, viết ví dụ, đáp án và ghi chú; chính các lượt đó đôi khi chép ý
của slide bên cạnh, nên bài xuất ra vẫn có hai slide giống nhau. Embedding một mình không phân biệt được "trùng ý"
với "cùng chủ đề" (cặp trùng thật có khi chỉ giống 0,7, cặp khác ý có khi giống 0,95), nên embedding chỉ chọn cặp
nghi ngờ, còn trùng hay không do một câu hỏi hẹp cho model trả lời có/không.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from services.llm.json_utils import parse_json_response
from services.quality.duplicate_content import _candidate_indices, _fold, _slide_text
from services.source.retrieval import cosine_similarity, embed_texts

_SUSPECT_SIMILARITY = 0.78
_MAX_PAIRS = 6

_SAME_CONTENT_QUESTION = (
    "You compare two slides of one presentation. Decide whether the later slide substantially repeats the earlier "
    "one: it presents the same points, data, example or analysis again, instead of adding something new (a "
    "different aspect, a deeper step, a new example or an application). Two slides on the same topic that say "
    "different things are not repeats. Return strict JSON only: {\"repeats\":boolean}"
)


def _suspect_pairs(
    deck: Dict[str, Any],
    *,
    model_name: str,
    embedder: Optional[Callable[[Sequence[str]], Sequence[Sequence[float]]]] = None,
) -> List[Tuple[int, int, float]]:
    """Các cặp (slide sau, slide trước, độ giống) đáng hỏi lại, mỗi slide sau một cặp, giống nhất trước."""
    slides = deck.get("slides") or []
    indices = _candidate_indices(deck)
    if len(indices) < 2:
        return []
    texts = [_slide_text(slides[index]) for index in indices]
    try:
        vectors = embed_texts(texts, model_name=model_name, embedder=embedder)
    except Exception as error:
        print(f"[final_duplicates] embedding unavailable; exact repeats only: {error}")
        vectors = None
    pairs: List[Tuple[int, int, float]] = []
    for later in range(1, len(indices)):
        best: Optional[Tuple[int, float]] = None
        for earlier in range(later):
            if _fold(texts[earlier]) == _fold(texts[later]):
                score = 1.0
            elif vectors is not None and len(vectors) == len(texts):
                score = cosine_similarity(vectors[earlier], vectors[later])
            else:
                continue
            if best is None or score > best[1]:
                best = (earlier, score)
        if best and best[1] >= _SUSPECT_SIMILARITY:
            pairs.append((indices[later], indices[best[0]], best[1]))
    return sorted(pairs, key=lambda pair: -pair[2])[:_MAX_PAIRS]


def _brief(slide: Dict[str, Any]) -> Dict[str, Any]:
    """Rút gọn một slide (tiêu đề, tối đa 8 ý, bảng) để đưa cho AI so sánh."""
    return {
        "title": str(slide.get("title") or ""),
        "bullets": [str(value) for value in (slide.get("bullets") or []) if str(value).strip()][:8],
        "table": slide.get("table") if isinstance(slide.get("table"), dict) else None,
    }


async def _repeats(content_extractor, earlier: Dict[str, Any], later: Dict[str, Any]) -> bool:
    """Hỏi AI xem slide sau có nhắc lại đúng nội dung của slide trước không."""
    raw = await content_extractor._llm_completion_plain_text(
        [
            {"role": "system", "content": _SAME_CONTENT_QUESTION},
            {"role": "user", "content": json.dumps({"earlier": _brief(earlier), "later": _brief(later)}, ensure_ascii=False)},
        ],
        max_tokens=60,
        temperature=0.0,
        json_mode=True,
    )
    parsed = parse_json_response(raw)
    return isinstance(parsed, dict) and parsed.get("repeats") is True


def _purpose(deck: Dict[str, Any], index: int) -> str:
    """Mục đích của slide ở vị trí `index` trong dàn ý đã khoá (hoặc tiêu đề của nó); rỗng nếu không có."""
    outline = deck.get("locked_outline") or []
    if 0 <= index < len(outline) and isinstance(outline[index], dict):
        return str(outline[index].get("purpose") or outline[index].get("title") or "").strip()
    return ""


async def repair_final_duplicates(
    content_extractor,
    deck: Dict[str, Any],
    *,
    model_name: str,
    embedder: Optional[Callable[[Sequence[str]], Sequence[Sequence[float]]]] = None,
) -> Dict[str, Any]:
    """Tìm slide lặp ý slide trước (embedding chọn cặp, model xác nhận) và viết lại slide sau theo mục đích riêng."""
    if not isinstance(deck, dict) or not hasattr(content_extractor, "_llm_completion_plain_text"):
        return deck
    # Embedding runs on the CPU; keep it off the event loop that serves the other decks.
    pairs = await asyncio.to_thread(_suspect_pairs, deck, model_name=model_name, embedder=embedder)
    if not pairs:
        return deck
    slides = deck["slides"]
    answers = await asyncio.gather(
        *(_repeats(content_extractor, slides[original], slides[later]) for later, original, _ in pairs),
        return_exceptions=True,
    )
    issues: List[Dict[str, Any]] = []
    for (later, original, score), answer in zip(pairs, answers):
        if answer is not True:
            continue
        purpose = _purpose(deck, later)
        issues.append({
            "index": later,
            "type": "duplicate_content",
            "severity": "high",
            "target_fields": ["title", "bullets", "notes"],
            "instruction": (
                f"This slide repeats slide {original + 1} (\"{str(slides[original].get('title') or '')[:120]}\"). "
                "Rewrite it so it adds what that slide does not: "
                + (f"its planned purpose is \"{purpose[:200]}\"; " if purpose else "")
                + "keep it on the same topic, use different points, data or examples, and do not change the other slide."
            ),
            "evidence": f"duplicate_of={original}; similarity={score:.3f}",
        })
    if not issues:
        print(f"[final_duplicates] suspects={[(p[0], p[1]) for p in pairs]} confirmed=[]")
        return deck
    from services.quality.deck_coherence import _refine_one_by_one

    repaired, changed = await _refine_one_by_one(content_extractor, deck, issues)
    print(
        f"[final_duplicates] suspects={[(p[0], p[1]) for p in pairs]} "
        f"confirmed={[issue['index'] for issue in issues]} rewritten={changed}"
    )
    return repaired
