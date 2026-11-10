"""Chọn hình cho từng slide (không có, ảnh, biểu đồ hay bảng) bằng AI, có cách chọn dự phòng khi AI lỗi; kèm bố
cục chia cột cho slide có hình.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from services.llm.json_utils import parse_json_response


_VISUAL_VALUES = {"none", "image", "chart", "table"}


def _slide_text(slide: Dict[str, Any], max_chars: int = 900) -> str:
    """Ghép chữ của slide (tiêu đề và ý) thành một đoạn ngắn để gửi AI."""
    title = str(slide.get("title") or "").strip()
    bullets = slide.get("bullets") or slide.get("content") or []
    if isinstance(bullets, str):
        parts = [bullets]
    else:
        parts = [str(x) for x in bullets if str(x).strip()]
    notes = str(slide.get("notes") or slide.get("script") or "").strip()
    return "\n".join([title] + parts + ([notes] if notes else []))[:max_chars]


def _is_dense_for_image(slide: Dict[str, Any]) -> bool:
    """Slide quá nhiều chữ nên thêm ảnh sẽ chật và khó đọc."""
    bullets = slide.get("bullets") or slide.get("content") or []
    if isinstance(bullets, str):
        items = [line.strip() for line in bullets.splitlines() if line.strip()]
    else:
        items = [str(item).strip() for item in bullets if str(item).strip()]
    visible_chars = sum(len(item) for item in items)
    longest_item = max((len(item) for item in items), default=0)
    return (
        len(items) > 7
        or visible_chars > 760
        or (len(items) >= 6 and visible_chars > 560)
        or (len(items) >= 5 and longest_item > 190)
    )


def _heuristic_visual(slide: Dict[str, Any], *, want_images: bool) -> str:
    """Hình dự phòng khi AI không trả lời: slide code thì không có hình, đã có bảng hoặc biểu đồ thì giữ, còn lại có ảnh nếu bật ảnh và không quá dày chữ."""
    from services.quality.technical import slide_has_code_content

    if slide_has_code_content(slide):
        return "none"
    layout = str(slide.get("layout") or "").strip().lower()
    # Slide đã có object table/chart thật sự → luôn ưu tiên
    if isinstance(slide.get("table"), dict) or "table" in layout:
        return "table"
    if isinstance(slide.get("chart"), dict) or slide.get("chart_type") or "chart" in layout:
        return "chart"

    # Whether prose becomes a chart or table is the visual planner's call; without it a slide keeps text.
    if _is_dense_for_image(slide):
        return "none"
    if want_images:
        return "image"
    return "none"


def _declared_visual(slide: Dict[str, Any]) -> Optional[str]:
    """Chỉ lấy loại hình đã được khai báo rõ trên slide (bảng, biểu đồ, ảnh)."""
    layout = str(slide.get("layout") or "").strip().lower()
    # Models sometimes encode chart-ready category/value data as an inline
    # table. A clear chart title is the stronger semantic contract; keeping the
    # table here would prevent the chart builder from ever seeing the slide.
    if isinstance(slide.get("table"), dict):
        from services.visuals.charts import chart_intent_from_slide
        if chart_intent_from_slide(slide, slide_spec=slide):
            return "chart"
    if isinstance(slide.get("table"), dict) or "table" in layout:
        return "table"
    if isinstance(slide.get("chart"), dict) or slide.get("chart_type") or "chart" in layout:
        return "chart"
    if slide.get("image") or slide.get("image_url") or "image" in layout:
        return "image"
    return None


_FILLER_HEADINGS = {
    "noi dung chinh", "noi dung", "goc nhin bo sung", "bo sung", "khac", "y chinh", "y khac", "phan 1", "phan 2",
    "nhom 1", "nhom 2", "main content", "main points", "content", "additional perspective", "additional",
    "other", "others", "group 1", "group 2", "part 1", "part 2",
}


def _is_filler_heading(heading: str) -> bool:
    """Nhãn cột chung chung vô nghĩa như "Nội dung chính", "Khác"."""
    import unicodedata
    folded = unicodedata.normalize("NFD", str(heading or "").casefold().replace("đ", "d"))
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")
    return " ".join(folded.replace(":", " ").split()) in _FILLER_HEADINGS


def _apply_planned_composition(slide: Dict[str, Any], item: Dict[str, Any], visual: str) -> None:
    """Áp bố cục không có hình (hai cột) mà AI chọn cho slide, không làm mất nội dung."""
    if visual != "none":
        return
    current_layout = str(slide.get("layout") or "").strip().lower()
    # A slide already composed in columns carries its headings in its bullets ("Heading — point");
    # composing it again prefixed every bullet once more, and the headings piled up with each edit.
    if current_layout in {"intro", "title", "thankyou", "thank_you", "text_table", "text_chart", "text_image", "split_columns"}:
        return
    if str(item.get("composition") or "standard").strip().lower() != "split_columns":
        return

    bullets = slide.get("bullets") or slide.get("content") or []
    if not isinstance(bullets, list) or not 4 <= len(bullets) <= 8:
        return

    def valid_indices(value: Any) -> List[int]:
        """Lấy các vị trí ý hợp lệ từ danh sách AI trả về."""
        if not isinstance(value, list):
            return []
        result: List[int] = []
        for raw_index in value:
            try:
                index = int(raw_index)
            except (TypeError, ValueError):
                continue
            if 0 <= index < len(bullets) and index not in result:
                result.append(index)
        return result

    left_indices = valid_indices(item.get("left_indices"))
    right_indices = valid_indices(item.get("right_indices"))
    if not left_indices or not right_indices or set(left_indices) & set(right_indices):
        return
    assigned = set(left_indices) | set(right_indices)
    for index in range(len(bullets)):
        if index not in assigned:
            (left_indices if len(left_indices) <= len(right_indices) else right_indices).append(index)

    left_heading = str(item.get("left_heading") or "").strip()[:48]
    right_heading = str(item.get("right_heading") or "").strip()[:48]
    if not left_heading or not right_heading or left_heading.casefold() == right_heading.casefold():
        return
    # A heading that says nothing about its group would be printed in front of every bullet.
    if _is_filler_heading(left_heading) or _is_filler_heading(right_heading):
        return

    slide["bullets"] = [
        *[f"{left_heading} — {str(bullets[index]).strip()}" for index in left_indices],
        *[f"{right_heading} — {str(bullets[index]).strip()}" for index in right_indices],
    ]
    slide["layout"] = "split_columns"


_COLUMN_PREFIX_RE = re.compile(r"^(.{1,48}?)\s[—–-]\s(?=\S)")


def limit_split_columns(slides: List[Dict[str, Any]]) -> int:
    """Giữ slide hai cột ở mức khoảng một phần ba bài và không có hai slide liền nhau."""
    content = [i for i, s in enumerate(slides) if isinstance(s, dict)
               and str(s.get("layout") or "").lower() not in {"intro", "title", "thankyou", "thank_you"}]
    split = [i for i in content if str(slides[i].get("layout") or "").lower() == "split_columns"]
    allowed = max(1, (len(content) + 2) // 3)
    kept: List[int] = []
    changed = 0
    for index in split:
        if len(kept) < allowed and (not kept or index - kept[-1] > 1):
            kept.append(index)
            continue
        bullets = [str(b) for b in (slides[index].get("bullets") or [])]
        matches = [_COLUMN_PREFIX_RE.match(b) for b in bullets]
        headings = {m.group(1).strip().casefold() for m in matches if m}
        if bullets and all(matches) and len(headings) <= 2:
            slides[index]["bullets"] = [b[m.end():] for b, m in zip(bullets, matches)]
        slides[index]["layout"] = "text_only"
        changed += 1
    if changed:
        print(f"[slide_quality] two-column layout limited: {changed} slide(s) back to plain bullets")
    return changed


_CHART_REQUEST = re.compile(r"biểu đồ|đồ thị|\bcharts?\b|\bgraphs?\b", re.IGNORECASE)


def requested_visuals(structured: Dict[str, Any], visual_plan: Dict[int, str]) -> Tuple[List[int], Dict[int, str]]:
    """Hình người dùng yêu cầu đích danh, theo cách bước chọn hình (AI) đã đọc yêu cầu: (các slide phải có ảnh,
    {slide: loại biểu đồ người dùng chỉ định})."""
    forced_images: List[int] = []
    chart_types: Dict[int, str] = {}
    for idx, slide in enumerate((structured or {}).get("slides") or []):
        if not isinstance(slide, dict) or not slide.get("_visual_requested"):
            continue
        if str(visual_plan.get(idx) or "").strip().lower() == "image":
            forced_images.append(idx)
        if slide.get("_requested_chart_type"):
            chart_types[idx] = str(slide["_requested_chart_type"])
    return forced_images, chart_types


async def build_visual_plan(
    content_extractor,
    structured: Dict[str, Any],
    raw_content: str,
    *,
    want_images: bool = False,
) -> Dict[int, str]:
    """Quyết định hình chính cho từng slide: không, ảnh, bảng hay biểu đồ. AI chọn, có quy tắc dự phòng và giới hạn số ảnh."""
    slides = structured.get("slides") or [] if isinstance(structured, dict) else []
    if not isinstance(slides, list) or not slides:
        return {}

    fallback: Dict[int, str] = {
        idx: (_declared_visual(slide) or _heuristic_visual(slide, want_images=want_images))
        for idx, slide in enumerate(slides)
        if isinstance(slide, dict)
    }
    if not hasattr(content_extractor, "_llm_completion_plain_text"):
        return fallback

    payload = {
        "raw_input_excerpt": str(raw_content or "")[:5000],
        "want_images": bool(want_images),
        "slides": [
            {
                "slide_index": idx,
                "title": str(slide.get("title") or ""),
                "bullets": slide.get("bullets") or slide.get("content") or [],
                "layout": str(slide.get("layout") or ""),
                "text": _slide_text(slide, max_chars=700),
            }
            for idx, slide in enumerate(slides)
            if isinstance(slide, dict)
        ],
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are a presentation visual-routing planner.\n"
                "Choose the best primary visual for each slide: none, image, chart, or table.\n"
                "Rules:\n"
                "- The user request outranks every rule below: when it asks for a visual on a particular slide, by "
                "its number or by its topic (for example 'slide 3 as a table', 'an image for the photosynthesis "
                "slide'), give that slide exactly that visual, even on a dense slide. A slide the request says to "
                "keep without a visual is none. Mark such a slide requested_by_user=true and, when the request names a "
                "chart kind (line, bar or column, pie), give it as chart_type; otherwise requested_by_user=false and "
                "chart_type=null.\n"
                "- chart: only for explicit comparable numeric data with at least two meaningful points. When the "
                "user request asks for a chart of some data, the slide carrying that data is a chart, not a table.\n"
                "- table: for comparisons, before/after, pros/cons, options, criteria, status, or repeated key-value structure.\n"
                "- image: for conceptual/story/domain slides when images are requested and chart/table is not better.\n"
                "- none: for title, conclusion, thin, or abstract slides where a visual would add little value.\n"
                "- none: also for dense slides with over 7 bullets or roughly over 760 visible characters; "
                "readability is more important than decorative image coverage.\n"
                "- When want_images=true, keep the whole deck visually balanced: roughly half of the content "
                "slides should use an image, chart, or table when suitable, and at least 35% should use images "
                "when chart/table coverage is low. Do not count cover or closing slides toward this target.\n"
                "- Avoid more than two consecutive none slides when a relevant, non-dense image candidate exists.\n"
                "- For a none slide with 4-8 bullets that naturally forms exactly two meaningful groups, set "
                "composition=split_columns and return concise left_heading/right_heading plus zero-based "
                "left_indices/right_indices covering the bullets. Otherwise use composition=standard.\n"
                "- Evaluate composition as a fallback for every slide, including image candidates, because deck-level "
                "balancing may later remove a lower-priority image.\n"
                "- Return image_priority from 0.0 to 1.0 for every image choice: use higher values only when the "
                "image materially explains the slide rather than merely decorating it.\n"
                "- Do not force split columns merely for variety; both groups must have distinct meanings, and each "
                "heading must name what its group is about (never a filler such as Main content, Additional "
                "perspective, Nội dung chính or Góc nhìn bổ sung).\n"
                "- Do not choose chart/table from prose if the data structure is weak.\n"
                "Return strict JSON only: {\"slides\":[{\"slide_index\":number,"
                "\"visual\":\"none|image|chart|table\",\"composition\":\"standard|split_columns\","
                "\"image_priority\":number,\"requested_by_user\":boolean,\"chart_type\":\"bar|line|pie|null\","
                "\"left_heading\":string,\"right_heading\":string,"
                "\"left_indices\":[number],\"right_indices\":[number]}]}."
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    try:
        raw = await content_extractor._llm_completion_plain_text(
            messages,
            max_tokens=min(2600, 300 + len(fallback) * 115),
            temperature=0.05,
            json_mode=True,
        )
        parsed = parse_json_response(raw)
        items = parsed.get("slides") if isinstance(parsed, dict) else None
        if not isinstance(items, list):
            return fallback
        plan = dict(fallback)
        items_by_index: Dict[int, Dict[str, Any]] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                idx = int(item.get("slide_index"))
            except Exception:
                continue
            visual = str(item.get("visual") or "").strip().lower()
            if idx in plan and visual in _VISUAL_VALUES:
                items_by_index[idx] = item
                from services.quality.technical import slide_has_code_content
                if slide_has_code_content(slides[idx]):
                    plan[idx] = "none"
                    continue
                if item.get("requested_by_user") is True and isinstance(slides[idx], dict):
                    # What the user asked for on this slide is kept as asked: no density or image-count rule
                    # below may take it away, and the image step creates it even past the plan's image budget.
                    plan[idx] = visual
                    slides[idx]["_visual_requested"] = True
                    chart_type = str(item.get("chart_type") or "").strip().lower()
                    if visual == "chart" and chart_type in {"bar", "line", "pie"}:
                        slides[idx]["_requested_chart_type"] = chart_type
                    continue
                declared = _declared_visual(slides[idx]) if isinstance(slides[idx], dict) else None
                if declared in {"chart", "table"} and visual != declared:
                    continue
                if visual == "image" and not want_images:
                    visual = "none"
                if visual == "image" and _is_dense_for_image(slides[idx]):
                    visual = "none"
                plan[idx] = visual
        if want_images:
            boundary_indices = {
                idx for idx, slide in enumerate(slides)
                if str((slide or {}).get("layout") or "").strip().lower()
                in {"intro", "title", "thankyou", "thank_you"}
            }
            for idx in boundary_indices:
                plan[idx] = "none"
            fallback_candidates = [
                idx for idx, visual in fallback.items()
                if (
                    idx not in boundary_indices
                    and visual == "image"
                    and plan.get(idx) not in {"chart", "table"}
                )
            ]
            content_indices = [idx for idx in range(len(slides)) if idx not in boundary_indices]
            maximum_images = max(1, (len(content_indices) * 55 + 99) // 100)
            planned_image_indices = [
                idx for idx in content_indices
                if plan.get(idx) == "image" and not (slides[idx] or {}).get("_visual_requested")
            ]
            while len(planned_image_indices) > maximum_images:
                def removal_key(candidate: int) -> tuple[float, int, int]:
                    """Thứ tự bỏ bớt ảnh khi vượt giới hạn: ảnh ít giá trị nhất bị bỏ trước."""
                    item = items_by_index.get(candidate) or {}
                    try:
                        priority = max(0.0, min(1.0, float(item.get("image_priority") or 0.0)))
                    except (TypeError, ValueError):
                        priority = 0.0
                    others = [idx for idx in planned_image_indices if idx != candidate]
                    nearest = min((abs(candidate - idx) for idx in others), default=len(slides))
                    return priority, nearest, candidate

                removed = min(planned_image_indices, key=removal_key)
                plan[removed] = "none"
                planned_image_indices.remove(removed)
                print(
                    "[slide_quality] visual plan capped: "
                    f"demoted slide {removed}, maximum_images={maximum_images}"
                )
            structured_visuals = sum(
                1 for idx in content_indices if plan.get(idx) in {"chart", "table"}
            )
            image_floor = (len(content_indices) * 35 + 99) // 100
            visual_target = (len(content_indices) + 1) // 2
            minimum_images = min(
                len(fallback_candidates),
                max(1, image_floor, visual_target - structured_visuals),
            )
            planned_images = sum(1 for visual in plan.values() if visual == "image")
            if planned_images < minimum_images:
                selected = {idx for idx, visual in plan.items() if visual == "image"}
                remaining = {idx for idx in fallback_candidates if idx not in selected}
                while planned_images < minimum_images and remaining:
                    # Pick the candidate furthest from an existing image so the
                    # deck does not receive all fallback visuals at the start.
                    anchors = selected or {-1, len(slides)}
                    idx = max(
                        remaining,
                        key=lambda candidate: (
                            min(abs(candidate - anchor) for anchor in anchors),
                            len((slides[candidate].get("bullets") or slides[candidate].get("content") or [])),
                        ),
                    )
                    plan[idx] = "image"
                    selected.add(idx)
                    remaining.remove(idx)
                    planned_images += 1
                print(
                    "[slide_quality] visual plan augmented: "
                    f"{planned_images} image slide(s), minimum={minimum_images}"
                )

            # Even a sufficient total can be poor when all visuals are clustered.
            # Break long text-only runs while suitable image candidates remain.
            run_start = 0
            while run_start < len(slides):
                if plan.get(run_start) != "none":
                    run_start += 1
                    continue
                run_end = run_start
                while run_end + 1 < len(slides) and plan.get(run_end + 1) == "none":
                    run_end += 1
                if run_end - run_start + 1 > 2:
                    eligible = [
                        idx for idx in fallback_candidates
                        if run_start <= idx <= run_end and plan.get(idx) == "none"
                    ]
                    if eligible and planned_images < maximum_images:
                        midpoint = (run_start + run_end) / 2
                        chosen = min(eligible, key=lambda idx: abs(idx - midpoint))
                        plan[chosen] = "image"
                        planned_images += 1
                        continue
                run_start = run_end + 1

        # A slide whose bullets are a labelled series of comparable values (four quarters, yearly
        # totals) reads far better as a chart, and the planner often leaves it as plain text.
        # When the request itself asks for a chart, the same series wins over a table the planner chose.
        from services.visuals.charts import labelled_value_series
        chart_asked = bool(_CHART_REQUEST.search(str(raw_content or "")))
        for idx, slide in enumerate(slides):
            replaceable = {"none", "table"} if chart_asked else {"none"}
            if plan.get(idx) not in replaceable or not isinstance(slide, dict):
                continue
            if str(slide.get("layout") or "").strip().lower() in {"intro", "title", "thankyou", "thank_you"}:
                continue
            if labelled_value_series(slide.get("bullets") or []):
                plan[idx] = "chart"
                print(f"[slide_quality] visual plan: slide {idx} has a labelled value series -> chart")
        # A series the user dictated for a chart ("biểu đồ doanh thu theo quý: Quý 1 là 320, ...")
        # belongs on the slide that talks about it, whatever visual the planner picked there.
        from services.visuals.charts import _inline_series_candidates, _slide_match_score
        dictated: set = set()
        for candidate in _inline_series_candidates(raw_content):
            scores = {
                idx: _slide_match_score(slide, candidate)
                for idx, slide in enumerate(slides)
                if isinstance(slide, dict) and idx not in dictated
                and str(slide.get("layout") or "").strip().lower() not in {"intro", "title", "thankyou", "thank_you"}
            }
            if not scores:
                continue
            best = max(scores, key=lambda idx: (scores[idx], plan.get(idx) == "chart"))
            if scores[best] < 2:
                continue
            dictated.add(best)
            if plan.get(best) != "chart":
                print(f"[slide_quality] visual plan: slide {best} carries a chart the request dictated ({plan.get(best)} -> chart)")
                plan[best] = "chart"
        for idx, item in items_by_index.items():
            if 0 <= idx < len(slides) and isinstance(slides[idx], dict):
                _apply_planned_composition(slides[idx], item, plan.get(idx, "none"))
        limit_split_columns(slides)
        print(f"[slide_quality] visual plan: {plan}")
        return plan
    except Exception as e:
        print(f"[slide_quality] visual plan fallback: {e}")
        return fallback
