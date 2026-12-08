"""Job tạo bài: chạy một task "generate_slide_spec" từ đầu đến cuối.

`run_slide_spec` đọc như mục lục của cả quy trình; mỗi bước là một hàm của `GenerationJob`:
  1. write_deck          AI lập dàn ý rồi viết bài (content/extractor.py, deck/outline_first.py). Task chỉ lập dàn ý
                         để người dùng duyệt thì dừng ở đây (deck/outline_review.py).
  2. review_and_lock     Đối chiếu nguồn, AI soát lỗi, khoá số slide và thứ tự (deck/ground_and_lock.py).
  3. choose_visuals      AI chọn hình cho từng slide: không, ảnh, bảng hay biểu đồ (visuals/visual_plan.py).
  4. build_tables_and_charts   Dựng bảng và biểu đồ từ số liệu trong bài (visuals/tables.py, visuals/charts.py).
  5. make_images         Tạo ảnh minh hoạ (images/pipeline.py); ảnh lỗi thì slide giữ bố cục chữ.
  6. package             Đóng gói thành slide spec (deck/spec_payload.py).
Tiến độ đi theo chặng (tasks/progress.py); dàn ý rồi bản nháp được lưu làm bản xem trước cho giao diện.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from services.content.extractor import TaskCancelledError
from services.content.factory import new_task_extractor
from services.deck.finalize import assert_deck_structure_locked, paths_by_slide_id, specs_by_slide_id
from services.deck.ground_and_lock import ground_finalize_and_lock
from services.deck.outline_first import OutlineReady
from services.deck.outline_review import finish_outline_task
from services.deck.spec_payload import build_slide_spec_payload
from services.images import build_image_paths_for_slides
from services.quality.text_review import improve_slide_text_quality
from services.quality.title_case import sentence_case_deck_titles
from services.revision.rules import apply_explicit_chart_type_targets, explicit_slide_instruction_from_prompt
from services.source.plan_limits import form_wants_slide_images, plan_slide_maximum, resolve_plan_image_limit
from services.tasks.progress import StageProgress
from services.tasks.queue import RedisQueue, exc_to_error_message
from services.visuals.charts import build_chart_specs_for_slides
from services.visuals.tables import build_table_specs_for_slides
from services.visuals.visual_plan import build_visual_plan, requested_visuals

Deck = Dict[str, Any]


async def run_slide_spec(queue: RedisQueue, task_id: str, task_data: Dict[str, Any]) -> None:
    """Chạy trọn một task tạo bài và ghi kết quả (completed, cancelled hoặc error) vào hàng đợi."""
    job = GenerationJob(queue, GenerationRequest.from_task(task_id, task_data))
    try:
        await queue.update_task_status(task_id, "processing", progress=10)
        deck = await job.write_deck()
        if deck is None or await job.cancelled():
            return                                    # chỉ lập dàn ý để duyệt, hoặc người dùng đã huỷ
        deck, signature = await job.review_and_lock(deck)
        visuals = await job.choose_visuals(deck)
        await job.build_tables_and_charts(deck, visuals, signature)
        image_paths = await job.make_images(deck, visuals)
        if await job.cancelled():
            return
        result = await job.package(deck, visuals, image_paths, signature)
        await queue.update_task_status(task_id, "completed", progress=100, result=result)
        print(f"[worker] Task {task_id}: JSON Spec done")
    except TaskCancelledError:
        await queue.update_task_status(task_id, "cancelled", progress=0, result={"message": "Task cancelled by user"})
    except Exception as error:
        print(f"[worker] Task {task_id} error: {error}")
        await queue.update_task_status(task_id, "error", progress=0, result={"error": exc_to_error_message(error)})


@dataclass
class GenerationRequest:
    """Dữ liệu của một task tạo bài, đọc một lần từ `task_data` do route /api/generate-slide-spec dựng."""

    task_id: str
    plan: str
    target_slides: Optional[int]      # None: để AI tự chọn số slide
    image_limit: int
    want_images: bool
    raw_content: str                  # lời nhắn, hoặc văn bản của file tải lên
    user_instruction: Optional[str]   # lời dặn thêm khi có file
    source_is_document: bool
    source_file_path: Optional[str]   # file PDF gốc, để lấy hình có sẵn làm ảnh minh hoạ
    slide_count_notice: Optional[str]
    slide_theme: Optional[str]
    mode: str                         # "lecture", "presentation" hoặc "" (AI tự đoán)
    outline_only: bool
    approved_outline: Optional[Dict[str, Any]]

    @classmethod
    def from_task(cls, task_id: str, data: Dict[str, Any]) -> "GenerationRequest":
        """Đọc và chuẩn hoá dữ liệu task; gói FREE không ghi số slide thì dùng số slide tối đa của gói."""
        plan = (data.get("plan") or "pro").strip().lower()
        try:
            requested = int(data.get("slide_count")) if data.get("slide_count") is not None else None
        except (TypeError, ValueError):
            requested = None
        target = requested if requested and requested > 0 else (plan_slide_maximum("free") if plan == "free" else None)
        return cls(
            task_id=task_id,
            plan=plan,
            target_slides=target,
            image_limit=resolve_plan_image_limit(plan, target, data.get("image_limit")),
            want_images=form_wants_slide_images(data.get("generate_images", True)),
            raw_content=data.get("raw_content") or "",
            user_instruction=data.get("user_instruction"),
            source_is_document=bool(data.get("source_is_document")),
            source_file_path=data.get("source_file_path"),
            slide_count_notice=data.get("slide_count_notice"),
            slide_theme=data.get("slide_theme"),
            mode=str(data.get("mode") or ""),
            outline_only=bool(data.get("outline_only")),
            approved_outline=data.get("approved_outline"),
        )

    @property
    def instruction_text(self) -> str:
        """Lời nhắn của người dùng (khi có file thì là lời dặn thêm, không có thì là chính nội dung)."""
        return str(self.user_instruction or self.raw_content or "")

    @property
    def deck_size(self) -> int:
        """Số slide ước tính, để chia thanh tiến độ: theo dàn ý đã duyệt, số slide yêu cầu, hoặc 10."""
        plan = (self.approved_outline or {}).get("plan") if isinstance(self.approved_outline, dict) else None
        return len((plan or {}).get("outline") or []) or self.target_slides or 10


@dataclass
class Visuals:
    """Hình đã chọn cho từng slide (theo vị trí slide): kế hoạch hình, bảng, biểu đồ và các slide sẽ có ảnh."""

    plan: Dict[int, str]
    image_slides: Set[int]
    requested_images: Set[int]
    requested_chart_types: Dict[int, str]
    tables: Dict[int, Any] = field(default_factory=dict)
    charts: Dict[int, Any] = field(default_factory=dict)


class GenerationJob:
    """Các bước của một task tạo bài; dùng chung một ContentExtractor riêng và một thanh tiến độ."""

    def __init__(self, queue: RedisQueue, request: GenerationRequest):
        """Dựng một ContentExtractor riêng cho task và cấu hình nó theo yêu cầu (chế độ, chỉ lập dàn ý, dàn ý đã duyệt)."""
        self.queue = queue
        self.request = request
        self.progress = StageProgress(self._write_progress)
        self.progress.shown = 10
        self.extractor = new_task_extractor(request.task_id)
        self.extractor._chosen_mode = request.mode
        self.extractor._outline_only = request.outline_only     # dừng sau khi lập dàn ý để người dùng duyệt
        self.extractor._approved_outline = request.approved_outline
        self.extractor._on_llm_call = self.progress.call_done   # mỗi lời gọi AI đẩy thanh tiến độ lên một chút
        self.extractor._report_preview = self._save_preview

    async def cancelled(self) -> bool:
        """Người dùng đã bấm huỷ task này chưa."""
        return await self.queue.is_task_cancelled(self.request.task_id)

    async def _write_progress(self, value: int, result: Optional[Dict[str, Any]] = None) -> None:
        """Ghi phần trăm tiến độ (và kết quả tạm nếu có) vào trạng thái của task."""
        await self.queue.update_task_status(self.request.task_id, "processing", progress=value, result=result)

    async def _save_preview(self, preview: Dict[str, Any]) -> None:
        """Lưu dàn ý rồi bản nháp để giao diện hiện mờ trong lúc chờ bản cuối."""
        await self.queue.save_preview(self.request.task_id, preview)
        # Dàn ý là một mốc cố định của chặng viết bài, bản nháp thì gần cuối chặng đó.
        await self.progress.floor(30 if preview.get("stage") == "outline" else 52)

    # ---- 1. Viết bài ----------------------------------------------------------------------------------------

    async def write_deck(self) -> Optional[Deck]:
        """AI lập dàn ý rồi viết bài. Trả None khi task chỉ lập dàn ý để người dùng duyệt (dàn ý đã được lưu)."""
        request = self.request
        if request.outline_only:
            await self.progress.stage(15, 95, 3)
        else:
            await self.progress.stage(15, 60, 3 * request.deck_size)

        async def on_chunk(done: int, total: int) -> None:
            """Báo tiến độ (từ 20 đến 55%) mỗi khi xong một phần của tài liệu dài."""
            if total > 0:
                await self.progress.set(20 + int(35 * done / total), result={"chunks": {"done": done, "total": total}})

        try:
            deck = await self.extractor.extract_and_structure(
                request.raw_content,
                progress_cb=on_chunk,
                should_stop=self.cancelled,
                target_slides_override=request.target_slides,
                force_exact_slide_count=request.target_slides is not None,
                user_instruction=request.user_instruction,
                source_is_document=request.source_is_document,
            )
        except OutlineReady as ready:
            await finish_outline_task(self.queue, request.task_id, ready)
            return None
        if not deck.get("_outline_locked"):
            # Nguồn đã viết sẵn từng slide ("Slide 1: ..."): không qua dàn ý nên trau chuốt chữ và chỉnh số slide ở đây.
            deck = await self._polish_explicit_slides(deck)
        return deck

    async def _polish_explicit_slides(self, deck: Deck) -> Deck:
        """Trau chuốt chữ của bài người dùng đã chia sẵn từng slide, rồi chỉnh đúng số slide được yêu cầu."""
        raw = self.request.raw_content
        deck = await improve_slide_text_quality(
            self.extractor,
            deck,
            task_id=self.request.task_id,
            max_refines=8,
            source_language=(
                self.extractor._detect_output_language_hint(raw) if raw
                else getattr(self.extractor, "_slide_lang_hint", "auto")
            ),
        )
        if self.request.target_slides:
            deck = await self.extractor._force_slide_count_exact(deck, int(self.request.target_slides))
        return deck

    # ---- 2. Soát và khoá bài --------------------------------------------------------------------------------

    async def review_and_lock(self, deck: Deck):
        """Bám nguồn, các lượt soát lỗi, rồi khoá số slide và thứ tự; trả bài cùng chữ ký khoá."""
        request = self.request
        await self.progress.stage(60, 72 if request.want_images else 90, 1.5 * request.deck_size)
        deck, signature = await ground_finalize_and_lock(
            self.extractor,
            deck,
            raw_content=request.raw_content,
            user_instruction=request.instruction_text,
            task_id=request.task_id,
            plan=request.plan,
            target_slides=request.target_slides,
        )
        if request.slide_count_notice:
            deck["_slide_count_notice"] = request.slide_count_notice
        return deck, signature

    # ---- 3. Chọn hình ---------------------------------------------------------------------------------------

    def _visual_context(self) -> str:
        """Lời nhắn và nguồn, đưa cho các bước chọn và dựng hình."""
        parts = [
            f"USER REQUEST:\n{self.request.instruction_text}" if self.request.instruction_text else "",
            f"SOURCE CONTENT:\n{self.request.raw_content}" if self.request.raw_content else "",
        ]
        return "\n\n".join(part for part in parts if part)

    async def choose_visuals(self, deck: Deck) -> Visuals:
        """AI chọn cho mỗi slide: không có hình, ảnh, bảng hay biểu đồ; ghi nhận hình người dùng yêu cầu rõ."""
        plan = await build_visual_plan(self.extractor, deck, self._visual_context(), want_images=self.request.want_images)
        requested_images, requested_chart_types = requested_visuals(deck, plan)
        image_slides = {int(index) for index, kind in (plan or {}).items() if str(kind or "").strip().lower() == "image"}
        if not image_slides:
            # AI không chọn ảnh cho slide nào: slide có bố cục ảnh hoặc đã có ảnh vẫn được làm ảnh.
            image_slides = {
                index for index, slide in enumerate(deck.get("slides") or [])
                if isinstance(slide, dict)
                and ("image" in str(slide.get("layout") or "").lower() or slide.get("image_url"))
            }
        return Visuals(plan, image_slides, set(requested_images), requested_chart_types)

    # ---- 4. Bảng và biểu đồ ---------------------------------------------------------------------------------

    async def build_tables_and_charts(self, deck: Deck, visuals: Visuals, signature) -> None:
        """Dựng bảng rồi biểu đồ từ số liệu trong bài và gắn vào slide; bìa và slide kết không có hình."""
        context = self._visual_context()
        visuals.tables = await build_table_specs_for_slides(
            self.extractor, deck, task_id=self.request.task_id, should_stop=self.cancelled,
            raw_content=context, visual_plan=visuals.plan,
        )
        visuals.charts = await build_chart_specs_for_slides(
            self.extractor, deck, task_id=self.request.task_id, should_stop=self.cancelled,
            table_indices=set(visuals.tables), raw_content=context, visual_plan=visuals.plan,
            values_from_source=True,
        )
        apply_explicit_chart_type_targets(visuals.charts, visuals.requested_chart_types)
        _attach_visuals_to_slides(deck, visuals)
        assert_deck_structure_locked(deck, signature)
        _clear_cover_and_closing(deck, visuals)

    # ---- 5. Ảnh minh hoạ ------------------------------------------------------------------------------------

    async def make_images(self, deck: Deck, visuals: Visuals) -> Optional[Dict[int, Any]]:
        """Tạo ảnh cho các slide được chọn. Lỗi ảnh không làm hỏng bài: slide không có ảnh thì về bố cục chữ."""
        image_paths = None
        if self.request.want_images:
            image_paths = await self._generate_images(deck, visuals)
        _drop_empty_image_frames(deck, visuals, image_paths)
        return image_paths

    async def _generate_images(self, deck: Deck, visuals: Visuals) -> Optional[Dict[int, Any]]:
        """Gọi quy trình ảnh (hình trong tài liệu, rồi FLUX, Imagen, cuối cùng ảnh kho); tiến độ chạy từ 72 đến 90%."""
        self.progress.stop()                                  # chặng ảnh báo theo số ảnh, không theo lời gọi AI
        await self.progress.set(72, result={"images": {"done": 0, "total": 0}})

        async def on_image(done: int, total: int) -> None:
            """Cập nhật tiến độ theo số ảnh đã làm xong: chặng từ 72% tới 90%."""
            await self.progress.set(72 + int(18 * done / total) if total > 0 else 72,
                                    result={"images": {"done": done, "total": total}})

        request = self.request
        try:
            return await build_image_paths_for_slides(
                self.extractor, deck, request.task_id,
                chart_specs=visuals.charts, table_specs=visuals.tables,
                image_limit=request.image_limit,
                should_stop=self.cancelled,
                progress_cb=on_image,
                plan=request.plan,
                target_indices=sorted(visuals.image_slides) or None,
                force_target_indices=sorted(visuals.requested_images),
                force_instructions={
                    index: explicit_slide_instruction_from_prompt(request.instruction_text, index)
                    for index in visuals.requested_images
                },
                visual_plan=visuals.plan,
                source_file_path=request.source_file_path,
            )
        except Exception as error:
            print(f"[worker:spec] image generation failed: {error!r}")
            return None

    # ---- 6. Đóng gói ----------------------------------------------------------------------------------------

    async def package(self, deck: Deck, visuals: Visuals, image_paths, signature) -> Dict[str, Any]:
        """Kiểm tra khoá lần cuối, viết hoa tiêu đề kiểu tiếng Việt, rồi đóng gói thành slide spec cho front-end."""
        assert_deck_structure_locked(deck, signature)
        self.progress.stop()
        await self.progress.set(92)
        sentence_case_deck_titles(deck)        # mọi lượt trước có thể đã viết hoa tiêu đề kiểu tiếng Anh
        return build_slide_spec_payload(
            task_id=self.request.task_id,
            structured_content=deck,
            chart_specs=specs_by_slide_id(deck, visuals.charts),
            table_specs=specs_by_slide_id(deck, visuals.tables),
            image_paths=paths_by_slide_id(deck, image_paths),
            slide_theme=self.request.slide_theme,
        )


# ---- Các bước nhỏ không gọi AI -------------------------------------------------------------------------------

def _slide_at(deck: Deck, index: int) -> Optional[Dict[str, Any]]:
    """Slide ở vị trí `index`, hoặc None nếu không có."""
    slides: List[Any] = deck.get("slides") or []
    return slides[index] if 0 <= index < len(slides) and isinstance(slides[index], dict) else None


def _attach_visuals_to_slides(deck: Deck, visuals: Visuals) -> None:
    """Gắn bảng, biểu đồ vào slide và đặt bố cục tương ứng; slide được chọn làm ảnh thì bỏ bảng, biểu đồ."""
    for index in visuals.image_slides:
        visuals.tables.pop(index, None)
        visuals.charts.pop(index, None)
        slide = _slide_at(deck, index)
        if slide is not None:
            slide.pop("table", None)
            slide.pop("chart", None)
            slide["layout"] = "text_image"
    for index, spec in visuals.tables.items():
        slide = _slide_at(deck, index)
        if slide is not None:
            slide.update(table=spec, layout="text_table")
            slide.pop("chart", None)
    for index, spec in visuals.charts.items():
        slide = _slide_at(deck, index)
        if slide is not None:
            slide.update(chart=spec, layout="text_chart")
            slide.pop("table", None)


def _clear_cover_and_closing(deck: Deck, visuals: Visuals) -> None:
    """Trang bìa và slide kết không có ảnh, bảng hay biểu đồ."""
    last = len(deck.get("slides") or []) - 1
    for index in {0, last}:
        if index < 0:
            continue
        visuals.plan[index] = "none"
        visuals.image_slides.discard(index)
        visuals.tables.pop(index, None)
        visuals.charts.pop(index, None)


def _drop_empty_image_frames(deck: Deck, visuals: Visuals, image_paths: Optional[Dict[int, Any]]) -> None:
    """Slide được chọn làm ảnh mà không có ảnh (lỗi hoặc trùng) trở lại bố cục chữ, để giao diện không có khung trống."""
    for index in visuals.image_slides - set((image_paths or {}).keys()):
        slide = _slide_at(deck, index)
        if slide is None:
            continue
        if not slide.get("image_url") and str(slide.get("layout") or "").strip().lower() == "text_image":
            slide["layout"] = "text_only"
        visuals.plan[index] = "none"
