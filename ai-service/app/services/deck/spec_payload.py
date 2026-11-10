"""Đóng gói kết quả của một bài thành "slide spec" JSON mà front-end và Document Service đọc, và làm ngược lại.

- build_slide_spec_payload: gắn bảng, biểu đồ, ảnh vào đúng slide, chọn bố cục, ghi phiên bản spec.
- structured_content_from_spec_payload / apply_current_spec: đọc lại một spec đã lưu (hoặc bài đang mở trong
  trình soạn) thành dữ liệu nội bộ, làm điểm xuất phát cho lần sửa bài.
- Các hàm phụ: suy ra bố cục slide, bỏ hình trùng, xoá câu nhắc tới biểu đồ không có.
Không gọi AI, không đụng tới HTTP; dùng chung cho tạo bài, sửa bài và nhận bài có sẵn.
"""
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import json
import re

from services.deck.theme_palette import normalize_slide_preset
from services.quality.slide_text import plain_slide_block as _plain_slide_block
from services.quality.slide_text import plain_slide_text as _plain_slide_text
from services.revision.rules import fold_revision_text as _fold_revision_text


OUTPUT_DIR = Path(__file__).resolve().parents[3] / "outputs"


def _image_url_from_path(path_str: str) -> Optional[str]:
    """Đổi đường dẫn file ảnh trên đĩa thành địa chỉ /outputs/... để front-end tải; ảnh nằm ngoài thư mục outputs thì trả None."""
    try:
        p = Path(path_str).resolve()
        rel = p.relative_to(OUTPUT_DIR.resolve())
        return "/outputs/" + str(rel).replace("\\", "/")
    except Exception:
        return None


_TITLE_SLIDE_SUBTITLE = "Tạo bởi LecGen"
_CONTENT_SLIDE_FOOTER = "LecGen"
# Hint cho frontend: slide có nhiều bullet quá mức này nên được coi là dày nội dung.
_MAX_BULLETS_BEFORE_PPTX_SPLIT = 6

_SLIDE_SPEC_VERSION = "1.3"


def _mime_from_image_path(path_str: str) -> Optional[str]:
    """Đoán loại ảnh (jpeg, png, webp) từ đuôi file; đuôi lạ thì trả None."""
    ext = Path(path_str or "").suffix.lower()
    if ext in (".jpg", ".jpeg"):
        return "image/jpeg"
    if ext == ".png":
        return "image/png"
    if ext == ".webp":
        return "image/webp"
    return None


def _resolve_visual_theme(structured_content: dict, slide_theme: Optional[str]) -> Tuple[str, Optional[str]]:
    """Trả về (color_theme_key, slide_preset_or_none)."""
    preset_raw = (slide_theme or "").strip().lower() or None
    resolved = normalize_slide_preset(preset_raw)
    if resolved:
        return resolved, resolved
    # No reader takes a colour from this field: the frontend themes the deck from its template or from
    # the AI design brief. It stays only so the payload keeps its shape.
    return "default", None


def infer_slide_layout(
    chart: Optional[Dict[str, Any]],
    image: Optional[Dict[str, Any]],
    table: Optional[Dict[str, Any]] = None,
    slide_spec: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Optional[str]]:
    """
    Ưu tiên đọc layout do AI tự phân loại từ slide spec trước (nếu có).
    Nếu không có, fallback sang khớp dựa trên visual element (bảng full-width; ảnh/chart cột phải).
    """
    # 1. Ưu tiên layout do AI chỉ định
    if slide_spec and isinstance(slide_spec, dict) and slide_spec.get("layout"):
        ai_layout = str(slide_spec.get("layout")).strip().lower()
        # Boundary layouts have dedicated FE renderers. Other AI layout hints
        # still pass through the proven visual-data fallback below.
        if ai_layout in {"intro", "title"}:
            return "intro", None
        if ai_layout in {"thankyou", "thank_you"}:
            return "thankyou", None
        valid_layouts = {"text_only", "text_image", "text_table", "text_chart", "split_columns", "timeline", "big_quote", "hero_stat", "normal"}
        visual_layout_available = (
            (ai_layout == "text_image" and bool(image))
            or (ai_layout == "text_table" and bool(table))
            or (ai_layout == "text_chart" and bool(chart))
            or ai_layout in {"split_columns", "timeline", "big_quote", "hero_stat"}
        )
        if ai_layout in valid_layouts and ai_layout not in {"text_only", "normal"} and visual_layout_available:
            primary = None
            if "image" in ai_layout or image:
                primary = "image"
            elif "table" in ai_layout or table:
                primary = "table"
            elif "chart" in ai_layout or chart:
                primary = "chart"
            return ai_layout, primary

    # 2. Fallback
    if table and table.get("headers") and table.get("rows"):
        return "text_table", "table"
    has_img = bool(image and (image.get("path") or image.get("url")))
    has_chart = chart is not None
    if has_img and has_chart:
        return "text_image", "image"
    if has_img:
        return "text_image", "image"
    if has_chart:
        return "text_chart", "chart"
    return "text_only", None


def resolve_unique_visual_specs(
    slides: List[Dict[str, Any]],
    external_specs: Optional[dict],
    kind: str,
) -> Dict[int, Dict[str, Any]]:
    """Mỗi bảng hoặc biểu đồ chỉ gắn vào một slide, là slide khớp nhất, để không lặp cùng một hình ở nhiều slide."""
    candidates: Dict[str, List[Tuple[int, Dict[str, Any], float]]] = {}
    external = external_specs or {}
    for idx, slide in enumerate(slides):
        if not isinstance(slide, dict):
            continue
        raw_specs: List[Dict[str, Any]] = []
        slide_id = str(slide.get("slide_id") or "").strip()
        external_spec = external.get(slide_id) if slide_id else None
        if not isinstance(external_spec, dict):
            external_spec = external.get(idx)
        if isinstance(external_spec, dict):
            raw_specs.append(external_spec)
        embedded = slide.get(kind)
        if isinstance(embedded, dict):
            raw_specs.append(embedded)

        slide_text = " ".join(
            [str(slide.get("title") or "")]
            + [str(item) for item in (slide.get("bullets") or slide.get("content") or [])]
        )
        slide_tokens = set(re.findall(r"[a-z0-9]+", _fold_revision_text(slide_text)))
        for spec in raw_specs:
            canonical = json.dumps(spec, ensure_ascii=False, sort_keys=True, default=str)
            spec_tokens = set(re.findall(r"[a-z0-9]+", _fold_revision_text(canonical)))
            overlap = len(slide_tokens & spec_tokens)
            score = overlap / max(1, min(len(slide_tokens), len(spec_tokens)))
            candidates.setdefault(canonical, []).append((idx, spec, score))

    resolved: Dict[int, Tuple[Dict[str, Any], float]] = {}
    for group in candidates.values():
        idx, spec, score = max(group, key=lambda item: (item[2], -item[0]))
        current = resolved.get(idx)
        if current is None or score > current[1]:
            resolved[idx] = (spec, score)
    return {idx: spec for idx, (spec, _) in resolved.items()}


_VISUAL_SCHEMA_LINE_RE = re.compile(
    r"^\s*(?:chart|type|chart_type|title|x_axis|y_axis|x-axis|y-axis|labels|categories|"
    r"series|series_name|values|data|year|revenue)\s*(?::|$)",
    re.IGNORECASE,
)


def clean_visual_schema_bullets(
    bullets: List[str],
    *,
    title: str = "",
    has_chart: bool = False,
) -> List[str]:
    """Gỡ các dòng dữ liệu nội bộ của biểu đồ (schema) bị lọt vào chữ hiển thị trên slide."""
    clean = [str(item or "").strip() for item in bullets if str(item or "").strip()]
    schema_flags = [bool(_VISUAL_SCHEMA_LINE_RE.match(item)) for item in clean]
    if sum(schema_flags) < 2 and not any(item.lower() == "chart" for item in clean):
        return clean

    narrative = [item for item, is_schema in zip(clean, schema_flags) if not is_schema]
    if narrative or has_chart:
        return narrative

    language_sample = f"{title} {' '.join(clean)}"
    vietnamese = bool(re.search(r"[\u00c0-\u1ef9]", language_sample))
    return [
        "Dữ liệu hiện có chưa đủ để tạo biểu đồ xu hướng đáng tin cậy."
        if vietnamese
        else "The available data is insufficient to build a reliable trend chart."
    ]


_ABSENT_CHART_REFERENCE_RE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:"
    r"bieu\s+do\s+(?:minh\s+hoa|cho\s+thay|the\s+hien|so\s+sanh)|"
    r"(?:the\s+)?chart\s+(?:illustrates?|shows?|presents?|compares?)"
    r")\b",
    re.IGNORECASE,
)


def remove_absent_chart_references(
    bullets: List[str],
    *,
    has_chart: bool,
) -> List[str]:
    """Bỏ câu nhắc "biểu đồ bên dưới" khi slide thực ra không có biểu đồ (spec không hợp lệ đã bị loại)."""
    if has_chart:
        return bullets
    return [
        bullet
        for bullet in bullets
        if not _ABSENT_CHART_REFERENCE_RE.match(
            _fold_revision_text(str(bullet or "").strip())
        )
    ]

def build_slide_spec_payload(
    *,
    task_id: str,
    structured_content: dict,
    chart_specs: Optional[dict],
    table_specs: Optional[dict],
    image_paths: Optional[dict],
    slide_theme: Optional[str] = None,
    **kwargs,
) -> dict:
    """Đóng gói kết quả cuối thành JSON trả cho Document Service: từng slide kèm bảng, biểu đồ, ảnh, bố cục và theme."""
    slides = structured_content.get("slides") or []
    unique_tables = resolve_unique_visual_specs(slides, table_specs, "table")
    unique_charts = resolve_unique_visual_specs(slides, chart_specs, "chart")
    color_theme, slide_preset = _resolve_visual_theme(structured_content, slide_theme)
    out_slides: List[Dict[str, Any]] = []
    for idx, slide in enumerate(slides):
        if not isinstance(slide, dict):
            continue
        row: Dict[str, Any] = {
            "index": idx,
            "slide_id": str(slide.get("slide_id") or f"slide-{idx + 1:03d}"),
            "title": _plain_slide_text(slide.get("title") or ""),
            "bullets": [_plain_slide_block(x) for x in (slide.get("bullets") or slide.get("content") or []) if _plain_slide_block(x)],
            "notes": _plain_slide_text(slide.get("notes") or slide.get("script") or ""),
            "chart": None,
            "table": None,
            "image": None,
            "pedagogical_role": _plain_slide_text(slide.get("pedagogical_role") or "") or None,
            "source_pages": [
                int(page)
                for page in (slide.get("source_pages") or [])
                if str(page).isdigit() and int(page) > 0
            ],
        }
        if idx in unique_charts:
            c_spec = dict(unique_charts[idx])
            c_spec["type"] = c_spec.get("chart_type")
            c_spec["categories"] = c_spec.get("labels")
            row["chart"] = c_spec
        row["bullets"] = clean_visual_schema_bullets(
            row["bullets"],
            title=row["title"],
            has_chart=bool(row["chart"]),
        )
        row["bullets"] = remove_absent_chart_references(
            row["bullets"],
            has_chart=bool(row["chart"]),
        )
        if idx in unique_tables:
            row["table"] = unique_tables[idx]
        image_key = row["slide_id"] if image_paths and row["slide_id"] in image_paths else idx
        if image_paths and image_key in image_paths:
            img_path = str(image_paths[image_key])
            img_url = _image_url_from_path(img_path)
            img = {
                "path": img_path,
                "url": img_url,
                "mime": _mime_from_image_path(img_path),
            }
            row["image"] = img
        elif slide.get("image_url"):
            row["image"] = {
                "path": None,
                "url": _plain_slide_text(slide.get("image_url")),
                "mime": None,
                "source": "user_url",
            }
        layout, primary = infer_slide_layout(row.get("chart"), row.get("image"), row.get("table"), slide_spec=slide)
        row["layout"] = layout
        row["primary_visual"] = primary
        row["presentation_mode"] = str(
            slide.get("presentation_mode")
            or structured_content.get("presentation_mode")
            or "presentation"
        ).strip().lower()
        n_bullets = len(row["bullets"])
        row["likely_multi_pptx_slides"] = bool(n_bullets > _MAX_BULLETS_BEFORE_PPTX_SPLIT)
        out_slides.append(row)

    deck_title = str(structured_content.get("title") or "")
    notices: List[Dict[str, str]] = []
    slide_count_notice = structured_content.get("_slide_count_notice")
    if slide_count_notice:
        notices.append({"type": "slide_count_reduced", "message": str(slide_count_notice)})
    return {
        "task_id": task_id,
        "status": "completed",
        "mode": "json_spec",
        "spec_version": _SLIDE_SPEC_VERSION,
        "slide_preset": slide_preset,
        "color_theme": color_theme,
        "title_slide": {
            "title": deck_title,
            "subtitle": _TITLE_SLIDE_SUBTITLE,
        },
        "content_slide_footer": _CONTENT_SLIDE_FOOTER,
        "notices": notices,
        "deck": {
            "title": deck_title,
            "presentation_mode": structured_content.get("presentation_mode") or "presentation",
            "learning_objectives": [
                _plain_slide_text(item)
                for item in (structured_content.get("learning_objectives") or [])
                if _plain_slide_text(item)
            ],
            "slides": out_slides,
        },
    }


def apply_current_spec(source_result: Dict[str, Any], current_spec: Optional[str]) -> Dict[str, Any]:
    """Khi sửa bài, lấy bài đang mở trong trình soạn (current_spec) làm điểm xuất phát thay cho bản cũ lưu ở máy chủ, để giữ các chỉnh sửa tay của giảng viên."""
    if not current_spec or not str(current_spec).strip():
        return source_result
    try:
        parsed = json.loads(current_spec)
    except (TypeError, ValueError):
        raise ValueError("current_spec must be valid JSON")
    if isinstance(parsed, dict):
        parsed = parsed.get("slides")
    if not isinstance(parsed, list) or not parsed:
        return source_result

    slides: List[Dict[str, Any]] = []
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            continue
        row = dict(item)
        # The editor calls the cover "title"; the generator's layout name is "intro".
        if str(row.get("layout") or "").strip().lower() == "title":
            row["layout"] = "intro"
        row.setdefault("slide_id", f"slide-{idx + 1:03d}")
        slides.append(row)
    if not slides:
        return source_result

    merged = dict(source_result)
    deck = dict(merged.get("deck") or {})
    deck["slides"] = slides
    merged["deck"] = deck
    return merged


def structured_content_from_spec_payload(spec_payload: Dict[str, Any]) -> Dict[str, Any]:
    """Chuyển kết quả JSON đã hoàn thành về lại dạng dữ liệu nội bộ (slide, bảng, biểu đồ, ảnh) để làm đầu vào cho lần sửa."""
    deck = (spec_payload or {}).get("deck") if isinstance(spec_payload, dict) else None
    if not isinstance(deck, dict):
        raise ValueError("Previous task result does not contain a deck")

    slides_out: List[Dict[str, Any]] = []
    for idx, slide in enumerate(deck.get("slides") or []):
        if not isinstance(slide, dict):
            continue
        row: Dict[str, Any] = {
            "slide_id": str(slide.get("slide_id") or f"slide-{idx + 1:03d}"),
            "title": _plain_slide_text(slide.get("title") or f"Slide {idx + 1}"),
            "bullets": [
                _plain_slide_text(x)
                for x in (slide.get("bullets") or [])
                if _plain_slide_text(x)
            ],
            "notes": _plain_slide_text(slide.get("notes") or ""),
        }
        if slide.get("pedagogical_role"):
            row["pedagogical_role"] = _plain_slide_text(slide.get("pedagogical_role"))
        if slide.get("presentation_mode"):
            row["presentation_mode"] = _plain_slide_text(slide.get("presentation_mode")).lower()
        if isinstance(slide.get("source_pages"), list):
            row["source_pages"] = [
                int(page)
                for page in slide.get("source_pages")
                if str(page).isdigit() and int(page) > 0
            ]
        layout = str(slide.get("layout") or "").strip()
        if layout:
            row["layout"] = layout
        image = slide.get("image")
        if isinstance(image, dict) and image.get("url"):
            row["image_url"] = str(image.get("url"))
        table = slide.get("table")
        if isinstance(table, dict):
            row["table"] = table
        chart = slide.get("chart")
        if isinstance(chart, dict):
            row["chart"] = chart
        slides_out.append(row)

    if not slides_out:
        raise ValueError("Previous task deck has no slides")
    result = {
        "title": _plain_slide_text(deck.get("title") or "Bài thuyết trình"),
        "slides": slides_out,
    }
    if deck.get("presentation_mode"):
        result["presentation_mode"] = deck.get("presentation_mode")
    if isinstance(deck.get("learning_objectives"), list):
        result["learning_objectives"] = deck.get("learning_objectives")
    return result


def complete_bullets_from_previous(
    current: List[Any],
    previous: List[Any],
    expected: int,
) -> List[str]:
    """Khi AI viết lại ra ít ý hơn yêu cầu, bổ sung các ý còn thiếu từ bản trước, bỏ những ý gần giống ý đã có."""
    result = [str(item).strip() for item in current if str(item).strip()]

    def tokens(value: str) -> set[str]:
        """Tách câu thành tập từ không dấu, bỏ từ nối, để so độ giống nhau giữa hai ý."""
        ignored = {
            "va", "voi", "cua", "cho", "cac", "nhung", "mot", "duoc", "the",
            "and", "with", "the", "for", "from", "that", "this", "are", "is",
        }
        return {
            token for token in re.sub(r"[^a-z0-9]+", " ", _fold_revision_text(value)).split()
            if len(token) >= 2 and token not in ignored
        }

    for item in previous:
        candidate = str(item).strip()
        if not candidate:
            continue
        candidate_tokens = tokens(candidate)
        duplicate = False
        for existing in result:
            existing_tokens = tokens(existing)
            if not candidate_tokens or not existing_tokens:
                duplicate = candidate.casefold() == existing.casefold()
            else:
                overlap = len(candidate_tokens & existing_tokens)
                duplicate = (
                    overlap >= 3
                    and overlap / max(1, min(len(candidate_tokens), len(existing_tokens))) >= 0.5
                )
            if duplicate:
                break
        if not duplicate:
            result.append(candidate)
        if len(result) >= expected:
            break
    return result[:expected]


