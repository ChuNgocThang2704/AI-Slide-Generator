"""Quy trình ảnh minh hoạ. Chọn slide nào cần ảnh (theo kế hoạch hình và điểm ưu tiên), nhờ AI hiểu nội dung
slide (semantics.py), viết prompt (prompts.py), tạo ảnh qua các nhà cung cấp theo thứ tự dự phòng (providers.py),
rồi kiểm tra ảnh (validation.py). Ảnh không đạt thì thử nguồn khác: ảnh stock hoặc hình có sẵn trong tài liệu.
"""
from __future__ import annotations
import asyncio
import hashlib
import time
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx
from PIL import Image, ImageStat

from core.config import (
    IMAGE_DIR,
    IMAGE_GEN_API_BASE_URL,
    IMAGE_GEN_API_KEY,
    IMAGE_GEN_TIMEOUT_SEC,
    IMAGE_GUIDANCE_SCALE,
    IMAGE_HEIGHT,
    IMAGE_CLIP_MIN_SCORE,
    IMAGE_MAX_SLIDES_WITH_IMAGES,
    IMAGE_GEN_CONCURRENCY,
    IMAGE_MODEL_TYPE,
    IMAGE_SENSITIVE_ALLOW_FLUX,
    IMAGE_STEPS,
    IMAGE_WIDTH,
)
from .semantics import (
    _build_deck_context,
    _classify_risk,
    _get_image_semantic,
    _slide_type,
)
from .prompts import (
    IMAGE_NEGATIVE_PROMPT,
    IMAGE_STYLE_LOCKED,
    _DEFAULT_NEGATIVE,
    _ILLUSTRATION_NEGATIVE,
    _merge_negative_prompt,
    _select_best_scene,
    _simplify_prompt_for_retry,
    _vlm_reasons_to_negative,
)
from .validation import (
    _clip_score_image,
    _estimate_clip_tokens,
    _validate_output_image,
    _vlm_judge_image,
    _write_debug_json,
    _write_image_quality_report,
)
from .providers import (
    _try_secondary_ai_image_fallback,
    _try_stock_photo_fallback,
    _must_have_stock_photos,
)
from services.source.figures import (
    extract_pdf_visual_candidates,
    match_source_visuals_to_slides,
    match_source_visuals_with_ai,
)


_IMAGE_SERVER_DOWN_UNTIL = [0.0]  # monotonic deadline; set when the self-hosted image server refuses connections

def _image_fingerprint(path: str) -> Optional[tuple[int, tuple[float, float, float]]]:
    """Vân tay nhỏ của ảnh (mã băm cỡ nhỏ và màu trung bình) để nhận ra ảnh giống nhau."""
    try:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            grayscale = rgb.convert("L").resize((9, 8))
            pixels = list(grayscale.get_flattened_data())
            mean_color = tuple(ImageStat.Stat(rgb.resize((1, 1))).mean[:3])
        value = 0
        for row in range(8):
            offset = row * 9
            for column in range(8):
                value = (value << 1) | int(pixels[offset + column] > pixels[offset + column + 1])
        return value, mean_color
    except Exception:
        return None


def _remove_duplicate_deck_images(
    paths: Dict[int, str],
    debug_records: List[Dict[str, Any]],
) -> Dict[int, str]:
    """Bỏ ảnh trùng hoặc gần giống để một bài không lặp cùng một hình."""
    kept: Dict[int, str] = {}
    fingerprints: List[tuple[int, str, Optional[tuple[int, tuple[float, float, float]]]]] = []
    records_by_index = {
        int(record.get("slide_index")): record
        for record in debug_records
        if isinstance(record, dict) and str(record.get("slide_index", "")).isdigit()
    }
    for index, path in sorted(paths.items()):
        try:
            digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        except OSError:
            digest = ""
        fingerprint = _image_fingerprint(path)
        duplicate_of: Optional[int] = None
        for previous_index, previous_digest, previous_fingerprint in fingerprints:
            exact_match = bool(digest and digest == previous_digest)
            near_match = (
                fingerprint is not None
                and previous_fingerprint is not None
                and (fingerprint[0] ^ previous_fingerprint[0]).bit_count() <= 2
                and sum(abs(a - b) for a, b in zip(fingerprint[1], previous_fingerprint[1])) <= 45
            )
            if exact_match or near_match:
                duplicate_of = previous_index
                break
        if duplicate_of is None:
            kept[index] = path
            fingerprints.append((index, digest, fingerprint))
            continue

        record = records_by_index.get(index)
        if record is not None:
            record["status"] = "rejected_duplicate"
            record["duplicate_of_slide"] = duplicate_of
            record.pop("image_path", None)
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass
        print(f"[slide_images] slide {index} duplicate of slide {duplicate_of}; image removed")
    return kept





def _is_continuation_slide(slide: Dict[str, Any], prev_slide: Optional[Dict[str, Any]] = None) -> bool:
    """Slide tiếp nối slide trước (tiêu đề có "(tiếp)" hoặc cùng tiêu đề gốc)."""
    title = str(slide.get("title") or "").strip()
    if not title:
        return False
    if re.search(r"\s*\((?:tiếp|tiep|continued)\)\s*$", title, re.IGNORECASE):
        return True
    if prev_slide:
        prev_title = str(prev_slide.get("title") or "").strip()
        def _base_title(t: str) -> str:
            """Tiêu đề bỏ phần "(tiếp)", viết thường."""
            return re.sub(r"\s*\((?:tiếp|tiep|continued)\)\s*$", "", t, flags=re.IGNORECASE).strip().lower()
        if _base_title(title) == _base_title(prev_title):
            return True
    return False


def _titles_share_visual_topic(left: Dict[str, Any], right: Dict[str, Any]) -> bool:
    """Hai slide có tiêu đề chung chủ đề hình ảnh (dùng chung nhiều từ)."""
    def tokens(slide: Dict[str, Any]) -> set[str]:
        """Tập từ không dấu trong tiêu đề slide."""
        value = unicodedata.normalize("NFKD", str(slide.get("title") or ""))
        value = "".join(ch for ch in value if not unicodedata.combining(ch)).lower()
        return {
            token for token in re.findall(r"[a-z0-9_]{3,}", value)
            if token not in {"slide", "phan", "tiep", "example", "dinh", "nghia"}
        }

    left_tokens = tokens(left)
    right_tokens = tokens(right)
    if not left_tokens or not right_tokens:
        return False
    return len(left_tokens & right_tokens) / min(len(left_tokens), len(right_tokens)) >= 0.6


def _normalize_slide_content(slide: Dict[str, Any]) -> Dict[str, Any]:
    """Chuyển nội dung dạng đoạn văn thành danh sách ý ngắn để dựng prompt ảnh."""
    if not isinstance(slide, dict):
        return {}
    normalized = dict(slide)
    bullets = normalized.get("bullets")
    content = normalized.get("content")
    if bullets:
        return normalized
    if isinstance(content, str):
        parts = re.split(r"[.!?;]\s+|\n+", content)
        normalized["bullets"] = [p.strip() for p in parts if len(p.strip()) > 10][:4]
    elif isinstance(content, list):
        normalized["bullets"] = [str(x).strip() for x in content if str(x).strip()][:4]
    return normalized



# Keep the quality hint short: FLUX's CLIP encoder truncates prompts after 77 tokens.
_ULTRA_PROMPT_SUFFIX = ", professional detail, coherent lighting"

_FACTUAL_CONTENT_TYPES = frozenset({"historical", "medical_diagram"})
_FACTUAL_RISK_TAGS = frozenset({
    "historical",
    "religious",
    "medical_diagram",
    "person_protected",
    "political_sensitive",
    "crisis_sensitive",
    "legal_sensitive",
    "identity_sensitive",
    "child_sensitive",
    "map_symbol_sensitive",
})

def _requires_factual_visual_source(
    semantic: Dict[str, Any],
    content_type: str,
    risk: Optional[str],
) -> bool:
    """Quyết định theo yêu cầu về sự thật (cần ảnh thật, đúng người hay địa danh) chứ không theo chủ đề rộng."""
    source = str(semantic.get("visual_source") or "either").strip().lower()
    if source in {"stock", "scientific_reference"}:
        return True
    if any(bool(semantic.get(flag)) for flag in (
        "requires_exact_identity",
        "requires_exact_location",
        "requires_exact_event",
        "requires_scientific_accuracy",
    )):
        return True
    return (
        str(content_type or "").lower() in _FACTUAL_CONTENT_TYPES
        or str(risk or "").lower() in _FACTUAL_RISK_TAGS
    )


def _allows_generated_factual_fallback(semantic: Dict[str, Any]) -> bool:
    """Không được vẽ ảnh giả khi slide cần hình thật chính xác (người, địa điểm cụ thể, tài liệu khoa học)."""
    if str(semantic.get("visual_source") or "").lower() == "scientific_reference":
        return False
    return not any(bool(semantic.get(flag)) for flag in (
        "requires_exact_identity",
        "requires_exact_location",
        "requires_exact_event",
        "requires_scientific_accuracy",
    ))


def _slug_tokens(text: str) -> set:
    """Các từ từ 4 chữ cái trở lên trong một chuỗi."""
    return {t for t in re.findall(r"[a-z]{4,}", (text or "").lower())}


def _unverified_stock_verdict(meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Kết luận cho ảnh stock khi AI chấm ảnh không chạy được (hết hạn mức...): chỉ dựa vào độ trùng từ giữa địa chỉ ảnh và từ khoá tìm."""
    meta = meta or {}
    slug = str(meta.get("page_url") or "").rstrip("/").rsplit("/", 1)[-1]
    overlap = _slug_tokens(slug.replace("-", " ").replace("_", " ")) & _slug_tokens(str(meta.get("query") or ""))
    matched = len(overlap) >= 2
    return {
        "relevance_score": 0.5 if matched else 0.2,
        "artifact_score": 0.0,
        "style_match_score": 0.5,
        "reasons": [
            "VLM judge unavailable; "
            + (f"accepted unverified (page slug matches query: {sorted(overlap)})" if matched
               else "rejected unverified (page slug does not match the slide's query)")
        ],
        "pass": matched,
        "severe_failure": False,
        "unverified": True,
    }


async def _process_single_slide(
    idx: int,
    client: httpx.AsyncClient,
    content_extractor,
    structured: Dict[str, Any],
    slides: List[Dict[str, Any]],
    table_specs: Optional[Dict[int, Dict[str, Any]]],
    chart_specs: Optional[Dict[int, Dict[str, Any]]],
    deck_title: str,
    task_id: str,
    base: str,
    headers: Dict[str, str],
    negative: str,
    url: str,
    should_stop: Optional[Any],
    plan_tier: str = "pro",
    force_requested: bool = False,
    requested_instruction: str = "",
    taken_stock: Optional[Set[str]] = None,
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Làm ảnh cho một slide (các bước ở `_SlideImageJob.run`). Trả về (đường dẫn ảnh, hồ sơ); huỷ thì (None, None)."""
    job = _SlideImageJob(
        idx=idx, client=client, extractor=content_extractor, structured=structured, slides=slides,
        table_specs=table_specs, chart_specs=chart_specs, deck_title=deck_title, task_id=task_id,
        base=base, headers=headers, negative=negative, url=url, should_stop=should_stop,
        plan_tier=plan_tier, force_requested=force_requested, requested_instruction=requested_instruction,
        taken_stock=taken_stock,
    )
    try:
        return await job.run()
    except _Stopped:
        return None, None


class _Stopped(Exception):
    """Người dùng đã huỷ task giữa chừng."""


_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


class _SlideImageJob:
    """Làm ảnh cho một slide. Thứ tự thử (dừng ở nơi đầu tiên có ảnh đạt):

    1. Bỏ qua slide nối tiếp, slide đã có bảng hoặc biểu đồ.
    2. AI hiểu slide và viết mô tả ảnh (prompt).
    3. Gói Free: chỉ dùng ảnh kho.
    4. Chủ đề cần ảnh thật (lịch sử, bản đồ, người thật...): thử ảnh kho đã kiểm chứng trước.
    5. FLUX tự host: lần đầu với prompt chính, lần sau với prompt đơn giản hơn.
    6. Imagen (ảnh AI dự phòng).
    7. Ảnh kho (Pexels, Wikimedia).
    Ảnh AI qua kiểm tra điểm ảnh, CLIP và AI chấm. Đã xuống tới ảnh kho (bước 3, 7) thì slide luôn có ảnh: ảnh kho
    đạt AI chấm, không có thì ảnh đã chấm khá nhất, rồi ảnh theo chủ đề hoặc lĩnh vực của slide.
    """

    def __init__(self, *, idx, client, extractor, structured, slides, table_specs, chart_specs, deck_title,
                 task_id, base, headers, negative, url, should_stop, plan_tier, force_requested, requested_instruction,
                 taken_stock=None):
        """Nhận ngữ cảnh của cả bài (client HTTP, extractor, slide, bảng, biểu đồ, dấu huỷ) cho slide `idx`; kết quả và lỗi của lượt làm ảnh ghi vào `self.record`."""
        self.idx = idx
        self.client = client
        self.extractor = extractor
        self.structured = structured
        self.slides = slides
        self.table_specs = table_specs
        self.chart_specs = chart_specs
        self.deck_title = deck_title
        self.task_id = task_id
        self.base = base
        self.headers = headers
        self.negative = negative
        self.url = url
        self.should_stop = should_stop
        self.plan_tier = plan_tier
        self.force_requested = force_requested
        self.requested_instruction = requested_instruction
        self.rejected_stock: List[Dict[str, Any]] = []   # ảnh kho bị chấm trượt, để cứu lại ảnh khá nhất
        # Địa chỉ ảnh kho đã có slide lấy, dùng chung cả bài để không slide nào lấy trùng.
        self.taken_stock: Set[str] = set() if taken_stock is None else taken_stock
        self.saved = False
        self.image_path: Optional[str] = None
        self.last_error: Optional[str] = None

    async def run(self) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        """Các bước làm ảnh cho slide, theo thứ tự ở mô tả lớp."""
        await self._check_stop()
        skipped = self._prepare_slide()
        if skipped is not None:
            return None, skipped
        await self._understand_slide()
        if self.plan_tier == "free":
            return await self._stock_only()
        self._start_record()
        if self.sensitive_route:
            await self._try_verified_stock_first()
            if not self.saved and not self.allow_generated:
                self._skip_generated_for_sensitive()
                await self._try_stock_fallback()
                return self.image_path, self.record
        if not self.saved:
            await self._generate_with_flux()
        if not self.saved:
            await self._check_stop()
            await self._try_secondary_ai()
        if not self.saved:
            await self._check_stop()
            await self._try_stock_fallback()
        if not self.saved:
            # Không cứu ảnh đã trượt kiểm tra: slide không có ảnh còn hơn ảnh sai.
            self.record["status"] = "failed_validation"
            self._keep_last_error()
            print(f"[slide_images] slide {self.idx} failed all validations. No image will be included.")
        return self.image_path, self.record

    async def _check_stop(self) -> None:
        """Ném `_Stopped` nếu người dùng đã huỷ task."""
        if self.should_stop is not None and await self.should_stop():
            raise _Stopped()

    def _keep_last_error(self) -> None:
        """Ghi lỗi gần nhất vào nhật ký của lượt làm ảnh, nếu nhật ký chưa có lỗi nào."""
        if self.last_error and not self.record.get("error"):
            self.record["error"] = self.last_error

    # ---- 1. Chuẩn bị slide ----------------------------------------------------------------------------------

    def _prepare_slide(self) -> Optional[Dict[str, Any]]:
        """Chuẩn hoá slide; trả hồ sơ "bỏ qua" cho slide nối tiếp, slide có bảng hoặc biểu đồ, không thì None."""
        idx = self.idx
        slide = _normalize_slide_content(self.slides[idx])
        if self.force_requested and str(self.requested_instruction or "").strip():
            instruction = str(self.requested_instruction).strip()
            slide.update(title="Hình minh họa theo yêu cầu", bullets=[instruction], content=[instruction],
                         _image_revision_instruction=instruction)
        self.slide = slide
        previous = _normalize_slide_content(self.slides[idx - 1]) if idx > 0 else None
        if _is_continuation_slide(slide, previous):
            print(f"[slide_images] skip image for continuation slide {idx} ({slide.get('title')})")
            return {"slide_index": idx, "title": str(slide.get("title") or ""), "status": "skipped_continuation_slide"}
        if "title" in slide:
            slide["title"] = re.sub(r"\s*\((?:tiếp|tiep|continued)\)\s*$", "", str(slide["title"]), flags=re.IGNORECASE).strip()
        if self.deck_title and not slide.get("_deck_title"):
            slide["_deck_title"] = re.sub(r"\s*\((?:tiếp|tiep|continued)\)\s*$", "", self.deck_title, flags=re.IGNORECASE).strip()
        if self.table_specs and idx in self.table_specs:
            print(f"[slide_images] skip image for table slide {idx}")
            return {"slide_index": idx, "title": str(slide.get("title") or ""), "status": "skipped_table_spec_route",
                    "table_spec": self.table_specs[idx]}
        if self.chart_specs and idx in self.chart_specs:
            print(f"[slide_images] skip image for chart slide {idx}")
            return {"slide_index": idx, "title": str(slide.get("title") or ""), "status": "skipped_chart_spec_route",
                    "chart_spec": self.chart_specs[idx]}
        return None

    # ---- 2. Hiểu slide và viết prompt -----------------------------------------------------------------------

    async def _understand_slide(self) -> None:
        """AI hiểu slide (loại, lĩnh vực, mức nhạy cảm) rồi chọn cảnh và viết prompt tốt nhất trong các phương án."""
        slide = self.slide
        self.semantic = await _get_image_semantic(self.extractor, slide)
        self.slide_type = _slide_type(self.semantic)
        self.content_type = str(self.semantic.get("content_type") or "normal")
        self.domain = str(self.semantic.get("domain") or "general")
        # Ảnh người dùng yêu cầu rõ thì không áp phong cách an toàn cho chủ đề nhạy cảm.
        self.risk = None if str(slide.get("_image_revision_instruction") or "").strip() else _classify_risk(self.semantic)
        self.semantic["risk"] = self.risk
        deck_context = _build_deck_context(
            self.slides, self.idx, deck_title=str(slide.get("_deck_title") or self.structured.get("title") or ""),
        )
        _scene, self.scene_candidates, self.alternate_prompt = await _select_best_scene(
            self.extractor, slide, self.slide_type, self.content_type, self.idx, self.semantic,
            self.domain, self.risk, deck_context=deck_context,
        )
        best = max(
            self.scene_candidates or [{"scene": "", "prompt": "", "prompt_quality": {}}],
            key=lambda c: (float((c.get("prompt_quality") or {}).get("score_after") or 0.0), -len(str(c.get("prompt") or ""))),
        )
        self.scene = str(best.get("scene") or "")
        self.prompt = str(best.get("prompt") or "")
        self.prompt_quality = dict(best.get("prompt_quality") or {})

    # ---- Ảnh kho: chấm, cứu, lưu (dùng ở bước 3, 4 và 7) ----------------------------------------------------

    def _stock_judge(self, min_relevance: float, remember: bool = True):
        """Hàm cho quy trình ảnh kho gọi với từng ảnh tìm được: AI chấm ảnh, trả đạt hay không."""
        async def judge(image_bytes: bytes, meta: Dict[str, Any]) -> bool:
            """Nhờ AI chấm một ảnh kho: ghi kết quả vào `meta`, nhớ ảnh bị loại để cứu về sau, trả True nếu ảnh đạt."""
            verdict = await _vlm_judge_image(
                self.client, image_bytes=image_bytes, prompt=self.prompt, slide=self.slide,
                semantic=self.semantic, min_relevance=min_relevance, is_stock_photo=True,
            )
            verdict = verdict if verdict is not None else _unverified_stock_verdict(meta)
            meta["vlm_judge"] = verdict
            if remember:
                self.rejected_stock.append({
                    "bytes": image_bytes,
                    "relevance_score": float(verdict.get("relevance_score") or 0.0),
                    "severe_failure": bool(verdict.get("severe_failure") or False),
                    "extension": str(meta.get("extension") or ".jpg"),
                    "image_url": str(meta.get("image_url") or ""),
                    "meta": {
                        "status": "saved_external_fallback",
                        "external_source": meta.get("source"),
                        "external_query": meta.get("query"),
                        "external_page_url": meta.get("page_url"),
                        "external_vlm_judge": verdict,
                        "external_license": meta.get("license"),
                        "external_license_url": meta.get("license_url"),
                        "external_author": meta.get("author"),
                    },
                })
            return bool(verdict.get("pass"))
        return judge

    def _stock_min_relevance(self) -> float:
        """Ảnh người dùng yêu cầu rõ phải sát slide hơn ảnh minh hoạ thường."""
        return 0.80 if self.force_requested else 0.45

    def _best_rejected_stock(self, label: str = "", min_relevance: float = 0.30,
                             allow_severe: bool = False) -> Optional[Dict[str, Any]]:
        """Không ảnh kho nào đạt ngưỡng: lấy ảnh liên quan nhất trong số đã chấm, nếu không lỗi nặng và đủ `min_relevance`."""
        pool = [c for c in self.rejected_stock
                if c.get("image_url") not in self.taken_stock
                and (allow_severe or not c.get("severe_failure", False)) and c.get("relevance_score", 0.0) >= min_relevance]
        if not pool:
            return None
        best = max(pool, key=lambda c: (not c.get("severe_failure", False), c.get("relevance_score", 0.0)))
        print(f"[slide_images] slide {self.idx} {label}recovering best stock candidate with relevance={best.get('relevance_score')}")
        meta = best["meta"]
        if best.get("image_url"):
            self.taken_stock.add(best["image_url"])
        # _save_stock đọc tên khoá của ảnh vừa tìm (source, query...), không phải tên trong hồ sơ (external_*).
        return {"bytes": best["bytes"], "extension": best["extension"], **meta,
                "source": meta.get("external_source"), "query": meta.get("external_query"),
                "page_url": meta.get("external_page_url"), "license": meta.get("external_license"),
                "license_url": meta.get("external_license_url"), "author": meta.get("external_author")}

    async def _must_have_stock(self, label: str = "") -> Optional[Dict[str, Any]]:
        """Đã xuống tới ảnh kho thì slide phải có ảnh. Ảnh đã chấm khá nhất (liên quan từ 0,30) nếu có; không thì tìm
        thêm vài ảnh theo từ khoá tiếng Anh của slide và từ khoá chung của lĩnh vực, AI chấm cùng lúc, lấy ảnh điểm
        cao nhất trong mọi ảnh đã chấm (không ngưỡng loại; ảnh lỗi nặng chỉ dùng khi không còn ảnh nào khác).
        None chỉ khi không kho nào trả được ảnh."""
        rescued = self._best_rejected_stock(label)
        if rescued:
            return rescued

        def pixels_ok(raw: bytes) -> bool:
            return bool(_validate_output_image(raw, prompt_text=self.prompt, strict=False).get("ok"))

        candidates = await _must_have_stock_photos(
            self.client, self.slide, self.semantic, self.content_type, self.risk, accept_fn=pixels_ok,
            taken=self.taken_stock,
        )
        judge = self._stock_judge(self._stock_min_relevance())
        await asyncio.gather(*[judge(c["bytes"], c) for c in candidates], return_exceptions=True)
        best = (self._best_rejected_stock(f"{label}(last stock step) ", min_relevance=0.0)
                or self._best_rejected_stock(f"{label}(last stock step) ", min_relevance=0.0, allow_severe=True))
        free = [c for c in candidates if str(c.get("image_url") or "") not in self.taken_stock]
        if best is None and free:
            # AI chấm lỗi với mọi ảnh: vẫn lấy ảnh đầu tiên đã qua kiểm tra điểm ảnh.
            self.taken_stock.add(str(free[0].get("image_url") or ""))
            best = {**free[0], "external_vlm_judge": {"pass": None, "note": "last stock step, judge failed"}}
        return best

    def _save_stock(self, external: Dict[str, Any], record: Dict[str, Any]) -> None:
        """Lưu ảnh kho đã đạt vào thư mục ảnh và ghi nguồn, giấy phép vào hồ sơ."""
        ext = str(external.get("extension") or ".jpg").lower()
        ext = ext if ext in _IMAGE_EXTENSIONS else ".jpg"
        dest = IMAGE_DIR / f"{self.task_id}_{self.idx}_external{ext}"
        dest.write_bytes(external["bytes"])
        self.image_path = str(dest.resolve())
        self.saved = True
        record.update(
            status="saved_external_fallback",
            image_path=self.image_path,
            response_len=len(external["bytes"]),
            external_source=external.get("source"),
            external_query=external.get("query"),
            external_page_url=external.get("page_url"),
            external_vlm_judge=external.get("external_vlm_judge") or external.get("vlm_judge"),
            external_license=external.get("license"),
            external_license_url=external.get("license_url"),
            external_author=external.get("author"),
        )

    # ---- 3. Gói Free: chỉ ảnh kho ---------------------------------------------------------------------------

    async def _stock_only(self) -> Tuple[Optional[str], Dict[str, Any]]:
        """Gói Free không sinh ảnh AI: chỉ tìm ảnh kho, AI chấm từng ảnh."""
        idx = self.idx
        print(f"[slide_images] slide {idx} plan=free -> skip AI generation, use stock photo only")
        record = {
            "slide_index": idx, "title": str(self.slide.get("title") or ""), "status": "pending_stock_only",
            "plan_tier": "free", "content_type": self.content_type, "semantic": self.semantic,
        }
        external = await _try_stock_photo_fallback(
            self.client, self.slide, self.semantic, self.content_type, self.risk,
            vlm_validate_fn=self._stock_judge(self._stock_min_relevance()),
            taken=self.taken_stock,
        )
        external = external or await self._must_have_stock("(free) ")
        if external:
            self._save_stock(external, record)
            print(f"[slide_images] slide {idx} (free) saved stock photo (source={external.get('source')})")
            return self.image_path, record
        record["status"] = "failed"
        print(f"[slide_images] slide {idx} (free) no stock photo found")
        return None, record

    # ---- Hồ sơ của các gói trả phí --------------------------------------------------------------------------

    def _start_record(self) -> None:
        """Thêm hậu tố chất lượng cho gói Ultra, ghi nhật ký prompt, dựng hồ sơ và các thông số gọi FLUX."""
        idx, prompt_quality = self.idx, self.prompt_quality
        if self.plan_tier == "ultra" and self.prompt:
            self.prompt = self.prompt.rstrip(", ") + _ULTRA_PROMPT_SUFFIX
            print(f"[slide_images] slide {idx} plan=ultra -> premium prompt suffix applied")
        if self.risk:
            print(f"[slide_images] slide {idx} risk={self.risk} -> illustration style override")
        if len(self.scene_candidates) > 1:
            scores = [round(float((c.get("prompt_quality") or {}).get("score_after") or 0.0), 3) for c in self.scene_candidates]
            print(f"[slide_images] slide {idx} multi-scene scores={scores}")
        tokens = _estimate_clip_tokens(self.prompt)
        coverage = (f"coverage={prompt_quality.get('score_after')}/{prompt_quality.get('threshold')} "
                    f"step={prompt_quality.get('reinforced_step')}")
        if prompt_quality.get("missed_anchors"):
            coverage += f" missed={prompt_quality['missed_anchors'][:3]}"
        print(f"[slide_images] slide {idx} [{self.slide_type}/{self.content_type}/{self.domain}] "
              f"semantic(a/o/c={self.semantic.get('action')}/{self.semantic.get('object')}/{self.semantic.get('context')}) "
              f"{coverage} prompt ({len(self.prompt)}c, est_tokens={tokens}): {self.prompt[:200]}")
        self.record: Dict[str, Any] = {
            "slide_index": idx, "title": str(self.slide.get("title") or ""), "status": "pending",
            "slide_type": self.slide_type, "content_type": self.content_type, "domain": self.domain,
            "risk": self.risk, "semantic": self.semantic, "raw_scene": self.scene[:500],
            "scene_candidates": self.scene_candidates, "prompt": self.prompt, "prompt_quality": prompt_quality,
            "prompt_chars": len(self.prompt), "prompt_est_tokens": tokens, "negative_prompt": self.negative,
            "negative_est_tokens": _estimate_clip_tokens(self.negative or ""), "model_type": IMAGE_MODEL_TYPE,
            "width": IMAGE_WIDTH, "height": IMAGE_HEIGHT, "steps": IMAGE_STEPS,
            "guidance_scale": float(IMAGE_GUIDANCE_SCALE),
        }
        if prompt_quality and prompt_quality.get("coverage_ok") is False and self.content_type not in {"historical"}:
            self.record["prompt_coverage_warning"] = "coverage_check_failed_generation_allowed"
            print(f"[slide_images] slide {idx} prompt coverage warning; generation remains allowed "
                  f"(score={prompt_quality.get('score_after')}, threshold={prompt_quality.get('threshold')})")
        steps = IMAGE_STEPS
        if self.plan_tier == "ultra":
            steps = max(IMAGE_STEPS, int(IMAGE_STEPS * 1.3))   # Ultra: thêm 30% bước khử nhiễu cho ảnh nét hơn
            print(f"[slide_images] slide {idx} plan=ultra -> steps boosted {IMAGE_STEPS} -> {steps}")
        self.steps = steps
        self.flux_payload = {"width": IMAGE_WIDTH, "height": IMAGE_HEIGHT, "steps": steps,
                             "guidance_scale": float(IMAGE_GUIDANCE_SCALE), "return_base64": False}
        self.sensitive_route = _requires_factual_visual_source(self.semantic, self.content_type, self.risk)
        self.allow_generated = bool(IMAGE_SENSITIVE_ALLOW_FLUX and _allows_generated_factual_fallback(self.semantic))

    # ---- 4. Chủ đề cần ảnh thật -----------------------------------------------------------------------------

    async def _try_verified_stock_first(self) -> None:
        """Chủ đề cần ảnh thật (lịch sử, bản đồ, người thật...): thử ảnh kho đã kiểm chứng trước ảnh AI."""
        record = self.record
        record["priority_route"] = "factual_source_then_validated_generation"
        record["sensitive_allow_generated_model"] = self.allow_generated
        print(f"[slide_images] slide {self.idx} factual route -> try verified source before generated AI")
        external = await _try_stock_photo_fallback(
            self.client, self.slide, self.semantic, self.content_type, self.risk,
            vlm_validate_fn=self._stock_judge(0.72, remember=False),
            taken=self.taken_stock,
        )
        if not external:
            record["priority_external_rejection"] = "no valid stock candidate"
        else:
            validation = _validate_output_image(external["bytes"], prompt_text=self.prompt, strict=False)
            record["priority_external_output_validation"] = validation
            if validation.get("ok"):
                self._save_stock(external, record)
                record["used_attempt"] = "priority_external"
                print(f"[slide_images] slide {self.idx} sensitive route saved stock image first")
            else:
                record["priority_external_rejection"] = f"output_validation_failed (reasons={validation.get('reasons')})"
        if not self.saved:
            record["secondary_ai_route"] = "deferred_until_after_flux"
            print(f"[slide_images] slide {self.idx} sensitive route -> try FLUX before secondary AI")

    def _skip_generated_for_sensitive(self) -> None:
        """Chủ đề nhạy cảm, cấu hình không cho dùng ảnh AI: bỏ FLUX và Imagen, xuống thẳng bước ảnh kho."""
        self.record["sensitive_generated_skipped"] = True
        print(f"[slide_images] slide {self.idx} sensitive route -> skip generated-model fallback (IMAGE_SENSITIVE_ALLOW_FLUX=false)")

    # ---- 5. FLUX tự host ------------------------------------------------------------------------------------

    def _flux_attempts(self) -> List[Dict[str, Any]]:
        """Lần thử chính với prompt tốt nhất, rồi một lần với prompt khác hoặc đơn giản hơn (nếu khác prompt chính)."""
        attempts = [{"label": "primary", "prompt": self.prompt, "negative": self.negative}]
        retry = self.alternate_prompt or _simplify_prompt_for_retry(self.semantic, self.slide, self.content_type)
        if retry and retry.strip() != self.prompt.strip():
            attempts.append({"label": "semantic_retry", "prompt": retry, "negative": self.negative})
        return attempts

    async def _generate_with_flux(self) -> None:
        """Gọi máy FLUX qua các lần thử; máy không nối được thì tạm bỏ qua 10 phút cho mọi slide."""
        attempts = self._flux_attempts()
        self.record["attempts"] = []
        try:
            for number, attempt in enumerate(attempts):
                if self.saved:
                    break
                if time.monotonic() < _IMAGE_SERVER_DOWN_UNTIL[0]:
                    self.last_error = "image server unreachable (paused)"
                    break
                await self._check_stop()
                if await self._flux_attempt(number, attempt, attempts) != "next":
                    break
        except _Stopped:
            raise
        except Exception as error:
            print(f"[slide_images] slide {self.idx} error: {error}")
            self.last_error = str(error)
            self.record.update(status="exception", error=str(error))

    def _reject(self, attempt_record: Dict[str, Any], status: str, error: str, retry: bool, **final) -> str:
        """Ghi một lần thử bị loại; còn lần thử sau thì "next", không thì ghi lý do vào hồ sơ và "stop"."""
        attempt_record["status"] = status
        self.last_error = error
        self.record["attempts"].append(attempt_record)
        if retry:
            return "next"
        self.record["status"] = status
        self.record.update(final)
        return "stop"

    async def _flux_attempt(self, number: int, attempt: Dict[str, Any], attempts: List[Dict[str, Any]]) -> str:
        """Một lần gọi FLUX rồi kiểm tra ảnh (PNG hợp lệ, điểm ảnh, CLIP, AI chấm). Trả "saved", "next" hoặc "stop"."""
        idx, label, prompt = self.idx, attempt["label"], attempt["prompt"]
        has_next = number < len(attempts) - 1
        payload = {**self.flux_payload, "prompt": prompt}
        if attempt["negative"]:
            payload["negative_prompt"] = attempt["negative"]
        record = {"label": label, "prompt": prompt, "prompt_chars": len(prompt), "prompt_est_tokens": _estimate_clip_tokens(prompt)}
        try:
            print(f"[slide_images] slide {idx} calling {IMAGE_MODEL_TYPE} server: POST {self.url} (attempt={label}, steps={self.steps})")
            response = await self.client.post(self.url, json=payload, headers=self.headers)
        except Exception as error:
            record["error"] = str(error)
            if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout)):
                _IMAGE_SERVER_DOWN_UNTIL[0] = time.monotonic() + 600.0
                print("[slide_images] image server unreachable -> skipping it for 10 minutes")
            if number == 0:
                print(f"[slide_images] slide {idx} primary failed: {error} -> retry next candidate")
                return self._reject(record, "exception", str(error), retry=True)
            self._reject(record, "exception", str(error), retry=True)
            raise
        if response.status_code != 200:
            record.update(http_status=response.status_code, error=response.text[:500])
            print(f"[slide_images] slide {idx} {label} HTTP {response.status_code}: {response.text[:200]}")
            return self._reject(record, "http_error", f"HTTP {response.status_code}: {response.text[:120]}", retry=number == 0,
                                http_status=response.status_code, error=response.text[:500])
        raw = response.content
        if len(raw) < 8 or not raw.startswith(b"\x89PNG"):
            kind = (response.headers.get("content-type") or "").lower()
            record.update(content_type_header=kind, response_len=len(raw))
            print(f"[slide_images] slide {idx} {label}: not PNG (type={kind!r}, len={len(raw)})")
            return self._reject(record, "invalid_png", f"invalid PNG (type={kind!r}, len={len(raw)})", retry=number == 0,
                                content_type_header=kind, response_len=len(raw))
        return await self._check_generated(raw, number, attempt, attempts, record, has_next)

    async def _check_generated(self, raw: bytes, number: int, attempt, attempts, record, has_next: bool) -> str:
        """Kiểm tra ảnh FLUX vừa tạo: điểm ảnh, CLIP, rồi AI chấm; đạt thì lưu. AI chê thì lần sau tránh lỗi đó."""
        idx, label, prompt = self.idx, attempt["label"], attempt["prompt"]
        validation = _validate_output_image(raw, prompt_text=prompt)
        record["output_validation"] = validation
        if not validation.get("ok"):
            print(f"[slide_images] slide {idx} {label}: output validation failed (reasons={validation.get('reasons')})")
            return self._reject(record, "output_validation_failed", f"output_validation_failed: {validation.get('reasons')}",
                                retry=has_next, output_validation=validation)
        clip = await _clip_score_image(self.client, base_url=self.base, image_bytes=raw, text=prompt)
        if clip is not None:
            record.update(clip_score=clip, clip_min_score=float(IMAGE_CLIP_MIN_SCORE))
            if clip < float(IMAGE_CLIP_MIN_SCORE):
                print(f"[slide_images] slide {idx} {label}: CLIP mismatch (score={clip:.3f} < {float(IMAGE_CLIP_MIN_SCORE):.3f})")
                return self._reject(record, "clip_mismatch", f"clip_mismatch: score={clip} < {float(IMAGE_CLIP_MIN_SCORE)}",
                                    retry=has_next, clip_score=clip)
        verdict = await _vlm_judge_image(self.client, image_bytes=raw, prompt=prompt, slide=self.slide,
                                         semantic=self.semantic, min_relevance=0.70)
        if verdict is None:
            print(f"[slide_images] slide {idx} {label}: VLM unavailable -> reject unverified AI image")
            error = "vlm_unavailable: rejecting unverified AI image"
            return self._reject(record, "vlm_unavailable", error, retry=has_next, error=error)
        record["vlm_judge"] = verdict
        if not verdict.get("pass"):
            print(f"[slide_images] slide {idx} {label}: VLM reject "
                  f"(relevance={verdict.get('relevance_score')}, artifact={verdict.get('artifact_score')})")
            if has_next:
                self._avoid_in_next_attempts(verdict, attempts[number + 1:])
            return self._reject(record, "vlm_reject",
                                f"vlm_reject: relevance={verdict.get('relevance_score')}, artifact={verdict.get('artifact_score')}",
                                retry=has_next, vlm_judge=verdict)
        dest = IMAGE_DIR / f"{self.task_id}_{idx}.png"
        dest.write_bytes(raw)
        self.image_path = str(dest.resolve())
        self.saved = True
        self.record.update(status="saved", image_path=self.image_path, response_len=len(raw), output_validation=validation,
                           vlm_judge=verdict, used_attempt=label)
        if number > 0:
            self.record["used_simplified_retry"] = True
        record.update(status="saved", response_len=len(raw))
        self.record["attempts"].append(record)
        if label != "primary":
            print(f"[slide_images] slide {idx} saved by retry attempt: {label}")
        return "saved"

    def _avoid_in_next_attempts(self, verdict: Dict[str, Any], later_attempts: List[Dict[str, Any]]) -> None:
        """Lỗi AI chấm ra (chữ lạ, méo hình...) được thêm vào negative prompt của các lần thử sau."""
        extra = _vlm_reasons_to_negative(verdict.get("reasons") or [])
        if not extra:
            return
        print(f"[slide_images] slide {self.idx} VLM feedback → adding to negative: {extra[:120]}")
        for attempt in later_attempts:
            attempt["negative"] = _merge_negative_prompt(attempt.get("negative", ""), extra, max_words=55)

    # ---- 6. Imagen ------------------------------------------------------------------------------------------

    async def _try_secondary_ai(self) -> None:
        """Ảnh AI dự phòng (Imagen): qua kiểm tra điểm ảnh, CLIP và AI chấm như ảnh FLUX."""
        idx, record = self.idx, self.record
        raw = await _try_secondary_ai_image_fallback(
            self.client, prompt=self.prompt, negative_prompt=self.negative, payload_template=self.flux_payload,
        )
        if not raw:
            print(f"[slide_images] slide {idx} secondary AI fallback returned no usable image")
            record["ai_fallback_rejection"] = "returned no usable image"
            return
        validation = _validate_output_image(raw, prompt_text=self.prompt, strict=False)
        record["ai_fallback_output_validation"] = validation
        if not validation.get("ok"):
            print(f"[slide_images] slide {idx} secondary AI fallback rejected (reasons={validation.get('reasons')})")
            record["ai_fallback_rejection"] = f"output_validation_failed (reasons={validation.get('reasons')})"
            return
        clip = await _clip_score_image(self.client, base_url=self.base, image_bytes=raw, text=self.prompt)
        if clip is not None:
            record["ai_fallback_clip_score"] = clip
        verdict = await _vlm_judge_image(self.client, image_bytes=raw, prompt=self.prompt, slide=self.slide,
                                         semantic=self.semantic, min_relevance=0.65)
        if verdict is not None:
            record["ai_fallback_vlm_judge"] = verdict
        # AI chấm không trả lời (hết hạn mức, sự cố) là "chưa kiểm được", không phải "trượt".
        clip_ok = clip is None or clip >= float(IMAGE_CLIP_MIN_SCORE)
        if clip_ok and (verdict is None or bool(verdict.get("pass"))):
            dest = IMAGE_DIR / f"{self.task_id}_{idx}_ai_fallback.png"
            dest.write_bytes(raw)
            self.image_path = str(dest.resolve())
            self.saved = True
            record.update(status="saved_ai_fallback", image_path=self.image_path, response_len=len(raw),
                          ai_fallback_provider="secondary_generate_api")
            print(f"[slide_images] slide {idx} saved via secondary AI fallback")
        elif not clip_ok:
            print(f"[slide_images] slide {idx} secondary AI fallback rejected by CLIP "
                  f"(score={clip:.3f} < {float(IMAGE_CLIP_MIN_SCORE):.3f})")
            record["ai_fallback_rejection"] = f"clip_mismatch (score={clip:.3f})"
        else:
            print(f"[slide_images] slide {idx} secondary AI fallback rejected by VLM "
                  f"(relevance={verdict.get('relevance_score')}, artifact={verdict.get('artifact_score')})")
            record["ai_fallback_rejection"] = (f"vlm_reject (relevance={verdict.get('relevance_score')}, "
                                               f"artifact={verdict.get('artifact_score')})")

    # ---- 7. Ảnh kho -----------------------------------------------------------------------------------------

    async def _try_stock_fallback(self) -> None:
        """Ảnh kho (Pexels, Wikimedia) khi mọi ảnh AI đều không đạt; ảnh người dùng yêu cầu rõ chờ tối đa 3 phút."""
        idx, record = self.idx, self.record
        call = _try_stock_photo_fallback(
            self.client, self.slide, self.semantic, self.content_type, self.risk,
            vlm_validate_fn=self._stock_judge(self._stock_min_relevance()),
            taken=self.taken_stock,
        )
        try:
            external = await asyncio.wait_for(call, timeout=180.0) if self.force_requested else await call
        except asyncio.TimeoutError:
            external = None
            record["external_rejection"] = "forced stock fallback timed out after 180s"
            print(f"[slide_images] slide {idx} forced stock fallback timed out")
        if external:
            validation = _validate_output_image(external["bytes"], prompt_text=self.prompt, strict=False)
            record["external_output_validation"] = validation
            if not validation.get("ok"):
                print(f"[slide_images] slide {idx} judged stock photo failed pixel check (reasons={validation.get('reasons')})")
                external = None
        external = external or await self._must_have_stock()
        if not external:
            # Chỉ xảy ra khi cả Pexels và Wikimedia đều không trả được ảnh nào.
            record["external_fallback_rejection"] = "no stock photo reachable"
            if not record.get("status") or record["status"] == "pending":
                record["status"] = "failed"
            self._keep_last_error()
            return
        print(f"[slide_images] slide {idx} found external fallback candidate "
              f"(source={external.get('source')}, query={external.get('query')})")
        self._save_stock(external, record)


async def _validate_source_visual_candidate(
    client: httpx.AsyncClient,
    content_extractor,
    slide: Dict[str, Any],
    candidate: Dict[str, Any],
) -> Tuple[bool, Dict[str, Any]]:
    """Kiểm tra một hình có sẵn trong tài liệu có hợp slide không (AI nhìn ảnh); trả về (đạt hay không, hồ sơ)."""
    path = Path(str(candidate.get("path") or ""))
    record: Dict[str, Any] = {
        "slide_index": candidate.get("slide_index"),
        "title": str(slide.get("title") or ""),
        "status": "source_visual_rejected",
        "source_visual": candidate,
    }
    try:
        raw = path.read_bytes()
    except Exception as error:
        record["error"] = f"source_visual_read_failed: {error}"
        return False, record

    basic = _validate_output_image(
        raw,
        prompt_text=str(candidate.get("caption") or slide.get("title") or ""),
        strict=False,
    )
    record["source_output_validation"] = basic
    if not basic.get("ok"):
        return False, record

    semantic = await _get_image_semantic(content_extractor, slide)
    judge = await _vlm_judge_image(
        client,
        image_bytes=raw,
        prompt=str(candidate.get("caption") or slide.get("title") or ""),
        slide=slide,
        semantic=semantic,
        min_relevance=0.55,
        is_stock_photo=True,
    )
    record["source_vlm_judge"] = judge
    if judge is not None and not judge.get("pass"):
        return False, record
    record["status"] = "saved_source_visual"
    record["image_path"] = str(path.resolve())
    return True, record


async def _score_slide_for_image_async(
    content_extractor,
    slide: Dict[str, Any],
    idx: int,
    table_specs: Optional[Dict[int, Any]] = None,
    chart_specs: Optional[Dict[int, Any]] = None
) -> int:
    """Chấm điểm mức độ ưu tiên sinh ảnh cho slide dựa trên kết quả phân loại ngữ nghĩa của AI:
    - 0: Không sinh (Intro, Outro, Data, Table, Chart...)
    - 1: Ưu tiên thấp
    - 2: Ưu tiên trung bình (Normal slide)
    - 3: Ưu tiên cao nhất (Nội dung chuyên môn có ý nghĩa cao)
    """
    if not isinstance(slide, dict):
        return 0
        
    title = str(slide.get("title") or "").strip().lower()
    bullets = slide.get("bullets") or slide.get("content") or []
    
    # Existing table/chart data already owns the primary visual area.
    if table_specs and idx in table_specs:
        return 0
    if chart_specs and idx in chart_specs:
        return 0

    # Ask semantic AI before considering keyword fallback.
    from .semantics import _get_image_semantic
    semantic = await _get_image_semantic(content_extractor, slide)
    content_type = str(semantic.get("content_type") or "normal").strip().lower()
    semantic_source = str(semantic.get("source") or "").strip().lower()
    try:
        semantic_confidence = float(semantic.get("confidence") or 0.0)
    except Exception:
        semantic_confidence = 0.0
    
    # 3. Lọc bỏ các slide mang tính chất giới thiệu/kết luận/bảng biểu bằng AI
    if content_type in ("intro", "outro", "data"):
        print(f"[slide_images] AI classified slide {idx} as '{content_type}', skipping image.")
        return 0

    if semantic_confidence < 0.5 or semantic_source.startswith(("rule", "fallback")):
        folded_title = unicodedata.normalize("NFD", title)
        folded_title = "".join(
            char for char in folded_title if unicodedata.category(char) != "Mn"
        ).replace("\u0111", "d")
        metadata_terms = (
            "thanh vien", "nhom thuc hien", "sinh vien", "giang vien",
            "giao vien", "advisor", "member", "presenter", "author",
            "muc luc", "agenda", "noi dung chinh", "loi cam on",
            "thank you", "q&a", "hoi dap", "ket luan", "phan cong",
        )
        if any(term in folded_title for term in metadata_terms):
            print(
                f"[slide_images] Low-confidence fallback skipped metadata slide {idx} "
                f"('{title}')"
            )
            return 0
        
    # 4. Slide tiếp nối (tiếp theo) ưu tiên thấp
    if re.search(r"\s*\((?:tiếp|tiep|continued)\)\s*$", title):
        return 1
        
    # 5. Slide quá ngắn ưu tiên thấp
    if not bullets or len(bullets) < 2:
        return 1
        
    # 6. Slides the AI typed as a process, comparison or definition explain the most visually.
    if content_type in ("process", "comparison", "definition"):
        return 3
        
    return 2


async def build_image_paths_for_slides(
    content_extractor,
    structured: Dict[str, Any],
    task_id: str,
    *,
    chart_specs: Optional[Dict[int, Dict[str, Any]]] = None,
    table_specs: Optional[Dict[int, Dict[str, Any]]] = None,
    image_limit: Optional[int] = None,
    progress_cb: Optional[Any] = None,
    should_stop: Optional[Any] = None,
    plan: str = "pro",
    target_indices: Optional[List[int]] = None,
    force_target_indices: Optional[List[int]] = None,
    force_instructions: Optional[Dict[int, str]] = None,
    visual_plan: Optional[Dict[int, str]] = None,
    source_file_path: Optional[str] = None,
) -> Dict[int, str]:
    """Làm ảnh cho cả bài: chọn slide theo kế hoạch hình và điểm ưu tiên, giới hạn theo gói, làm song song, bỏ ảnh trùng. Trả về {vị trí slide: đường dẫn ảnh}."""
    import asyncio
    plan_tier = plan or "pro"
    base = (IMAGE_GEN_API_BASE_URL or "").strip()

    slides = structured.get("slides") or []
    if not slides:
        return {}

    forced_targets = {int(idx) for idx in (force_target_indices or [])}
    requested_instructions = {
        int(idx): str(value or "").strip()
        for idx, value in (force_instructions or {}).items()
        if str(value or "").strip()
    }
    configured_limit = max(1, IMAGE_MAX_SLIDES_WITH_IMAGES)
    if image_limit is not None:
        configured_limit = max(0, int(image_limit))
    if configured_limit <= 0:
        print("[slide_images] skip: image_limit <= 0")
        return {}

    # Chấm điểm toàn bộ slide song song bằng AI
    if target_indices is None and visual_plan:
        target_indices = sorted(
            int(idx)
            for idx, visual in visual_plan.items()
            if str(visual or "").strip().lower() == "image"
            and 0 <= int(idx) < len(slides)
        )
        if not target_indices:
            print("[slide_images] skip: visual plan selected no image slides")
            return {}

    # A semantic visual plan is authoritative. Scoring is fallback-only when no
    # target contract is available.
    if target_indices:
        target_slides = [
            (int(idx), 99)
            for idx in target_indices
            if 0 <= int(idx) < len(slides)
        ][:configured_limit]
        n = len(target_slides)
        if n <= 0:
            print("[slide_images] done: no eligible target slide found for image generation")
            return {}
        target_indices = [idx for idx, _ in target_slides]
        print(f"[slide_images] POST {base}/generate - {n} targeted slide(s): {target_indices}")
    else:
        allowed_indices: Optional[set[int]] = None
        if visual_plan:
            allowed_indices = {
                int(idx)
                for idx, visual in visual_plan.items()
                if str(visual or "").strip().lower() == "image"
            }
            if not allowed_indices:
                print("[slide_images] skip: visual plan selected no image slides")
                return {}

        score_tasks = [
            _score_slide_for_image_async(content_extractor, slide, i, table_specs, chart_specs)
            for i, slide in enumerate(slides)
            if allowed_indices is None or i in allowed_indices
        ]
        score_indices = [
            i for i, _slide in enumerate(slides)
            if allowed_indices is None or i in allowed_indices
        ]
        scores = await asyncio.gather(*score_tasks)

    # Lọc ra các slide có điểm ưu tiên > 0
        slide_scores = []
        for i, score in zip(score_indices, scores):
            if score > 0:
                slide_scores.append((i, score))
            
    # Sắp xếp theo điểm ưu tiên giảm dần, giữ nguyên thứ tự index ban đầu nếu bằng điểm
        slide_scores.sort(key=lambda x: (-x[1], x[0]))
    
    # Lấy ra tối đa configured_limit slide có điểm ưu tiên cao nhất
        target_slides = slide_scores[:configured_limit]
        n = len(target_slides)
    
        if n <= 0:
            print("[slide_images] done: no eligible slides found for image generation")
            return {}
        
    # Danh sách các index slide thực sự được đem đi sinh ảnh
        target_indices = [idx for idx, _ in target_slides]
    
        print(f"[slide_images] POST {base}/generate - {n} slide(s) in parallel based on priority: {target_indices}")

    out: Dict[int, str] = {}
    debug_records: List[Dict[str, Any]] = []
    headers: Dict[str, str] = {}
    if IMAGE_GEN_API_KEY:
        headers["Authorization"] = f"Bearer {IMAGE_GEN_API_KEY}"

    style_value = (IMAGE_STYLE_LOCKED or "").lower()
    illustration_mode = any(k in style_value for k in ("illustration", "vector", "cartoon", "flat"))
    default_negative = _ILLUSTRATION_NEGATIVE if illustration_mode else _DEFAULT_NEGATIVE
    negative = (IMAGE_NEGATIVE_PROMPT or "").strip() or default_negative
    negative = "text, watermark, logo"

    timeout = httpx.Timeout(IMAGE_GEN_TIMEOUT_SEC, connect=30.0)
    url = f"{base}/generate"
    deck_title = str(structured.get("title") or "").strip()

    concurrency = max(1, IMAGE_GEN_CONCURRENCY)
    sem = asyncio.Semaphore(concurrency)
    done_count = 0
    progress_lock = asyncio.Lock()

    async with httpx.AsyncClient(timeout=timeout) as client:
        source_matches: Dict[int, Dict[str, Any]] = {}
        if source_file_path and str(source_file_path).lower().endswith(".pdf"):
            try:
                candidates = await asyncio.to_thread(
                    extract_pdf_visual_candidates,
                    source_file_path,
                    task_id,
                )
                # A relevant source figure is stronger visual evidence than a
                # planner's generic image/no-image choice. Consider every body
                # slide, while preserving editable tables/charts and explicit
                # revise requests.
                source_eligible = [
                    idx
                    for idx, slide in enumerate(slides)
                    if idx not in forced_targets
                    and idx not in (table_specs or {})
                    and idx not in (chart_specs or {})
                    and str(slide.get("layout") or "").lower()
                    not in {"intro", "title", "thankyou", "thank_you"}
                ]
                source_matches = match_source_visuals_to_slides(
                    candidates,
                    slides,
                    eligible_indices=source_eligible,
                    max_matches=configured_limit,
                )
                source_matches = await match_source_visuals_with_ai(
                    content_extractor,
                    candidates,
                    slides,
                    eligible_indices=source_eligible,
                    existing_matches=source_matches,
                    max_matches=configured_limit,
                )
                print(
                    f"[slide_images] source PDF candidates={len(candidates)} "
                    f"matched={sorted(source_matches)}"
                )
            except Exception as error:
                print(f"[slide_images] source PDF extraction failed: {error!r}")

        for idx in sorted(source_matches):
            candidate = {**source_matches[idx], "slide_index": idx}
            accepted, record = await _validate_source_visual_candidate(
                client,
                content_extractor,
                _normalize_slide_content(slides[idx]),
                candidate,
            )
            debug_records.append(record)
            if accepted:
                out[idx] = str(candidate["path"])
                done_count += 1
                if progress_cb is not None:
                    try:
                        await progress_cb(done_count, n)
                    except Exception:
                        pass

        remaining_slots = max(0, configured_limit - len(out))
        source_indices = set(out)
        generated_target_indices = [
            idx for idx in target_indices
            if idx not in out
            and not any(
                _titles_share_visual_topic(slides[idx], slides[source_idx])
                for source_idx in source_indices
            )
        ][:remaining_slots]
        n = len(out) + len(generated_target_indices)

        async def worker(idx: int):
            """Làm ảnh cho một slide trong hàng chờ (chạy song song, có giới hạn số lượng)."""
            if should_stop is not None and await should_stop():
                return idx, None, None
            async with sem:
                if should_stop is not None and await should_stop():
                    return idx, None, None
                try:
                    path, debug_rec = await _process_single_slide(
                        idx=idx,
                        client=client,
                        content_extractor=content_extractor,
                        structured=structured,
                        slides=slides,
                        table_specs=table_specs,
                        chart_specs=chart_specs,
                        deck_title=deck_title,
                        task_id=task_id,
                        base=base,
                        headers=headers,
                        negative=negative,
                        url=url,
                        should_stop=should_stop,
                        plan_tier=plan_tier,
                        force_requested=idx in forced_targets,
                        requested_instruction=requested_instructions.get(idx, ""),
                        taken_stock=taken_stock,
                    )
                    nonlocal done_count
                    async with progress_lock:
                        done_count += 1
                        if progress_cb is not None:
                            try:
                                await progress_cb(done_count, n)
                            except Exception:
                                pass
                    return idx, path, debug_rec
                except Exception as e:
                    print(f"[slide_images] Task exception for slide {idx}: {e}")
                    return idx, None, None

        taken_stock: Set[str] = set()
        tasks = [worker(idx) for idx in generated_target_indices]
        results = await asyncio.gather(*tasks)

    # Sort results to maintain slide index order in debug records and output
    results.sort(key=lambda x: x[0])
    for idx, path, debug_rec in results:
        if path:
            out[idx] = path
        if debug_rec:
            debug_records.append(debug_rec)

    out = _remove_duplicate_deck_images(out, debug_records)
    print(f"[slide_images] done: {len(out)}/{n} images saved to {IMAGE_DIR}")
    _write_debug_json(task_id, "images", debug_records)
    _write_image_quality_report(task_id, debug_records)
    return out
