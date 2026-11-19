"""Các lời gọi AI sửa những slide đã có, dùng chung cho sửa bài và chốt bài.

- plan_slide_revision, revise_slide_deck, revise_selected_slides: AI đọc lời nhắn sửa bài, rồi viết lại cả bài
  hoặc chỉ các slide được nhắc tới (gọi từ services/revision/revise_deck.py).
- _polish_slide_bullets_quality: trau chuốt các ý của một slide (gọi từ quality/text_review.py).
- _ensure_deck_boundaries: bảo đảm bài mở bằng trang bìa và kết bằng slide tổng kết, sửa lại nếu thiếu.
- _merged_body_from_raw: gom văn bản nguồn ngắn thành một khối để lập dàn ý.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from services.revision.intent import PLANNER_INTENT_RULES, PLANNER_INTENT_SHAPE
from services.content.prompts import (
    ANTI_TRUNCATION_TOKEN_RULE,
    MAX_BULLETS_PER_SLIDE,
    MAX_WORDS_PER_BULLET,
    BULLET_WORD_RANGE,
)
from services.deck.lecture_mode import lecture_prompt_block


class SlideEditsMixin:
    # -----------------------------
    # FINAL SPEC: Expand + Grouping
    # -----------------------------

    """Nhóm phương thức của ContentExtractor về hoàn thiện bản cuối: mở rộng, gom nhóm và chỉnh nội dung slide theo lời dặn của người dùng."""
    def _user_instruction_block(self) -> str:
        """Trả về khối hướng dẫn của người dùng để inject vào system prompt nếu có."""
        instruction = getattr(self, "_user_instruction", None)
        blocks: List[str] = []
        if getattr(self, "_lecture_mode", False):
            blocks.append(lecture_prompt_block())
        if instruction and str(instruction).strip():
            blocks.append(
                f"USER REQUIREMENT (Apply this to guide the slide structure and focus. "
                f"Do NOT create a slide about this requirement itself):\n"
                f"{str(instruction).strip()}\n\n"
            )
        return "".join(blocks)

    # -----------------------------
    # FINAL SPEC: Slide generation
    # -----------------------------

    # -----------------------------
    # FINAL SPEC: Refine (final compose)
    # -----------------------------

    def _build_revision_messages(
        self,
        structured: Dict[str, Any],
        revision_prompt: str,
    ) -> List[Dict[str, str]]:
        """Dựng câu hỏi gửi AI để sửa cả bài theo lời nhắn."""
        payload = json.dumps(structured, ensure_ascii=False)
        system_msg = (
            self._llm_system_prefix()
            + "You are an expert presentation editor.\n\n"
            + "TASK: Revise an existing slide deck JSON according to the user's follow-up request.\n\n"
            + "REVISION RULES:\n"
            "- Apply the user's request directly while preserving useful content from the current deck.\n"
            "- Keep the same topic unless the user explicitly asks to change it.\n"
            "- Keep exactly the same slide count unless the user explicitly asks to add, remove, merge, split, or set a different count.\n"
            "- You may rewrite titles, bullets, notes, and layout fields when needed.\n"
            "- Each slide should have 3-4 concise, complete, presentation-style bullets.\n"
            "- Remove duplication and fix vague, broken, or generic bullets.\n"
            "- Do not mention that this is a revision; output the final deck only.\n\n"
            + ANTI_TRUNCATION_TOKEN_RULE
            + "\n"
            + self._output_language_instruction()
            + "Return ONLY JSON. Schema:\n"
            "{\"title\":\"...\",\"slides\":[{\"title\":\"...\",\"bullets\":[\"...\"],\"notes\":\"speaker script\",\"layout\":\"text_only\"}]}\n"
        )
        user_msg = (
            "Current deck JSON:\n"
            f"{payload}\n\n"
            "User revision request:\n"
            f"{revision_prompt}\n\n"
            "Return the revised deck JSON starting with { and ending with }."
            + self._user_lang_reminder()
        )
        return [{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}]

    def _apply_requested_translation(self, prompt: str) -> None:
        """Yêu cầu dịch bài thì đặt ngôn ngữ đầu ra theo ngôn ngữ cần dịch sang."""
        target = getattr(self, "_revision_target_language", None)
        if target:
            self._slide_lang_hint = target

    async def revise_slide_deck(
        self,
        structured: Dict[str, Any],
        revision_prompt: str,
    ) -> Dict[str, Any]:
        """Sửa cả bài đã có theo lời nhắn mới của người dùng."""
        base = self._normalize_structured_content(structured)
        prompt = str(revision_prompt or "").strip()
        if not prompt:
            return base
        self._slide_lang_hint = self._detect_output_language_hint(
            "\n\n".join(
                [
                    str(base.get("title") or ""),
                    "\n".join(str(s.get("title") or "") for s in base.get("slides") or [] if isinstance(s, dict)),
                    prompt,
                ]
            )
        )
        self._apply_requested_translation(prompt)
        msgs = self._build_revision_messages(base, prompt)
        target = max(1, min(len(base.get("slides") or []) or 8, 30))
        revised = await self._request_json_dict(
            msgs,
            target_slides=target,
            fast_mode=False,
            compose_mode=True,
            structured_output="slide_deck",
        )
        if not (isinstance(revised, dict) and isinstance(revised.get("slides"), list) and revised.get("slides")):
            return base
        return self._normalize_structured_content(revised)

    def _build_single_slide_revision_messages(
        self,
        deck_title: str,
        slide_index: int,
        slide: Dict[str, Any],
        revision_prompt: str,
    ) -> List[Dict[str, str]]:
        """Dựng câu hỏi gửi AI để sửa riêng một slide."""
        payload = json.dumps(slide, ensure_ascii=False)
        system_msg = (
            self._llm_system_prefix()
            + "You are an expert presentation editor.\n\n"
            + "TASK: Revise exactly ONE slide according to the user's request.\n\n"
            + "STRICT RULES:\n"
            "- Revise only the provided slide. Do not create extra slides.\n"
            "- Apply the user's request literally and narrowly. If the user asks to change a few words, change only those words.\n"
            "- Preserve the slide's core topic unless the user explicitly asks to change it.\n"
            "- Keep useful bullets that the user did not ask to change.\n"
            "- Return one slide as JSON with title, bullets, notes, and layout.\n"
            "- Notes must remain a natural 70-120 word presenter script grounded in the revised title and bullets; never describe the slide as an object or invent facts.\n"
            "- Do not mention that this is a revision.\n\n"
            + self._output_language_instruction()
            + "Return ONLY JSON with this shape:\n"
            "{\"title\":\"...\",\"bullets\":[\"...\"],\"notes\":\"...\",\"layout\":\"text_only\"}\n"
        )
        user_msg = (
            f"Deck title: {deck_title}\n"
            f"Slide number: {slide_index + 1}\n\n"
            "Current slide JSON:\n"
            f"{payload}\n\n"
            "User revision request:\n"
            f"{revision_prompt}\n\n"
            "Return the revised slide JSON only."
            + self._user_lang_reminder()
        )
        return [{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}]

    async def revise_selected_slides(
        self,
        structured: Dict[str, Any],
        revision_prompt: str,
        target_indices: List[int],
    ) -> Dict[str, Any]:
        """Chỉ sửa các slide được chọn, giữ nguyên mọi slide khác."""
        base = self._normalize_structured_content(structured)
        slides = base.get("slides") or []
        prompt = str(revision_prompt or "").strip()
        valid_indices = sorted({int(i) for i in (target_indices or []) if 0 <= int(i) < len(slides)})
        if not prompt or not valid_indices:
            return base

        self._slide_lang_hint = self._detect_output_language_hint(
            "\n\n".join(
                [
                    str(base.get("title") or ""),
                    "\n".join(str(slides[i].get("title") or "") for i in valid_indices if isinstance(slides[i], dict)),
                    prompt,
                ]
            )
        )

        self._apply_requested_translation(prompt)
        deck_title = str(base.get("title") or "Bài thuyết trình")
        for idx in valid_indices:
            current = dict(slides[idx]) if isinstance(slides[idx], dict) else {}
            msgs = self._build_single_slide_revision_messages(deck_title, idx, current, prompt)
            try:
                revised = await self._request_json_dict(
                    msgs,
                    target_slides=1,
                    fast_mode=False,
                    compose_mode=False,
                    structured_output=None,
                )
            except Exception as e:
                print(f"[revision] slide {idx + 1} revision failed: {e}")
                continue

            if not isinstance(revised, dict):
                continue
            normalized = self._normalize_structured_content({
                "title": deck_title,
                "slides": [revised],
            })
            new_slide = (normalized.get("slides") or [None])[0]
            if not isinstance(new_slide, dict):
                continue

            for visual_key in ("image_url", "table", "chart"):
                if current.get(visual_key) and not new_slide.get(visual_key):
                    new_slide[visual_key] = current.get(visual_key)
            slides[idx] = new_slide

        base["slides"] = slides
        return self._normalize_structured_content(base)

    def _build_revision_plan_messages(
        self,
        structured: Dict[str, Any],
        revision_prompt: str,
        context_slide_number: Optional[int] = None,
    ) -> List[Dict[str, str]]:
        """Dựng câu hỏi gửi AI để lập kế hoạch sửa bài (slide nào, thêm, xoá, đổi hình...)."""
        compact = {
            "title": structured.get("title") or "",
            "slides": [
                {
                    "number": idx + 1,
                    "title": str(slide.get("title") or ""),
                    "layout": str(slide.get("layout") or ""),
                    "has_image": bool(slide.get("image_url")),
                    "bullets": [str(x) for x in (slide.get("bullets") or [])[:3]],
                }
                for idx, slide in enumerate(structured.get("slides") or [])
                if isinstance(slide, dict)
            ],
        }
        payload = json.dumps(compact, ensure_ascii=False)
        system_msg = (
            self._llm_system_prefix()
            + "You are a revision planner for an AI slide editor.\n\n"
            + "TASK: Convert the user's natural-language edit request into a small JSON plan.\n\n"
            + "Rules:\n"
            "- Do not edit the deck content here; only plan operations.\n"
            "- If the user mentions specific slide numbers, put them in target_slide_numbers.\n"
            "- If the request is about images, visuals, illustrations, photos, or pictures, include regenerate_image.\n"
            "- If the request is about wording, bullets, titles, notes, tone, length, or content, include rewrite_text.\n"
            "- If the request asks for table/chart/layout/design, include change_layout.\n"
            "- If the request asks to add, remove, merge, split, or reorder slides, include restructure_deck.\n"
            "- If the target is unclear but says whole/all/toan bo/deck, use scope deck.\n"
            "- Infer scope semantically from the complete request; do not rely on a fixed keyword list.\n"
            "- A selected slide is weak UI context, not a forced target. Use it only when the request "
            "does not identify another target and is naturally a single-slide edit.\n"
            "- Requests such as adding more visuals throughout the presentation may target several "
            "appropriate slides even when a selected slide is provided.\n"
            "- Prefer scope slides when one or more target slides are intended; otherwise use deck.\n"
            "- If the request is not an understandable editing instruction at all (random characters, no "
            "meaning), return operations as an empty list and add \"unclear\": true.\n\n"
            + PLANNER_INTENT_RULES
            + "\nReturn ONLY JSON with this shape:\n"
            "{\"scope\":\"slides|deck\",\"target_slide_numbers\":[1],\"operations\":[{\"type\":\"rewrite_text|regenerate_image|change_layout|restructure_deck\",\"instruction\":\"...\"}],\"preserve_unmentioned\":true" + PLANNER_INTENT_SHAPE + "}\n"
        )
        user_msg = (
            f"Current deck summary JSON:\n{payload}\n\n"
            f"Selected slide context (optional, not a forced target): {context_slide_number or 'none'}\n\n"
            f"User edit request:\n{revision_prompt}\n\n"
            "Return the plan JSON only."
        )
        return [{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}]

    async def plan_slide_revision(
        self,
        structured: Dict[str, Any],
        revision_prompt: str,
        context_slide_number: Optional[int] = None,
    ) -> Dict[str, Any]:
        """AI lập kế hoạch cho lời nhắn sửa bài trước khi áp dụng: slide nào cần sửa, thêm, xoá, đổi hình."""
        base = self._normalize_structured_content(structured)
        prompt = str(revision_prompt or "").strip()
        slide_count = len(base.get("slides") or [])
        if not prompt:
            return {
                "scope": "deck",
                "target_slide_numbers": [],
                "operations": [],
                "preserve_unmentioned": True,
            }

        msgs = self._build_revision_plan_messages(
            base,
            prompt,
            context_slide_number=context_slide_number,
        )
        planner_succeeded = False
        plan = {}
        # One retry: a single bad reply from the AI must not turn into a refused (or guessed) edit.
        for attempt in (1, 2):
            try:
                plan = await self._request_json_dict(
                    msgs,
                    target_slides=max(1, min(slide_count or 1, 10)),
                    fast_mode=True,
                    compose_mode=False,
                    structured_output=None,
                )
                planner_succeeded = isinstance(plan, dict) and bool(plan)
            except Exception as e:
                print(f"[revision_plan] planner failed (attempt {attempt}): {e}")
                plan = {}
            if planner_succeeded:
                break
        if not planner_succeeded:
            if context_slide_number and 1 <= context_slide_number <= slide_count:
                plan = {
                    "scope": "slides",
                    "target_slide_numbers": [context_slide_number],
                    "operations": [{"type": "rewrite_text", "instruction": prompt}],
                    "preserve_unmentioned": True,
                }

        if not isinstance(plan, dict):
            plan = {}

        scope = str(plan.get("scope") or "").strip().lower()
        if scope not in {"slides", "deck"}:
            scope = "slides" if plan.get("target_slide_numbers") else "deck"

        raw_targets = plan.get("target_slide_numbers") or []
        if not isinstance(raw_targets, list):
            raw_targets = [raw_targets]
        target_numbers: List[int] = []
        for item in raw_targets:
            try:
                n = int(item)
            except Exception:
                continue
            if 1 <= n <= slide_count:
                target_numbers.append(n)

        raw_ops = plan.get("operations") or []
        if not isinstance(raw_ops, list):
            raw_ops = []
        valid_types = {"rewrite_text", "regenerate_image", "change_layout", "restructure_deck"}
        operations: List[Dict[str, str]] = []
        for op in raw_ops:
            if not isinstance(op, dict):
                continue
            op_type = str(op.get("type") or "").strip().lower()
            if op_type not in valid_types:
                continue
            instruction = str(op.get("instruction") or prompt).strip()
            operations.append({"type": op_type, "instruction": instruction or prompt})

        unclear = planner_succeeded and not operations and not target_numbers and bool(plan.get("unclear"))
        if not operations and not unclear:
            operations = [{"type": "rewrite_text", "instruction": prompt}]

        return {
            # The planner's reading of the concrete operations (validated by services.revision.intent).
            "intent_raw": plan.get("intent") if planner_succeeded and isinstance(plan.get("intent"), dict) else None,
            "unclear": unclear,
            "scope": scope,
            "target_slide_numbers": sorted(set(target_numbers)),
            "operations": operations,
            "preserve_unmentioned": bool(plan.get("preserve_unmentioned", True)),
            "planner_succeeded": planner_succeeded,
        }

    def _build_polish_slide_messages(
        self,
        deck_title: str,
        slide_title: str,
        bullets: List[str],
    ) -> List[Dict[str, str]]:
        """Đánh bóng (polish) tất cả các gạch đầu dòng trong một slide để đảm bảo tính hoàn chỉnh/rõ ràng."""
        bullets_payload = json.dumps(bullets, ensure_ascii=False)
        system_msg = (
            self._llm_system_prefix()
            + "You are a strict slide-writing editor.\n\n"
            + "TASK: Rewrite bullets to be complete and meaningful.\n\n"
            + "RULES:\n"
            "- Keep original meaning and facts. Do not invent new facts.\n"
            "- Every bullet must be a complete sentence (no dangling tails).\n"
            "- Fix vague/truncated endings (e.g., ending after conjunction/preposition).\n"
            f"- Keep concise: roughly {BULLET_WORD_RANGE} words, hard max {MAX_WORDS_PER_BULLET} words each bullet.\n"
            "- Keep exactly the same number of bullets as input.\n"
            "- Same language as input.\n"
            "- Return ONLY JSON with schema: {\"bullets\": [\"...\", \"...\"]}\n"
        )
        user_msg = (
            f"Deck title: {deck_title}\n"
            f"Slide title: {slide_title}\n"
            f"Input bullets JSON: {bullets_payload}\n\n"
            "Rewrite all bullets following the rules."
            + self._user_lang_reminder()
        )
        return [{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}]


    async def _polish_slide_bullets_quality(
        self,
        structured: Dict[str, Any],
        max_slides: int = 24,
    ) -> Dict[str, Any]:
        """Lượt xử lý ưu tiên chất lượng: viết lại các gạch đầu dòng theo từng slide để giảm thiểu lỗi cụt nghĩa (semantic truncation)."""
        if not isinstance(structured, dict):
            return structured
        slides = structured.get("slides") or []
        if not isinstance(slides, list) or not slides:
            return structured

        deck_title = str(structured.get("title") or "Bài thuyết trình")
        processed = 0
        for slide in slides:
            if processed >= max_slides:
                break
            if not isinstance(slide, dict):
                continue
            slide_title = str(slide.get("title") or "Nội dung")
            bullets = slide.get("bullets") or []
            if not isinstance(bullets, list) or not bullets:
                continue
            in_bullets = [str(b or "").strip() for b in bullets if str(b or "").strip()]
            if not in_bullets:
                continue

            try:
                msgs = self._build_polish_slide_messages(deck_title, slide_title, in_bullets)
                data = await self._request_json_dict(
                    msgs,
                    target_slides=1,
                    fast_mode=False,
                    compose_mode=False,
                    structured_output="bullets",
                )
                out = data.get("bullets") if isinstance(data, dict) else None
                if isinstance(out, list) and out:
                    polished = [self._repair_incomplete_tail(str(x or "").strip()) for x in out if str(x or "").strip()]
                    # Giữ nguyên số lượng gạch đầu dòng nếu mô hình tạo ra thừa hoặc thiếu.
                    if len(polished) < len(in_bullets):
                        polished.extend(in_bullets[len(polished):])
                    polished = polished[: len(in_bullets)]
                    slide["bullets"] = polished[:MAX_BULLETS_PER_SLIDE]
            except Exception as e:
                print(f"Slide bullet polish failed ({slide_title!r}): {e}")

            processed += 1
        return structured

    def _ensure_deck_boundaries(
        self,
        structured: Dict[str, Any],
        target_slides: int,
    ) -> Dict[str, Any]:
        """Bảo đảm bài có bìa ở đầu và slide kết ở cuối (thêm hoặc đổi slide cuối thành slide kết). Chỉ dùng ở luồng dự phòng."""
        if not isinstance(structured, dict):
            return structured
        slides = structured.get("slides") or []
        if not isinstance(slides, list) or not slides:
            return structured

        lang = str(getattr(self, "_slide_lang_hint", "") or "").lower()
        vietnamese = lang == "vi"
        lecture_mode = bool(
            getattr(self, "_lecture_mode", False)
            or str(structured.get("presentation_mode") or "").strip().lower() == "lecture"
        )
        deck_title = str(structured.get("title") or "").strip()
        generic_titles = {
            "bai thuyet trinh",
            "bai trinh chieu",
            "presentation",
            "slide presentation",
            "lecture presentation",
        }
        if self._fold_language_text(deck_title) in generic_titles:
            structural_markers = (
                "muc tieu",
                "learning objective",
                "tong ket",
                "ket luan",
                "summary",
                "conclusion",
                "bai tap",
                "thuc hanh",
                "practice",
                "exercise",
                "activity",
                "quiz",
            )
            intro_prefix = re.compile(
                r"^\s*(?:giới\s+thiệu|gioi\s+thieu|tổng\s+quan|tong\s+quan|"
                r"introduction|overview)\s*(?:về|ve|to|of)?\s*[:\-–—]?\s*",
                re.IGNORECASE,
            )
            for candidate_slide in slides:
                if not isinstance(candidate_slide, dict):
                    continue
                candidate = str(candidate_slide.get("title") or "").strip()
                folded_candidate = self._fold_language_text(candidate)
                if (
                    not candidate
                    or folded_candidate in generic_titles
                    or any(marker in folded_candidate for marker in structural_markers)
                ):
                    continue
                candidate = intro_prefix.sub("", candidate).strip(" :-–—")
                if len(candidate.split()) >= 3:
                    deck_title = candidate
                    break
        if not deck_title or self._fold_language_text(deck_title) in generic_titles:
            deck_title = "Bài trình chiếu" if vietnamese else "Presentation"
        structured["title"] = deck_title

        if vietnamese:
            cover_fallback = (
                f"Khám phá {deck_title} qua các khái niệm, ví dụ và nội dung trọng tâm."
                if lecture_mode
                else f"Tổng quan về {deck_title} và những điểm đáng chú ý."
            )
        else:
            cover_fallback = (
                f"Explore the key concepts, examples, and practical ideas in {deck_title}."
                if lecture_mode
                else f"An overview of {deck_title} and the ideas that matter most."
            )
        if vietnamese:
            cover_notes = (
                f"Xin chào mọi người. Trong phần này, chúng ta sẽ cùng tìm hiểu {deck_title}. "
                + (
                    "Bài học sẽ đi từ những khái niệm nền tảng đến các ví dụ và cách vận dụng, "
                    "giúp người học nhận ra mối liên hệ giữa kiến thức và thực hành. "
                    "Trước khi bắt đầu, hãy thử liên hệ chủ đề này với những điều bạn đã biết; "
                    "sau đó chúng ta sẽ thống nhất các mục tiêu cần đạt."
                    if lecture_mode
                    else
                    "Phần trình bày tập trung vào bối cảnh, các luận điểm chính và ý nghĩa thực tiễn của chủ đề. "
                    "Trong quá trình theo dõi, hãy chú ý cách các ý liên kết với nhau và đâu là thông tin quan trọng nhất. "
                    "Trước hết, chúng ta bắt đầu từ bức tranh tổng quan."
                )
            )
        else:
            cover_notes = (
                f"Welcome. In this session, we will explore {deck_title}. "
                + (
                    "We will move from the foundational concepts to examples and practical application, "
                    "so that the relationship between knowledge and practice remains clear. "
                    "Before we begin, connect this topic with what you already know; "
                    "then we will establish the learning objectives for the session."
                    if lecture_mode
                    else
                    "The presentation focuses on the context, the central arguments, and the practical meaning of the topic. "
                    "As we move through it, notice how the ideas connect and which points carry the most significance. "
                    "Let us begin with the broader picture."
                )
            )
        cover = {
            "title": deck_title,
            "bullets": [cover_fallback],
            "notes": cover_notes,
            "layout": "intro",
            "pedagogical_role": "concept",
            "source_pages": [],
        }

        intro_index = next(
            (
                idx
                for idx, slide in enumerate(slides)
                if isinstance(slide, dict)
                and str(slide.get("layout") or "").strip().lower() in {"intro", "title"}
            ),
            None,
        )
        if intro_index is None:
            slides.insert(0, cover)
        else:
            intro_slide = slides.pop(intro_index)
            intro_slide["title"] = deck_title
            intro_slide["layout"] = "intro"
            intro_bullets = [
                str(item).strip()
                for item in (intro_slide.get("bullets") or [])
                if str(item).strip()
            ]
            folded_intro = self._fold_language_text(" ".join(intro_bullets))
            intro_text = " ".join(intro_bullets).strip()
            definition_copy = (
                len(intro_bullets) != 1
                or len(intro_text) > 150
                or ":" in intro_text[:40]
                or any(marker in folded_intro for marker in (
                    "dinh nghia", "khai niem la", "duoc dinh nghia", "definition", "is defined as"
                ))
            )
            wrong_mode_copy = not lecture_mode and any(
                marker in folded_intro
                for marker in ("bai giang", "lecture overview", "lecture introduction")
            )
            if not intro_bullets or wrong_mode_copy or definition_copy:
                intro_slide["bullets"] = [cover_fallback]
            if not str(intro_slide.get("notes") or "").strip():
                intro_slide["notes"] = cover_notes
            slides.insert(0, intro_slide)

        # Section generation can occasionally exceed its allocation. Keep both
        # deck boundaries and remove overflow from the end of the content run.
        while len(slides) > target_slides and len(slides) > 2:
            slides.pop(-2)

        closing = slides[-1] if isinstance(slides[-1], dict) else {}
        closing_layout = str(closing.get("layout") or "").strip().lower()
        closing_role = str(closing.get("pedagogical_role") or "").strip().lower()
        closing_title_folded = self._fold_language_text(str(closing.get("title") or ""))
        is_existing_closing = (
            closing_layout in {"thankyou", "thank_you"}
            or closing_role == "summary"
            or any(
                marker in closing_title_folded
                for marker in ("tong ket", "ket luan", "summary", "conclusion", "q&a", "hoi dap")
            )
        )
        existing_bullets = [
            str(item).strip()
            for item in (closing.get("bullets") or [])
            if str(item).strip()
        ]
        content_slides = [
            slide
            for slide in slides[1:-1]
            if isinstance(slide, dict)
            and str(slide.get("pedagogical_role") or "").strip().lower()
            not in {"learning_objectives", "practice", "knowledge_check", "summary"}
        ]

        def semantic_tokens(value: Any) -> set[str]:
            """Tập từ không dấu có nghĩa của một đoạn chữ, để so độ giống."""
            folded = self._fold_language_text(str(value or ""))
            ignored = {
                "and", "the", "for", "with", "from", "this", "that",
                "va", "voi", "cho", "cua", "cac", "nhung", "trong", "mot",
                "summary", "conclusion", "tong", "ket", "hoi", "dap",
                "program", "programs", "result", "results", "value", "values",
                "content", "contents", "information", "key", "idea", "ideas",
            }
            return {
                token
                for token in re.sub(r"[^a-z0-9]+", " ", folded).split()
                if len(token) >= 3 and token not in ignored
            }

        body_tokens: set[str] = set()
        for slide in content_slides:
            body_tokens.update(semantic_tokens(slide.get("title")))
            body_tokens.update(semantic_tokens(" ".join(str(x) for x in (slide.get("bullets") or []))))
        closing_tokens = semantic_tokens(" ".join(existing_bullets))
        closing_overlap = closing_tokens & body_tokens
        body_title_token_sets = [
            semantic_tokens(slide.get("title"))
            for slide in content_slides
            if semantic_tokens(slide.get("title"))
        ]
        aligned_closing_bullets = sum(
            1
            for bullet in existing_bullets
            if any(
                semantic_tokens(bullet) & title_tokens
                for title_tokens in body_title_token_sets
            )
        )
        closing_is_aligned = bool(
            existing_bullets
            and (
                len(closing_overlap) >= 3
                and len(closing_overlap) / max(1, len(closing_tokens)) >= 0.35
                and aligned_closing_bullets >= min(2, len(existing_bullets))
            )
        )

        if is_existing_closing and closing_is_aligned:
            closing_bullets = existing_bullets[:4]
        else:
            closing_bullets = []
            for slide in content_slides:
                bullets = [
                    str(item).strip()
                    for item in (slide.get("bullets") or [])
                    if str(item).strip()
                ]
                if bullets:
                    closing_bullets.append(bullets[0])
                if len(closing_bullets) >= 3:
                    break
            if not closing_bullets:
                objectives = [
                    str(item).strip()
                    for item in (structured.get("learning_objectives") or [])
                    if str(item).strip()
                ]
                closing_bullets = objectives[:3]
        if not closing_bullets:
            closing_bullets = (
                [
                    f"Các nội dung trọng tâm về {deck_title} đã được hệ thống hóa.",
                    "Cảm ơn và mời đặt câu hỏi.",
                ]
                if vietnamese
                else [
                    f"The key ideas about {deck_title} have been consolidated.",
                    "Thank you. Questions are welcome.",
                ]
            )
        existing_closing_title = str(closing.get("title") or "").strip()
        folded_closing_title = self._fold_language_text(existing_closing_title)
        closing_title_is_wrong_mode = not lecture_mode and any(
            marker in folded_closing_title
            for marker in ("ket thuc bai giang", "end of lecture", "lecture summary")
        )
        nearby_body_has_conclusion = any(
            any(
                marker in self._fold_language_text(str(slide.get("title") or ""))
                for marker in ("ket luan", "conclusion", "closing thoughts")
            )
            for slide in slides[max(1, len(slides) - 3):-1]
            if isinstance(slide, dict)
        )
        if not is_existing_closing or not existing_closing_title or closing_title_is_wrong_mode:
            if vietnamese:
                existing_closing_title = (
                    "Tổng kết và Hỏi đáp"
                    if lecture_mode
                    else f"Kết luận: {deck_title}"
                )
            else:
                existing_closing_title = (
                    "Summary and Q&A"
                    if lecture_mode
                    else f"Closing thoughts: {deck_title}"
                )
        if nearby_body_has_conclusion and not lecture_mode:
            existing_closing_title = "Cảm ơn và Hỏi đáp" if vietnamese else "Thank You and Q&A"
            closing_bullets = (
                ["Cảm ơn mọi người đã theo dõi. Mời đặt câu hỏi và trao đổi."]
                if vietnamese
                else ["Thank you for your attention. Questions and discussion are welcome."]
            )
        closing["title"] = existing_closing_title
        closing["layout"] = "thankyou"
        closing["pedagogical_role"] = "summary"
        closing["bullets"] = closing_bullets
        closing["notes"] = (
            f"Khép lại bài trình bày bằng cách nhắc lại các ý chính về {deck_title}. "
            "Nhấn mạnh mối liên hệ giữa các luận điểm vừa được phân tích và giá trị thực tiễn mà người nghe có thể ghi nhớ. "
            "Không cần đọc lại từng gạch đầu dòng; hãy cô đọng thông điệp quan trọng nhất bằng lời của người trình bày. "
            "Cuối cùng, mời người nghe nêu câu hỏi, chia sẻ điểm còn chưa rõ và liên hệ nội dung với kinh nghiệm hoặc phần thực hành tiếp theo."
            if vietnamese
            else (
                f"Close the presentation by revisiting the key ideas about {deck_title}. "
                "Emphasize how the main arguments connect and what practical value the audience should retain. "
                "Rather than reading each bullet again, restate the central message naturally in your own words. "
                "Finally, invite questions, clarify any remaining uncertainty, and connect the discussion to experience or the next practical activity."
            )
        )
        slides[-1] = closing

        structured["slides"] = slides[:target_slides]

        # Drop fragmented ASCII diagrams that document extraction incorrectly
        # split into separate bullets.
        for slide in structured["slides"]:
            if not isinstance(slide, dict):
                continue
            bullets = [str(item).strip() for item in (slide.get("bullets") or []) if str(item).strip()]
            art_indices = [
                idx for idx, item in enumerate(bullets)
                if re.fullmatch(r"[+\-|_=:\s]{4,}", item)
            ]
            if len(art_indices) >= 2:
                start = art_indices[0]
                if start > 0 and bullets[start - 1].rstrip().endswith(":"):
                    start -= 1
                end = art_indices[-1]
                bullets = bullets[:start] + bullets[end + 1:]
            slide["bullets"] = bullets
        return structured

    # -----------------------------
    # FINAL SPEC: Title repair (LLM semantic check)
    # -----------------------------

    def _merged_body_from_raw(self, raw_content: str) -> Dict[str, str]:
        """Chuẩn hóa nội dung ngắn thành dạng merged summary (## + bullet) không cần qua LLM."""
        norm = self._normalize_for_llm(raw_content or "")
        doc_title = "Bài thuyết trình"
        for ln in norm.split("\n"):
            s = ln.strip()
            if s.startswith("#"):
                doc_title = re.sub(r"^#+\s*", "", s).strip()[:120] or doc_title
                break
        body = (norm.strip() or (raw_content or "").strip())
        if not body:
            body = " "
        return {"title": doc_title, "content": body}
