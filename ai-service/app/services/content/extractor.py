"""Trích xuất và cấu trúc hóa nội dung sử dụng LLM

ContentExtractor orchestrates the full slide generation pipeline by
composing specialised mixins:
  - ChunkingMixin        → services.content.chunking
  - InputProcessingMixin → services.content.input_processing
  - LLMClientMixin       → services.llm.client
  - SlideNormalizerMixin → services.content.slide_normalizer
  - SlidePipelineMixin   → services.content.slide_pipeline
  - ImageExtractionMixin → services.content.image_extraction
"""
import asyncio
import copy
from typing import Dict, List, Any, Optional, Callable, Awaitable
import re
# pyrefly: ignore [missing-import]

from services.content.chunking import ChunkingMixin
from services.content.errors import TaskCancelledError
from services.content.prompts import (
    BULLETS_JSON_SCHEMA,
    BULLET_JSON_SCHEMA,
    EXPANDED_TEXT_JSON_SCHEMA,
    SECTIONS_JSON_SCHEMA,
    SLIDE_DECK_JSON_SCHEMA,
)
from services.llm.json_utils import (
    parse_json_response as _parse_json_response_util,
)
from services.content.input_processing import InputProcessingMixin
from services.llm.client import LLMClientMixin, _primary_host_completion, primary_host_ready
from services.content.slide_normalizer import SlideNormalizerMixin
from services.content.slide_pipeline import SlidePipelineMixin
from services.deck.lecture_mode import (
    build_source_page_index,
    enrich_lecture_deck,
    excerpt_across_document,
    excerpt_from_source_pages,
    has_explicit_structural_scope,
    has_source_pages,
    select_relevant_source_excerpt,
    with_section_markers,
    without_section_markers,
)
from services.content.image_extraction import ImageExtractionMixin
from services.deck.presentation_mode import classify_presentation_mode, lock_presentation_mode
from services.source.retrieval import retrieve_source_pages
from services.deck.outline_first import OutlineReady, generate_outline_first_deck
from services.llm.telemetry import infer_call_purpose
from services.deck.generation_context import GenerationContext, GenerationMode, bind_legacy_extractor_state
from services.deck.writing_style import style_rule


from config import (
    LLM_NUM_CTX,
    LLM_REPEAT_PENALTY,
    LLM_CHUNK_THRESHOLD,
    VLLM_TIMEOUT_SEC,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    SOURCE_RETRIEVAL_ENABLED,
    SOURCE_EMBEDDING_ENABLED,
    SOURCE_EMBEDDING_MODEL,
    SOURCE_RETRIEVAL_MIN_CONFIDENCE,
    SOURCE_RETRIEVAL_MAX_PAGES,
    VLLM_USE_GUIDED_JSON,
)

_DECK_LANG_RULE = (
    "LANGUAGE: Match the source: English input → English slides; Vietnamese → Vietnamese. "
    "If mixed, use the dominant language. Do not translate the whole deck to another language.\n"
)

# Ký tự có dấu tiếng Việt (heuristic đoán input).
_VN_DIACRITIC_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđĐ]"
)


_VN_DIACRITIC_SAFE_RE = re.compile(
    "["
    "\u00e0\u00e1\u1ea3\u00e3\u1ea1"
    "\u0103\u1eb1\u1eaf\u1eb3\u1eb5\u1eb7"
    "\u00e2\u1ea7\u1ea5\u1ea9\u1eab\u1ead"
    "\u00e8\u00e9\u1ebb\u1ebd\u1eb9"
    "\u00ea\u1ec1\u1ebf\u1ec3\u1ec5\u1ec7"
    "\u00ec\u00ed\u1ec9\u0129\u1ecb"
    "\u00f2\u00f3\u1ecf\u00f5\u1ecd"
    "\u00f4\u1ed3\u1ed1\u1ed5\u1ed7\u1ed9"
    "\u01a1\u1edd\u1edb\u1edf\u1ee1\u1ee3"
    "\u00f9\u00fa\u1ee7\u0169\u1ee5"
    "\u01b0\u1eeb\u1ee9\u1eed\u1eef\u1ef1"
    "\u1ef3\u00fd\u1ef7\u1ef9\u1ef5"
    "\u0111\u0110"
    "]",
    re.IGNORECASE,
)

_VN_ASCII_LANGUAGE_PATTERNS = (
    r"\btao\b",
    r"\btrinh\s+bay\b",
    r"\bhe\s+thong\b",
    r"\bquan\s+ly\b",
    r"\bbat\s+buoc\b",
    r"\bbang\s+so\s+sanh\b",
    r"\btieu\s+chi\b",
    r"\bnhan\s+xet\b",
    r"\btoc\s+do\b",
    r"\bxu\s+ly\b",
    r"\bchi\s+phi\b",
    r"\bvan\s+hanh\b",
    r"\btrai\s+nghiem\b",
    r"\bsinh\s+vien\b",
    r"\bbieu\s+do\b",
    r"\bket\s+luan\b",
    r"\bhinh\s+anh\b",
    r"\bnoi\s+dung\b",
    r"\bchinh\s+sua\b",
    r"\bgiu\s+nguyen\b",
)

AUTO_MIN_SLIDES = 5


class ContentExtractor(
    ChunkingMixin,
    InputProcessingMixin,
    LLMClientMixin,
    SlideNormalizerMixin,
    SlidePipelineMixin,
    ImageExtractionMixin,
):
    """Sử dụng LLM để trích xuất và cấu trúc hóa nội dung thành slides"""
    
    @property
    def primary_available(self) -> bool:
        """Máy tự host đã cấu hình và không đang bị tạm bỏ qua vì không nối được."""
        return primary_host_ready()

    @property
    def llm_available(self) -> bool:
        """Có mô hình nào để hỏi không: máy tự host đã cấu hình (và không đang bị tạm bỏ qua) hoặc có khoá Gemini."""
        return primary_host_ready() or self.gemini_available

    def __init__(self, model_name: str = "Qwen3-VL-8B"):
        """Khởi tạo; `model_name` là tên ghi vào nhật ký lời gọi (máy tự host dùng LLM_PRIMARY_MODEL, Gemini dùng GEMINI_MODEL)."""
        self.model_name = model_name
        self.gemini_api_key = GEMINI_API_KEY
        self.gemini_model = GEMINI_MODEL
        self.gemini_available = bool(self.gemini_api_key and self.gemini_model)
        self._slide_lang_hint: str = "auto"
        self._lecture_mode: bool = False
        self._source_content: str = ""
        self._focused_source_content: str = ""
        # Tiến độ extract (progress_cb): đếm mỗi lần vLLM trả JSON hợp lệ.
        self._extract_progress: Optional[Dict[str, Any]] = None
        self._generation_context = GenerationContext()

    def _set_generation_context(self, context: GenerationContext) -> None:
        """Lưu thông tin của yêu cầu hiện tại và đồng bộ sang các thuộc tính cũ của extractor."""
        bind_legacy_extractor_state(self, context)

    async def _ensure_auto_min_slide_count(
        self,
        structured_content: Dict[str, Any],
        *,
        target_slides_override: Optional[int],
        force_exact_slide_count: bool,
    ) -> Dict[str, Any]:
        """Khi người dùng không chỉ định số slide mà bài ít hơn mức tối thiểu (AUTO_MIN_SLIDES) thì ép lên mức tối thiểu."""
        if force_exact_slide_count or target_slides_override:
            return structured_content
        slides = structured_content.get("slides") if isinstance(structured_content, dict) else None
        if not isinstance(slides, list) or len(slides) >= AUTO_MIN_SLIDES:
            return structured_content
        return await self._force_slide_count_exact(structured_content, AUTO_MIN_SLIDES)

    async def _progress_track_bump(self) -> None:
        """Tăng tiến độ (done/total) sau mỗi lần gọi LLM thành công + parse JSON OK."""
        st = self._extract_progress
        if not st:
            return
        st["done"] = int(st["done"]) + 1
        d = st["done"]
        t = max(int(st["total"]), d + 1)
        st["total"] = t
        await st["cb"](d, t)

    def _progress_track_begin(
        self, cb: Callable[[int, int], Awaitable[None]]
    ) -> None:
        """Ước lượng ban đầu 18 bước; total tự giãn nếu pipeline gọi nhiều LLM hơn."""
        self._extract_progress = {"cb": cb, "done": 0, "total": 18}

    async def _progress_track_finalize(self) -> None:
        """Chốt done=total trong đoạn [0,1] để callback map lên 100% của phase extract."""
        st = self._extract_progress
        if not st:
            return
        d = int(st["done"])
        t = max(int(st["total"]), d)
        if d == 0:
            await st["cb"](1, 1)
        else:
            await st["cb"](t, t)

    def _progress_track_clear(self) -> None:
        """Xoá bộ đếm tiến độ."""
        self._extract_progress = None

    def _detect_output_language_hint(self, text: str) -> str:
        """'vi' | 'en' | 'auto' — dùng để bắt model không lật sang Anh khi input Việt."""
        t = (text or "").strip()[:12000]
        explicit = self._detect_requested_output_language(t)
        if explicit in {"vi", "en"}:
            return explicit
        if len(t) < 24:
            return "auto"
        folded = self._fold_language_text(t)
        ascii_vn_hits = sum(
            1 for pattern in _VN_ASCII_LANGUAGE_PATTERNS if re.search(pattern, folded, flags=re.IGNORECASE)
        )
        if ascii_vn_hits >= 3:
            return "vi"
        vn_hits = len(_VN_DIACRITIC_SAFE_RE.findall(t))
        letters = sum(1 for c in t if c.isalpha())
        if letters < 15:
            return "auto"
        # Có dấu tiếng Việt → ưu tiên output Việt (kể cả đoạn ngắn).
        if vn_hits >= 4 or (vn_hits >= 2 and vn_hits / max(1, letters) > 0.04):
            return "vi"
        if vn_hits <= 1 and letters > 50:
            return "en"
        return "auto"

    def _detect_requested_output_language(self, text: str) -> str:
        """Nhận ra khi lời dặn nói rõ muốn bài bằng tiếng Việt hoặc tiếng Anh; không nói rõ thì trả "auto"."""
        folded = self._fold_language_text(str(text or "")[:3000])
        if not folded:
            return "auto"
        en_patterns = (
            r"\b(?:write|create|make|generate|present|output|answer|translate)\b.{0,80}\b(?:in|to)\s+english\b",
            r"\b(?:english|eng)\s+(?:slides?|presentation|deck|output|version)\b",
            r"\b(?:slides?|presentation|deck|output|version)\s+(?:in|to)\s+(?:english|eng)\b",
            r"\b(?:bang|ra|sang|thanh)\s+(?:tieng\s+anh|english|eng)\b",
            r"\b(?:lam|tao|viet|trinh bay).{0,80}\b(?:tieng\s+anh|english|eng)\b",
        )
        vi_patterns = (
            r"\b(?:write|create|make|generate|present|output|answer|translate)\b.{0,80}\b(?:in|to)\s+vietnamese\b",
            r"\b(?:vietnamese|tieng\s+viet)\s+(?:slides?|presentation|deck|output|version)\b",
            r"\b(?:slides?|presentation|deck|output|version)\s+(?:in|to)\s+(?:vietnamese|tieng\s+viet)\b",
            r"\b(?:bang|ra|sang|thanh)\s+(?:tieng\s+viet|vietnamese)\b",
            r"\b(?:lam|tao|viet|trinh bay).{0,80}\b(?:tieng\s+viet|vietnamese)\b",
        )
        en_hit = any(re.search(p, folded, flags=re.IGNORECASE) for p in en_patterns)
        vi_hit = any(re.search(p, folded, flags=re.IGNORECASE) for p in vi_patterns)
        if en_hit and not vi_hit:
            return "en"
        if vi_hit and not en_hit:
            return "vi"
        return "auto"

    def _resolve_output_language_hint(self, source_text: str, user_instruction: str = "") -> str:
        """Chọn ngôn ngữ của bài theo thứ tự: người dùng nói rõ, ngôn ngữ của lời dặn, rồi ngôn ngữ của nguồn."""
        requested = self._detect_requested_output_language(user_instruction)
        if requested in {"vi", "en"}:
            return requested
        instruction_language = self._detect_output_language_hint(user_instruction)
        if instruction_language in {"vi", "en"}:
            return instruction_language
        instruction_words = set(
            re.findall(r"[a-z]+", self._fold_language_text(user_instruction))
        )
        vi_prompt_words = {
            "bai", "bang", "chuong", "giang", "hay", "lam", "noi",
            "slide", "tao", "tieng", "trinh", "trong", "tu", "viet",
        }
        en_prompt_words = {
            "chapter", "create", "deck", "document", "english", "file",
            "from", "generate", "lecture", "make", "presentation", "slides",
        }
        vi_hits = len(instruction_words & vi_prompt_words)
        en_hits = len(instruction_words & en_prompt_words)
        if vi_hits >= 2 and vi_hits > en_hits:
            return "vi"
        if en_hits >= 2 and en_hits > vi_hits:
            return "en"
        return self._detect_output_language_hint(source_text)

    async def _focus_document_scope(
        self,
        source_text: str,
        user_instruction: str,
        *,
        max_chars: int = 30000,
    ) -> str:
        """Thu hẹp tài liệu dài về phần người dùng nhờ: có mốc rõ (chương, trang) thì cắt theo mốc, không thì nhờ AI chọn trang liên quan."""
        source = str(source_text or "")
        instruction = str(user_instruction or "").strip()
        if not instruction:
            return source[:max_chars] if len(source) > max_chars else source

        if has_explicit_structural_scope(instruction):
            return select_relevant_source_excerpt(
                source,
                instruction,
                max_chars=max_chars,
            )

        if len(source) <= max_chars:
            return source

        if not has_source_pages(source):
            # DOCX and TXT have no pages: give them sections, so the page-aware search below can run; the markers are
            # removed again, so no slide cites a page the file does not have.
            marked = with_section_markers(source)
            if has_source_pages(marked):
                return without_section_markers(await self._focus_document_pages(marked, instruction, max_chars=max_chars))
        return await self._focus_document_pages(source, instruction, max_chars=max_chars)

    async def _focus_document_pages(self, source: str, instruction: str, *, max_chars: int) -> str:
        """Phần việc của `_focus_document_scope` trên văn bản đã có dấu trang: tìm trang liên quan, nhờ AI chọn, cắt."""
        retrieval = None
        retrieval_candidates = ""
        if SOURCE_RETRIEVAL_ENABLED:
            try:
                retrieval = await asyncio.to_thread(
                    retrieve_source_pages,
                    source,
                    instruction,
                    model_name=SOURCE_EMBEDDING_MODEL,
                    semantic_enabled=SOURCE_EMBEDDING_ENABLED,
                    max_pages=SOURCE_RETRIEVAL_MAX_PAGES,
                )
                if retrieval.pages:
                    retrieval_candidates = excerpt_from_source_pages(
                        source,
                        retrieval.pages,
                        max_chars=max(max_chars, 50000),
                        include_neighbors=False,
                    )
                    print(
                        "[pipeline] source retrieval candidates "
                        f"pages={retrieval.pages} "
                        f"confidence={retrieval.confidence:.2f} "
                        f"method={retrieval.method}"
                    )
                    if (
                        retrieval.confidence >= SOURCE_RETRIEVAL_MIN_CONFIDENCE
                        and not self.llm_available
                    ):
                        return excerpt_from_source_pages(
                            source,
                            retrieval.pages,
                            max_chars=max_chars,
                            include_neighbors=True,
                        )
            except Exception as exc:
                print(f"[pipeline] source retrieval failed: {exc}")

        page_index = build_source_page_index(retrieval_candidates or source)
        if page_index and self.llm_available:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You select source pages for a presentation generator. "
                        "Understand the request semantically even when the request and "
                        "document use different languages. Select only pages that directly "
                        "support the requested topic, plus pages needed for context. "
                        "Do not select pages merely because they share generic words. "
                        "Set whole_document to true when the topic of the request is the main subject of the "
                        "document, for example a lecture, summary or presentation based on the attached document, "
                        "even when the request also asks to stress some points. Set it to false only when the "
                        "request asks for a part of the document narrower than its main subject: one chapter, "
                        "period, event or sub-topic. "
                        "Return JSON only: "
                        '{"whole_document":false,"pages":[1,2],"confidence":0.0,"reason":"brief reason"}.'
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"USER REQUEST:\n{instruction}\n\n"
                        f"DOCUMENT PAGE INDEX:\n{page_index}\n\n"
                        "Choose the relevant page numbers."
                    ),
                },
            ]
            try:
                response = await self._llm_completion_plain_text(
                    messages,
                    max_tokens=500,
                    temperature=0.0,
                    json_mode=True,
                )
                decision = self._parse_json_response(response) or {}
                if decision.get("whole_document") is True:
                    # A lecture on the whole document keeps every part of it, each shortened to fit, instead of a
                    # few pages or only the beginning of the file.
                    print("[pipeline] request covers the whole document; keeping every part, shortened to fit")
                    return excerpt_across_document(source, max_chars=max_chars)
                raw_pages = decision.get("pages") or []
                confidence = float(decision.get("confidence") or 0.0)
                selected_pages = sorted(
                    {
                        int(page)
                        for page in raw_pages
                        if str(page).strip().isdigit()
                    }
                )
                if selected_pages and confidence >= 0.55:
                    focused = excerpt_from_source_pages(
                        source,
                        selected_pages,
                        max_chars=max_chars,
                        include_neighbors=False,
                    )
                    if focused:
                        print(
                            "[pipeline] AI semantic scope selected "
                            f"pages={selected_pages} confidence={confidence:.2f}"
                        )
                        return focused
                print(
                    "[pipeline] AI semantic scope was uncertain; "
                    "using lexical fallback"
                )
            except Exception as exc:
                print(f"[pipeline] AI semantic scope failed: {exc}")

        if (
            retrieval is not None
            and retrieval.pages
            and retrieval.confidence >= SOURCE_RETRIEVAL_MIN_CONFIDENCE
        ):
            print("[pipeline] AI reranker unavailable; using retrieval candidates")
            return excerpt_from_source_pages(
                source,
                retrieval.pages,
                max_chars=max_chars,
                include_neighbors=True,
            )

        return select_relevant_source_excerpt(
            source,
            instruction,
            max_chars=max_chars,
        )

    @staticmethod
    def _fold_language_text(text: str) -> str:
        """Bỏ dấu, đổi đ thành d, viết thường và gọn khoảng trắng để so sánh chữ."""
        import unicodedata
        s = unicodedata.normalize("NFD", str(text or ""))
        s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
        s = s.replace("đ", "d").replace("Đ", "D").lower()
        s = s.replace("\u0111", "d").replace("\u0110", "D").lower()
        return re.sub(r"\s+", " ", s)

    def _output_language_instruction(self) -> str:
        """Câu bắt buộc về ngôn ngữ của bài, đưa vào prompt."""
        h = getattr(self, "_slide_lang_hint", "auto") or "auto"
        if h == "vi":
            return (
                "OUTPUT LANGUAGE (MANDATORY): The requested output language is Vietnamese. "
                "Write EVERY deck title, slide title, bullet, and note in Vietnamese. "
                "Translate explanatory content when needed, but preserve code, formulas, identifiers, "
                "proper names, and standard technical terms accurately.\n"
                + style_rule("vi")
            )
        if h == "en":
            return (
                "OUTPUT LANGUAGE (MANDATORY): The requested output language is English. "
                "Write EVERY deck title, slide title, bullet, and note in English. "
                "Translate explanatory content when needed, but preserve code, formulas, identifiers, "
                "proper names, and standard technical terms accurately.\n"
                + style_rule("en")
            )
        return _DECK_LANG_RULE

    def _user_lang_reminder(self) -> str:
        """Nhắc ở user message — bổ sung cho system (tránh model trả Anh khi input Việt)."""
        h = getattr(self, "_slide_lang_hint", "auto") or "auto"
        if h == "vi":
            return "\n\nReminder: all titles and bullets must be in Vietnamese (tiếng Việt)."
        if h == "en":
            return "\n\nReminder: all titles and bullets must be in English."
        return ""

    def _llm_system_prefix(self) -> str:
        """Qwen3: tắt thinking nếu model hỗ trợ (tránh chậm/timeout khi cần JSON ngắn)."""
        if "qwen3" in (self.model_name or "").lower():
            return "/nothink\n"
        return ""

    def _is_prompt_input(self, text: str) -> bool:
        """Kiểm tra xem đầu vào là một câu lệnh ngắn/dàn ý hay là một tài liệu chi tiết."""
        t = (text or "").strip()
        if not t:
            return False
        # Nếu văn bản ngắn (dưới 800 ký tự), khả năng rất cao là câu lệnh/tiêu đề
        if len(t) < 800:
            return True
        # Nếu có cấu trúc tài liệu rõ ràng → không phải prompt
        has_headings = bool(re.search(
            r'^#{1,3}\s+\S|^(CHƯƠNG|Chương|PHẦN|Phần|MỤC|Mục)\s+\d',
            t, re.MULTILINE,
        ))
        if has_headings:
            return False
        has_bullets = bool(re.search(r'^\s*[-•*]\s+\S', t, re.MULTILINE))
        if has_bullets and len(t) > 1500:
            return False
        # Kiểm tra prompt keywords ở đầu văn bản
        prompt_indicators = [
            "tạo một", "tạo bài", "tạo slide", "viết bài", "viết slide", "hãy viết", "hãy tạo",
            "làm một", "làm slide", "thiết kế", "soạn slide", "soạn thảo", "viết hộ",
            "create a", "create slide", "generate a", "generate slide", "make a", "make slide",
            "write a", "write slide", "design a"
        ]
        t_lower = t.lower()
        for ind in prompt_indicators:
            if t_lower.startswith(ind):
                return True
        return False

    async def _generate_content_from_prompt(self, prompt: str, target_slides: int) -> str:
        """Sử dụng LLM để sinh ra một tài liệu chi tiết từ câu lệnh của người dùng."""
        system_msg = (
            "You are an expert content writer and researcher.\n\n"
            "TASK:\n"
            "Write a detailed, comprehensive document in the same language as the user's prompt (usually Vietnamese or English) "
            "based on the prompt. This document will be used to generate a presentation slide deck.\n\n"
            "REQUIREMENTS:\n"
            "- Write in-depth content with concrete facts, details, explanations, and structure.\n"
            "- Divide the content into logical sections using '##' followed by the section title (e.g., '## 1. Giới thiệu').\n"
            "- For each section, write detailed paragraphs explaining the concepts, why/how, impacts, and examples. Do not write short placeholders.\n"
            "- If the user's prompt includes an outline or list of slides (e.g., Slide 1: ..., Slide 2: ...), you MUST follow this structure. For each slide in the outline, create a corresponding section '## Slide Title' and write a detailed paragraph of content (at least 80-150 words of rich information) explaining that slide's topic, so that the slide generator has actual content to extract bullets from.\n"
            "- For a numbered slide outline, preserve the exact slide order and count. Never merge, split, reorder, or replace a requested slide.\n"
            "- Preserve every requested visual type and its data verbatim: table headers/rows, chart labels/values/units, and image subject. Put them only in their corresponding numbered section.\n"
            f"- Generate enough sections and detail to cover roughly {target_slides} slides.\n"
            "- Use a precise number only when it is given in the prompt, computed from numbers in the prompt "
            "(say so: a total, a growth rate), or established general knowledge (a historical date, a constant). "
            "NEVER invent statistics, survey or study results, percentages, financial figures, targets, forecasts, "
            "or the names of studies and organisations; describe such points qualitatively instead.\n"
            "- When the prompt is about one particular organisation, team, product, project or event and its own "
            "results (a company or board review, a project report, a class's results), the only facts about it are "
            "the ones in the prompt. Never invent what it did or has: initiatives, launches, hires, partnerships, "
            "certifications, customers, tools or incidents. Build the other sections from the given facts instead: "
            "what they show, what they imply, risks to watch, questions for the audience, and any requested "
            "priorities or recommendations, written as proposals. A general topic (a lesson, a technology, a "
            "field) is not affected by this rule.\n"
            "- Write in a formal, informative, and engaging tone.\n"
            "- DO NOT output slide JSON or code blocks. Output ONLY raw text/markdown content."
            "\n\n"
            + self._output_language_instruction()
        )
        messages = [
            {"role": "system", "content": self._llm_system_prefix() + system_msg},
            {"role": "user", "content": f"Prompt:\n{prompt}"}
        ]
        # Set a high max_tokens to prevent truncation of the generated document.
        return await self._llm_completion_plain_text(
            messages,
            max_tokens=3500,
            temperature=0.7,
        )

    async def extract_and_structure(
        self,
        raw_content: str,
        target_slides_override: Optional[int] = None,
        force_exact_slide_count: bool = False,
        progress_cb: Optional[Callable[[int, int], Awaitable[None]]] = None,
        should_stop: Optional[Callable[[], Awaitable[bool]]] = None,
        user_instruction: Optional[str] = None,
        doc_title_hint: Optional[str] = None,
        source_is_document: bool = False,
    ) -> Dict[str, Any]:
        """Biến văn bản nguồn (và lời dặn của người dùng) thành bài: tiêu đề, danh sách slide, ghi chú.

        Thứ tự việc:
          1. Chọn chế độ bài giảng hay thuyết trình (người dùng chọn thì dùng luôn, không thì AI phân loại, chạy song
             song với bước 4 vì bước đó không cần chế độ).
          2. Xác định ngôn ngữ của bài từ yêu cầu và nguồn.
          3. Nguồn đã viết sẵn từng slide ("Slide 1: ...") thì dùng nguyên, không nhờ AI.
          4. Nguồn chỉ là một câu lệnh ngắn thì AI viết ra nội dung chi tiết trước; nguồn là tài liệu thì giữ nguyên,
             tài liệu quá dài được thu hẹp theo phạm vi người dùng nhờ.
          5. Tài liệu dài hơn LLM_CHUNK_THRESHOLD: chia phần, tóm tắt, lập kế hoạch nội dung (chunking.py).
          6. AI lập dàn ý rồi viết bài (deck/outline_first.py). Dàn ý lỗi mới chuyển sang luồng dự phòng cũ.
          7. Chọn tiêu đề cho cả bài.
        Không có nhà cung cấp AI nào thì bài được dựng bằng quy tắc đơn giản (`_fallback_structure`).

        progress_cb(done, total): báo tiến độ, worker đổi thành khoảng 30–70% của cả công việc.

        Trả về {"title": ..., "slides": [{"title", "bullets", "notes", ...}], ...}. Bài đi qua dàn ý có
        `_outline_locked = True`: các bước sau chỉ sửa chữ, không đổi số slide hay thứ tự.
        """
        target_slides = int(target_slides_override or 10)
        context = GenerationContext(
            task_id=str(getattr(self, "_telemetry_task_id", "") or ""),
            source_text=raw_content or "",
            focused_source_text=raw_content or "",
            user_instruction=user_instruction or "",
            doc_title_hint=doc_title_hint or "",
            target_slides=target_slides,
            force_exact_slide_count=force_exact_slide_count,
        )
        self._set_generation_context(context)
        approved = getattr(self, "_approved_outline", None)
        if isinstance(approved, dict) and approved.get("plan"):
            return await self._author_from_approved_outline(approved, raw_content)
        chosen_mode = str(getattr(self, "_chosen_mode", "") or "").strip().lower()
        mode_task: Optional[asyncio.Task] = None
        if chosen_mode in {"lecture", "presentation"}:
            # The lecturer picked the kind of deck on the create form: no guessing.
            self._mode_decision = {
                "mode": chosen_mode, "confidence": 1.0, "provider": "user", "reason": "Chosen by the user.",
            }
        else:
            # Việc đoán chế độ chạy song song với bước thu hẹp tài liệu hoặc viết trước nội dung: hai bước đó không
            # dùng chế độ. Kết quả được chờ ở `settle_mode()`, ngay trước bước đầu tiên cần đến nó.
            mode_task = asyncio.create_task(
                classify_presentation_mode(self, self._source_content, self._user_instruction)
            )

        async def settle_mode() -> None:
            """Chờ kết quả đoán chế độ (nếu đang chạy) rồi ghi chế độ vào extractor và ngữ cảnh."""
            nonlocal mode_task
            if mode_task is not None:
                self._mode_decision = await mode_task
                mode_task = None
            self._presentation_mode = str(self._mode_decision.get("mode") or "presentation")
            self._lecture_mode = self._presentation_mode == "lecture"
            # Ghi lên ngữ cảnh hiện tại (các bước trước có thể đã đổi nó), không phải bản lúc bắt đầu.
            self._set_generation_context(self._generation_context.evolve(
                presentation_mode=self._presentation_mode,
                mode_decision=self._mode_decision,
            ))
            print(
                "[mode_classifier] "
                f"mode={self._presentation_mode} confidence={self._mode_decision.get('confidence')} "
                f"provider={self._mode_decision.get('provider')}"
            )
            if self._lecture_mode:
                print("[pipeline] lecture mode enabled")

        try:
            return await self._extract_and_structure_steps(
                raw_content,
                context=context,
                settle_mode=settle_mode,
                target_slides=target_slides,
                target_slides_override=target_slides_override,
                force_exact_slide_count=force_exact_slide_count,
                progress_cb=progress_cb,
                should_stop=should_stop,
                source_is_document=source_is_document,
            )
        finally:
            if mode_task is not None and not mode_task.done():
                mode_task.cancel()

    async def _extract_and_structure_steps(
        self,
        raw_content: str,
        *,
        context: GenerationContext,
        settle_mode: Callable[[], Awaitable[None]],
        target_slides: int,
        target_slides_override: Optional[int],
        force_exact_slide_count: bool,
        progress_cb: Optional[Callable[[int, int], Awaitable[None]]],
        should_stop: Optional[Callable[[], Awaitable[bool]]],
        source_is_document: bool,
    ) -> Dict[str, Any]:
        """Các bước 2–7 của `extract_and_structure` (xem mô tả ở đó). `settle_mode` phải được gọi trước khi dùng chế độ."""
        original_language_hint = self._resolve_output_language_hint(
            raw_content or "",
            self._user_instruction,
        )
        if original_language_hint in ("vi", "en"):
            self._slide_lang_hint = original_language_hint
            print(f"Slide language hint: {self._slide_lang_hint} (requested/source)")
        raw_content = self._strip_meta_instruction_lines(raw_content or "")

        # Nguồn đã chia sẵn từng slide thì không cần AI lập dàn ý.
        explicit_deck = self._parse_explicit_slide_blocks(raw_content)
        if explicit_deck:
            await settle_mode()
            self._set_generation_context(self._generation_context.evolve(mode=GenerationMode.EXPLICIT_SLIDES))
            print(f"Detected explicit slide blocks: {len(explicit_deck.get('slides') or [])} slide(s)")
            structured = self._normalize_structured_content(explicit_deck)
            if force_exact_slide_count and target_slides_override:
                structured = await self._force_slide_count_exact(structured, target_slides_override)
            if progress_cb:
                await progress_cb(1, 1)
            return self._finalize_presentation_mode(structured)

        # Nếu đầu vào là câu lệnh ngắn/dàn ý, tự động sinh nội dung chi tiết trước
        # An uploaded file remains authoritative even when it is shorter than
        # the heuristic 800-character prompt threshold.
        self._is_document_mode = source_is_document or not self._is_prompt_input(raw_content)
        context = context.evolve(
            mode=GenerationMode.DOCUMENT if self._is_document_mode else GenerationMode.PROMPT
        )
        self._set_generation_context(context)
        if self._is_document_mode:
            print("[pipeline] document mode: expand will be skipped to preserve technical detail")
            if self._user_instruction:
                focused_content = await self._focus_document_scope(
                    raw_content,
                    self._user_instruction,
                    max_chars=30000,
                )
                if focused_content and len(focused_content) < len(raw_content):
                    print(
                        "[pipeline] focused document scope: "
                        f"{len(raw_content)} -> {len(focused_content)} chars"
                    )
                    raw_content = focused_content
                    self._focused_source_content = focused_content
                    context = context.evolve(focused_source_text=focused_content)
                    self._set_generation_context(context)

        if self.llm_available and not self._is_document_mode and not getattr(self, "_fast_draft", False):
            print(f"Detected prompt/outline input. Pre-generating detailed content for {target_slides} slides...")
            if progress_cb:
                await progress_cb(1, 18)
            try:
                generated_doc = await self._generate_content_from_prompt(raw_content, target_slides)
                if generated_doc and len(generated_doc.strip()) > 50:
                    raw_content = generated_doc
                    self._is_document_mode = False  # generated doc treated as prompt output
                    print(f"Pre-generation complete. Document length: {len(raw_content)} chars.")
            except Exception as e:
                print(f"Failed to pre-generate content from prompt: {e}. Proceeding with raw prompt.")

        # Từ đây trở đi (dàn ý, luồng dự phòng, chốt bài) đều cần chế độ đã quyết.
        await settle_mode()
        context = self._generation_context

        self._slide_lang_hint = (
            original_language_hint
            if original_language_hint in ("vi", "en")
            else self._detect_output_language_hint(raw_content or "")
        )
        if self._slide_lang_hint in ("vi", "en"):
            print(f"Slide language hint: {self._slide_lang_hint} (match source)")
        # Use deterministic fallback only when no AI provider is available.
        # Gemini-only deployments still run the complete generation pipeline;
        # _llm_completion_plain_text() routes every pass to Gemini.
        if not self.llm_available:
            structured = self._normalize_structured_content(self._fallback_structure(raw_content))
            outline_locked = bool(structured.get("_outline_locked"))
            if not outline_locked and force_exact_slide_count and target_slides_override:
                structured = await self._force_slide_count_exact(structured, target_slides_override)
            if not outline_locked:
                structured = await self._ensure_auto_min_slide_count(
                    structured,
                    target_slides_override=target_slides_override,
                    force_exact_slide_count=force_exact_slide_count,
                )
            if progress_cb:
                await progress_cb(1, 1)
            return self._finalize_presentation_mode(structured)

        if progress_cb:
            self._progress_track_begin(progress_cb)
        try:
            # Tài liệu dài: chia phần và lập kế hoạch nội dung trước (vẫn dùng dàn ý khoá ở cuối).
            # Nếu content quá dài, dùng chunking.
            if len(raw_content) > LLM_CHUNK_THRESHOLD:
                print(
                    f"Content long ({len(raw_content)} chars > {LLM_CHUNK_THRESHOLD}), "
                    "using chunking strategy"
                )
                structured = await self._extract_with_chunking(
                    raw_content,
                    should_stop=should_stop,
                    target_slides_override=target_slides_override,
                )
                # A long document is planned outline-first as well; the legacy normalizer
                # would drop the lock and the requirement list and send the deck down the
                # legacy finalizer, so only the legacy fallback deck goes through it.
                if not structured.get("_outline_locked"):
                    structured = self._normalize_structured_content(structured)
                    if force_exact_slide_count and target_slides_override:
                        structured = await self._force_slide_count_exact(structured, target_slides_override)
                    structured = await self._ensure_auto_min_slide_count(
                        structured,
                        target_slides_override=target_slides_override,
                        force_exact_slide_count=force_exact_slide_count,
                    )
                structured["title"] = self._resolve_deck_title(
                    candidate=structured.get("title"),
                    raw_content=raw_content,
                    hint=self._doc_title_hint,
                )
                return self._finalize_presentation_mode(structured)

            if should_stop and await should_stop():
                raise TaskCancelledError("Task cancelled by user")

            # Short content goes straight to the slide pipeline without a summary call.
            merged_summary: Dict[str, str]
            print("Short content: skip summarize; merged body → pipeline")
            merged_summary = self._merged_body_from_raw(raw_content)
            slide_plan = self._estimate_reduce_slide_plan([], merged_summary["content"])
            target_slides = int(target_slides_override or slide_plan.get("target") or 10)

            # Tài liệu ngắn: lập dàn ý và viết bài ngay.
            try:
                print(f"[outline_first] planning exact {target_slides}-slide deck")
                planned = await generate_outline_first_deck(
                    self,
                    source_text=merged_summary["content"],
                    user_instruction=self._user_instruction,
                    target_slides=target_slides,
                    presentation_mode=self._presentation_mode,
                    language=getattr(self, "_slide_lang_hint", "auto") or "auto",
                )
                # The outline author already satisfies the locked schema. The legacy
                # normalizer may discard a short cover/closing slide, which breaks the
                # exact-count contract before semantic review can run.
                structured = copy.deepcopy(planned)
                structured["requirement_spec"] = planned.get("requirement_spec") or []
                structured["locked_outline"] = planned.get("locked_outline") or []
                structured["_outline_locked"] = True
                print("[outline_first] outline locked and deck authored")
            except OutlineReady:
                # The user asked to review the outline first: not a failure, so no fallback deck.
                raise
            except Exception as outline_error:
                print(f"[outline_first] fallback to legacy pipeline: {outline_error}")
                structured = await self._expand_group_generate_refine_pipeline(
                    merged_summary, target_slides
                )
            outline_locked = bool(structured.get("_outline_locked"))
            if not outline_locked and force_exact_slide_count and target_slides_override:
                structured = await self._force_slide_count_exact(structured, target_slides_override)
            if not outline_locked:
                structured = await self._ensure_auto_min_slide_count(
                    structured,
                    target_slides_override=target_slides_override,
                    force_exact_slide_count=force_exact_slide_count,
                )
            structured["title"] = self._resolve_deck_title(
                candidate=structured.get("title"),
                raw_content=raw_content,
                hint=self._doc_title_hint,
            )
            return self._finalize_presentation_mode(structured)
        finally:
            if progress_cb:
                await self._progress_track_finalize()
                self._progress_track_clear()

    async def _author_from_approved_outline(self, approved: Dict[str, Any], raw_content: str) -> Dict[str, Any]:
        """Viết bài theo dàn ý người dùng đã duyệt.

        `approved` gồm dàn ý (`plan`) và những gì bước lập dàn ý đã chuẩn bị (nguồn đã thu hẹp hoặc tóm tắt, kế hoạch
        nội dung, chế độ, ngôn ngữ). Không đọc, tóm tắt lại tài liệu hay đoán lại chế độ: bài phải được viết từ đúng
        nguồn mà người dùng đã thấy dàn ý của nó.
        """
        mode = str(approved.get("presentation_mode") or "presentation")
        self._mode_decision = {
            "mode": mode, "confidence": 1.0, "provider": "approved_outline",
            "reason": "Fixed when the outline the user approved was planned.",
        }
        self._presentation_mode = mode
        self._lecture_mode = mode == "lecture"
        source = str(approved.get("source") or "")
        document_mode = bool(approved.get("is_document_mode"))
        self._set_generation_context(self._generation_context.evolve(
            presentation_mode=mode,
            mode_decision=self._mode_decision,
            mode=GenerationMode.DOCUMENT if document_mode else GenerationMode.PROMPT,
            focused_source_text=source if document_mode else self._generation_context.focused_source_text,
        ))
        self._slide_lang_hint = str(approved.get("language") or "auto")
        content_plan = approved.get("content_plan") if isinstance(approved.get("content_plan"), dict) else None
        print(f"[outline_first] authoring the outline the user approved ({len(approved['plan']['outline'])} slides)")
        planned = await generate_outline_first_deck(
            self,
            source_text=source,
            user_instruction=self._user_instruction,
            target_slides=len(approved["plan"]["outline"]),
            presentation_mode=mode,
            language=self._slide_lang_hint,
            content_plan=content_plan,
            approved_plan=approved["plan"],
        )
        structured = copy.deepcopy(planned)
        if content_plan:
            structured["_content_plan"] = content_plan
        structured["title"] = self._resolve_deck_title(
            candidate=structured.get("title"),
            raw_content=raw_content,
            hint=self._doc_title_hint,
        )
        return self._finalize_presentation_mode(structured)

    def _finalize_presentation_mode(self, structured: Dict[str, Any]) -> Dict[str, Any]:
        """Khoá chế độ bài giảng hay thuyết trình vào bài; bài chưa qua dàn ý khoá thì bổ sung thông tin bài giảng."""
        deck = lock_presentation_mode(structured, getattr(self, "_mode_decision", None))
        if deck.get("_outline_locked"):
            return deck
        return enrich_lecture_deck(
            deck,
            self._source_content,
            locked_mode=getattr(self, "_presentation_mode", ""),
        )

    def _resolve_deck_title(
        self,
        candidate: Optional[str],
        raw_content: str,
        hint: Optional[str] = None,
    ) -> str:
        """1 điểm duy nhất quyết định deck title cuối cùng.

        Thứ tự ưu tiên:
          1. candidate từ pipeline nếu không generic và dài >= 6 chars
          2. Título từ trang bìa (400 chars đầu raw_content)
          3. Tên file (hint)
          4. Fallback 'Bài thuyết trình'
        """
        _GENERIC = {
            "bài thuyết trình", "presentation", "mở đầu", "giới thiệu",
            "introduction", "overview", "tổng quan", "chapter 1", "chương 1",
            "nội dung chính",
        }
        c = str(candidate or "").strip()
        if c and len(c) >= 6 and c.lower() not in _GENERIC and not any(g in c.lower() for g in _GENERIC):
            return c
        from_content = self._extract_smart_doc_title(raw_content, hint)
        if from_content and from_content != "Bài thuyết trình":
            return from_content
        if hint:
            s = str(hint).strip()
            if "." in s:
                s = s.rsplit(".", 1)[0]
            s = s.replace("_", " ").replace("-", " ").strip()
            if s and len(s) > 4:
                return s
        return "Bài thuyết trình"

    def _extract_smart_doc_title(self, raw_content: str, hint: Optional[str] = None) -> str:
        """Trích xuất tiêu đề thông minh từ trang bìa (350 ký tự đầu) hoặc tên file gốc sạch."""
        import re
        # 1. Làm sạch hint (tên file gốc)
        clean_hint = ""
        if hint:
            s = str(hint).strip()
            if "." in s:
                s = s.rsplit(".", 1)[0]
            s = s.replace("_", " ").replace("-", " ")
            s = re.sub(r"\s+", " ", s).strip()
            if s and len(s) > 4:
                clean_hint = s

        # 2. Quét trang bìa (400 ký tự đầu tiên của tài liệu)
        text_head = (raw_content or "").strip()[:400]
        lines = [l.strip() for l in text_head.split("\n") if l.strip()]
        
        # Bỏ các dòng rác phổ biến ở trang bìa báo cáo đại học
        garbage_keywords = [
            "trường đại học", "khoa công nghệ", "bộ giáo dục", "báo cáo bài tập", 
            "university", "department", "giáo viên hướng dẫn", "sinh viên thực hiện",
            "thành viên nhóm", "mã số sinh viên", "mssv", "lớp", "nhóm", "bài tập lớn",
            "btl", "tiểu luận", "luận văn", "đại học bách khoa"
        ]
        
        potential_titles = []
        for line in lines[:8]:
            line_lower = line.lower()
            if any(k in line_lower for k in garbage_keywords):
                continue
            words = line.split()
            # Ưu tiên tiêu đề dài từ 2 đến 12 từ
            if 2 <= len(words) <= 12:
                potential_titles.append(line)

        cover_title = potential_titles[0] if potential_titles else ""

        # 3. Kết hợp: Nếu có title trang bìa thì dùng, có thể ghép hậu tố Nhóm từ tên file
        if cover_title and len(cover_title) >= 6:
            if clean_hint and ("nhóm" in clean_hint.lower() or "nhom" in clean_hint.lower()):
                group_match = re.search(r'(nhóm\s+\d+|nhom\s+\d+)', clean_hint, re.IGNORECASE)
                if group_match:
                    return f"{cover_title} — {group_match.group(1)}"
            return cover_title
            
        if clean_hint:
            return clean_hint
            
        return "Bài thuyết trình"

    async def _request_json_dict(
        self,
        messages: List[Dict[str, str]],
        target_slides: int,
        fast_mode: bool = False,
        compose_mode: bool = False,
        structured_output: Optional[str] = None,
        call_purpose: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Gọi vLLM chat và parse JSON object đầu tiên trong response.

        structured_output:
            None — không guided JSON.
            \"slide_deck\" | \"expanded_text\" | \"sections\" | \"bullet\" | \"bullets\".
        """
        purpose = call_purpose or infer_call_purpose()
        _model, _msgs, _opts = self.model_name, messages, self._build_llm_options(
            target_slides=target_slides,
            fast_mode=fast_mode,
            compose_mode=compose_mode,
        )
        finish_reason: Optional[str] = None
        if not self.llm_available:
            raise RuntimeError(
                "No LLM backend available. Configure LLM_PRIMARY_BASE_URL (self-hosted vLLM) or GEMINI_API_KEY."
            )

        ts_eff = max(1, int(target_slides or 1))
        # Tăng budget: 12–18w/bullet × 3–4 bullets/slide × overhead ≈ 280–320 tokens/slide.
        # Cap cũ (6000) quá thấp cho 10 slides → JSON hay bị cắt → trigger repair loop.
        tokens_per_slide = 320 if compose_mode else 280
        cap = 14000 if compose_mode else 10000
        max_tokens = min(ts_eff * tokens_per_slide + 400, cap)
        max_tokens = max(768, max_tokens)

        base_payload: Dict[str, Any] = {
            "model": _model,
            "stream": False,
            "messages": _msgs,
            "temperature": float(_opts.get("temperature", 0.1)),
            "top_p": float(_opts.get("top_p", 0.9)),
            "max_tokens": max_tokens,
        }
        schema_map: Dict[str, Dict[str, Any]] = {
            "slide_deck": SLIDE_DECK_JSON_SCHEMA,
            "expanded_text": EXPANDED_TEXT_JSON_SCHEMA,
            "sections": SECTIONS_JSON_SCHEMA,
            "bullet": BULLET_JSON_SCHEMA,
            "bullets": BULLETS_JSON_SCHEMA,
        }
        guided_schema = schema_map.get(structured_output or "")
        use_guided = bool(VLLM_USE_GUIDED_JSON) and guided_schema is not None

        result_text = ""
        # Máy tự host được thử trước, có ràng buộc lược đồ JSON; không trả lời được thì gọi Gemini.
        primary_payload = dict(base_payload)
        primary_payload["response_format"] = (
            {"type": "json_schema", "json_schema": {"name": structured_output, "schema": guided_schema}}
            if use_guided else {"type": "json_object"}
        )
        primary_text = await _primary_host_completion(
            primary_payload, owner=self, purpose=purpose, timeout_sec=float(VLLM_TIMEOUT_SEC),
        )
        if primary_text is not None:
            result_text, finish_reason = primary_text, "stop"
        elif self.gemini_available:
            result_text = await self._gemini_completion_plain_text(
                _msgs,
                max_tokens=max_tokens,
                temperature=float(_opts.get("temperature", 0.1)),
                json_mode=True,
                call_purpose=purpose,
                fallback_from="primary",
            )
            finish_reason = "stop"
        else:
            raise RuntimeError("The self-hosted model did not answer and Gemini is not configured.")

        parsed = self._parse_json_response(result_text)
        if parsed is None:
            preview = (result_text or "")[:900].replace("\n", " ")
            print(f"No valid JSON parsed. finish_reason={finish_reason!r} Preview: {preview!r}")
            raise ValueError("No valid JSON found in model response")
        await self._progress_track_bump()
        return parsed

    def _parse_json_response(self, result_text: str) -> Optional[Dict[str, Any]]:
        """Lấy và đọc đối tượng JSON đầu tiên trong câu trả lời của AI."""
        return _parse_json_response_util(
            result_text,
            clean_result_text=self._clean_result_text,
        )


    def _build_llm_options(
        self,
        target_slides: int,
        fast_mode: bool = False,
        compose_mode: bool = False,
    ) -> Dict[str, Any]:
        """Adaptive decoding budget: enough for JSON, not too long to spill.

        Token budget per slide (JSON): keep bullets ~10–14 words to reduce finish_reason=length / cụt câu.
        """
        if fast_mode:
            num_predict = max(1000, min(1600, 520 + target_slides * 100))
        elif compose_mode:
            num_predict = max(1300, min(2600, 680 + target_slides * 155))
        else:
            num_predict = max(1450, min(2800, 800 + target_slides * 175))
        # Low temperature keeps bullets complete and the JSON on schema.
        return {
            "temperature": 0.05,
            "num_predict": num_predict,
            "top_p": 0.95,
            "repeat_penalty": max(1.01, LLM_REPEAT_PENALTY - 0.02),
            "num_ctx": LLM_NUM_CTX,
        }


