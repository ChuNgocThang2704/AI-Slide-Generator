"""Sửa một bài đã hoàn thành theo lời nhắn của người dùng.

build_revised_slide_spec_payload làm trọn một lần sửa: AI đọc lời nhắn (revision/intent.py), viết lại các slide
được nhắc tới hoặc cả bài, giữ nguyên phần còn lại, đổi số slide hay dịch bài khi được yêu cầu, dựng lại bảng,
biểu đồ, ảnh của các slide đã đổi, rồi đóng gói thành slide spec (deck/spec_payload.py).
review_revised_spec_payload soát bản sửa: slide nào lời nhắn không đụng tới thì phải giữ nguyên.
Hàm này được gọi từ job sửa bài (services/tasks/revision_job.py), không gọi trực tiếp từ route.
"""
from typing import Any, Dict, List, Optional
import json

from core.errors import TaskCancelledError
from services.content.extractor import ContentExtractor
from services.content.factory import new_task_extractor
from services.deck.finalize import (
    assert_deck_structure_locked,
    assign_stable_slide_ids,
    deck_structure_signature,
    paths_by_slide_id,
    specs_by_slide_id,
)
from services.llm.json_utils import parse_json_response
from services.deck.generation_context import GenerationContext, GenerationMode, bind_legacy_extractor_state
from services.deck.presentation_mode import lock_presentation_mode
from services.deck.spec_payload import build_slide_spec_payload, complete_bullets_from_previous
from services.images import build_image_paths_for_slides
from services.quality.deck_coherence import improve_deck_coherence
from services.quality.deck_review import review_deck
from services.quality.technical import validate_technical_content
from services.quality.text_review import improve_slide_titles_quality, improve_speaker_notes_quality
from services.quality.title_case import sentence_case_deck_titles
from services.revision.intent import added_indices, read_revision_request
from services.revision.rules import (
    apply_explicit_chart_type_targets,
    explicit_slide_instruction_from_prompt,
    internal_slide_to_spec_row as _internal_slide_to_spec_row,
)
from services.source.plan_limits import plan_slide_maximum
from services.visuals.charts import build_chart_specs_for_slides
from services.visuals.tables import _table_spec_has_text_evidence, build_table_specs_for_slides, normalize_table_spec
from services.visuals.translate import restore_dropped_bullets, translate_deck_text, translate_visual_text
from services.visuals.visual_plan import build_visual_plan


def review_revised_spec_payload(
    spec_payload: Dict[str, Any],
    *,
    previous_structured_content: Dict[str, Any],
    revision_prompt: str,
    plan_targets: List[int],
    wants_deck_restructure: bool,
    forced_table_targets: set[int],
    chart_type_targets: Dict[int, str],
    wants_image_revision: bool,
    image_instruction_targets: List[int],
    untouched_slides: Optional[Dict[int, Dict[str, Any]]] = None,
    expected_bullet_count: Optional[int] = None,
) -> Dict[str, Any]:
    """Cổng kiểm tra cuối (không dùng AI) cho kết quả sửa bài trước khi trả về: so với bản trước đó để phát hiện chỗ bị mất hoặc đổi ngoài ý muốn.

    `expected_bullet_count` là số ý người dùng yêu cầu, theo cách lời nhắn đã được đọc (services/revision/intent.py)."""
    deck = spec_payload.get("deck") if isinstance(spec_payload, dict) else None
    slides = deck.get("slides") if isinstance(deck, dict) else None
    if not isinstance(slides, list):
        return spec_payload

    old_slides = [
        s for s in (previous_structured_content.get("slides") or [])
        if isinstance(s, dict)
    ]
    issues: List[Dict[str, Any]] = []
    fixes: List[Dict[str, Any]] = []
    target_set = set(plan_targets or [])

    if not wants_deck_restructure and old_slides:
        if len(slides) != len(old_slides):
            issues.append({
                "type": "slide_count_changed",
                "expected": len(old_slides),
                "actual": len(slides),
            })
            normalized: List[Dict[str, Any]] = []
            for idx, old_slide in enumerate(old_slides):
                if idx < len(slides) and idx in target_set and isinstance(slides[idx], dict):
                    normalized.append(slides[idx])
                else:
                    normalized.append(_internal_slide_to_spec_row(idx, old_slide))
            slides[:] = normalized
            fixes.append({"type": "restored_slide_count", "count": len(slides)})

        for idx, old_slide in enumerate(old_slides):
            if idx in target_set or idx >= len(slides):
                continue
            if not isinstance(slides[idx], dict):
                slides[idx] = _internal_slide_to_spec_row(idx, old_slide)
                fixes.append({"type": "restored_non_target_slide", "slide": idx + 1})
                continue
            old_row = _internal_slide_to_spec_row(idx, old_slide)
            comparable_keys = ("title", "bullets", "notes", "layout", "table", "chart", "image")
            if any(slides[idx].get(k) != old_row.get(k) for k in comparable_keys):
                slides[idx] = old_row
                fixes.append({"type": "restored_non_target_slide", "slide": idx + 1})

    # The table, chart and wording passes run over the whole deck; on an add/delete they reworded
    # untouched slides and de-duplicated an existing table away against the new one.
    for idx, old_slide in (untouched_slides or {}).items():
        if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
            continue
        old_row = _internal_slide_to_spec_row(idx, old_slide)
        if any(slides[idx].get(k) != old_row.get(k) for k in ("title", "bullets", "notes", "layout", "table", "chart")):
            slides[idx] = {**slides[idx], **old_row, "slide_id": slides[idx].get("slide_id") or old_row["slide_id"]}
            fixes.append({"type": "restored_untouched_slide", "slide": idx + 1})

    for idx in sorted(forced_table_targets or set()):
        if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
            continue
        table = slides[idx].get("table")
        if (
            not isinstance(table, dict)
            or not table.get("headers")
            or not table.get("rows")
            or any(
                not isinstance(row, list)
                or len(row) != len(table.get("headers") or [])
                or any(not str(cell or "").strip() for cell in row)
                for row in (table.get("rows") or [])
            )
        ):
            issues.append({"type": "missing_or_invalid_table", "slide": idx + 1})
        slides[idx].pop("chart", None)
        slides[idx].pop("image", None)
        slides[idx]["layout"] = "text_table"
        slides[idx]["primary_visual"] = "table"

    for idx, chart_type in (chart_type_targets or {}).items():
        if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
            continue
        chart = slides[idx].get("chart")
        if isinstance(chart, dict):
            chart["chart_type"] = chart_type
            chart["type"] = chart_type
            slides[idx]["layout"] = "text_chart"
            slides[idx]["primary_visual"] = "chart"
            fixes.append({"type": "enforced_chart_type", "slide": idx + 1, "chart_type": chart_type})
        else:
            issues.append({"type": "missing_chart_for_requested_chart_type", "slide": idx + 1})

    if wants_image_revision:
        for idx in image_instruction_targets or []:
            if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
                continue
            slides[idx].pop("table", None)
            slides[idx].pop("chart", None)
            slides[idx]["layout"] = "text_image"
            slides[idx]["primary_visual"] = "image"
            if not isinstance(slides[idx].get("image"), dict):
                issues.append({"type": "missing_image_after_image_revision", "slide": idx + 1})

    if expected_bullet_count is not None:
        for idx in sorted(target_set):
            if not (0 <= idx < len(slides)) or not isinstance(slides[idx], dict):
                continue
            bullets = [
                str(item).strip()
                for item in (slides[idx].get("bullets") or [])
                if str(item).strip()
            ]
            if len(bullets) > expected_bullet_count:
                slides[idx]["bullets"] = bullets[:expected_bullet_count]
                fixes.append({
                    "type": "enforced_exact_bullet_count",
                    "slide": idx + 1,
                    "count": expected_bullet_count,
                })
            elif len(bullets) < expected_bullet_count:
                issues.append({
                    "type": "bullet_count_mismatch",
                    "slide": idx + 1,
                    "expected": expected_bullet_count,
                    "actual": len(bullets),
                })

    for idx, slide in enumerate(slides):
        if not isinstance(slide, dict):
            continue
        if not str(slide.get("slide_id") or "").strip():
            old_slide_id = (
                old_slides[idx].get("slide_id")
                if idx < len(old_slides) and isinstance(old_slides[idx], dict)
                else None
            )
            slide["slide_id"] = str(old_slide_id or f"slide-{idx + 1:03d}")
        slide["index"] = idx
        if slide.get("table"):
            slide["layout"] = "text_table"
            slide["primary_visual"] = "table"
        elif slide.get("chart"):
            slide["layout"] = "text_chart"
            slide["primary_visual"] = "chart"
        elif slide.get("image"):
            slide["layout"] = "text_image"
            slide["primary_visual"] = "image"
        else:
            slide["primary_visual"] = None

    spec_payload["post_review"] = {
        "kind": "revise_contract_qa",
        "prompt_excerpt": str(revision_prompt or "")[:300],
        "issues": issues,
        "fixes": fixes,
        "ok": not issues,
    }
    return spec_payload


async def build_revised_slide_spec_payload(
    *,
    task_id: str,
    previous_structured_content: Dict[str, Any],
    revision_prompt: str,
    slide_theme: Optional[str],
    want_images: bool,
    image_limit: int,
    plan: str,
    should_stop,
    target_slide_indices: Optional[List[int]] = None,
    context_slide_number: Optional[int] = None,
    content_extractor_instance: Optional[ContentExtractor] = None,
    user_authored: bool = False,
) -> Dict[str, Any]:
    """Làm trọn một lần sửa bài và trả slide spec mới; các bước nằm trong `RevisionJob.run`."""
    job = RevisionJob(
        task_id=task_id,
        previous=previous_structured_content,
        prompt=revision_prompt,
        slide_theme=slide_theme,
        want_images=want_images,
        image_limit=image_limit,
        plan=plan,
        should_stop=should_stop,
        selected=list(target_slide_indices or []),
        context_slide_number=context_slide_number,
        extractor=content_extractor_instance or new_task_extractor(task_id),
        user_authored=user_authored,
    )
    return await job.run()


def _visual_kind(slide: Dict[str, Any]) -> str:
    """Loại hình slide đang có: "table", "chart", "image" hoặc "none"."""
    if isinstance(slide.get("table"), dict):
        return "table"
    if isinstance(slide.get("chart"), dict):
        return "chart"
    if slide.get("image_url") or "image" in str(slide.get("layout") or "").lower():
        return "image"
    return "none"


def _bullet_count(slide: Any) -> int:
    """Số ý không rỗng của một slide."""
    if not isinstance(slide, dict):
        return 0
    return len([bullet for bullet in (slide.get("bullets") or []) if str(bullet).strip()])


class RevisionJob:
    """Một lần sửa bài. Các bước chạy theo thứ tự trong `run`; trạng thái dùng chung giữa các bước là thuộc tính.

    Thuật ngữ:
    - `old_slides`: các slide của bài trước khi sửa (sau khi đổi số slide, nếu lời nhắn yêu cầu).
    - `targets`: vị trí các slide được sửa; slide ngoài danh sách này được trả về nguyên vẹn.
    - `revised`: bài đang được sửa, đi qua từng bước.
    """

    def __init__(self, *, task_id, previous, prompt, slide_theme, want_images, image_limit, plan, should_stop,
                 selected, context_slide_number, extractor, user_authored):
        """Nhận đầu vào của một lần sửa bài (bài cũ, lời nhắn, slide được chọn, giới hạn ảnh, gói) và đặt trạng thái ban đầu cho các bước."""
        self.task_id = task_id
        self.previous = previous
        self.prompt = prompt
        self.slide_theme = slide_theme
        self.want_images = want_images
        self.image_limit = image_limit
        self.plan = plan
        self.should_stop = should_stop
        self.selected = selected                        # slide chọn qua form (slide đang mở, ô số slide)
        self.context_slide_number = context_slide_number
        self.extractor = extractor
        self.user_authored = user_authored              # bài người dùng tự làm hoặc nhập từ PPTX
        self.old_slides: List[Any] = previous.get("slides") or []
        self.changed_fields: List[str] = []
        self.translated_in_place: Optional[Dict[str, Any]] = None
        self.added: List[int] = []                      # vị trí các slide mới thêm
        self.image_targets: List[int] = []
        self.untouched: Dict[int, Dict[str, Any]] = {}
        self.forced_tables: set = set()

    async def run(self) -> Dict[str, Any]:
        """Các bước của một lần sửa bài, theo đúng thứ tự."""
        await self.read_request()                 # 1. AI đọc lời nhắn: sửa slide nào, thêm, xoá, dịch, đổi số slide
        self.decide_what_changes()                # 2. sửa chữ, làm lại ảnh hay đổi cấu trúc bài
        await self.rewrite()                      # 3. AI viết lại cả bài, các slide được nhắc tới, hoặc dịch tại chỗ
        await self.apply_add_and_delete()         # 4. thêm, xoá slide; slide cũ giữ nguyên
        await self.keep_slide_count()             # 5. không tự thêm, bớt slide khi không được yêu cầu
        await self.retranslate_shortened_slides() # 6. bản dịch không được làm mất ý
        self.restore_visuals_after_deck_rewrite() # 7. viết lại cả bài chỉ đổi chữ, hình và bố cục giữ nguyên
        self.put_back_untouched_slides()          # 8. slide ngoài phạm vi sửa trở về nguyên vẹn
        await self.enforce_bullet_count()         # 9. đúng số ý người dùng yêu cầu
        self.mark_image_targets()                 # 10. slide cần làm lại ảnh
        if await self.should_stop():
            raise TaskCancelledError()
        await self.polish()                       # 11. trau chuốt tiêu đề, ghi chú, mạch bài; dịch bảng và biểu đồ
        await self.review_facts()                 # 12. soát kiến thức phần vừa viết
        self.keep_bullet_count()                  #     trau chuốt và soát không được làm lệch số ý đã xin
        self.lock_structure()                     # 13. tiêu đề người dùng gõ là cuối cùng; khoá số slide và thứ tự
        await self.plan_visuals()                 # 14. chọn hình cho từng slide
        await self.build_tables()                 # 15. dựng bảng
        await self.build_charts()                 # 16. dựng biểu đồ
        await self.make_images()                  # 17. làm lại ảnh khi được yêu cầu
        return self.package()                     # 18. đóng gói và soát lần cuối

    # ---- 1. Đọc lời nhắn ------------------------------------------------------------------------------------

    async def read_request(self) -> None:
        """AI đọc lời nhắn (services/revision/intent.py); chưa đọc được hay quá mơ hồ thì giữ nguyên bài và báo lỗi."""
        self._bind_context()
        self.revision_plan = await self.extractor.plan_slide_revision(
            self.previous, self.prompt, context_slide_number=self.context_slide_number,
        )
        planner_succeeded = bool(self.revision_plan.get("planner_succeeded"))
        self.intent = read_revision_request(
            self.revision_plan.get("intent_raw"),
            planner_succeeded=planner_succeeded,
            slide_count=len(self.old_slides),
            context_slide_number=self.context_slide_number,
        )
        if not planner_succeeded and not self.selected and not self.intent.edit:
            # Đoán bằng từ khoá sẽ sửa nhầm slide mà không ai biết, nên giữ nguyên bài.
            raise RuntimeError(
                "Hệ thống chưa đọc được yêu cầu chỉnh sửa lúc này (AI tạm thời không phản hồi). "
                "Bài được giữ nguyên, bạn vui lòng thử lại sau ít phút."
            )
        await self._ask_visual_when_layout_changes()
        await self._resize_if_asked()
        intent = self.intent
        self.add_count = intent.add_count
        self.delete_targets = list(intent.delete)
        self.title_overrides = dict(intent.titles)
        self.visual_requests = dict(intent.visuals)
        self.extractor._revision_target_language = intent.language
        if self.revision_plan.get("unclear") and not self.selected:
            raise RuntimeError(
                "Chưa hiểu yêu cầu chỉnh sửa. Hãy mô tả rõ hơn, ví dụ: \"Rút gọn slide 3\" hoặc \"Thêm 1 slide về ...\"."
            )
        self.targets = self._target_slides()

    async def _ask_visual_when_layout_changes(self) -> None:
        """The plan says the request changes the layout of some slides but names no visual for them (seen in lecture
        decks: "show slide 9 as a table" planned as change_layout with no visual). One short question reads which
        visual the request asks for on those slides, in the planner's own format."""
        operations = self.revision_plan.get("operations") or []
        if self.intent.visuals or not any(isinstance(op, dict) and op.get("type") == "change_layout" for op in operations):
            return
        slides = sorted({index + 1 for index in (self.intent.edit or [])}
                        or {number for number in (self.revision_plan.get("target_slide_numbers") or []) if isinstance(number, int)})
        if not slides:
            return
        question = (
            "A user asked to edit slides of a deck. Say which visual the request asks for on each of the slides "
            f"{slides}: \"table\", \"chart\" (with chart_type \"bar\", \"line\" or \"pie\" when the kind is named), "
            "\"image\", or \"none\" to remove the visual. Leave out a slide whose visual the request does not ask to "
            "change. keep_text is true when the visual is added beside the slide's text, false when the slide is "
            "turned into it. Return strict JSON only: {\"visuals\":[{\"slide\":number,\"visual\":string,"
            "\"chart_type\":string|null,\"keep_text\":boolean}]}"
        )
        try:
            raw = await self.extractor._llm_completion_plain_text(
                [{"role": "system", "content": question}, {"role": "user", "content": self.prompt}],
                max_tokens=300, temperature=0.0, json_mode=True,
            )
            parsed = parse_json_response(raw)
        except Exception as error:
            print(f"[revise-spec] visual question failed: {error!r}")
            return
        if not isinstance(parsed, dict):
            return
        wanted = [item for item in parsed.get("visuals") or [] if isinstance(item, dict) and item.get("slide") in slides]
        read = read_revision_request({"visuals": wanted}, planner_succeeded=True, slide_count=len(self.old_slides),
                                     context_slide_number=self.context_slide_number)
        self.intent.visuals.update(read.visuals)
        self.intent.chart_types.update(read.chart_types)
        self.intent.keep_text.update({index: read.keep_text[index] for index in read.visuals if index in read.keep_text})

    def _bind_context(self) -> None:
        """Gắn ngữ cảnh sửa bài vào extractor; giữ nguyên chế độ (bài giảng, thuyết trình) của bài đang sửa."""
        mode = str(self.previous.get("presentation_mode") or "presentation").strip().lower()
        if mode not in {"lecture", "presentation"}:
            mode = "presentation"
        decision = self.previous.get("mode_decision")
        if not isinstance(decision, dict):
            decision = {"mode": mode, "confidence": 1.0, "provider": "existing_deck",
                        "reason": "Preserved from the deck being revised."}
        self.existing_decision = decision
        bind_legacy_extractor_state(
            self.extractor,
            GenerationContext(
                task_id=self.task_id,
                mode=GenerationMode.REVISION,
                user_instruction=self.prompt,
                target_slides=max(2, len(self.old_slides)),
                output_language=str(getattr(self.extractor, "_slide_lang_hint", "auto") or "auto"),
                presentation_mode=mode,
            ).evolve(mode_decision=decision),
        )

    async def _resize_if_asked(self) -> None:
        """"Rút bài còn 8 slide": đưa bài về đúng số slide trước, rồi sửa cả bài."""
        intent = self.intent
        if not (intent.total_slides and not self.selected and self.old_slides):
            return
        resized = await self.extractor._force_slide_count_exact(
            self.previous, min(intent.total_slides, plan_slide_maximum(self.plan)),
        )
        self.previous = {**self.previous, **resized}
        self.old_slides = self.previous.get("slides") or []
        # Số slide trong lời nhắn là số của bài trước khi đổi: không còn đúng nữa.
        intent.titles, intent.visuals, intent.chart_types, intent.keep_text = {}, {}, {}, {}
        intent.edit, intent.keep = [], []
        self.revision_plan = {**self.revision_plan, "scope": "deck", "target_slide_numbers": []}

    def _target_slides(self) -> List[int]:
        """Slide được sửa: slide lời nhắn nêu tên, không có thì phạm vi AI chọn, slide đang mở, hoặc slide đổi tiêu đề.
        Slide người dùng bảo giữ nguyên thì không bao giờ được sửa."""
        count = len(self.previous.get("slides") or [])
        targets = [
            int(number) - 1 for number in (self.revision_plan.get("target_slide_numbers") or [])
            if isinstance(number, int) or str(number).isdigit()
        ]
        targets = [index for index in targets if 0 <= index < count]
        if self.intent.edit:
            targets = list(self.intent.edit)
            self.revision_plan = {**self.revision_plan, "target_slide_numbers": [index + 1 for index in targets]}
        if not targets and self.selected:
            targets = list(self.selected)
        if not targets and self.title_overrides:
            targets = sorted(self.title_overrides.keys())
        return [index for index in targets if index not in set(self.intent.keep)]

    # ---- 2. Loại thay đổi -----------------------------------------------------------------------------------

    def decide_what_changes(self) -> None:
        """Từ kế hoạch của AI và ý định đã đọc: có sửa chữ không, làm lại ảnh không, đổi cấu trúc cả bài không."""
        ops = {
            str(op.get("type") or "").strip().lower()
            for op in (self.revision_plan.get("operations") or []) if isinstance(op, dict)
        }
        if self.add_count or self.delete_targets:
            ops.add("restructure_deck")
        if self.title_overrides:
            ops.add("rewrite_text")
        self.wants_text = bool(ops & {"rewrite_text", "change_layout", "restructure_deck"})
        self.wants_image = "regenerate_image" in ops
        self.wants_restructure = "restructure_deck" in ops or (
            self.revision_plan.get("scope") == "deck" and not self.targets
        )

    # ---- 3. Viết lại ----------------------------------------------------------------------------------------

    async def rewrite(self) -> None:
        """AI viết lại: dịch tại chỗ khi lời nhắn chỉ xin dịch, cả bài khi đổi cấu trúc, hoặc chỉ các slide được nhắc tới."""
        await self._translate_in_place_if_only_translation()
        if self.translated_in_place is not None:
            self.revised = self.translated_in_place
            self.changed_fields.append("text" if self.targets else "deck")
        elif self.wants_restructure:
            self.revised = await self.extractor.revise_slide_deck(self.previous, self.prompt)
            self.changed_fields.append("deck")
        elif self.wants_text and self.targets:
            self.revised = await self.extractor.revise_selected_slides(self.previous, self.prompt, self.targets)
            self.changed_fields.append("text")
        elif self.wants_text:
            self.revised = await self.extractor.revise_slide_deck(self.previous, self.prompt)
            self.changed_fields.append("text")
        else:
            self.revised = {
                "title": self.previous.get("title") or "Bài thuyết trình",
                "slides": [dict(slide) for slide in (self.previous.get("slides") or []) if isinstance(slide, dict)],
            }
        self.revised = lock_presentation_mode(self.revised, self.existing_decision)

    async def _translate_in_place_if_only_translation(self) -> None:
        """Lời nhắn chỉ xin dịch: dịch từng chuỗi tại chỗ thay vì để AI viết lại cả bài (nó hay đảo, bịa slide)."""
        intent = self.intent
        target = intent.language
        whole_request = bool(target) and not (
            self.add_count or self.delete_targets or self.title_overrides or intent.visuals or intent.bullet_count
        ) and (
            intent.translate_only if intent.translate_only is not None
            else len(str(self.prompt or "").split()) <= 14     # AI nêu ngôn ngữ mà không nói chỉ dịch: lời nhắn ngắn thì coi là chỉ dịch
        )
        if not whole_request:
            return
        # Chỉ slide người dùng nêu hoặc chọn mới thu hẹp bản dịch (danh sách của AI hay bỏ sót slide kết).
        translation_targets = list(self.selected or []) or list(intent.edit)
        self.translated_in_place = await translate_deck_text(
            self.extractor, self.previous, target, translation_targets or None,
        )
        if self.translated_in_place is not None:
            # Các bước sau trả lại mọi slide ngoài `targets`: danh sách phải phủ hết phần đã dịch.
            self.targets = list(translation_targets) or list(range(len(self.old_slides)))

    # ---- 4. Thêm và xoá slide -------------------------------------------------------------------------------

    async def apply_add_and_delete(self) -> None:
        """Xoá đúng các slide được nêu, thêm đúng số slide được xin; các slide cũ còn lại giữ nguyên."""
        if self.wants_restructure and self.old_slides:
            await self._delete_and_count()
        new_count = len(self.revised.get("slides") or [])
        self.added = added_indices(self.intent, len(self.old_slides), new_count) or []
        if not self.added and self.add_count and new_count > len(self.old_slides):
            # Lời nhắn không nói vị trí: slide mới ở cuối (trước slide kết, xem bên dưới).
            added = min(self.add_count, new_count - len(self.old_slides))
            self.added = list(range(new_count - added, new_count))
        if self.added:
            await self._insert_new_slides()

    async def _delete_and_count(self) -> None:
        """Bỏ các slide bị xoá khỏi bài cũ; khi thêm slide mà AI trả sai số slide thì chỉnh lại cho đúng."""
        slides = [slide for slide in (self.revised.get("slides") or []) if isinstance(slide, dict)]
        if self.delete_targets:
            slides = [
                dict(slide) for index, slide in enumerate(self.old_slides)
                if index not in set(self.delete_targets) and isinstance(slide, dict)
            ]
        if self.add_count:
            expected = len(self.old_slides) + self.add_count
            # AI trả đúng số slide thì giữ vị trí nó chèn; sai thì dựng lại cho đúng số.
            if len(slides) != expected:
                fixed = await self.extractor._force_slide_count_exact({**self.revised, "slides": slides}, expected)
                slides = [dict(slide) for slide in (fixed.get("slides") or []) if isinstance(slide, dict)]
        self.revised["slides"] = slides

    async def _insert_new_slides(self) -> None:
        """Dựng lại bài từ các slide cũ đã lưu và chỉ chèn các slide mới, rồi AI viết lại riêng các slide mới."""
        model_slides = [slide for slide in (self.revised.get("slides") or []) if isinstance(slide, dict)]
        additions = [dict(model_slides[index]) for index in self.added if 0 <= index < len(model_slides)]
        rebuilt = [dict(slide) for slide in self.old_slides if isinstance(slide, dict)]
        # Bài kết bằng slide kết: nội dung mới chèn trước slide kết chứ không sau nó.
        last_old = self.old_slides[-1] if self.old_slides and isinstance(self.old_slides[-1], dict) else {}
        if (
            str(last_old.get("layout") or "").strip().lower() in {"thankyou", "thank_you", "closing"}
            and min(self.added) >= len(rebuilt)
            and len(rebuilt) >= 2
        ):
            self.added = [index - 1 for index in self.added]
        for offset, index in enumerate(self.added):
            if offset >= len(additions):
                break
            rebuilt.insert(max(0, min(index, len(rebuilt))), additions[offset])
        self.revised["slides"] = rebuilt
        self.revised = await self.extractor.revise_selected_slides(
            self.revised,
            "Rewrite only the newly added slide(s) so they satisfy the user's request exactly. "
            "Keep them distinct from existing slides, preserve the requested topic, intent, language, "
            "bullet count, visual requirement, and insertion purpose. Do not replace the request with "
            "a merely related example or opportunity.\n\nOriginal user request:\n"
            f"{self.prompt}",
            self.added,
        )
        deck_title = self.revised.get("title")
        sentence_case_deck_titles(self.revised, self.added)
        self.revised["title"] = deck_title

    # ---- 5. Giữ số slide ------------------------------------------------------------------------------------

    def _count_changes_allowed(self) -> bool:
        """Lời nhắn có xin thêm hoặc xoá slide không."""
        return bool(self.add_count or self.delete_targets)

    async def keep_slide_count(self) -> None:
        """Sửa chữ hay bố cục không được ngầm thêm, bớt slide: chỉ thêm, xoá rõ ràng mới đổi số slide."""
        if not self.old_slides or self._count_changes_allowed():
            return
        slides = [slide for slide in (self.revised.get("slides") or []) if isinstance(slide, dict)]
        if len(slides) != len(self.old_slides):
            self.revised = await self.extractor._force_slide_count_exact(self.revised, len(self.old_slides))

    # ---- 6. Dịch không mất ý --------------------------------------------------------------------------------

    async def retranslate_shortened_slides(self) -> None:
        """AI hay tóm tắt khi dịch: slide nào ít ý hơn bản gốc thì được dịch lại riêng, từng ý một."""
        slides = self.revised.get("slides") or []
        if not (self.intent.language and self.old_slides and not self._count_changes_allowed()
                and len(slides) == len(self.old_slides)):
            return
        shortened = [
            index for index, (new, old) in enumerate(zip(slides, self.old_slides))
            if _bullet_count(new) < _bullet_count(old)
        ]
        if not shortened:
            return
        print(f"[revise-spec] translation dropped bullets on slides {shortened}; translating them one by one")
        try:
            for index in shortened:
                wanted = _bullet_count(self.old_slides[index])
                base = {**self.revised, "slides": [
                    dict(self.old_slides[i]) if i == index else slide for i, slide in enumerate(self.revised["slides"])
                ]}
                retried = await self.extractor.revise_selected_slides(
                    base,
                    f"{self.prompt} MANDATORY: translate this slide bullet by bullet. Return exactly "
                    f"{wanted} bullets, in the same order, one for each original bullet; do not merge, drop or "
                    "summarise any of them.",
                    [index],
                )
                retried_slides = retried.get("slides") or []
                if index < len(retried_slides) and _bullet_count(retried_slides[index]) > _bullet_count(self.revised["slides"][index]):
                    self.revised["slides"][index] = retried_slides[index]
        except Exception as error:
            print(f"[revise-spec] per-slide translation retry failed: {error!r}")

    # ---- 7. Giữ hình khi viết lại cả bài --------------------------------------------------------------------

    def restore_visuals_after_deck_rewrite(self) -> None:
        """Viết lại cả bài (sửa câu chữ, dịch, đổi giọng) chỉ đổi chữ: bảng, biểu đồ, ảnh, bố cục giữ nguyên, bìa vẫn là bìa."""
        slides = self.revised.get("slides") or []
        if not (self.wants_restructure and self.old_slides and not self._count_changes_allowed()
                and len(slides) == len(self.old_slides)):
            return
        for index, (new, old) in enumerate(zip(slides, self.old_slides)):
            if not isinstance(new, dict) or not isinstance(old, dict) or index in self.visual_requests:
                continue
            for key in ("table", "chart"):
                if isinstance(old.get(key), dict) and not isinstance(new.get(key), dict):
                    new[key] = old[key]
            if old.get("image_url") and not new.get("image_url"):
                new["image_url"] = old["image_url"]
            if old.get("layout"):
                new["layout"] = old["layout"]
            if old.get("slide_id") and not new.get("slide_id"):
                new["slide_id"] = old["slide_id"]
            if index == 0 and str(old.get("layout") or "").lower() in {"intro", "title"}:
                new["bullets"] = (new.get("bullets") or [])[: max(1, _bullet_count(old))]

    # ---- 8. Slide ngoài phạm vi sửa -------------------------------------------------------------------------

    def put_back_untouched_slides(self) -> None:
        """Slide ngoài phạm vi sửa trở về nguyên vẹn; slide được sửa giữ hình, ảnh và bố cục nó đang có."""
        if self.targets and self.old_slides and not self.wants_restructure:
            self._line_up_selected_slides()
        if self.intent.keep and self.old_slides and not self._count_changes_allowed():
            # "Giữ nguyên slide 2" khi sửa cả bài: các slide đó trở về y như cũ.
            kept = self.revised.get("slides") or []
            if len(kept) == len(self.old_slides):
                for index in self.intent.keep:
                    if 0 <= index < len(self.old_slides) and isinstance(self.old_slides[index], dict):
                        kept[index] = dict(self.old_slides[index])
        for index, title in self.title_overrides.items():
            slides = self.revised.get("slides") or []
            if 0 <= index < len(slides) and isinstance(slides[index], dict):
                if index < len(self.old_slides) and isinstance(self.old_slides[index], dict):
                    slides[index] = dict(self.old_slides[index])
                slides[index]["title"] = title
        for index, slide in enumerate(self.revised.get("slides") or []):
            if isinstance(slide, dict) and not self.wants_restructure and index < len(self.old_slides) \
                    and isinstance(self.old_slides[index], dict):
                self._carry_over_from_old_slide(index, slide, self.old_slides[index])

    def _line_up_selected_slides(self) -> None:
        """Ghép slide AI trả về vào đúng vị trí: chỉ slide được sửa lấy bản mới, còn lại lấy bản cũ."""
        slides = [slide for slide in (self.revised.get("slides") or []) if isinstance(slide, dict)]
        by_target: Dict[int, Dict[str, Any]] = {}
        if len(slides) == len(self.targets) and len(slides) != len(self.old_slides):
            # AI chỉ trả các slide được sửa, theo thứ tự của danh sách.
            by_target = {target: slides[pos] for pos, target in enumerate(self.targets) if pos < len(slides)}
        lined_up: List[Dict[str, Any]] = []
        for index, old in enumerate(self.old_slides):
            if not isinstance(old, dict):
                continue
            candidate = by_target.get(index)
            if candidate is None and index < len(slides):
                candidate = slides[index]
            lined_up.append(dict(candidate) if index in self.targets and isinstance(candidate, dict) else dict(old))
        self.revised["slides"] = lined_up

    def _carry_over_from_old_slide(self, index: int, slide: Dict[str, Any], old: Dict[str, Any]) -> None:
        """Slide ngoài phạm vi về bản cũ; slide được sửa chữ không bị đổi ngầm thành slide ảnh, bảng hay biểu đồ."""
        if self.targets and index not in self.targets:
            self.revised["slides"][index] = dict(old)
            return
        if not slide.get("image_url") and old.get("image_url"):
            slide["image_url"] = old.get("image_url")
        if old.get("slide_id") and not slide.get("slide_id"):
            slide["slide_id"] = old.get("slide_id")
        if index in self.targets and index not in self.visual_requests:
            for key in ("table", "chart"):
                if isinstance(old.get(key), dict):
                    slide[key] = old.get(key)
                else:
                    slide.pop(key, None)
            if old.get("image_url"):
                slide["image_url"] = old.get("image_url")
            else:
                slide.pop("image_url", None)
            slide["layout"] = old.get("layout") or slide.get("layout")
            # Bìa vẫn là bìa: viết lại không được biến dòng phụ một câu thành các ý của thân bài.
            if index == 0 and str(old.get("layout") or "").lower() in {"intro", "title"}:
                slide["bullets"] = (slide.get("bullets") or [])[: max(1, _bullet_count(old))]
        if index not in self.targets:
            if "table" not in slide and isinstance(old.get("table"), dict):
                slide["table"] = old.get("table")
            if "chart" not in slide and isinstance(old.get("chart"), dict):
                slide["chart"] = old.get("chart")

    # ---- 9. Đúng số ý ---------------------------------------------------------------------------------------

    async def enforce_bullet_count(self) -> None:
        """Lời nhắn xin đúng N ý: slide sai số ý được AI viết lại một lần, rồi cắt bớt hoặc bù ý cũ cho đủ."""
        self.count_targets = sorted(set(self.targets) | set(self.added))
        expected = self.intent.bullet_count
        if expected is None or not self.count_targets or not self.wants_text:
            return
        slides = self.revised.get("slides") or []
        mismatched = [
            index for index in self.count_targets
            if 0 <= index < len(slides) and isinstance(slides[index], dict) and _bullet_count(slides[index]) != expected
        ]
        if mismatched:
            await self._rewrite_to_bullet_count(mismatched, expected)
        self._trim_or_fill_bullets(expected)

    async def _rewrite_to_bullet_count(self, mismatched: List[int], expected: int) -> None:
        """AI viết lại các slide sai số ý với yêu cầu bắt buộc đúng N ý; bản nào đủ ý thì nhận."""
        slides = self.revised.get("slides") or []
        try:
            result = await self.extractor.revise_selected_slides(
                self.revised,
                f"{self.prompt}\n\nMANDATORY OUTPUT CONTRACT: Each targeted slide must contain EXACTLY "
                f"{expected} bullet points, neither fewer nor more. Return complete slide content.",
                mismatched,
            )
            returned = [slide for slide in (result.get("slides") or []) if isinstance(slide, dict)] \
                if isinstance(result, dict) else []
            for pos, index in enumerate(mismatched):
                candidate = returned[pos] if len(returned) == len(mismatched) else (
                    returned[index] if index < len(returned) else None
                )
                if not isinstance(candidate, dict):
                    continue
                bullets = [str(item).strip() for item in (candidate.get("bullets") or []) if str(item).strip()]
                if len(bullets) < expected:
                    continue
                candidate["bullets"] = bullets[:expected]
                old = self.old_slides[index] if index < len(self.old_slides) else None
                if isinstance(old, dict):
                    if not candidate.get("image_url") and old.get("image_url"):
                        candidate["image_url"] = old.get("image_url")
                    if old.get("slide_id") and not candidate.get("slide_id"):
                        candidate["slide_id"] = old.get("slide_id")
                slides[index] = candidate
        except Exception as error:
            print(f"[revise-spec] exact bullet-count retry failed: {error!r}")

    def keep_bullet_count(self) -> None:
        """Polishing and the fact review run after step 9 and can merge or condense bullets (seen: "keep exactly 3"
        came out with 1); the requested count is applied again to what they return."""
        expected = self.intent.bullet_count
        if expected is not None and self.count_targets and self.wants_text:
            self._trim_or_fill_bullets(expected)

    def _trim_or_fill_bullets(self, expected: int) -> None:
        """Không slide nào vượt số ý được xin; thiếu thì bù bằng ý cũ (trừ khi lời nhắn xin bỏ bớt nội dung)."""
        slides = self.revised.get("slides") or []
        for index in self.count_targets:
            if not (0 <= index < len(slides)) or not isinstance(slides[index], dict):
                continue
            bullets = [str(item).strip() for item in (slides[index].get("bullets") or []) if str(item).strip()]
            if len(bullets) > expected:
                slides[index]["bullets"] = bullets[:expected]
            elif len(bullets) < expected:
                # An explicit count is what the user asked for, also with "shorten" (read as removing content): the
                # model writing 2 bullets for "keep exactly 3" is topped up from the slide's own earlier bullets.
                old = self.old_slides[index] if index < len(self.old_slides) else None
                if isinstance(old, dict):
                    slides[index]["bullets"] = complete_bullets_from_previous(bullets, old.get("bullets") or [], expected)

    # ---- 10. Slide cần làm lại ảnh --------------------------------------------------------------------------

    def mark_image_targets(self) -> None:
        """Ghi lời dặn riêng của từng slide cần làm lại ảnh (không dùng cả lời nhắn, tránh lẫn yêu cầu của slide khác)."""
        if not self.wants_image:
            return
        # Slide người dùng xin rõ bảng hay biểu đồ thì không làm ảnh: bộ lập kế hoạch hay kèm "làm lại ảnh" khi
        # lời nhắn nói "thêm biểu đồ", và ảnh từng ghi đè lên biểu đồ được xin.
        structured = {
            index for index, kind in self.visual_requests.items() if str(kind or "").strip().lower() in {"table", "chart"}
        }
        self.image_targets = [
            index for index in (self.targets or list(range(len(self.revised.get("slides") or []))))
            if index not in structured
        ]
        if not self.image_targets:
            self.wants_image = False
            return
        for index in self.image_targets:
            slides = self.revised.get("slides") or []
            if 0 <= index < len(slides) and isinstance(slides[index], dict):
                instruction = explicit_slide_instruction_from_prompt(self.prompt, index)
                slides[index]["_image_revision_instruction"] = instruction or self.prompt

    # ---- 11. Trau chuốt -------------------------------------------------------------------------------------

    async def polish(self) -> None:
        """Trau chuốt tiêu đề, ghi chú và mạch bài của phần vừa sửa; bài được dịch thì dịch cả bảng và biểu đồ."""
        language = getattr(self.extractor, "_slide_lang_hint", "auto") or "auto"
        # Bản dịch tại chỗ đã sát nghĩa: trau chuốt tiêu đề, ghi chú sẽ viết lại nó.
        if not self.wants_restructure and self.translated_in_place is None:
            self.revised = await improve_slide_titles_quality(self.extractor, self.revised, source_language=language)
            self.revised = await improve_speaker_notes_quality(self.extractor, self.revised, source_language=language)
        if self.wants_text and not self.wants_restructure:
            self.revised, technical_issues = validate_technical_content(self.revised)
            # Lượt mạch bài kể lại slide cho hợp cả bài: hợp với bài AI viết, không hợp với bài người dùng mang tới
            # (biến một danh sách chương thành slide khác) hay bản dịch (bỏ các ý nó cho là thừa).
            if not self.user_authored and not self.intent.language:
                self.revised = await improve_deck_coherence(
                    self.extractor, self.revised, task_id=self.task_id,
                    allowed_indices=self.targets or None, precomputed_issues=technical_issues,
                )
        if self.intent.language:
            await translate_visual_text(self.extractor, self.revised, self.intent.language)
            if not self._count_changes_allowed():
                # Dù các lượt trên làm gì, không slide nào ra khỏi bản dịch với ít ý hơn bản gốc.
                await restore_dropped_bullets(self.extractor, self.revised, self.old_slides, self.intent.language)

    # ---- 12. Soát kiến thức ---------------------------------------------------------------------------------

    async def review_facts(self) -> None:
        """Phần vừa viết được soát kiến thức như bài mới tạo. Không soát bài người dùng mang tới, bản dịch,
        hay bài làm từ tài liệu (tài liệu không có ở đây, số liệu từ nó không được "sửa" theo trí nhớ)."""
        from_document = any(isinstance(slide, dict) and slide.get("source_pages") for slide in self.old_slides)
        if self.user_authored or self.intent.language or from_document:
            return
        if self._count_changes_allowed():
            written = list(self.added)
        elif self.targets:
            written = list(self.targets)
        else:
            written = list(range(len(self.revised.get("slides") or [])))
        self.revised = await review_deck(self.extractor, self.revised, request=self.prompt or "", only_indices=written)

    # ---- 13. Khoá cấu trúc ----------------------------------------------------------------------------------

    def lock_structure(self) -> None:
        """Tiêu đề người dùng gõ là cuối cùng; gắn id slide ổn định và khoá số slide, thứ tự cho các bước sau."""
        for index, title in self.title_overrides.items():
            slides = self.revised.get("slides") or []
            if 0 <= index < len(slides) and isinstance(slides[index], dict):
                slides[index]["title"] = title
        self.revised = lock_presentation_mode(self.revised, self.existing_decision)
        # Sửa bài giữ nguyên bìa và slide kết của người dùng: không chạy lại bước bảo đảm bìa, slide kết của lúc tạo bài.
        self.revised = assign_stable_slide_ids(self.revised)
        self.signature = deck_structure_signature(self.revised)
        self.revised["_structure_locked"] = True
        self.revised["_structure_signature"] = list(self.signature)

    # ---- 14. Chọn hình --------------------------------------------------------------------------------------

    async def plan_visuals(self) -> None:
        """Chọn hình cho từng slide. Bản dịch và slide không được sửa giữ hình đang có; hình người dùng xin là cuối cùng."""
        slides = self.revised.get("slides") or []
        if self.translated_in_place is not None:
            self.visual_plan = {index: _visual_kind(slide) for index, slide in enumerate(slides) if isinstance(slide, dict)}
        else:
            self.visual_plan = await build_visual_plan(
                self.extractor, self.revised, self.prompt or "", want_images=self.want_images,
            )
        self.visual_requests = {index: kind for index, kind in self.intent.visuals.items() if index < len(slides)}
        for index in self.title_overrides:
            if index in self.visual_requests or index >= len(self.old_slides):
                continue
            old = self.old_slides[index] if isinstance(self.old_slides[index], dict) else {}
            self.visual_plan[index] = _visual_kind(old)
        if self.wants_restructure:
            self._keep_visuals_of_surviving_slides()
        for index, kind in self.visual_requests.items():
            self.visual_plan[index] = kind
            if kind == "table":
                self.forced_tables.add(index)
        if self.wants_image:
            for index in self.image_targets:
                self.visual_plan[index] = "image"
                slides = self.revised.get("slides") or []
                if 0 <= index < len(slides) and isinstance(slides[index], dict):
                    slides[index].pop("table", None)
                    slides[index].pop("chart", None)
                    slides[index]["layout"] = "text_image"

    def _keep_visuals_of_surviving_slides(self) -> None:
        """Thêm hay xoá slide: mỗi slide cũ còn lại giữ nguyên hình của nó (vị trí mới -> slide cũ đã lưu)."""
        surviving = [
            slide for index, slide in enumerate(self.old_slides)
            if index not in set(self.delete_targets) and isinstance(slide, dict)
        ]
        cursor = 0
        for index in range(len(self.revised.get("slides") or [])):
            if index in set(self.added):
                continue
            if cursor >= len(surviving):
                break
            old = surviving[cursor]
            cursor += 1
            if self._count_changes_allowed() and index not in self.visual_requests:
                self.untouched[index] = old
            self.visual_plan[index] = _visual_kind(old)

    # ---- 15. Bảng -------------------------------------------------------------------------------------------

    async def build_tables(self) -> None:
        """Dựng bảng theo kế hoạch hình; slide người dùng xin bảng thì AI sửa bảng cũ hoặc tạo bảng mới theo lời nhắn."""
        self.table_specs = await build_table_specs_for_slides(
            self.extractor, self.revised, task_id=self.task_id, should_stop=self.should_stop,
            raw_content=self.prompt or "", visual_plan=self.visual_plan,
        )
        for index in self.forced_tables:
            if 0 <= index < len(self.revised.get("slides") or []):
                await self._build_requested_table(index)

    async def _build_requested_table(self, index: int) -> None:
        """Bảng người dùng xin cho một slide: sửa bảng đang có (giữ cột, hàng cũ) hoặc tạo bảng mới từ lời nhắn."""
        old = self.old_slides[index] if index < len(self.old_slides) and isinstance(self.old_slides[index], dict) else {}
        old_table = old.get("table")
        slide = self.revised["slides"][index]
        # A slide being turned into a table has had its points cleared by now; the table is built from the points
        # it had (given none, the model wrote "No bullet text provided" or invented another subject).
        if not [b for b in (slide.get("bullets") or []) if str(b).strip()] and old.get("bullets"):
            slide = {**slide, "bullets": old.get("bullets"), "notes": slide.get("notes") or old.get("notes") or ""}
        if isinstance(old_table, dict):
            context = (
                "Revise the existing table according to the user request. Preserve every existing header and row "
                "unless the request explicitly changes or removes it. Return the complete final table, never only the delta.\n\n"
                f"Existing table JSON:\n{json.dumps(old_table, ensure_ascii=False)}\n\n"
                f"User request:\n{self.prompt}"
            )
            raw = await self.extractor.extract_table_spec({"slide": slide, "context": context})
        else:
            # Asked for a "comparison table", the model invented one about another subject (survey methods on a
            # climate-impacts slide). The table is built from what the slide itself says.
            context = (
                "Build a table for this slide as the user requests, from the slide's own content: its bullets and "
                "notes. Use the column headers and row criteria the request names; otherwise choose them so the "
                "slide's points fit as rows. Every cell states only what the slide says; never add a fact, figure or "
                "topic the slide does not contain. Return the complete table JSON, never leave cells empty.\n\n"
                f"User request:\n{self.prompt}"
            )
            raw = await self.extractor.create_table_spec({"slide": slide, "context": context})
        spec = normalize_table_spec(raw)
        complete = spec and all(
            isinstance(row, list) and len(row) == len(spec.get("headers") or []) and all(str(cell or "").strip() for cell in row)
            for row in (spec.get("rows") or [])
        )
        slide_text = " ".join([str(slide.get("title") or ""), *map(str, slide.get("bullets") or []),
                               str(slide.get("notes") or "")])
        if complete and not isinstance(old_table, dict) and not _table_spec_has_text_evidence(spec, slide_text):
            print(f"[revise-spec] requested table for slide {index + 1} not drawn from the slide: {json.dumps(spec, ensure_ascii=False)[:300]}")
            # Once more as extraction, which reads the table out of the slide's own points.
            spec = normalize_table_spec(await self.extractor.extract_table_spec({"slide": slide, "context": context}))
            complete = bool(spec) and all(
                isinstance(row, list) and len(row) == len(spec.get("headers") or []) and all(str(cell or "").strip() for cell in row)
                for row in (spec.get("rows") or [])
            ) and _table_spec_has_text_evidence(spec, slide_text)
            if not complete:
                print(f"[revise-spec] requested table for slide {index + 1} dropped: {json.dumps(spec, ensure_ascii=False)[:300]}")
        if complete:
            self.table_specs[index] = spec
        else:
            self.table_specs.pop(index, None)

    # ---- 16. Biểu đồ ----------------------------------------------------------------------------------------

    async def build_charts(self) -> None:
        """Dựng biểu đồ theo kế hoạch hình rồi gắn bảng, biểu đồ vào slide; slide xin thêm hình vẫn giữ chữ cũ."""
        self.chart_specs = await build_chart_specs_for_slides(
            self.extractor, self.revised, task_id=self.task_id, should_stop=self.should_stop,
            table_indices=set(self.table_specs), raw_content=self.prompt or "", visual_plan=self.visual_plan,
        )
        self.chart_type_requests = dict(self.intent.chart_types)
        apply_explicit_chart_type_targets(self.chart_specs, self.chart_type_requests)
        self._keep_text_when_adding_a_visual()
        slides = self.revised.get("slides") or []
        for index, spec in self.table_specs.items():
            if 0 <= index < len(slides) and isinstance(slides[index], dict):
                slides[index]["table"] = spec
        for index, spec in self.chart_specs.items():
            if 0 <= index < len(slides) and isinstance(slides[index], dict):
                slides[index]["chart"] = spec
        assert_deck_structure_locked(self.revised, self.signature)

    def _keep_text_when_adding_a_visual(self) -> None:
        """"Thêm bảng/biểu đồ vào slide N": slide giữ chữ cũ và có thêm hình, không bị viết lại thành slide về hình."""
        for index, keep in self.intent.keep_text.items():
            slides = self.revised.get("slides") or []
            if not keep or not (0 <= index < len(self.old_slides)) or index >= len(slides):
                continue
            if index not in self.table_specs and index not in (self.chart_specs or {}):
                continue
            old = self.old_slides[index] if isinstance(self.old_slides[index], dict) else {}
            if isinstance(old.get("table"), dict) or isinstance(old.get("chart"), dict):
                continue  # slide đã có hình: lời nhắn này thay hình đó
            kept = [bullet for bullet in (old.get("bullets") or []) if str(bullet).strip()][:3]
            if old.get("title") and kept:
                slides[index]["title"] = old["title"]
                slides[index]["bullets"] = kept

    # ---- 17. Ảnh --------------------------------------------------------------------------------------------

    async def make_images(self) -> None:
        """Làm lại ảnh khi lời nhắn xin; slide không làm được ảnh mới giữ ảnh cũ, các thay đổi chữ vẫn giữ."""
        self.image_paths = None
        if not (self.want_images and self.wants_image):
            return
        image_requests = [index for index, kind in self.visual_requests.items() if str(kind or "").strip().lower() == "image"]
        try:
            self.image_paths = await build_image_paths_for_slides(
                self.extractor, self.revised, self.task_id,
                chart_specs=self.chart_specs, table_specs=self.table_specs,
                image_limit=self.image_limit, should_stop=self.should_stop, plan=self.plan,
                target_indices=self.targets or None,
                force_target_indices=sorted(image_requests),
                force_instructions={index: explicit_slide_instruction_from_prompt(self.prompt, index) for index in image_requests},
                visual_plan=self.visual_plan,
            )
            if self.image_paths:
                self.changed_fields.append("image")
        except Exception as error:
            print(f"[revise-spec] image generation failed, continue without images: {error!r}")
            self.image_paths = None
        self._keep_old_images_where_new_ones_failed()

    def _keep_old_images_where_new_ones_failed(self) -> None:
        """Slide không làm được ảnh mới giữ lại ảnh cũ (không báo lỗi cả lần sửa)."""
        missing = [index for index in self.image_targets if index not in (self.image_paths or {})]
        if not missing:
            return
        print(f"[revise-spec] WARNING: image generation failed for slide(s) {', '.join(str(i + 1) for i in missing)}; "
              "keeping original image_url from previous spec.")
        slides = self.revised.get("slides") or []
        for index in missing:
            if not (0 <= index < len(slides)) or not isinstance(slides[index], dict):
                continue
            old = self.old_slides[index] if index < len(self.old_slides) and isinstance(self.old_slides[index], dict) else {}
            if old.get("image_url"):
                slides[index]["image_url"] = old["image_url"]
                self.image_paths = self.image_paths or {}
                self.image_paths[index] = old["image_url"]
        self.changed_fields.append("image_partial")

    # ---- 18. Đóng gói ---------------------------------------------------------------------------------------

    def package(self) -> Dict[str, Any]:
        """Đóng gói thành slide spec, soát lần cuối (slide không được sửa phải y như cũ), ghi phạm vi đã sửa."""
        assert_deck_structure_locked(self.revised, self.signature)
        payload = build_slide_spec_payload(
            task_id=self.task_id,
            structured_content=self.revised,
            chart_specs=specs_by_slide_id(self.revised, self.chart_specs),
            table_specs=specs_by_slide_id(self.revised, self.table_specs),
            image_paths=paths_by_slide_id(self.revised, self.image_paths),
            slide_theme=self.slide_theme,
        )
        payload = review_revised_spec_payload(
            payload,
            previous_structured_content=self.previous,
            revision_prompt=self.prompt,
            plan_targets=self.count_targets or self.targets,
            wants_deck_restructure=self.wants_restructure,
            forced_table_targets=self.forced_tables,
            chart_type_targets=self.chart_type_requests,
            wants_image_revision=self.wants_image,
            image_instruction_targets=self.image_targets if self.wants_image else [],
            untouched_slides=self.untouched,
            expected_bullet_count=self.intent.bullet_count,
        )
        mismatches = [
            issue for issue in (payload.get("post_review", {}).get("issues") or [])
            if isinstance(issue, dict) and issue.get("type") == "bullet_count_mismatch"
        ]
        if mismatches:
            # Fewer bullets than asked (the slide had too few to top up from) is still the revision the user
            # asked for; failing it threw the whole edit away. The count stays in post_review for the log.
            print(f"[revise-spec] WARNING: bullet count not met: {mismatches}")
        payload["revision_plan"] = self.revision_plan
        payload["revision_scope"] = "deck" if self.wants_restructure else (
            "slide" if self.targets else str(self.revision_plan.get("scope") or "deck")
        )
        payload["target_slide_indices"] = self.targets
        payload["changed_fields"] = sorted(set(self.changed_fields))
        return payload
