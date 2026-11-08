"""Các hàm bổ trợ để phân mảnh (chunking), tóm tắt (summarization) và xử lý ở giai đoạn gộp (reduce-stage)."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Awaitable, Callable, Dict, List, Optional

from config import (
    LLM_CHUNK_FAST_TIMEOUT_SEC,
    LLM_CHUNK_PARALLEL,
    LLM_CHUNK_TIMEOUT_SEC,
    LLM_SUBCHUNK_TIMEOUT_SEC,
)
from services.source.content_plan import content_plan_from_sections


def _planning_score(value: Any, default: float = 0.5) -> float:
    """Ép điểm lập kế hoạch về khoảng từ 0 đến 1; sai thì dùng mặc định."""
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


from services.content.errors import TaskCancelledError


class ChunkingMixin:
    async def _generate_from_content_plan(
        self,
        merged_summary: Dict[str, str],
        target_slides: int,
        content_plan,
    ) -> Dict[str, Any]:
        """Làm bài từ kế hoạch nội dung của tài liệu dài (lập dàn ý trước); lỗi thì quay về luồng cũ."""
        from services.deck.outline_first import OutlineReady, generate_outline_first_deck

        try:
            planned = await generate_outline_first_deck(
                self,
                source_text=merged_summary["content"],
                user_instruction=str(getattr(self, "_user_instruction", "") or ""),
                target_slides=target_slides,
                presentation_mode=str(getattr(self, "_presentation_mode", "presentation") or "presentation"),
                language=str(getattr(self, "_slide_lang_hint", "auto") or "auto"),
                content_plan=content_plan.to_dict(),
            )
            planned["_content_plan"] = content_plan.to_dict()
            print("[content_plan] hierarchical outline authored and locked")
            return planned
        except OutlineReady:
            # The user asked to review the outline first: not a failure, so no fallback deck.
            raise
        except Exception as error:
            print(f"[content_plan] planner failed; using legacy long-document pipeline: {error}")
            legacy = await self._expand_group_generate_refine_pipeline(merged_summary, target_slides)
            legacy = await self._force_slide_count_exact(legacy, target_slides)
            legacy["_content_plan"] = content_plan.to_dict()
            legacy["_content_plan_fallback"] = True
            return legacy

    def _estimate_summary_bullets(self, content: str, fast_mode: bool = False) -> int:
        """Ước lượng số lượng gạch đầu dòng (bullet points) tóm tắt cho bước map (map step)."""
        length = len(content or "")
        if fast_mode:
            return 5
        if length < 1800:
            return 5
        if length < 4000:
            return 6
        return 7

    def _build_summary_messages(self, content: str, fast_mode: bool = False) -> List[Dict[str, str]]:
        """Tạo danh sách tin nhắn (prompt) để gửi cho LLM tóm tắt đoạn văn bản trước khi tổng hợp slide cuối cùng."""
        normalized = self._normalize_for_llm(content)
        # Cân bằng giữa tốc độ và chất lượng: cắt bớt nội dung prefill cho các trường hợp không ưu tiên tốc độ.
        content_limit = 5000 if fast_mode else 5800
        content_preview = normalized[:content_limit] if len(normalized) > content_limit else normalized
        bullet_limit = self._estimate_summary_bullets(content, fast_mode=fast_mode)
        if fast_mode:
            word_limit = 16
        else:
            word_limit = 22

        system_msg = self._llm_system_prefix() + (
            "You extract key points from long documents for later slide generation.\n\n"
            + self._output_language_instruction()
            + self._user_instruction_block()
            + "TASK:\n"
            "- Extract only important ideas; drop redundant examples and filler.\n"
            "- Paraphrase in your own words; keep proper names, numbers, dates, and technical terms.\n"
            "- Each bullet is a complete sentence with enough context for a slide (not a few words).\n"
            f"- Target ~12–16 words per bullet, max {word_limit} words; prefer finishing the sentence over filling length.\n"
            "- Do not use double-quote characters inside title/bullets (breaks JSON).\n"
            "- One idea per bullet—do not merge unrelated ideas.\n"
            f"- For long passages: return at least 4 bullets. At most {bullet_limit} bullets.\n"
            "- Score importance from 0.0 to 1.0 based on relevance to the user's goal and source-wide significance.\n"
            "- Score complexity from 0.0 to 1.0 based on explanation difficulty, not text length.\n"
            "- Return ONLY JSON, no markdown fences or extra commentary.\n"
            "- Schema: {\"title\": \"section name\", \"bullets\": [\"...\"], \"importance\": 0.0, \"complexity\": 0.0}\n"
        )
        user_msg = (
            "Summarize this document chunk for the final slide step.\n\n"
            "Prioritize content that directly supports the user's requested scope. "
            "Do not replace it with earlier or more general sections.\n\n"
            f"TEXT:\n{content_preview}\n\n"
            "Return JSON starting with { and ending with }."
            + self._user_lang_reminder()
        )
        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ]

    def _fallback_summary(self, content: str, max_bullets: int = 5) -> Dict[str, Any]:
        """Tạo phần tóm tắt dự phòng từ văn bản thô khi việc tóm tắt bằng LLM bị lỗi."""
        fallback = self._fallback_structure(content)
        title = fallback.get("title") or "Nội dung chính"
        bullets: List[str] = []
        for slide in fallback.get("slides", []):
            for bullet in slide.get("bullets", []):
                clean = str(bullet).strip()
                if clean:
                    bullets.append(clean)
                if len(bullets) >= max_bullets:
                    break
            if len(bullets) >= max_bullets:
                break
        return {
            "title": title,
            "bullets": bullets[:max_bullets],
        }

    async def _summarize_chunk(self, chunk_content: str, fast_mode: bool = False) -> Dict[str, Any]:
        """Bước Map: tóm tắt một phân mảnh (chunk) thành một tập hợp các gạch đầu dòng ngắn gọn."""
        messages = self._build_summary_messages(chunk_content, fast_mode=fast_mode)
        max_bullets = self._estimate_summary_bullets(chunk_content, fast_mode=fast_mode)
        try:
            summary = await self._request_json_dict(
                messages,
                target_slides=max(2, max_bullets // 2),
                fast_mode=fast_mode,
            )
            title = str(summary.get("title") or "Nội dung chính").strip()[:120]
            importance = _planning_score(summary.get("importance"))
            complexity = _planning_score(summary.get("complexity"))
            raw_bullets = summary.get("bullets", [])
            if isinstance(raw_bullets, str):
                raw_bullets = [raw_bullets]
            if not isinstance(raw_bullets, list):
                raise ValueError("Summary bullets missing")
            bullets = [str(b).strip() for b in raw_bullets if str(b).strip()][:max_bullets]
            if not bullets:
                raise ValueError("Summary bullets empty")
            # Model đôi khi trả quá ít bullet (đặc biệt 1-2 bullet) cho cả đoạn dài
            # → deck sau bị "một dòng một slide"
            if len(bullets) < 4 and len(chunk_content or "") > 900 and not fast_mode:
                try:
                    base_msgs = self._build_summary_messages(chunk_content, fast_mode=False)
                    retry_msgs = [
                        {
                            "role": "system",
                            "content": base_msgs[0]["content"]
                            + "\n\nMANDATORY: Long passage—return at least 4 distinct bullets; "
                            "do not merge everything into one bullet; each bullet must be one independent idea.\n",
                        },
                        base_msgs[1],
                    ]
                    summary2 = await self._request_json_dict(
                        retry_msgs,
                        target_slides=max(2, max_bullets // 2),
                        fast_mode=False,
                    )
                    rb2 = summary2.get("bullets", [])
                    if isinstance(rb2, str):
                        rb2 = [rb2]
                    if isinstance(rb2, list):
                        b2 = [str(b).strip() for b in rb2 if str(b).strip()][:max_bullets]
                        if len(b2) >= len(bullets):
                            title = str(summary2.get("title") or title).strip()[:120]
                            bullets = b2
                            importance = _planning_score(summary2.get("importance"), importance)
                            complexity = _planning_score(summary2.get("complexity"), complexity)
                            print(f"  (chunk summary retry → {len(bullets)} bullets)")
                except Exception as re:
                    print(f"  (chunk summary retry skipped: {re})")
            return {
                "title": title or "Nội dung chính",
                "bullets": bullets,
                "importance": importance,
                "complexity": complexity,
            }
        except Exception as e:
            print(f"Summary fallback due to error: {e}")
            return self._fallback_summary(chunk_content, max_bullets=max_bullets)

    def _merge_chunk_summaries(self, summaries: List[Dict[str, Any]]) -> Dict[str, str]:
        """Đầu vào của bước Reduce: gộp các bản tóm tắt phân mảnh thành một tài liệu nhỏ gọn dạng markdown."""
        lines: List[str] = []
        doc_title = "Bài thuyết trình"
        for idx, summary in enumerate(summaries, start=1):
            title = str(summary.get("title") or f"Phần {idx}").strip()
            if idx == 1 and title:
                doc_title = title[:120]
            lines.append(f"## {title or f'Phần {idx}'}")
            for bullet in summary.get("bullets", []):
                clean = str(bullet).strip()
                if clean:
                    lines.append(f"- {clean}")
            lines.append("")
        return {
            "title": doc_title,
            "content": "\n".join(lines).strip(),
        }


    def _estimate_reduce_slide_plan(self, summaries: List[Dict[str, Any]], merged_content: str) -> Dict[str, int]:
        """Ước lượng số lượng slide mục tiêu/tối thiểu/tối đa cho bước tổng hợp cuối cùng từ các bản tóm tắt rút gọn."""
        section_count = max(1, len(summaries))
        bullet_count = sum(len(section.get("bullets", [])) for section in summaries)
        content_len = len(merged_content or "")

        target_from_sections = section_count + max(1, section_count // 3)
        target_from_bullets = ((bullet_count + 1) // 3) + 2
        target_from_length = 8
        if content_len >= 3000:
            target_from_length = 10
        if content_len >= 5000:
            target_from_length = 12
        if content_len >= 8000:
            target_from_length = 14

        target = max(target_from_sections, target_from_bullets, target_from_length)

        # Các bản tóm tắt có dung lượng lớn hơn sẽ cần một slide deck rộng hơn một chút.
        if bullet_count >= 36:
            target += 1
        if content_len >= 9000:
            target += 1

        # Khi chạy server mạnh, cho phép tự động sinh nhiều slide hơn cho tài liệu dài (tối đa 40 slide).
        # Tránh tình trạng bị kẹp quá chặt quanh ~10-22 slide cho file 100 trang.
        target = max(section_count, min(40, target))
        min_slides = max(
            section_count,
            target - 1,
        )
        max_slides = min(
            45,
            target + 5,
        )
        return {
            "target": target,
            "min": min_slides,
            "max": max_slides,
        }


    # ------------------------------------------------------------------
    # Paragraph-based split (fallback khi không có heading structure)
    # ------------------------------------------------------------------

    def _split_by_paragraph_blocks(
        self,
        content: str,
        max_chars: int = 7000,
        min_chars: int = 1500,
    ) -> List[str]:
        """Chia content theo ranh giới đoạn văn khi không detect được heading.

        Mỗi block có độ dài từ min_chars đến max_chars.
        Block nhỏ phía sau được merge vào block trước.
        """
        import re as _re
        paragraphs = _re.split(r'\n{2,}', content.strip())
        chunks: List[str] = []
        current: str = ""

        for para in paragraphs:
            para = para.strip()
            if not para:
                continue
            candidate = f"{current}\n\n{para}" if current else para
            if len(candidate) > max_chars and len(current) >= min_chars:
                chunks.append(current.strip())
                current = para
            else:
                current = candidate

        if current.strip():
            if chunks and len(current.strip()) < min_chars:
                chunks[-1] = f"{chunks[-1]}\n\n{current.strip()}"
            else:
                chunks.append(current.strip())

        return chunks if chunks else [content]

    async def _summarize_chunk_with_retries(
        self,
        chunk: str,
        chunk_idx: int,
        total_chunks: int,
        should_stop: Optional[Callable[[], Awaitable[bool]]] = None,
    ) -> List[Dict[str, Any]]:
        """Bước Map: xử lý một phân mảnh (chunk) -> trả về một hoặc nhiều dictionary tóm tắt (chia nhỏ hơn thành subchunk nếu gặp lỗi timeout)."""
        print(f"Summarizing chunk {chunk_idx + 1}/{total_chunks} ({len(chunk)} chars)...")
        parts: List[Dict[str, Any]] = []
        try:
            summary_result = await asyncio.wait_for(
                self._summarize_chunk(chunk),
                timeout=LLM_CHUNK_TIMEOUT_SEC,
            )
            bullets_got = len(summary_result.get("bullets", []))
            print(f"  ✓ Chunk {chunk_idx + 1} summary done → {bullets_got} bullets")
            parts.append(summary_result)
        except asyncio.TimeoutError:
            print(
                f"  ! Chunk {chunk_idx + 1} summary timeout (>{LLM_CHUNK_TIMEOUT_SEC:.0f}s), retry fast mode"
            )
            try:
                summary_result = await asyncio.wait_for(
                    self._summarize_chunk(chunk, fast_mode=True),
                    timeout=LLM_CHUNK_FAST_TIMEOUT_SEC,
                )
                bullets_got = len(summary_result.get("bullets", []))
                print(f"  ✓ Chunk {chunk_idx + 1} fast summary done → {bullets_got} bullets")
                parts.append(summary_result)
            except asyncio.TimeoutError:
                print(
                    f"  ! Chunk {chunk_idx + 1} still timeout (>{LLM_CHUNK_FAST_TIMEOUT_SEC:.0f}s), split smaller for summary"
                )
                subchunks = self._split_chunk_by_size(chunk, max_chars=3200)
                for sub_idx, subchunk in enumerate(subchunks):
                    if should_stop and await should_stop():
                        raise TaskCancelledError("Task cancelled by user")
                    try:
                        sub_result = await asyncio.wait_for(
                            self._summarize_chunk(subchunk, fast_mode=True),
                            timeout=LLM_SUBCHUNK_TIMEOUT_SEC,
                        )
                        parts.append(sub_result)
                        print(
                            f"    ✓ Subchunk {sub_idx + 1}/{len(subchunks)} summary done"
                        )
                    except asyncio.TimeoutError:
                        print(
                            f"    ✗ Subchunk {sub_idx + 1}/{len(subchunks)} timeout, skipping"
                        )
                    except Exception as e:
                        print(
                            f"    ✗ Subchunk {sub_idx + 1}/{len(subchunks)} error: {e}"
                        )
        except TaskCancelledError:
            raise
        except Exception as e:
            print(f"  ✗ Chunk {chunk_idx + 1} error: {e}")
        return parts

    async def _extract_with_chunking(
        self,
        raw_content: str,
        should_stop: Optional[Callable[[], Awaitable[bool]]] = None,
        target_slides_override: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Chiến lược phân mảnh (Chunking strategy): chia nội dung theo Heading; tóm tắt đồng thời (summary map) theo cấu hình LLM_CHUNK_PARALLEL;
        gộp lại (merge) rồi đưa vào cùng một luồng xử lý `_expand_group_generate_refine_pipeline` như đối với nội dung ngắn.
        """
        chunks = self._split_by_headings(raw_content)

        # Fallback: nếu không detect được heading và content rất dài
        # → chia theo paragraph để tránh 1 chunk khổng lồ (50+ trang) bị summarize cắt tại 5800 chars.
        if len(chunks) == 1 and len(raw_content) > 12000:
            print(
                f"[chunking] No headings detected in {len(raw_content)}-char content; "
                "switching to paragraph-block split."
            )
            para_chunks = self._split_by_paragraph_blocks(raw_content, max_chars=7000)
            if len(para_chunks) > 1:
                chunks = para_chunks
                print(f"[chunking] Paragraph split: {len(chunks)} blocks")

        if len(chunks) == 1:
            if should_stop and await should_stop():
                raise TaskCancelledError("Task cancelled by user")
            # Một chunk: summary → merge → cùng pipeline slide chuẩn.
            summary_result = await self._summarize_chunk(chunks[0])
            merged_summary = self._merge_chunk_summaries([summary_result])
            slide_plan = self._estimate_reduce_slide_plan([summary_result], merged_summary["content"])
            target_slides = int(target_slides_override or slide_plan.get("target") or 10)
            content_plan = content_plan_from_sections(
                deck_goal=merged_summary.get("title") or "Create a coherent presentation",
                sections=[{**summary_result, "chunk_index": 0}],
                target_slides=target_slides,
            )
            final_result = await self._generate_from_content_plan(
                merged_summary, target_slides, content_plan
            )
            if merged_summary.get("title") and final_result.get("title") == "Bài thuyết trình":
                final_result["title"] = merged_summary["title"]
            return final_result

        
        n_chunks = len(chunks)
        print(
            f"Split into {n_chunks} chunks based on headings "
            f"(LLM_CHUNK_PARALLEL={max(1, int(LLM_CHUNK_PARALLEL))})"
        )

        summary_sections: List[Dict[str, Any]] = []
        parallel = max(1, int(LLM_CHUNK_PARALLEL))
        sem = asyncio.Semaphore(parallel)

        async def _run_chunk(idx: int, chunk: str) -> tuple:
            """Tóm tắt một phần của tài liệu dài (chạy song song có giới hạn), thử lại nếu quá thời gian."""
            if should_stop and await should_stop():
                raise TaskCancelledError("Task cancelled by user")
            async with sem:
                if should_stop and await should_stop():
                    raise TaskCancelledError("Task cancelled by user")
                plist = await self._summarize_chunk_with_retries(
                    chunk, idx, n_chunks, should_stop=should_stop
                )
                page_numbers = sorted(
                    {
                        int(value)
                        for value in re.findall(r"(?im)^\s*PAGE\s+(\d+)\b", chunk)
                    }
                )
                for section in plist:
                    if not isinstance(section, dict):
                        continue
                    section.setdefault("chunk_index", idx)
                    if page_numbers:
                        section.setdefault("source_pages", page_numbers)
            return idx, plist

        indexed = await asyncio.gather(
            *[_run_chunk(i, c) for i, c in enumerate(chunks)]
        )
        indexed = sorted(indexed, key=lambda x: x[0])
        for _i, plist in indexed:
            summary_sections.extend(plist)

        if should_stop and await should_stop():
            raise TaskCancelledError("Task cancelled by user")

        if not summary_sections:
            print("Warning: No chunk summaries available, using fallback structure")
            return self._normalize_structured_content(self._fallback_structure(raw_content))

        merged_summary = self._merge_chunk_summaries(summary_sections)
        slide_plan = self._estimate_reduce_slide_plan(summary_sections, merged_summary["content"])
        reduce_target_slides = slide_plan["target"]
        print(
            f"Reducing {len(summary_sections)} summaries into final deck (~{reduce_target_slides} slides, min {slide_plan['min']})..."
        )

        if should_stop and await should_stop():
            raise TaskCancelledError("Task cancelled by user")
        target_slides = int(target_slides_override or slide_plan.get("target") or 10)
        content_plan = content_plan_from_sections(
            deck_goal=merged_summary.get("title") or "Create a coherent presentation",
            sections=[
                {
                    **section,
                    "chunk_index": section.get("chunk_index", index),
                }
                for index, section in enumerate(summary_sections)
            ],
            target_slides=target_slides,
        )

        final_result = await self._generate_from_content_plan(
            merged_summary, target_slides, content_plan
        )
        if merged_summary.get("title") and final_result.get("title") == "Bài thuyết trình":
            final_result["title"] = merged_summary["title"]

        print(f"Done: {len(final_result.get('slides', []))} slides total")
        return final_result
