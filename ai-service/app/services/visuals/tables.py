"""Normalize và build table specs cho slide (PPTX + JSON spec)."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Set

from services.images.validation import _write_debug_json as _write_debug_json_base
from services.visuals.charts import chart_intent_from_slide
from services.visuals.data_review import review_visual_data_specs
from services.llm.json_utils import parse_json_response
from services.quality.slide_text import fold_text
_MAX_COLS = 8
_MAX_DATA_ROWS = 12
_MAX_CELL_CHARS = 120
_PAIR_LINE_RE = re.compile(r"^\s*([^:;\-–—]{2,48})\s*:\s*([^:]{2,})$")


_MD_SEPARATOR_RE = re.compile(r"^\s*:?-{2,}:?\s*$")
_NUMERIC_VALUE_RE = re.compile(
    r"^\s*[-+]?\d+(?:[.,]\d+)?\s*(?:%|/10|/100|diem|score|k|m|tr|trieu|ty)?\s*$",
    re.IGNORECASE,
)
_SENTENCE_END_RE = re.compile(r"[.!?。]\s*$")


def _slide_lines(slide: Dict[str, Any]) -> List[str]:
    """Các dòng chữ (gạch đầu dòng) của slide, bỏ dòng rỗng."""
    bullets = slide.get("bullets") or slide.get("content") or []
    if isinstance(bullets, str):
        return [ln.strip() for ln in bullets.splitlines() if ln.strip()]
    return [str(b).strip() for b in bullets if str(b).strip()]


def _table_from_markdown_lines(lines: List[str]) -> Optional[Dict[str, Any]]:
    """Dựng bảng từ các dòng kiểu Markdown có dấu | (cần ít nhất hai dòng)."""
    table_lines = [ln for ln in lines if ln.count("|") >= 2]
    if len(table_lines) < 2:
        return None
    rows: List[List[str]] = []
    for line in table_lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or all(_MD_SEPARATOR_RE.match(c or "") for c in cells):
            continue
        rows.append(cells)
    if len(rows) < 2:
        return None
    return normalize_table_spec({"title": "", "headers": rows[0], "rows": rows[1:]})


def deterministic_table_spec_from_slide(slide: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Dựng bảng ngay từ chữ của slide khi slide đã viết sẵn bảng (các dòng có dấu |), không cần AI.

    Các dòng "nhãn: giá trị" không được tự đoán thành bảng bằng từ khoá (so sánh, ưu điểm...): slide nào nên có bảng
    là do AI chọn hình (visual plan) quyết định."""
    return _table_from_markdown_lines(_slide_lines(slide))


def _raw_table_candidates(raw_content: str) -> List[Dict[str, Any]]:
    """Trích xuất các bảng markdown rõ ràng từ đầu vào gốc của người dùng.

    Điều này giúp giữ lại các bảng mà LLM có thể viết lại thành các dòng bullet văn xuôi sau đó.
    """
    lines = str(raw_content or "").splitlines()
    candidates: List[Dict[str, Any]] = []
    current_heading = ""
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("#"):
            current_heading = line.lstrip("#").strip()
            i += 1
            continue
        if line.count("|") < 2:
            i += 1
            continue

        table_lines: List[str] = []
        start_i = i
        while i < len(lines) and lines[i].strip().count("|") >= 2:
            table_lines.append(lines[i].strip())
            i += 1

        spec = _table_from_markdown_lines(table_lines)
        if not spec:
            continue

        context_lines: List[str] = []
        j = i
        while j < len(lines):
            nxt = lines[j].strip()
            if nxt.startswith("#"):
                break
            if nxt:
                context_lines.append(nxt)
            j += 1
        context = fold_text(" ".join([current_heading] + table_lines + context_lines[:4]))
        wants_table = any(k in context for k in ("bang", "table", "tao bang", "bang so sanh", "comparison table", "thong so ky thuat"))
        wants_chart = any(k in context for k in ("bieu do", "chart", "radar", "cot", "duong", "tron", "pie", "bar", "line"))
        if wants_chart and not wants_table:
            continue
        if not wants_table:
            continue

        if current_heading:
            spec["title"] = current_heading
        candidates.append(
            {
                "source": "raw_markdown",
                "heading": current_heading,
                "context": context,
                "spec": spec,
                "start_line": start_i,
            }
        )
    return candidates


def _slide_match_score(slide: Dict[str, Any], candidate: Dict[str, Any]) -> int:
    """Điểm khớp giữa một bảng ứng viên và một slide, dựa trên các từ chung."""
    spec = candidate.get("spec") or {}
    slide_text = fold_text(
        " ".join(
            [str(slide.get("title") or "")]
            + [str(x) for x in (slide.get("bullets") or slide.get("content") or [])]
        )
    )
    score = 0
    heading = fold_text(str(candidate.get("heading") or ""))
    if heading and any(tok in slide_text for tok in heading.split() if len(tok) >= 4):
        score += 2
    for h in spec.get("headers") or []:
        hf = fold_text(str(h))
        if hf and hf in slide_text:
            score += 2
    for row in (spec.get("rows") or [])[:8]:
        if not row:
            continue
        first = fold_text(str(row[0]))
        if first and first in slide_text:
            score += 2
        for cell in row[1:4]:
            cf = fold_text(str(cell))
            if cf and cf in slide_text:
                score += 1
    return score


def _without_sparse_cells(headers: List[str], rows: List[List[str]]) -> tuple[List[str], List[List[str]]]:
    """Bảng trên slide không được có ô trống: bỏ cột mà quá nửa số hàng để trống (nguồn không nêu thông tin đó),
    bỏ hàng chỉ còn mỗi ô đầu, ô trống còn lại ghi "—" để người xem biết nguồn không nêu chứ không phải lỗi hiển thị."""
    keep = [0] + [
        col for col in range(1, len(headers))
        if sum(1 for row in rows if not row[col]) * 2 <= len(rows)
    ]
    headers = [headers[col] for col in keep]
    rows = [[row[col] for col in keep] for row in rows]
    rows = [row for row in rows if row[0] and any(row[1:])]
    return headers, [[cell or "—" for cell in row] for row in rows]


# A list whose items are themselves printed lists: "['[[3, 3], [4, 6]]', ...]". A plain ['a', 'b'] (a Python
# lesson's own example) is kept.
_QUOTED_LIST = re.compile(r"\[\s*['\"]\s*\[")


def normalize_table_spec(raw: Any) -> Optional[Dict[str, Any]]:
    """Chuẩn hóa spec bảng từ dict (LLM hoặc JSON client). Trả None nếu không hợp lệ."""
    if not isinstance(raw, dict):
        return None
    headers_raw = raw.get("headers")
    rows_raw = raw.get("rows")
    if not isinstance(headers_raw, list) or not isinstance(rows_raw, list):
        return None
    def trim_text(value: Any, limit: int) -> str:
        """Gọn khoảng trắng và cắt chữ trong ô cho vừa giới hạn, cắt ở ranh giới từ."""
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        if len(text) <= limit:
            return text
        cut = text[:limit].rstrip()
        if limit < len(text) and not text[limit].isspace():
            boundary = cut.rfind(" ")
            if boundary > max(8, limit // 2):
                cut = cut[:boundary]
        return cut.rstrip(" ,;:-")

    headers = [trim_text(h, 60) for h in headers_raw if str(h).strip()]
    if len(headers) < 2:
        return None
    headers = headers[:_MAX_COLS]
    ncols = len(headers)
    rows: List[List[str]] = []
    for row in rows_raw:
        if not isinstance(row, (list, tuple)):
            continue
        # A cell keeps its whole text: cut at 120 characters it ended mid-phrase on the slide ("và lắp đặt thêm
        # điểm truy", bài khảo sát 13/12). The slide sets the table's font to what fits.
        # A cell holding a list or dict, or a printed list of printed lists, is the model's data leaking into the
        # table, not text to show (seen in a matrix exercise table): that row is dropped. "[[3, 3], [4, 6]]" stays.
        if any(isinstance(c, (list, tuple, dict)) or _QUOTED_LIST.search(str(c or "")) for c in row[:ncols]):
            continue
        cells = [re.sub(r"\s+", " ", str(c or "")).strip() for c in row[:ncols]]
        while len(cells) < ncols:
            cells.append("")
        rows.append(cells[:ncols])
        if len(rows) >= _MAX_DATA_ROWS:
            break
    if len(rows) < 1:
        return None
    headers, rows = _without_sparse_cells(headers, rows)
    if len(headers) < 2 or len(rows) < 1:
        return None
    title = trim_text(raw.get("title"), 100)
    return {
        "title": title,
        "headers": headers,
        "rows": rows,
    }


def _table_spec_has_text_evidence(spec: Dict[str, Any], text: str) -> bool:
    """Cổng chặn bảng chung: các tiêu đề/neo hàng phải được hỗ trợ bởi văn bản gốc."""
    if not isinstance(spec, dict):
        return False
    headers = [str(h).strip() for h in (spec.get("headers") or []) if str(h).strip()]
    rows = spec.get("rows") or []
    if len(headers) < 2 or not isinstance(rows, list) or len(rows) < 1:
        return False
    folded = fold_text(text)
    header_hits = sum(1 for h in headers if fold_text(h) and fold_text(h) in folded)
    first_col_hits = 0
    compact_cells = 0
    total_cells = 0
    sentence_like_cells = 0
    for row in rows[:8]:
        if not isinstance(row, (list, tuple)) or not row:
            continue
        first = fold_text(str(row[0] or ""))
        if first and (first in folded or any(tok in folded for tok in first.split() if len(tok) >= 3)):
            first_col_hits += 1
        for cell in row[: len(headers)]:
            cell_text = str(cell or "").strip()
            if not cell_text:
                continue
            total_cells += 1
            if len(cell_text) <= _MAX_CELL_CHARS:
                compact_cells += 1
            if len(cell_text.split()) >= 12 or _SENTENCE_END_RE.search(cell_text):
                sentence_like_cells += 1
    if total_cells == 0:
        return False
    if (
        sentence_like_cells > max(2, total_cells // 2)
        and header_hits < min(2, len(headers))
        and first_col_hits < min(2, len(rows))
    ):
        return False
    has_grid = "|" in text and text.count("|") >= 4
    return has_grid or first_col_hits >= min(2, len(rows)) or header_hits >= min(2, len(headers))


def normalize_table_spec_from_slide(slide: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Đọc `slide['table']` nếu client gửi kèm deck JSON."""
    t = slide.get("table")
    if isinstance(t, dict):
        return normalize_table_spec(t)
    return None


def _looks_like_table_slide(slide: Dict[str, Any]) -> bool:
    """Slide có các gạch đầu dòng đã là bảng kiểu Markdown (nhiều dòng có dấu |)."""
    if normalize_table_spec_from_slide(slide):
        return False
    bullets = slide.get("bullets") or slide.get("content") or []
    if isinstance(bullets, str):
        lines = [ln.strip() for ln in bullets.splitlines() if ln.strip()]
    else:
        lines = [str(b).strip() for b in bullets if str(b).strip()]
    if len(lines) < 2:
        return False
    pipe_lines = sum(1 for ln in lines if ln.count("|") >= 2)
    if pipe_lines >= 2:
        return True
    if re.search(r"^\s*\|.+\|\s*$", lines[0]) and pipe_lines >= 1:
        return True
    return False


def _write_debug_json(task_id: str, records: list[Dict[str, Any]]) -> None:
    """Ghi hồ sơ dựng bảng ra file debug theo task_id."""
    _write_debug_json_base(task_id, "tables", records)


_FINISH_SYSTEM = (
    "A presentation has tables on some slides. Judge by meaning, however the cells or bullets are worded.\n"
    "1. repeats: a table that compares the same things on mostly the same criteria as another table in the deck "
    "repeats it; list each such pair of slide_index values. Tables on the same criteria about different things, or "
    "different tables, are not repeats.\n"
    "2. drop_bullets: for each slide that keeps its table, the indexes of the bullets that only restate values the "
    "table already shows and add nothing. A remark, conclusion, comparison, question or definition beside the table "
    "is never a restatement.\n"
    "Return strict JSON only: {\"repeats\":[[slide_index,slide_index]],\"drop_bullets\":{\"slide_index\":[bullet_index]}}"
)


def _copy_to_drop(slides: List[Any], tables: Dict[int, Dict[str, Any]], first: int, second: int) -> int:
    """Hai slide mang cùng một bảng: bỏ bản ở slide có tiêu đề ít khớp với bảng hơn (hoà thì bỏ bản sau).

    Model chọn bản giữ lại thì hay giữ bản đầu tiên kể cả khi slide sau mới là slide "So sánh A và B" mà bảng thuộc
    về (bài ngăn xếp 12/12: bảng ở lại slide khái niệm, slide so sánh chỉ còn "Bảng dưới đây tóm tắt...")."""
    def words(text: Any) -> set:
        return {w for w in re.findall(r"\w+", str(text or "").casefold()) if len(w) > 1}

    def named(idx: int) -> int:
        # How many of the things the table compares (its columns after the first) the slide title names; words
        # every column shares ("dạng chuẩn") say nothing about which slide is the comparison.
        compared = [words(h) for h in (tables[idx].get("headers") or [])[1:]]
        shared = set.intersection(*compared) if compared else set()
        title = words(slides[idx].get("title"))
        return sum(bool((column - shared) & title) for column in compared)

    a, b = sorted((first, second))
    return a if named(b) > named(a) else b


async def _finish_tables(content_extractor, slides: List[Any], tables: Dict[int, Dict[str, Any]]) -> None:
    """Bước cuối sau khi dựng bảng: bỏ bảng lặp lại một bảng khác và bỏ các ý chỉ nhắc lại số liệu đã có trong bảng.

    Cả hai là câu hỏi về nghĩa nên hỏi AI một lần, không đếm từ trùng: hai bảng cùng tiêu chí nhưng về hai thứ khác
    nhau, hay một nhận xét dùng lại vài chữ của bảng, đều bị cách đếm từ coi là trùng. AI không trả lời thì giữ nguyên.
    """
    indexes = [idx for idx in sorted(tables) if 0 <= idx < len(slides) and isinstance(slides[idx], dict)]
    if not indexes or not hasattr(content_extractor, "_llm_completion_plain_text"):
        return
    payload = [{
        "slide_index": idx,
        "slide_title": str(slides[idx].get("title") or ""),
        "table": {"headers": tables[idx].get("headers") or [], "rows": (tables[idx].get("rows") or [])[:_MAX_DATA_ROWS]},
        "bullets": [{"index": number, "text": str(bullet)} for number, bullet in enumerate(slides[idx].get("bullets") or [])],
    } for idx in indexes]
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _FINISH_SYSTEM},
             {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            max_tokens=300,
            temperature=0.0,
            json_mode=True,
        )
    except Exception as error:
        print(f"[slide_tables] table review skipped: {error}")
        return
    answer = parse_json_response(raw)
    if not isinstance(answer, dict):
        return
    dropped = []
    for pair in answer.get("repeats") or []:
        if not (isinstance(pair, list) and len(pair) == 2 and all(isinstance(i, int) and i in tables for i in pair)):
            continue
        if pair[0] == pair[1] or pair[0] in dropped or pair[1] in dropped:
            continue
        dropped.append(_copy_to_drop(slides, tables, *pair))
    for idx in dropped:
        tables.pop(idx, None)
        slides[idx].pop("table", None)
        if str(slides[idx].get("layout") or "").lower() == "text_table":
            slides[idx]["layout"] = "text_only"
    if dropped:
        print(f"[slide_tables] repeated table(s) dropped from slide(s): {dropped}")
    by_slide = answer.get("drop_bullets") if isinstance(answer.get("drop_bullets"), dict) else {}
    for key, numbers in by_slide.items():
        try:
            idx = int(key)
        except (TypeError, ValueError):
            continue
        if idx not in tables or not isinstance(numbers, list):
            continue
        if str(slides[idx].get("pedagogical_role") or "").lower() in {"practice", "knowledge_check"}:
            continue   # a task or question is never a restatement of the table (an exercise slide lost every task)
        bullets = list(slides[idx].get("bullets") or [])
        gone = {n for n in numbers if isinstance(n, int) and 0 <= n < len(bullets)}
        if gone:
            slides[idx]["bullets"] = [bullet for n, bullet in enumerate(bullets) if n not in gone]
            print(f"[slide_tables] slide {idx}: {len(gone)} bullet(s) already in its table removed")


async def build_table_specs_for_slides(
    content_extractor,
    structured: Dict[str, Any],
    *,
    task_id: str = "",
    should_stop: Optional[Any] = None,
    raw_content: str = "",
    visual_plan: Optional[Dict[int, str]] = None,
) -> Dict[int, Dict[str, Any]]:
    """{slide_index: table spec} — ưu tiên `slide.table` từ JSON; không thì LLM khi giống bảng."""
    slides = structured.get("slides") or []
    if not slides:
        return {}

    if structured.get("_explicit_slide_mode"):
        out: Dict[int, Dict[str, Any]] = {}
        debug_records: list[Dict[str, Any]] = []
        for idx, slide in enumerate(slides):
            if not isinstance(slide, dict):
                continue
            inline = normalize_table_spec_from_slide(slide)
            if not inline:
                continue
            out[idx] = inline
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "source": "explicit_inline_table",
                    "spec": inline,
                    "status": "created",
                }
            )
            print(f"[slide_tables] slide {idx} table: explicit inline {len(inline['rows'])} row(s)")
        await _finish_tables(content_extractor, slides, out)
        if task_id:
            _write_debug_json(task_id, debug_records)
        return out

    out: Dict[int, Dict[str, Any]] = {}
    debug_records: list[Dict[str, Any]] = []

    raw_candidates = _raw_table_candidates(raw_content)
    assigned_raw: Set[int] = set()
    if raw_candidates:
        used_slides: Set[int] = set()
        for cand_idx, candidate in enumerate(raw_candidates):
            best_idx = -1
            best_score = 0
            for idx, slide in enumerate(slides):
                planned_visual = str(
                    (visual_plan or {}).get(idx)
                    or (visual_plan or {}).get(str(idx))
                    or ""
                ).strip().lower()
                if idx in used_slides or not isinstance(slide, dict) or (planned_visual and planned_visual != "table"):
                    continue
                score = _slide_match_score(slide, candidate)
                if score > best_score:
                    best_score = score
                    best_idx = idx
            if best_idx < 0 or best_score < 1:
                debug_records.append(
                    {
                        "slide_index": None,
                        "title": str(candidate.get("heading") or ""),
                        "source": "raw_markdown",
                        "spec": candidate.get("spec"),
                        "status": "unmatched",
                        "match_score": best_score,
                    }
                )
                continue
            spec = candidate.get("spec")
            evidence_text = " ".join([
                str(candidate.get("heading") or ""),
                str(candidate.get("context") or ""),
                " ".join(_slide_lines(slides[best_idx])),
                raw_content[:5000],
            ])
            if not isinstance(spec, dict) or not _table_spec_has_text_evidence(spec, evidence_text):
                debug_records.append(
                    {
                        "slide_index": best_idx,
                        "title": str((slides[best_idx] or {}).get("title") or candidate.get("heading") or ""),
                        "source": "raw_markdown",
                        "spec": spec,
                        "status": "no_text_evidence",
                        "match_score": best_score,
                    }
                )
                continue
            out[best_idx] = spec
            used_slides.add(best_idx)
            assigned_raw.add(best_idx)
            debug_records.append(
                {
                    "slide_index": best_idx,
                    "title": str((slides[best_idx] or {}).get("title") or candidate.get("heading") or ""),
                    "source": "raw_markdown",
                    "spec": spec,
                    "status": "created",
                    "match_score": best_score,
                }
            )
            print(f"[slide_tables] slide {best_idx} table: raw markdown {len(spec['rows'])} row(s)")

    for idx, slide in enumerate(slides):
        if should_stop is not None and await should_stop():
            break
        if not isinstance(slide, dict):
            continue
        from services.quality.technical import slide_has_code_content
        if slide_has_code_content(slide):
            debug_records.append({
                "slide_index": idx,
                "title": str(slide.get("title") or ""),
                "source": "technical_quality",
                "status": "skipped_code_content",
            })
            continue
        if idx in assigned_raw:
            continue
        planned_visual = str(
            (visual_plan or {}).get(idx)
            or (visual_plan or {}).get(str(idx))
            or ""
        ).strip().lower()
        if planned_visual and planned_visual != "table":
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "source": "visual_plan",
                    "status": f"skipped_planned_{planned_visual}",
                }
            )
            continue
        if planned_visual != "table" and chart_intent_from_slide(slide):
            continue
        inline = normalize_table_spec_from_slide(slide)
        if inline:
            out[idx] = inline
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "source": "inline_json",
                    "spec": inline,
                    "status": "created",
                }
            )
            print(f"[slide_tables] slide {idx} table: inline {len(inline['rows'])} row(s)")
            continue

        deterministic = deterministic_table_spec_from_slide(slide)
        # An explicitly requested table should be reconstructed by the table LLM
        # from the requested columns and slide evidence. The generic two-column
        # deterministic fallback loses the user's schema.
        if planned_visual != "table" and deterministic and _table_spec_has_text_evidence(deterministic, " ".join(_slide_lines(slide) + [raw_content[:2500]])):
            out[idx] = deterministic
            debug_records.append(
                {
                    "slide_index": idx,
                    "title": str(slide.get("title") or ""),
                    "source": "deterministic",
                    "spec": deterministic,
                    "status": "created",
                }
            )
            print(f"[slide_tables] slide {idx} table: deterministic {len(deterministic['rows'])} row(s)")
            continue

        # Nếu prompt gốc đã chứa các bảng markdown rõ ràng, tránh yêu cầu LLM
        # tự tạo thêm các bảng so sánh từ các slide chỉ chứa văn xuôi. Các bảng
        # dạng inline/deterministic ở trên vẫn được đi qua.
        if raw_candidates:
            continue

        if planned_visual != "table" and not _looks_like_table_slide(slide):
            continue
        if not hasattr(content_extractor, "extract_table_spec"):
            continue
        raw = await content_extractor.extract_table_spec(
            {
                "slide": slide,
                "context": "\n".join(
                    [
                        "Slide:",
                        "\n".join(_slide_lines(slide)),
                        "",
                        "Original user/source excerpt:",
                        str(raw_content or "")[:2500],
                    ]
                ),
            }
        )
        spec = normalize_table_spec(raw)
        if spec and not _table_spec_has_text_evidence(spec, " ".join(_slide_lines(slide) + [raw_content[:2500]])):
            spec = None
        rec = {
            "slide_index": idx,
            "title": str(slide.get("title") or ""),
            "source": "llm",
            "raw": raw,
            "spec": spec,
            "status": "created" if spec else "invalid_or_empty",
        }
        debug_records.append(rec)
        if spec:
            out[idx] = spec
            print(f"[slide_tables] slide {idx} table: llm {len(spec['rows'])} row(s)")

    out, debug_records = await review_visual_data_specs(
        content_extractor,
        structured,
        out,
        debug_records,
        kind="table",
        raw_content=raw_content,
    )

    for idx in list(out):
        planned_visual = str(
            (visual_plan or {}).get(idx)
            or (visual_plan or {}).get(str(idx))
            or ""
        ).strip().lower()
        if planned_visual and planned_visual != "table":
            out.pop(idx, None)

    # A table the AI built with a single row compares nothing: it is the slide's list turned sideways, and keeping it
    # would also strip the bullets it repeats. The slide keeps its bullets. Tables the user wrote are kept as given.
    for idx in [i for i, spec in out.items() if i not in assigned_raw and len(spec.get("rows") or []) < 2]:
        out.pop(idx)
        debug_records.append({"slide_index": idx, "source": "shape_check", "status": "dropped_single_row"})
        print(f"[slide_tables] slide {idx}: single-row table dropped; the slide keeps its bullets")

    await _finish_tables(content_extractor, slides, out)
    if task_id:
        _write_debug_json(task_id, debug_records)
    return out
