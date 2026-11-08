"""Job tạo bài: chạy một task "generate_slide_spec" từ đầu đến cuối.

Các bước, theo đúng thứ tự:
  1. ContentExtractor đọc nguồn, AI lập dàn ý rồi viết slide (content/extractor.py, deck/outline_first.py).
     Task chỉ lập dàn ý để người dùng duyệt thì dừng ở đây (deck/outline_review.py).
  2. Đối chiếu nguồn, AI soát lỗi, khoá số slide và thứ tự (deck/ground_and_lock.py).
  3. AI chọn hình cho từng slide: không, ảnh, bảng hay biểu đồ (visuals/visual_plan.py).
  4. Dựng bảng và biểu đồ (visuals/tables.py, visuals/charts.py).
  5. Tạo ảnh minh hoạ (images/pipeline.py); ảnh lỗi thì bỏ qua ảnh, không làm hỏng cả bài.
  6. Đóng gói thành slide spec (deck/spec_payload.py) và ghi kết quả.
Tiến độ đi theo chặng (tasks/progress.py); dàn ý rồi bản nháp được lưu làm bản xem trước cho giao diện.
"""
from typing import Any, Dict, Optional

from services.content.extractor import TaskCancelledError
from services.content.factory import new_task_extractor
from services.tasks.queue import RedisQueue, exc_to_error_message
from services.deck.finalize import assert_deck_structure_locked
from services.deck.finalize import paths_by_slide_id, specs_by_slide_id
from services.deck.ground_and_lock import ground_finalize_and_lock
from services.deck.outline_first import OutlineReady
from services.deck.outline_review import finish_outline_task
from services.images import build_image_paths_for_slides
from services.quality.text_review import improve_slide_text_quality
from services.quality.title_case import sentence_case_deck_titles
from services.tasks.progress import StageProgress
from services.visuals.charts import build_chart_specs_for_slides
from services.visuals.tables import build_table_specs_for_slides
from services.visuals.visual_plan import build_visual_plan, requested_visuals
from config import FREE_SLIDE_LIMIT
from services.deck.spec_payload import build_slide_spec_payload
from services.revision.rules import apply_explicit_chart_type_targets as _apply_explicit_chart_type_targets
from services.revision.rules import explicit_slide_instruction_from_prompt as _explicit_slide_instruction_from_prompt
from services.source.plan_limits import form_wants_slide_images, resolve_plan_image_limit



async def run_slide_spec(queue: RedisQueue, task_id: str, task_data: Dict[str, Any]):
    """Xử lý tạo slide spec trong Redis worker."""

    try:
        await queue.update_task_status(task_id, "processing", progress=10)

        plan_norm = (task_data.get("plan") or "pro").strip().lower()
        free_mode = plan_norm == "free"

        slide_count_raw = task_data.get("slide_count")
        slide_count_int = None
        if slide_count_raw is not None:
            try:
                slide_count_int = int(slide_count_raw)
            except Exception:
                slide_count_int = None

        target_slides_override = (
            slide_count_int if (slide_count_int and slide_count_int > 0)
            else (FREE_SLIDE_LIMIT if free_mode else None)
        )
        force_exact_slide_count = target_slides_override is not None
        resolved_image_limit = resolve_plan_image_limit(
            plan_norm,
            target_slides_override,
            task_data.get("image_limit"),
        )

        async def should_stop() -> bool:
            """Cho biết task đã bị huỷ chưa."""
            return await queue.is_task_cancelled(task_id)

        content_extractor = new_task_extractor(task_id)
        # A quick draft skips the pre-written source document and the speaker-notes review.
        content_extractor._fast_draft = bool(task_data.get("fast"))
        content_extractor._chosen_mode = str(task_data.get("mode") or "")
        # Duyệt dàn ý (deck/outline_review.py): dừng sau khi lập dàn ý, hoặc viết theo dàn ý đã duyệt.
        content_extractor._outline_only = bool(task_data.get("outline_only"))
        content_extractor._approved_outline = task_data.get("approved_outline")

        async def write_progress(value: int, result: Optional[Dict[str, Any]] = None) -> None:
            await queue.update_task_status(task_id, "processing", progress=value, result=result)

        progress = StageProgress(write_progress)
        progress.shown = 10
        # Every AI call moves the bar a little within the current stage (services/tasks/progress.py).
        content_extractor._on_llm_call = progress.call_done

        async def report_preview(preview: Dict[str, Any]) -> None:
            """Lưu dàn ý rồi bản nháp để giao diện hiện mờ trong lúc chờ bản cuối."""
            await queue.save_preview(task_id, preview)
            # The outline is a fixed point of the writing stage, the draft is near its end.
            await progress.floor(30 if preview.get("stage") == "outline" else 52)

        content_extractor._report_preview = report_preview
        structured_content = task_data.get("content")
        raw_content = task_data.get("raw_content") or ""
        instruction_text = str(task_data.get("user_instruction") or raw_content or "")

        # Stage one: plan the outline and write the deck (most of the time). Planning only the outline for
        # review is a few calls and the whole task; writing from an approved outline skips the planning.
        approved_plan = (content_extractor._approved_outline or {}).get("plan") if isinstance(
            content_extractor._approved_outline, dict) else None
        deck_size = len((approved_plan or {}).get("outline") or []) or target_slides_override or 10
        want_img = form_wants_slide_images(task_data.get("generate_images"))
        if content_extractor._outline_only:
            await progress.stage(15, 95, 3)
        else:
            await progress.stage(15, 60, 3 * deck_size)

        if structured_content:
            # Nếu đã có content structured sẵn
            if force_exact_slide_count and target_slides_override and isinstance(structured_content, dict):
                structured_content = await content_extractor._force_slide_count_exact(structured_content, int(target_slides_override))
            structured_content = await improve_slide_text_quality(
                content_extractor,
                structured_content,
                task_id=task_id,
                max_refines=8,
                source_language=getattr(content_extractor, "_slide_lang_hint", "auto"),
            )
            if force_exact_slide_count and target_slides_override and isinstance(structured_content, dict):
                structured_content = await content_extractor._force_slide_count_exact(
                    structured_content, int(target_slides_override)
                )
        else:
            async def on_chunk(done: int, total: int):
                """Báo tiến độ (từ 20 đến 55%) mỗi khi xong một phần của tài liệu dài."""
                if total <= 0:
                    return
                await progress.set(20 + int(35 * done / total), result={"chunks": {"done": done, "total": total}})

            try:
                structured_content = await content_extractor.extract_and_structure(
                    raw_content,
                    progress_cb=on_chunk,
                    should_stop=should_stop,
                    target_slides_override=target_slides_override,
                    force_exact_slide_count=force_exact_slide_count,
                    user_instruction=task_data.get("user_instruction"),
                    source_is_document=bool(task_data.get("source_is_document")),
                )
            except OutlineReady as ready:
                # The user reviews the outline before any slide is written.
                await finish_outline_task(queue, task_id, ready)
                return

            if not structured_content.get("_outline_locked"):
                structured_content = await improve_slide_text_quality(
                    content_extractor,
                    structured_content,
                    task_id=task_id,
                    max_refines=8,
                    source_language=(
                        content_extractor._detect_output_language_hint(raw_content or "")
                        if raw_content
                        else getattr(content_extractor, "_slide_lang_hint", "auto")
                    ),
                )
            if (not structured_content.get("_outline_locked") and force_exact_slide_count
                    and target_slides_override and isinstance(structured_content, dict)):
                structured_content = await content_extractor._force_slide_count_exact(
                    structured_content, int(target_slides_override)
                )

        if await queue.is_task_cancelled(task_id):
            return

        # Stage two: grounding, review and the last fixes, then tables and charts.
        await progress.stage(60, 72 if want_img else 90, 1.5 * deck_size)

        structured_content, locked_signature = await ground_finalize_and_lock(
            content_extractor,
            structured_content,
            raw_content=raw_content or "",
            user_instruction=instruction_text,
            task_id=task_id,
            plan=plan_norm,
            target_slides=target_slides_override,
        )
        slide_count_notice = task_data.get("slide_count_notice")
        if slide_count_notice and isinstance(structured_content, dict):
            structured_content["_slide_count_notice"] = slide_count_notice

        visual_context = "\n\n".join(
            part
            for part in (
                f"USER REQUEST:\n{instruction_text}" if instruction_text else "",
                f"SOURCE CONTENT:\n{raw_content}" if raw_content else "",
            )
            if part
        )
        visual_plan = await build_visual_plan(
            content_extractor,
            structured_content,
            visual_context,
            want_images=form_wants_slide_images(task_data.get("generate_images")),
        )
        # The visual planner (AI) read the request: what the user asked for on a given slide is marked there.
        requested_images, requested_chart_types = requested_visuals(structured_content, visual_plan)
        image_target_indices = {
            int(idx)
            for idx, visual in (visual_plan or {}).items()
            if str(visual or "").strip().lower() == "image"
        }
        if not image_target_indices:
            for idx, slide in enumerate(structured_content.get("slides") or []):
                if not isinstance(slide, dict):
                    continue
                layout = str(slide.get("layout") or "").strip().lower()
                if "image" in layout or slide.get("image_url"):
                    image_target_indices.add(idx)
        if image_target_indices:
            print(f"[worker:spec] forced image target slide(s): {sorted(image_target_indices)}")

        table_specs = await build_table_specs_for_slides(
            content_extractor, structured_content,
            task_id=task_id, should_stop=should_stop,
            raw_content=visual_context,
            visual_plan=visual_plan,
        )
        chart_specs = await build_chart_specs_for_slides(
            content_extractor, structured_content,
            task_id=task_id, should_stop=should_stop,
            table_indices=set(table_specs.keys()),
            raw_content=visual_context,
            visual_plan=visual_plan,
        )
        _apply_explicit_chart_type_targets(chart_specs, requested_chart_types)
        for idx in image_target_indices:
            table_specs.pop(idx, None)
            chart_specs.pop(idx, None)
            slides = structured_content.get("slides") or []
            if 0 <= idx < len(slides) and isinstance(slides[idx], dict):
                slides[idx].pop("table", None)
                slides[idx].pop("chart", None)
                slides[idx]["layout"] = "text_image"

        note_slides = structured_content.get("slides") or []
        for idx, spec in table_specs.items():
            if 0 <= idx < len(note_slides) and isinstance(note_slides[idx], dict):
                note_slides[idx]["table"] = spec
                note_slides[idx].pop("chart", None)
                note_slides[idx]["layout"] = "text_table"
        for idx, spec in chart_specs.items():
            if 0 <= idx < len(note_slides) and isinstance(note_slides[idx], dict):
                note_slides[idx]["chart"] = spec
                note_slides[idx].pop("table", None)
                note_slides[idx]["layout"] = "text_chart"
        assert_deck_structure_locked(structured_content, locked_signature)

        # ── Image generation (tuỳ chọn) ───────────────────────────
        boundary_indices = {0, len(structured_content.get("slides") or []) - 1}
        for boundary_idx in boundary_indices:
            if boundary_idx < 0:
                continue
            visual_plan[boundary_idx] = "none"
            image_target_indices.discard(boundary_idx)
            table_specs.pop(boundary_idx, None)
            chart_specs.pop(boundary_idx, None)

        image_paths = None
        if want_img:
            # Stage three: pictures report their own count, not AI calls.
            progress.stop()
            await progress.set(72, result={"images": {"done": 0, "total": 0}})

            async def on_image_progress(done: int, total: int):
                """Báo tiến độ tạo ảnh (từ 72 đến 90%)."""
                await progress.set(72 + int(18 * done / total) if total > 0 else 72,
                                   result={"images": {"done": done, "total": total}})

            try:
                image_paths = await build_image_paths_for_slides(
                    content_extractor, structured_content, task_id,
                    chart_specs=chart_specs, table_specs=table_specs,
                    image_limit=resolved_image_limit,
                    should_stop=should_stop,
                    progress_cb=on_image_progress,
                    plan=plan_norm,
                    target_indices=sorted(image_target_indices) or None,
                    force_target_indices=sorted(requested_images),
                    force_instructions={
                        idx: _explicit_slide_instruction_from_prompt(instruction_text, idx)
                        for idx in requested_images
                    },
                    visual_plan=visual_plan,
                    source_file_path=task_data.get("source_file_path"),
                )
            except Exception as image_error:
                print(
                    f"[worker:spec] image generation failed: {image_error!r}"
                )
                image_paths = None

        if await queue.is_task_cancelled(task_id):
            return

        # Failed or duplicate image candidates must not leave an empty
        # image frame in the FE. Keep the complete text and fall back to a
        # valid text composition; explicit user revisions can try again.
        resolved_image_indices = set((image_paths or {}).keys())
        for idx in image_target_indices - resolved_image_indices:
            slides = structured_content.get("slides") or []
            if not (0 <= idx < len(slides) and isinstance(slides[idx], dict)):
                continue
            slide = slides[idx]
            if not slide.get("image_url") and str(slide.get("layout") or "").strip().lower() == "text_image":
                slide["layout"] = "text_only"
            visual_plan[idx] = "none"

        # ── Build Spec Payload ────────────────────────────────────
        assert_deck_structure_locked(structured_content, locked_signature)
        progress.stop()
        await progress.set(92)

        # Last word on capitals: every pass above may have written a title the English way.
        sentence_case_deck_titles(structured_content)
        spec_payload = build_slide_spec_payload(
            task_id=task_id,
            structured_content=structured_content,
            chart_specs=specs_by_slide_id(structured_content, chart_specs),
            table_specs=specs_by_slide_id(structured_content, table_specs),
            image_paths=paths_by_slide_id(structured_content, image_paths),
            slide_theme=task_data.get("slide_theme")
        )

        await queue.update_task_status(
            task_id, "completed", progress=100,
            result=spec_payload,
        )
        print(f"[worker] Task {task_id}: JSON Spec done")

    except TaskCancelledError:
        await queue.update_task_status(
            task_id, "cancelled", progress=0,
            result={"message": "Task cancelled by user"},
        )
    except Exception as e:
        print(f"[worker] Task {task_id} error: {e}")
        await queue.update_task_status(
            task_id, "error", progress=0,
            result={"error": exc_to_error_message(e)},
        )
