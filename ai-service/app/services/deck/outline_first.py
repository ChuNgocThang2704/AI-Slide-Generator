"""Luồng chính tạo bài: AI lập dàn ý trước, khoá dàn ý, rồi mới viết nội dung từng slide.

Vì sao làm hai bước: nếu để AI vừa nghĩ cấu trúc vừa viết chữ trong một lần, số slide và thứ tự hay lệch, yêu cầu
nhỏ của người dùng dễ bị bỏ sót. Tách ra thì dàn ý kiểm tra được ngay (đúng số slide, có bìa và kết, có đủ mục
bài giảng) trước khi tốn công viết chữ.

Kết quả có `_outline_locked = True`: các bước sau (soát lỗi, dựng bảng/biểu đồ/ảnh) chỉ được sửa chữ, không được
đổi số slide hay thứ tự.
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Dict, List, Optional, Set

from core.config import ROLE_FIELDS_ENABLE, ULTRA_SLIDE_LIMIT_MAX
from services.deck.outline_schema import author_schema, plan_schema
from services.source.condense import SOURCE_BUDGET_MAX
from services.llm.json_utils import parse_json_response
from services.quality.grounding_policy import policy_for_extractor, unsupported_numeric_anchors
from services.quality.text_review import _detect_language_issues
from services.quality.math_text import MATH_RULE


_INTRO_LAYOUTS = {"intro", "title"}
_CLOSING_LAYOUTS = {"thankyou", "thank_you", "closing"}
# Every slide takes one of these roles; the planner and author are told the set, and an outline using
# any other name is sent back for repair.
_ROLE_CONTRACT = (
    "pedagogical_role must be exactly one of: learning_objectives, concept, worked_example, demonstration, "
    "practice, knowledge_check, summary. "
)
_OBJECTIVE_ROLES = {"learning_objectives"}
_EXAMPLE_ROLES = {"worked_example", "demonstration", "practice"}
_CHECK_ROLES = {"knowledge_check", "practice"}
_SLIDE_ROLES = {"concept", "summary"} | _OBJECTIVE_ROLES | _EXAMPLE_ROLES | _CHECK_ROLES
# Trần theo gói cao nhất: trần riêng từng gói do approved_outline_for kiểm và báo lỗi rõ. Trần cũ 40 còn sót từ trước
# khi Ultra lên 50 slide đã cắt âm thầm dàn ý 50 mục duyệt trên web về 40 (13/12).
_MAX_OUTLINE_SLIDES = ULTRA_SLIDE_LIMIT_MAX


class OutlineReady(Exception):
    """Báo dàn ý đã lập xong khi người dùng muốn duyệt dàn ý trước (`_outline_only`).

    Không phải lỗi: đây là điểm dừng của bước "lập dàn ý". Nơi gọi bắt ngoại lệ này, trả `plan` cho người dùng
    xem và lưu `context` (nguồn đã chuẩn bị, chế độ, ngôn ngữ) để bước viết bài sau đó dùng lại, khỏi đọc và tóm
    tắt tài liệu lần nữa.
    """

    def __init__(self, plan: Dict[str, Any], context: Dict[str, Any]):
        """`plan` là dàn ý đã lập, `context` là ngữ cảnh để viết bài tiếp sau khi người dùng duyệt xong."""
        super().__init__("outline ready for review")
        self.plan = plan
        self.context = context


def merge_reviewed_outline(plan: Dict[str, Any], reviewed: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Ghép dàn ý người dùng đã sửa vào dàn ý AI lập, trả về dàn ý mới để viết bài.

    `reviewed` là danh sách slide theo thứ tự mới; mỗi slide có `title`, `purpose` và `source_index` (vị trí trong
    dàn ý của AI, None nếu là slide người dùng thêm). Slide giữ vai trò, bố cục, ý bắt buộc của slide gốc; slide
    thêm mới là slide nội dung thường. Bìa luôn ở đầu, slide tổng kết luôn ở cuối. Các yêu cầu (`requirement_spec`)
    chỉ giữ những yêu cầu còn slide mang chúng, và đánh lại số slide: người dùng đã xoá hay viết lại slide nào thì yêu
    cầu của slide đó coi như người dùng không cần nữa, để bước viết không viết lại nội dung cũ dưới tiêu đề mới và
    bước soát sau không tự thêm lại.
    """
    original = [item for item in (plan.get("outline") or []) if isinstance(item, dict)]
    items: List[Dict[str, Any]] = []
    new_index_of: Dict[int, int] = {}
    # A slide the user rewrote no longer carries the requirements planned for its old wording.
    rewritten: set = set()
    for position, entry in enumerate(reviewed[:_MAX_OUTLINE_SLIDES]):
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title") or "").strip()[:200]
        purpose = str(entry.get("purpose") or "").strip()[:600]
        if not title:
            continue
        try:
            source_index = int(entry.get("source_index"))
        except (TypeError, ValueError):
            source_index = -1
        base = dict(original[source_index]) if 0 <= source_index < len(original) else {
            "pedagogical_role": "concept",
            "layout_hint": "text_only",
            "required_components": [],
        }
        if 0 <= source_index < len(original):
            # A rewritten title or purpose replaces what the components were derived from.
            if title != str(base.get("title") or "").strip() or purpose != str(base.get("purpose") or "").strip():
                base["required_components"] = []
                rewritten.add(source_index)
            else:
                new_index_of[source_index] = len(items)
        base.update(title=title, purpose=purpose or title)
        items.append(base)
    if len(items) < 2:
        raise ValueError("a reviewed outline needs at least a cover and a closing slide")
    items[0]["layout_hint"] = "intro"
    items[-1]["layout_hint"] = "thankyou"
    items[-1]["pedagogical_role"] = "summary"
    for item in items[1:-1]:
        if str(item.get("layout_hint") or "").strip().lower() in _INTRO_LAYOUTS | _CLOSING_LAYOUTS:
            item["layout_hint"] = "text_only"
        if str(item.get("pedagogical_role") or "").strip().lower() not in _SLIDE_ROLES:
            item["pedagogical_role"] = "concept"
    for number, item in enumerate(items, start=1):
        item["index"] = number

    requirements: List[Dict[str, Any]] = []
    for requirement in plan.get("requirement_spec") or []:
        if not isinstance(requirement, dict):
            continue
        assigned: List[int] = []
        for value in requirement.get("assigned_slide_indices") or []:
            try:
                assigned.append(int(value))
            except (TypeError, ValueError):
                continue
        if not assigned:
            requirements.append(dict(requirement))
            continue
        # The planner numbers slides from 1; accept 0-based lists too.
        zero_based = 0 in assigned
        kept = sorted({
            new_index_of[value if zero_based else value - 1] + (0 if zero_based else 1)
            for value in assigned
            if (value if zero_based else value - 1) in new_index_of
        })
        if kept:
            requirements.append(dict(requirement, assigned_slide_indices=kept))
    return {**plan, "outline": items, "requirement_spec": requirements, "_reviewed_by_user": True}


def _deck_claim_texts(deck: Any) -> List[str]:
    """Gom các đoạn chữ của bài (tiêu đề, ghi chú, gạch đầu dòng) để kiểm tra số liệu có trong nguồn không."""
    if not isinstance(deck, dict):
        return []
    texts: List[str] = []
    for slide in deck.get("slides") or []:
        if not isinstance(slide, dict):
            continue
        texts.extend([str(slide.get("title") or ""), str(slide.get("notes") or "")])
        texts.extend(str(value) for value in (slide.get("bullets") or []))
        table = slide.get("table")
        if isinstance(table, dict):
            texts.extend(str(value) for value in (table.get("headers") or []))
            for row in table.get("rows") or []:
                if isinstance(row, list):
                    texts.extend(str(value) for value in row)
    return texts


def _valid_outline(
    plan: Any,
    target_slides: int,
    presentation_mode: str,
    *,
    require_lecture_roles: bool = True,
) -> bool:
    """Dàn ý hợp lệ khi đủ số slide, slide nào cũng có tiêu đề và mục đích, mở bằng bìa, kết bằng slide tổng kết, vai trò nằm trong 7 vai trò cho phép, và (bài giảng từ 6 slide) đủ mục tiêu, ví dụ, kiểm tra."""
    if not isinstance(plan, dict):
        return False
    outline = plan.get("outline")
    if not isinstance(outline, list) or len(outline) != target_slides:
        return False
    if not all(
        isinstance(item, dict)
        and str(item.get("title") or "").strip()
        and str(item.get("purpose") or "").strip()
        for item in outline
    ):
        return False
    first_layout = str(outline[0].get("layout_hint") or "").strip().lower()
    last_layout = str(outline[-1].get("layout_hint") or "").strip().lower()
    last_role = str(outline[-1].get("pedagogical_role") or "").strip().lower()
    if first_layout not in _INTRO_LAYOUTS:
        return False
    if last_layout not in _CLOSING_LAYOUTS and last_role != "summary":
        return False
    if require_lecture_roles and any(
        str(item.get("pedagogical_role") or "").strip().lower() not in _SLIDE_ROLES for item in outline
    ):
        return False
    if require_lecture_roles and presentation_mode == "lecture" and target_slides >= 6:
        roles = {
            str(item.get("pedagogical_role") or "").strip().lower()
            for item in outline[1:-1]
        }
        if not roles.intersection(_OBJECTIVE_ROLES):
            return False
        if not roles.intersection(_EXAMPLE_ROLES):
            return False
        if not roles.intersection(_CHECK_ROLES):
            return False
    return True


def _authored_deck_problems(
    deck: Any,
    target_slides: int,
    *,
    enforce_density: bool = True,
) -> List[str]:
    """Liệt kê từng chỗ bài đã viết sai hợp đồng (số slide, thiếu tiêu đề hay gạch đầu dòng, quá dày chữ, slide cuối
    không phải tổng kết), bằng lời cụ thể để gửi lại cho AI sửa đúng chỗ và ghi log khi vẫn sai."""
    if not isinstance(deck, dict) or not isinstance(deck.get("slides"), list):
        return ["the reply is not a JSON object with a slides list"]
    slides = deck["slides"]
    problems: List[str] = []
    if len(slides) != target_slides:
        problems.append(f"the deck has {len(slides)} slides but locked_outline has {target_slides}; write exactly one slide per outline item")
    empty = [
        number for number, slide in enumerate(slides, start=1)
        if not isinstance(slide, dict) or not str(slide.get("title") or "").strip() or not isinstance(slide.get("bullets"), list)
    ]
    if empty:
        problems.append(f"slides {empty} need a title and a bullets list")
    if slides and isinstance(slides[-1], dict) and str(slides[-1].get("pedagogical_role") or "").strip().lower() != "summary":
        problems.append("the last slide must keep pedagogical_role=summary")
    if not enforce_density or empty:
        return problems
    for number, slide in enumerate(slides, start=1):
        bullets = slide.get("bullets") or []
        role = str(slide.get("pedagogical_role") or "").strip().lower()
        if number == 1:
            limit = 4
        elif number == len(slides):
            limit = 6
        elif role in _EXAMPLE_ROLES | _CHECK_ROLES:
            limit = 10   # the prompt asks 3-8 lines; two over is tolerated
        else:
            limit = 8
        # Lines shown, not list items: three items of five lines each filled a worked example with twelve lines of
        # 9px text (bài vòng lặp Python 13/12). A program block (a multi-line item with indented lines) is laid
        # out on its own and is not counted.
        shown = sum(
            0 if re.search(r"\n[ \t]{2,}\S", str(b)) else max(1, len(str(b).strip().splitlines())) for b in bullets
        )
        if shown > limit:
            problems.append(f"slide {number} shows {shown} lines; keep at most {limit} and move detail to notes")
    return problems


def _density_rule(presentation_mode: str) -> str:
    """Độ dày chữ trên slide. Bài thuyết trình nói là chính nên slide gọn; bài giảng là tài liệu sinh viên đọc và
    học lại, nên mỗi ý là một câu đủ nghĩa kèm chi tiết, ví dụ của nguồn chứ không chỉ là một nhãn ngắn."""
    if presentation_mode == "lecture":
        return (
            "Slide density for a lecture students read and study from: cover 1-3 bullets, ordinary slides 4-6 "
            "bullets, closing 3-5 bullets, example/check slides 3-8 lines, code slides at most 10 lines. Each bullet "
            "restates one point in your own words as a complete statement of 12-28 words and keeps the concrete "
            "detail that makes the point (the reason, the defining property, the example, the number); never copy "
            "a source sentence or paragraph, and never write a bare label that only names the topic. Each slide "
            "holds only what its own outline item's title and purpose cover, whatever order the source uses. "
            "Ordinary slides hold about 400-750 visible characters, slides with an image about 350-600. Never dump "
            "a long document or full program into one slide."
        )
    return (
        "Keep visual density presentation-ready: cover 1-3 bullets, ordinary slides 3-6 bullets, closing 2-5 "
        "bullets, example/check slides 3-6 visible prompts, and code slides at most 10 concise lines. Never dump a "
        "long document or full program into one slide. Keep ordinary visible content near 500 characters and never "
        "exceed about 760 characters when an image is useful. Every bullet is ONE line of at most 18 words (a "
        "'Label: explanation' bullet counts its label); the reasoning, examples and second clauses belong in "
        "speaker notes."
    )


_RESULT_ROLES = {"worked_example", "demonstration"}
_ANSWER_ROLES = {"knowledge_check", "practice"}

_ROLE_FIELDS_RULE = (
    "Every worked_example or demonstration slide also returns \"result\": the concrete result it reaches (the "
    "numbers, values or program output), never a promise to show it later. Every knowledge_check or practice slide "
    "also returns \"answers\": one concrete answer per question or task on that slide, in order. "
)

_FILL_ROLE_FIELD = (
    "Complete one slide of a lecture. For a worked example or demonstration, reply {\"result\": string}: the "
    "concrete result the slide reaches from its own data (the numbers, values or the program output). For a knowledge "
    "check or practice slide, reply {\"answers\": [string]}: one concrete answer per question or task, in order. "
    "Write in the language of the slide. Return strict JSON only."
)


# A number that is data rather than a step or question number: two or more digits, or a decimal ("24", "0.5").
_DATA_NUMBER = re.compile(r"\d{2,}|\d+[.,]\d+")


def _missing_role_field(slide: Any) -> str:
    """Trường bắt buộc mà slide còn thiếu theo vai trò: "result", "answers" hoặc "" nếu đủ.

    Một trường có chữ nhưng không mang thông tin cũng tính là thiếu, vì model nhỏ hay điền cho có:
    - kết quả chỉ lặp lại chữ đã có trên slide ("Tổng hợp kết quả tính toán"), hoặc slide làm trên dữ liệu số mà kết
      quả không có con số nào;
    - đáp án chỉ lặp lại câu hỏi.
    """
    role = _role(slide)
    shown = _folded_text(" ".join([str(slide.get("title") or "")] + [str(b) for b in slide.get("bullets") or []]))
    if role in _RESULT_ROLES:
        result = _folded_text(slide.get("result"))
        data = " ".join([shown, _folded_text(slide.get("notes"))])
        if not result or result in shown or (_DATA_NUMBER.search(data) and not re.search(r"\d", result)):
            return "result"
    if role in _ANSWER_ROLES:
        answers = [_folded_text(a) for a in slide.get("answers") or [] if str(a or "").strip()] \
            if isinstance(slide.get("answers"), list) else []
        if not [answer for answer in answers if answer not in shown]:
            return "answers"
    return ""


def _role_field_problems(deck: Any) -> List[str]:
    """Các slide thiếu trường bắt buộc theo vai trò, bằng lời để gửi vào vòng sửa của bước viết bài."""
    slides = deck.get("slides") if isinstance(deck, dict) else None
    problems = []
    for number, slide in enumerate(slides or [], start=1):
        missing = _missing_role_field(slide)
        if missing == "result":
            problems.append(f"slide {number} is a worked example: give the concrete result it reaches in \"result\"")
        elif missing == "answers":
            problems.append(f"slide {number} is a check or practice slide: give one answer per question in \"answers\"")
    return problems


async def _fill_role_fields(content_extractor: Any, deck: Any, language: str) -> Any:
    """Hỏi riêng từng slide còn thiếu trường bắt buộc (một lời gọi mỗi slide, chạy song song); slide vẫn thiếu thì để
    nguyên và ghi log, không làm hỏng cả bài."""
    slides = deck.get("slides") if isinstance(deck, dict) else None
    targets = [(index, slide) for index, slide in enumerate(slides or []) if _missing_role_field(slide)]
    if not targets:
        return deck

    async def fill(slide: Dict[str, Any]) -> Dict[str, Any]:
        """Một lời gọi xin trường còn thiếu cho một slide."""
        payload = {key: slide.get(key) for key in ("title", "bullets", "notes", "pedagogical_role")}
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _FILL_ROLE_FIELD},
             {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            max_tokens=900,
            temperature=0.0,
            json_mode=True,
        )
        parsed = parse_json_response(raw)
        return parsed if isinstance(parsed, dict) else {}

    replies = await asyncio.gather(*(fill(slide) for _, slide in targets), return_exceptions=True)
    still = []
    for (index, slide), reply in zip(targets, replies):
        if isinstance(reply, dict):
            if _missing_role_field(slide) == "result" and str(reply.get("result") or "").strip():
                slide["result"] = str(reply["result"]).strip()
            elif _missing_role_field(slide) == "answers" and isinstance(reply.get("answers"), list):
                slide["answers"] = [str(a).strip() for a in reply["answers"] if str(a or "").strip()]
        if _missing_role_field(slide):
            still.append(index + 1)
    print(f"[outline_first] role fields filled for slides {[i + 1 for i, _ in targets if i + 1 not in still]}"
          + (f"; still missing on slides {still}" if still else ""))
    return deck


def _folded_text(value: Any) -> str:
    """Chữ thường, gộp khoảng trắng, để so một kết quả hay đáp án đã có trong chữ của slide chưa."""
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _carries(text: str, value: str) -> bool:
    """`text` đã mang `value` chưa: có đủ mọi con số của value (cách diễn đạt có thể khác), hoặc có nguyên văn value."""
    numbers = re.findall(r"\d+(?:[.,]\d+)?", value)
    if numbers:
        return all(number in text for number in numbers)
    return _folded_text(value) in _folded_text(text)


def _numbers(text: Any) -> Set[str]:
    """Các con số trong một đoạn chữ, dấu phẩy thập phân coi như dấu chấm."""
    return {number.replace(",", ".") for number in re.findall(r"\d+(?:[.,]\d+)?", str(text or ""))}


def _same_example(slide: Dict[str, Any], entry: Dict[str, Any]) -> bool:
    """Slide còn giữ đủ dữ kiện của ví dụ lúc viết bài: kết quả đã ghi lúc đó chỉ đúng với đúng các dữ kiện đó."""
    return set(entry.get("givens") or []) <= _numbers(" ".join(map(str, slide.get("bullets") or [])))


def _place_role_fields(slide: Dict[str, Any], entry: Dict[str, Any]) -> bool:
    """Đặt kết quả lên slide và đáp án vào ghi chú nếu chúng chưa có ở đó; trả True nếu có thêm gì."""
    added = False
    result = str(entry.get("result") or "").strip()
    if result and _role(slide) in _RESULT_ROLES and _same_example(slide, entry):
        bullets = slide.get("bullets") if isinstance(slide.get("bullets"), list) else []
        # A bullet under the result label is the result, even when a later pass reworded it or corrected its value:
        # adding the stored one again would repeat it, or bring back a value the recompute check had fixed.
        label = f"{entry.get('result_label') or ''}:".casefold()
        labelled = len(label) > 1 and any(str(bullet).strip().casefold().startswith(label) for bullet in bullets)
        # The AI read the slide when it was written and found the result already stated in other words ("Output:"
        # and the printed lines): as long as those bullets are still there, the result is on the slide.
        shown = bool(set(entry.get("shown_in") or []) & {str(bullet) for bullet in bullets})
        if not labelled and not shown and not _carries(" ".join(map(str, bullets)), result):
            slide["bullets"] = [*bullets, f"{entry['result_label']}: {result}"]
            added = True
    answers = [str(a).strip() for a in entry.get("answers") or [] if str(a or "").strip()]
    if answers and _role(slide) in _ANSWER_ROLES:
        notes = str(slide.get("notes") or "")
        if sum(_carries(notes, answer) for answer in answers) * 2 < len(answers) or not any(_carries(notes, a) for a in answers):
            key = " ".join(f"{number}) {answer}" for number, answer in enumerate(answers, start=1))
            slide["notes"] = f"{notes.rstrip()}\n{entry['answers_label']}: {key}".strip()
            added = True
    return added


_RESULT_SHOWN_SYSTEM = (
    "Each item is a worked-example slide and the result its example arrives at. Judge by meaning, in any wording, "
    "language or format (a value, printed output, a final line): does some bullet already state that result? "
    "Return strict JSON only: {\"shown\":[index]} with the indexes of the items whose bullets already state it."
)


async def _results_shown_in_words(content_extractor, candidates: Dict[int, tuple]) -> Set[int]:
    """Hỏi AI một lần: slide nào đã nêu kết quả bằng cách diễn đạt khác (nên không cần thêm dòng "Kết quả:")."""
    if not candidates:
        return set()
    items = [{"index": index, "bullets": bullets, "result": result} for index, (bullets, result) in candidates.items()]
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _RESULT_SHOWN_SYSTEM},
             {"role": "user", "content": json.dumps(items, ensure_ascii=False)}],
            max_tokens=120,
            temperature=0.0,
            json_mode=True,
        )
    except Exception as error:
        print(f"[outline_first] result check failed: {error}")
        return set()
    parsed = parse_json_response(raw)
    shown = parsed.get("shown") if isinstance(parsed, dict) else None
    return {value for value in shown or [] if isinstance(value, int) and value in candidates}


async def _show_role_fields(content_extractor, deck: Any, language: str) -> None:
    """Đưa kết quả lên slide và đáp án vào ghi chú khi chúng chưa có ở đó, bỏ hai trường phụ khỏi slide, và ghi lại
    chúng ở cấp bài (`_role_fields`) để `restore_role_fields` đặt lại nếu một lượt soát sau làm mất.

    So chữ chỉ biết slide đã có kết quả khi có đủ con số hay nguyên văn; slide nào so chữ thấy thiếu thì AI đọc lại
    xem kết quả có được nêu bằng cách khác không, để không thêm một dòng "Kết quả:" nói lại điều slide đã nói."""
    slides = deck.get("slides") if isinstance(deck, dict) else None
    titles = " ".join(str(slide.get("title") or "") for slide in slides or [] if isinstance(slide, dict))
    vietnamese = language == "vi" or (language not in ("vi", "en") and bool(re.search(r"[À-ỹ]", titles)))
    result_label, answers_label = ("Kết quả", "Đáp án") if vietnamese else ("Result", "Answers")
    kept: Dict[str, Any] = {}
    for index, slide in enumerate(slides or []):
        if not isinstance(slide, dict):
            continue
        entry = {
            "result": str(slide.pop("result", "") or "").strip(),
            "answers": [str(a).strip() for a in slide.pop("answers", None) or [] if str(a or "").strip()],
            "result_label": result_label,
            "answers_label": answers_label,
        }
        bullets_text = " ".join(map(str, slide.get("bullets") or []))
        entry["givens"] = sorted(_numbers(bullets_text) - _numbers(entry["result"]))
        if entry["result"] or entry["answers"]:
            kept[str(index)] = entry
    candidates = {}
    for key, entry in kept.items():
        slide = slides[int(key)]
        bullets = [str(bullet) for bullet in slide.get("bullets") or []]
        if entry["result"] and _role(slide) in _RESULT_ROLES and not _carries(" ".join(bullets), entry["result"]):
            candidates[int(key)] = (bullets, entry["result"])
    for index in await _results_shown_in_words(content_extractor, candidates):
        kept[str(index)]["shown_in"] = candidates[index][0]
    for key, entry in kept.items():
        _place_role_fields(slides[int(key)], entry)
    if kept and isinstance(deck, dict):
        deck["_role_fields"] = kept


def restore_role_fields(deck: Any) -> Any:
    """Sau mọi lượt soát và viết lại: kết quả và đáp án mà bước viết bài đã bảo đảm phải còn trên slide. Lượt nào
    làm mất (ví dụ coi "Kết quả: ..." là lặp ý mà bỏ đi) thì đặt lại, vì đó là nội dung bắt buộc chứ không phải văn phong.
    Ví dụ đã được viết lại với dữ kiện khác thì không đặt lại kết quả cũ: nó sẽ trái với kết quả mới trên slide."""
    entries = deck.get("_role_fields") if isinstance(deck, dict) else None
    slides = deck.get("slides") if isinstance(deck, dict) else None
    if not isinstance(entries, dict) or not isinstance(slides, list):
        return deck
    restored = [int(index) + 1 for index, entry in entries.items()
                if index.isdigit() and int(index) < len(slides) and isinstance(slides[int(index)], dict)
                and _place_role_fields(slides[int(index)], entry)]
    if restored:
        print(f"[outline_first] restored results or answers a later pass removed on slides {restored}")
    return deck


def _valid_authored_deck(
    deck: Any,
    target_slides: int,
    *,
    enforce_density: bool = True,
) -> bool:
    """Bài đã viết hợp lệ khi `_authored_deck_problems` không còn lỗi nào."""
    return not _authored_deck_problems(deck, target_slides, enforce_density=enforce_density)


def _unwrap_nested_deck(deck: Any) -> Any:
    """Model đôi khi bọc cả bài thêm một lớp: {"slides":[{"title":..,"slides":[...]}]}. Khi danh sách slide chỉ có
    đúng một phần tử và phần tử đó lại mang danh sách "slides" riêng thì đó là bài thật, lấy bài bên trong."""
    while isinstance(deck, dict):
        slides = deck.get("slides")
        if not (isinstance(slides, list) and len(slides) == 1 and isinstance(slides[0], dict)
                and isinstance(slides[0].get("slides"), list)):
            break
        print("[outline_first] authored deck was wrapped in an extra slides layer; using the inner deck")
        deck = {**{k: v for k, v in deck.items() if k != "slides"}, **slides[0]}
    return deck


def _align_to_outline(deck: Any, plan: Dict[str, Any]) -> Any:
    """Bài viết ra thừa vài slide so với dàn ý: ghép lần lượt từng mục dàn ý với slide cùng tiêu đề và bỏ slide
    thừa không ứng với mục nào. Không ghép được trọn vẹn thì để nguyên cho bước sửa."""
    outline = [item for item in plan.get("outline") or [] if isinstance(item, dict)]
    slides = deck.get("slides") if isinstance(deck, dict) else None
    if not isinstance(slides, list) or not outline or not 0 < len(slides) - len(outline) <= 3:
        return deck

    def folded(value: Any) -> str:
        """Chuỗi chữ thường, bỏ dấu câu và khoảng trắng thừa, để so hai tiêu đề không phụ thuộc cách viết."""
        return re.sub(r"\W+", " ", str(value or "")).strip().casefold()

    kept = []
    position = 0
    for item in outline:
        title = folded(item.get("title"))
        match = None
        for candidate in range(position, len(slides)):
            other = folded(slides[candidate].get("title") if isinstance(slides[candidate], dict) else "")
            if title and other and (title == other or title in other or other in title):
                match = candidate
                break
        if match is None:
            # The model retitled the slides, so titles cannot pair them: pair by what each slide says instead.
            kept = _best_alignment(outline, slides)
            if kept is None:
                return deck
            break
        kept.append(match)
        position = match + 1
    dropped = [index + 1 for index in range(len(slides)) if index not in kept]
    print(f"[outline_first] authored deck had extra slides {dropped}; kept one slide per outline item")
    return {**deck, "slides": [slides[index] for index in kept]}


def _best_alignment(outline: List[Dict[str, Any]], slides: List[Any]) -> Optional[List[int]]:
    """Slide nào của bài viết thừa ứng với mục dàn ý nào, khi tiêu đề đã bị viết lại và không ghép theo tên được.

    Chọn n slide giữ thứ tự (bìa là slide đầu, slide kết là slide cuối) sao cho tổng độ giống chữ giữa mục dàn ý
    và slide là lớn nhất; slide còn lại là slide thừa. Trước đây một slide thừa mà tiêu đề bị đổi làm hỏng cả bài
    (bài khí hậu 12/12: 11 slide cho dàn ý 10 mục, sửa lại vẫn thế, bài bị huỷ)."""
    n, m = len(outline), len(slides)
    if n < 3 or m <= n or not all(isinstance(slide, dict) for slide in slides):
        return None

    def words(*parts: Any) -> set:
        return {w for w in re.findall(r"\w+", " ".join(str(part or "") for part in parts).casefold()) if len(w) > 1}

    item_words = [words(item.get("title"), item.get("purpose")) for item in outline]
    slide_words = [words(slide.get("title"), *(slide.get("bullets") or [])[:3]) for slide in slides]

    def similarity(i: int, j: int) -> float:
        a, b = item_words[i], slide_words[j]
        return len(a & b) / len(a | b) if a and b else 0.0

    NEG = float("-inf")
    best = [[NEG] * m for _ in range(n)]
    came = [[-1] * m for _ in range(n)]
    best[0][0] = similarity(0, 0)                      # the cover stays the first slide
    for i in range(1, n):
        for j in range(i, m - (n - 1 - i)):
            previous = max(range(i - 1, j), key=lambda k: best[i - 1][k], default=None)
            if previous is None or best[i - 1][previous] == NEG:
                continue
            best[i][j] = best[i - 1][previous] + similarity(i, j)
            came[i][j] = previous
    if best[n - 1][m - 1] == NEG:                       # the closing stays the last slide
        return None
    kept = [m - 1]
    for i in range(n - 1, 0, -1):
        kept.append(came[i][kept[-1]])
    kept = kept[::-1]
    # With no shared words there is nothing to choose by: leave the deck to the repair step instead of dropping a
    # slide at random.
    middle = [similarity(i, kept[i]) for i in range(1, n - 1)]
    if not middle or sum(value >= 0.1 for value in middle) * 2 < len(middle):
        return None
    return kept


_CODE_FENCE = re.compile(r"^\s*```[A-Za-z0-9_+-]*[ \t]*\r?\n?|\r?\n?```\s*$")


def _fold_code(deck: Any) -> Any:
    """Chương trình model viết trong trường `code` (nhiều dòng thật, có thụt lề) thành một ý cuối slide.

    Để code lẫn trong các ý, model viết thành một câu liền ("Mã nguồn Python: class Stack: def push(self...; ...")
    nên slide không dựng được khối code (bài ngăn xếp 13/12). Trường riêng cho model chỗ để viết từng dòng."""
    for slide in (deck.get("slides") if isinstance(deck, dict) else None) or []:
        if not isinstance(slide, dict) or "code" not in slide:
            continue
        code = slide.pop("code")
        text = _CODE_FENCE.sub("", str(code or "").replace("\r\n", "\n")).rstrip()
        if not text.strip():
            continue
        bullets = [b for b in (slide.get("bullets") or []) if isinstance(b, str)]
        # A copy of the program already among the bullets (same first line) is not added twice.
        first = text.strip().splitlines()[0].strip()
        if any(first and first in b and "\n" in b for b in bullets):
            continue
        slide["bullets"] = [*bullets, text]
    return deck


def _keep_outline_roles(deck: Any, plan: Dict[str, Any]) -> Any:
    """Dàn ý đã khoá thì vai trò từng slide lấy theo dàn ý: model viết bài hay đổi nhãn vai trò (nhất là slide cuối)
    dù nội dung vẫn đúng dàn ý, và một cái nhãn sai không đáng để viết lại cả bài."""
    deck = _fold_code(deck)
    outline = plan.get("outline") or []
    slides = deck.get("slides") if isinstance(deck, dict) else None
    if not isinstance(slides, list) or len(slides) != len(outline):
        return deck
    for slide, item in zip(slides, outline):
        role = str(item.get("pedagogical_role") or "").strip().lower() if isinstance(item, dict) else ""
        if isinstance(slide, dict) and role in _SLIDE_ROLES:
            slide["pedagogical_role"] = role
    # The closing slide is a summary by contract, even when the outline only marked its layout.
    if isinstance(slides[-1], dict):
        slides[-1]["pedagogical_role"] = "summary"
    return deck


def _sparse_document_guidance(grounding_policy: Any, source: str) -> str:
    """Lời dặn thêm khi tài liệu nguồn quá ít dữ kiện (dưới 120 từ): không bịa thêm để lấp đủ số slide."""
    if not (grounding_policy.source_is_authoritative and len(source.split()) < 120):
        return ""
    return (
        "SPARSE DOCUMENT: The source has few distinct facts. Allocate the exact slide count across supported "
        "facts and different views of those same facts; a chart or table may show the same data without asserting "
        "a new cause. Use explicitly labelled discussion questions if needed. Do not create a slide about causes, "
        "strategy, challenges, lessons, or future plans unless the source actually states them. "
    )


async def generate_outline_first_deck(
    content_extractor,
    *,
    source_text: str,
    user_instruction: str,
    target_slides: int,
    presentation_mode: str,
    language: str,
    content_plan: Optional[Dict[str, Any]] = None,
    approved_plan: Optional[Dict[str, Any]] = None,
    request: str = "",
) -> Dict[str, Any]:
    """Lập dàn ý đúng `target_slides` slide, khoá nó, rồi viết nội dung bám theo dàn ý.

    `request` là lời người dùng gõ khi `user_instruction` rỗng (đề gõ thẳng, không kèm file): khi đó `source_text`
    là bản nháp AI viết từ đề, nên các bước soát dàn ý theo yêu cầu (slide độn, bìa, vai trò) cần đề gốc này.

    Gọi AI tối đa 4 lần:
      1. Người lập dàn ý: đổi yêu cầu thành danh sách `requirement_spec` (từng ý phải có) và `outline` (mỗi slide
         một tiêu đề, mục đích, vai trò sư phạm, bố cục). Sai hợp đồng (thiếu slide, thiếu bìa/kết, vai trò lạ)
         thì gửi lại một lần kèm lý do.
      2. Người viết: viết tiêu đề, gạch đầu dòng, ghi chú cho từng slide theo đúng dàn ý. Quá dày chữ hoặc có số
         liệu không có trong nguồn thì gửi lại một lần.

    Duyệt dàn ý: khi `content_extractor._outline_only` bật, hàm dừng sau bước 1 bằng `OutlineReady`. Khi có
    `approved_plan` (dàn ý người dùng đã duyệt, xem `merge_reviewed_outline`), bỏ qua bước 1 và viết theo đúng
    dàn ý đó; số slide là số slide của dàn ý.
    """
    if isinstance(approved_plan, dict) and approved_plan.get("outline"):
        target_slides = len(approved_plan["outline"])
    target_slides = max(2, int(target_slides))
    # A typed request reaches here as a drafted document; the planner and the author still read the words the user
    # typed (with the purpose brief and its limits, such as "no prices") as the instruction.
    user_instruction = str(user_instruction or request or "")
    source = str(source_text or "")[:SOURCE_BUDGET_MAX]
    grounding_policy = policy_for_extractor(content_extractor, source)
    sparse_document_guidance = _sparse_document_guidance(grounding_policy, source)
    planner_payload = {
        "source": source,
        "user_instruction": str(user_instruction or ""),
        "target_slides": target_slides,
        "presentation_mode": presentation_mode,
        "output_language": language,
        "grounding_policy": grounding_policy.to_dict(),
    }
    if isinstance(content_plan, dict) and content_plan.get("sections"):
        planner_payload["content_plan"] = content_plan
    planner_messages = [{
        "role": "system",
        "content": (
            "You are a senior presentation architect. Convert the complete user instruction into an atomic "
            "requirement_spec, then design an exact-count outline before any slide prose is written. Treat every "
            "named topic, example, comparison, error, correction, formula, data item, exercise, audience constraint, "
            "language, scope, and requested depth as mandatory. "
            f"{grounding_policy.instruction_block()} "
            f"{sparse_document_guidance}"
            "When the source is a document divided into headed sections and the request covers the document (or a "
            "chapter of it), every section that teaches content gets at least one body item: give small sections "
            "a shared item instead of dropping them, and never leave a section for the closing slide to mention "
            "first. "
            "requirement_spec must contain the user's explicit requirements and requirements necessarily implied by "
            "the requested scope. Do not promote every optional source detail into a mandatory requirement. Put "
            "useful source enrichment in outline.required_components instead. "
            "deck_title names the subject of the whole deck in a few words, so it can be told apart from other decks "
            "in a list; it is never a section label (an introduction, an overview, a summary). "
            "Slide 1, the cover, is made in code from deck_title, so do not plan it: outline lists only slides 2 "
            "through target_slides (target_slides - 1 items, indexed from 2). In a lecture of six or more slides, item 2 "
            "is the learning_objectives item: titled as the lesson's objectives, it states what learners will be able "
            "to do and teaches nothing yet, so teaching starts at item 3. Otherwise item 2 already presents content. The source's own title page "
            "(its title, subtitle, author, team or date) belongs to the cover, never to a body slide. "
            "The last item must use layout_hint=thankyou and "
            "pedagogical_role=summary; it may synthesize, recommend a next step, or invite questions, but must not "
            "introduce a new lesson topic or exercise. Every topic, part, example or exercise the request names gets its "
            "own slide first; the default lesson frame never takes the place of one of them. Only with the slides "
            "that remain, in lecture mode with at least six slides, add a separate "
            "learning_objectives item as item 2, a worked_example/demonstration/practice item, and a knowledge_check "
            "or practice item after its prerequisite concepts, unless the request already asks for them (then "
            "those slides are the request's own). Allocate one clear purpose per slide. "
            f"{_ROLE_CONTRACT}"
            "In presentation mode, do not add a learning-objectives slide, knowledge check, practice, or worked "
            "example unless the user explicitly requests it. In presentation mode the body follows the arc the "
            "request sets out: when it names parts (for example the context, the results and the conclusion; the "
            "user's problem, the solution and its benefits; the current situation, the solution and the steps), "
            "cover each named part with its own body slide, in that order, and finish one part before starting the "
            "next, starting at item 2. Without named parts, open with why the "
            "subject matters, then the main points, then what follows from them. Never spend a slide on an agenda, "
            "a transition or a repeat of another slide, and keep a single closing slide (the conclusion or next "
            "step) with no separate thank-you slide. Allocate the available body slides to every named "
            "analysis topic, comparison, roadmap, metric, and recommendation before adding enrichment. Never merge "
            "two explicitly requested major sections merely to make room for an unrequested teaching device. "
            "Ensure every atomic requirement is assigned to at least one slide index (2 through target_slides). "
            "When content_plan is provided, use its importance, complexity, source_refs, and recommended_slides as "
            "the section coverage budget. Cover every section with recommended_slides > 0; do not allocate slides "
            "from source text length alone. Sections with zero allocation must not be silently merged into an "
            "unrelated topic; include them only when another section's purpose genuinely covers them. "
            "Return strict JSON only: {\"deck_title\":string,\"requirement_spec\":[{\"id\":string,"
            "\"description\":string,\"required_components\":[string],\"assigned_slide_indices\":[number],"
            "\"priority\":\"mandatory|supporting\"}],"
            "\"outline\":[{\"index\":number,\"title\":string,\"purpose\":string,"
            "\"required_components\":[string],\"pedagogical_role\":string,\"layout_hint\":string}]}."
        ),
    }, {"role": "user", "content": json.dumps(planner_payload, ensure_ascii=False)}]
    if isinstance(approved_plan, dict) and approved_plan.get("outline"):
        plan = approved_plan
    else:
        budget = [] if planner_payload.get("content_plan") else await _topic_budget(
            content_extractor, user_instruction, source, target_slides, presentation_mode)
        if budget:
            planner_payload["topic_budget"] = budget
            planner_messages[0]["content"] += (
                " topic_budget shares the slides among the request's topics: the items in each topic's range "
                "(item numbers) are about that topic only, in that order, and that topic's examples and "
                "exercises are among its own items, never gathered at the end. No item falls outside the listed "
                "topics, apart from the learning objectives and the closing."
            )
            planner_messages[1]["content"] = json.dumps(planner_payload, ensure_ascii=False)
        plan = await _plan_outline(
            content_extractor, planner_messages, target_slides, presentation_mode, language=language,
            request=user_instruction,
        )
    if getattr(content_extractor, "_outline_only", False):
        raise OutlineReady(plan, {
            "source": source,
            "content_plan": content_plan if isinstance(content_plan, dict) else None,
            "presentation_mode": presentation_mode,
            "language": language,
            "user_instruction": str(user_instruction or ""),
            # Whether the source is an uploaded document decides the grounding rules of the later steps.
            "is_document_mode": bool(getattr(content_extractor, "_is_document_mode", False)),
        })
    from services.deck.preview import report_preview

    await report_preview(content_extractor, plan.get("outline"), "outline", from_outline=True)
    return await _author_deck(
        content_extractor,
        plan=plan,
        source=source,
        user_instruction=user_instruction,
        presentation_mode=presentation_mode,
        language=language,
        content_plan=content_plan,
        grounding_policy=grounding_policy,
        target_slides=target_slides,
    )


_TITLE_MARKUP = ("$", "\\", "**", "`", "<")
_LANGUAGE_NAMES = {"vi": "Vietnamese", "en": "English"}


def _off_language_slides(slides: List[Any], language: str) -> List[int]:
    """Số thứ tự (từ 1) các slide viết lệch sang ngôn ngữ khác `language`; chỉ kiểm khi biết rõ là "vi" hay "en"."""
    return [
        number
        for number, slide in enumerate(slides, start=1)
        if isinstance(slide, dict) and _detect_language_issues(slide, language)
    ]


def _outline_off_language(outline: List[Dict[str, Any]], language: str) -> bool:
    """Tiêu đề của cả dàn ý, gộp lại, có viết bằng `language` không (từng tiêu đề quá ngắn để đoán riêng)."""
    titles = " ".join(str(item.get("title") or "") for item in outline if isinstance(item, dict))
    return bool(_detect_language_issues({"title": titles}, language))


def _outline_problems(
    plan: Any, target_slides: int, presentation_mode: str, language: str = "auto", *, structure: bool = True
) -> List[str]:
    """Liệt kê từng lỗi cấu trúc của dàn ý bằng lời cụ thể, để gửi lại cho AI sửa đúng chỗ.

    Ngoài hợp đồng cứng của `_valid_outline` còn kiểm: slide mục tiêu phải ngay sau bìa, chỉ một slide kết, không
    quá một slide tổng kết trước slide kết, tiêu đề không chứa ký hiệu định dạng. Model nhỏ hay bỏ qua các quy tắc
    nằm giữa lời dặn dài, nhưng sửa tốt khi được chỉ ra đúng slide sai.
    """
    if not isinstance(plan, dict) or not isinstance(plan.get("outline"), list):
        return ["the reply is not a JSON object with an outline list"]
    outline = [item for item in plan["outline"] if isinstance(item, dict)]
    problems: List[str] = []
    if len(outline) != target_slides:  # left only when code could not fit the count
        problems.append(f"the outline has {len(outline)} items but must have exactly {target_slides}")
    if not outline:
        return problems

    def role(item: Dict[str, Any]) -> str:
        """Vai trò sư phạm của một mục dàn ý, chữ thường."""
        return str(item.get("pedagogical_role") or "").strip().lower()

    def layout(item: Dict[str, Any]) -> str:
        """Gợi ý bố cục (`layout_hint`) của một mục dàn ý, chữ thường."""
        return str(item.get("layout_hint") or "").strip().lower()

    for number, item in enumerate(outline, start=1):
        if not str(item.get("title") or "").strip() or not str(item.get("purpose") or "").strip():
            problems.append(f"item {number} needs a title and a purpose")
        title = str(item.get("title") or "")
        if any(mark in title for mark in _TITLE_MARKUP):
            problems.append(f"item {number} title contains markup or math code; write it as plain text")
    if _outline_off_language(outline, language):
        problems.append(f"titles must be written in {_LANGUAGE_NAMES[language]}, the output_language")
    if structure and layout(outline[0]) not in _INTRO_LAYOUTS:
        problems.append("item 1 must be the cover with layout_hint=intro")
    if structure and layout(outline[-1]) not in _CLOSING_LAYOUTS and role(outline[-1]) != "summary":
        problems.append(
            f"item {len(outline)} must be the closing slide with layout_hint=thankyou and pedagogical_role=summary"
        )
    # The cover's role label is fixed in code (_normalize_structure); it is not worth a whole outline repair.
    unknown = [n for n, item in enumerate(outline, start=1) if n > 1 and role(item) not in _SLIDE_ROLES]
    if unknown:
        problems.append(f"items {unknown} use a pedagogical_role outside the allowed set")
    closings = [n for n, item in enumerate(outline[:-1], start=1) if layout(item) in _CLOSING_LAYOUTS]
    if closings:
        problems.append(
            f"only the last item may be a closing or thank-you slide; items {closings} are closings too, "
            "so give those positions real content"
        )
    body = outline[1:-1]
    body_summaries = [n for n, item in enumerate(body, start=2) if role(item) == "summary"]
    # The closing already sums the lesson up (_with_recap): a recap just before it read as the same slide twice
    # ("Tổng kết và hướng phát triển", then "Tổng kết bài học": bài Java 50 slide 13/12).
    if body_summaries:
        problems.append(
            f"items {body_summaries} are summaries, but the closing slide is the deck's only summary; give "
            "those positions real content"
        )
    if structure and presentation_mode == "lecture" and target_slides >= 6:
        # The cover labelled learning_objectives is a mislabelled cover (fixed in code), not an objectives slide.
        objectives = [n for n, item in enumerate(outline, start=1) if n > 1 and role(item) in _OBJECTIVE_ROLES]
        if not objectives:
            problems.append("add a learning_objectives item as item 2, right after the cover")
        elif objectives != [2]:
            problems.append(
                f"the learning objectives are at item(s) {objectives}; use exactly one "
                "learning_objectives item, at item 2 right after the cover"
            )
        roles = {role(item) for item in body}
        if not roles.intersection(_EXAMPLE_ROLES):
            problems.append("add at least one worked_example, demonstration, or practice item")
        if not roles.intersection(_CHECK_ROLES):
            problems.append("add a knowledge_check or practice item after the concepts it checks")
    return problems


def _normalize_structure(
    plan: Dict[str, Any], presentation_mode: str, *, keep_request_structure: bool = False
) -> Dict[str, Any]:
    """Sửa bằng code phần cấu trúc còn sai sau khi AI đã sửa: slide mục tiêu lên ngay sau bìa, slide kết thừa ở giữa
    thành slide thường, slide tổng kết giữa bài dời về cuối. Số slide của từng yêu cầu được đánh lại."""
    outline = list(plan.get("outline") or [])
    if len(outline) < 2:
        return plan
    for item in outline[1:-1]:
        if str(item.get("layout_hint") or "").strip().lower() in _CLOSING_LAYOUTS:
            item["layout_hint"] = "text_only"
    # The first and last items are the cover and the closing slide by contract, whatever the planner labelled them:
    # a cover marked learning_objectives, or a quiz placed last, would otherwise steer every later review.
    # A cover labelled summary (seen after a repair that moved the cover) would be reviewed as a recap.
    plan = _closing_in_code(plan, presentation_mode)
    outline = list(plan.get("outline") or [])
    outline[0]["pedagogical_role"] = "concept"
    outline[0]["layout_hint"] = "intro"
    if _role(outline[-1]) != "summary":
        print(f"[outline_first] closing item was {_role(outline[-1]) or 'unlabelled'}; made it the summary")
        outline[-1]["pedagogical_role"] = "summary"
    if str(outline[-1].get("layout_hint") or "").strip().lower() not in _CLOSING_LAYOUTS:
        outline[-1]["layout_hint"] = "thankyou"
    if len(outline) >= 4:
        objectives = [i for i in range(1, len(outline) - 1) if _role(outline[i]) in _OBJECTIVE_ROLES]
        if objectives and objectives[0] != 1:
            first = objectives[0]
            plan = _reordered(plan, [0, first, *[i for i in range(1, len(outline)) if i != first]])
            print(f"[outline_first] moved learning objectives from item {first + 1} to item 2")
        elif not objectives and presentation_mode == "lecture" and len(outline) >= 6 and not keep_request_structure:
            plan = _with_lesson_item(plan, "objectives")
    # A request that lists its own parts is the structure: the default lesson frame (objectives, an example, a check)
    # only fills what the request leaves open, so it adds nothing here.
    if presentation_mode == "lecture" and len(plan.get("outline") or []) >= 6 and not keep_request_structure:
        # The lecture contract (objectives, an example, a check) is kept in code, not only asked of the planner.
        for kind, roles in (("example", _EXAMPLE_ROLES), ("check", _CHECK_ROLES)):
            body_roles = {_role(item) for item in (plan.get("outline") or [])[1:-1]}
            if not body_roles.intersection(roles):
                plan = _with_lesson_item(plan, kind)
    if presentation_mode == "lecture":
        plan = _checks_after_teaching(plan)
    return _closing_summaries_last(plan)


# Order of a lesson's body: what is taught (concepts, worked examples, demonstrations), then practice, then the
# knowledge check. Slides of the same kind keep their relative order.
_BODY_STAGE = {"practice": 1, "knowledge_check": 2}


def _checks_after_teaching(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Dời slide luyện tập và kiểm tra ra sau mọi slide giảng và ví dụ của bài giảng.

    Model hay đặt câu kiểm tra trước phần giảng nó hỏi tới, hay ví dụ giải mẫu sau bài luyện tập; đây là lỗi thứ tự
    nên sửa bằng code theo vai trò từng slide, không theo chủ đề. Slide mục tiêu, tổng kết và slide kết giữ chỗ.
    """
    outline = plan.get("outline") or []
    if len(outline) < 5:
        return plan
    fixed_roles = _OBJECTIVE_ROLES | {"summary"}
    body = [i for i in range(1, len(outline) - 1) if _role(outline[i]) not in fixed_roles]
    ordered = sorted(body, key=lambda i: (_BODY_STAGE.get(_role(outline[i]), 0), body.index(i)))
    if ordered == body:
        return plan
    slots = iter(ordered)
    order = [next(slots) if i in body else i for i in range(len(outline))]
    moved = [i + 1 for i in body if _BODY_STAGE.get(_role(outline[i]))]
    print(f"[outline_first] moved practice and check items {moved} after the teaching items")
    return _reordered(plan, order)


def _role(item: Any) -> str:
    """Vai trò sư phạm (`pedagogical_role`) của một mục dàn ý, chữ thường; rỗng nếu mục không phải dict."""
    return str(item.get("pedagogical_role") or "").strip().lower() if isinstance(item, dict) else ""


def _assigned_items(plan: Dict[str, Any]) -> set:
    """Vị trí (từ 0) các mục dàn ý được giao ít nhất một yêu cầu của người dùng."""
    outline = plan.get("outline") or []
    values = []
    for requirement in plan.get("requirement_spec") or []:
        for value in (requirement.get("assigned_slide_indices") or []) if isinstance(requirement, dict) else []:
            try:
                values.append(int(value))
            except (TypeError, ValueError):
                continue
    zero_based = 0 in values
    return {value if zero_based else value - 1 for value in values if 0 <= (value if zero_based else value - 1) < len(outline)}


def _sole_slide_items(plan: Dict[str, Any]) -> set:
    """Vị trí (từ 0) các mục là slide duy nhất của ít nhất một yêu cầu: đổi nội dung mục đó là mất yêu cầu."""
    outline = plan.get("outline") or []
    per_requirement = []
    for requirement in plan.get("requirement_spec") or []:
        values = []
        for value in (requirement.get("assigned_slide_indices") or []) if isinstance(requirement, dict) else []:
            try:
                values.append(int(value))
            except (TypeError, ValueError):
                continue
        per_requirement.append(values)
    zero_based = any(0 in values for values in per_requirement)
    sole = set()
    for values in per_requirement:
        positions = {value if zero_based else value - 1 for value in values}
        positions = {p for p in positions if 0 <= p < len(outline)}
        if len(positions) == 1:
            sole |= positions
    return sole


def _droppable_items(plan: Dict[str, Any], filler: Optional[List[int]] = None) -> List[int]:
    """Các mục giữa bài có thể bỏ mà không mất yêu cầu nào, theo thứ tự nên bỏ trước: mục độn đã được chỉ ra, tổng
    kết thừa, rồi slide khái niệm không gánh yêu cầu nào (từ cuối bài lên). Không bao giờ là bìa, slide kết, slide
    mục tiêu, ví dụ hay bài tập."""
    outline = plan.get("outline") or []
    assigned = _assigned_items(plan)
    body = range(1, len(outline) - 1)
    keep_roles = _OBJECTIVE_ROLES | _EXAMPLE_ROLES | _CHECK_ROLES
    order: List[int] = []
    for number in sorted(set(filler or []), reverse=True):
        if 0 < number - 1 < len(outline) - 1 and _role(outline[number - 1]) not in keep_roles:
            order.append(number - 1)
    summaries = [i for i in body if _role(outline[i]) == "summary"]
    order += [i for i in reversed(summaries[:-1]) if i not in order]
    order += [i for i in reversed(body) if i not in assigned and _role(outline[i]) == "concept" and i not in order]
    return order


def _without_items(plan: Dict[str, Any], dropped: List[int]) -> Dict[str, Any]:
    """Dàn ý sau khi bỏ các mục ở vị trí `dropped`, giữ nguyên thứ tự các mục còn lại."""
    outline = plan.get("outline") or []
    return _reordered(plan, [i for i in range(len(outline)) if i not in set(dropped)])


# Items that are never dropped or merged to meet the slide count: what the lesson promises (objectives, examples,
# practice, checks) and its recap.
_PROTECTED_ROLES = _OBJECTIVE_ROLES | _EXAMPLE_ROLES | _CHECK_ROLES | {"summary"}


def _mergeable_pairs(outline: List[Any]) -> List[int]:
    """Vị trí đầu của các cặp mục giữa bài liền nhau có thể gộp (không mục nào thuộc vai trò được giữ), từ cuối bài lên.
    Nhãn khác "concept" hay nhãn thiếu không chặn việc gộp: model nhỏ gắn nhãn vai trò lộn xộn."""
    return [i for i in range(len(outline) - 3, 0, -1)
            if _role(outline[i]) not in _PROTECTED_ROLES and _role(outline[i + 1]) not in _PROTECTED_ROLES]


def _fixed_ends(plan: Any) -> Any:
    """Bìa và slide kết theo hợp đồng, bất kể model gắn nhãn gì: mục đầu là bìa, mục cuối là slide kết tổng kết.
    Làm trước khi kiểm dàn ý có hợp lệ không, để một cái nhãn sai không làm hỏng cả bài."""
    outline = plan.get("outline") if isinstance(plan, dict) else None
    if not isinstance(outline, list) or len(outline) < 2 or not all(isinstance(item, dict) for item in outline):
        return plan
    last = outline[-1]
    if _role(last) != "summary" and str(last.get("layout_hint") or "").strip().lower() not in _CLOSING_LAYOUTS:
        # The planner ended on a body slide, not a closing. Relabelling it would hide that from every later check, and
        # the writer would teach new material after the knowledge check, with no recap at all.
        last["_planned_as_body"] = _role(last) or True   # its planned role, kept when it stays in the body
    outline[0]["layout_hint"] = "intro"
    last["layout_hint"] = "thankyou"
    last["pedagogical_role"] = "summary"
    return plan


_CLOSING_ITEM = {
    "lecture": (("Tổng kết bài học", "Lesson summary"), (
        "Tóm tắt các ý chính đã học trong bài, không thêm nội dung hay câu hỏi mới",
        "Sum up the main points of the lesson, with no new material or questions")),
    "presentation": (("Kết luận", "Conclusion"), (
        "Kết luận và bước tiếp theo rút ra từ bài, không thêm nội dung mới",
        "The conclusion and next step drawn from the talk, with no new material")),
}


def _closing_in_code(plan: Dict[str, Any], presentation_mode: str) -> Dict[str, Any]:
    """Slide kết của dàn ý cuối cùng.

    Planner vẫn kết bằng một slide nội dung sau khi đã được báo: slide đó ở lại thân bài, một chỗ giữa bài được nhường
    (`_free_one_slot`) và slide kết do code dựng được thêm vào cuối. Bài giảng thì slide kết luôn do code đặt tên và
    mô tả: model nhỏ hay gộp tổng kết với câu hỏi hoặc với nội dung mới vào mục cuối, rồi lặp lại câu hỏi của slide
    kiểm tra ngay trước đó.
    """
    outline = list(plan.get("outline") or [])
    if len(outline) < 3:
        return plan
    vietnamese = bool(re.search(r"[À-ỹ]", " ".join(str(item.get("title") or "") for item in outline)))
    titles, purposes = _CLOSING_ITEM["lecture" if presentation_mode == "lecture" else "presentation"]
    closing = {
        "title": titles[0] if vietnamese else titles[1],
        "purpose": purposes[0] if vietnamese else purposes[1],
        "pedagogical_role": "summary",
        "layout_hint": "thankyou",
        "required_components": [],
    }
    last = outline[-1]
    planned = last.pop("_planned_as_body", False)
    if planned:
        freed = _free_one_slot(plan)
        if freed is not None:
            items = [dict(item) for item in freed.get("outline") or []]
            # Its own role stays (review questions remain a check); only a recap label becomes ordinary content.
            role = planned if isinstance(planned, str) else ""
            items[-1]["pedagogical_role"] = role if role in _SLIDE_ROLES - {"summary"} else "concept"
            items[-1]["layout_hint"] = "text_only"
            items.append(closing)
            for number, item in enumerate(items, start=1):
                item["index"] = number
            print(f"[outline_first] the planner ended on body content ({last.get('title')!r}); kept it in the body "
                  "and added a closing slide")
            return {**freed, "outline": items}
        # No free slot: the planner's last item keeps its own title and purpose as the closing, so what it planned
        # there (the review questions, or a requested topic) is not replaced by a generic recap.
        print(f"[outline_first] no free slot for a separate closing; kept {last.get('title')!r} as the closing")
        return _with_recap(plan, vietnamese)
    # A recap slide already right before the closing keeps the closing as the planner wrote it: renaming it a lesson
    # summary as well would give two recaps in a row.
    # The planner's own closing is also kept when it is the only slide of a requirement (a closing it wrote as
    # "summary and knowledge check"): a generic recap in its place would drop what the user asked for.
    if presentation_mode == "lecture" and _role(outline[-2]) != "summary":
        if len(outline) - 1 in _sole_slide_items(plan):
            return _with_recap(plan, vietnamese)
        last.update(title=closing["title"], purpose=closing["purpose"])
    return plan


_RECAP_TOO = (
    " Trước nội dung đó, tóm tắt ngắn các ý chính đã học trong bài.",
    " Before that, briefly sum up the main points of the lesson.",
)


def _with_recap(plan: Dict[str, Any], vietnamese: bool) -> Dict[str, Any]:
    """Slide kết giữ nội dung planner viết (câu hỏi kiểm tra, khi không còn chỗ cho slide riêng) vẫn phải tóm tắt bài:
    slide cuối chỉ có câu hỏi thì bài không có phần tổng kết (vòng tuần hoàn nước 12/12)."""
    last = plan["outline"][-1]
    recap = _RECAP_TOO[0 if vietnamese else 1]
    purpose = str(last.get("purpose") or "").strip()
    if recap.strip() not in purpose:
        last["purpose"] = (purpose + recap).strip()
    return plan


def _merged_title(first: str, second: str) -> str:
    """Tiêu đề của hai mục đã gộp nêu cả hai chủ đề. Giữ tiêu đề mục đầu thì người viết slide tưởng mục sau bị bỏ
    và dồn nó sang slide kế tiếp, đẩy lệch cả bài (bài ma trận 12/12: "Phép nhân hai ma trận" chiếm chỗ "Đa thức
    ma trận"). Quá dài thì giữ tiêu đề đầu; nội dung mục sau vẫn nằm trong mục đích của slide."""
    first, second = " ".join(first.split()), " ".join(second.split())
    if not second or second.casefold() in first.casefold():
        return first
    joiner = " và " if re.search(r"[À-ỹ]", first + second) else " and "
    head, colon, rest = first.partition(": ")
    other_head, other_colon, other_rest = second.partition(": ")
    if colon and other_colon and head.casefold() == other_head.casefold():
        # "Ví dụ: A" + "Ví dụ: B" reads as "Ví dụ: A và B", not "Ví dụ: A và ví dụ: B".
        combined = f"{head}: {rest}{joiner}{other_rest}"
        return combined if len(combined) <= 64 else first   # longer wraps to four lines on the slide
    if joiner.strip() in first.split() or joiner.strip() in second.split():
        joiner = ", "   # "A và B và C" reads as one run-on list; a comma keeps the two topics apart
    combined = first + joiner + second[:1].lower() + second[1:] if second[:2].istitle() else first + joiner + second
    return combined if len(combined) <= 64 else first   # longer wraps to four lines on the slide


def _merge_items(plan: Dict[str, Any], keep: int, drop: int) -> Dict[str, Any]:
    """Gộp mục `drop` vào mục `keep` (keep < drop): một slide nói cả hai ý, các yêu cầu giao cho mục bị gộp chuyển sang
    mục giữ lại, rồi bỏ mục bị gộp."""
    outline = plan.get("outline") or []
    a, b = outline[keep], outline[drop]
    merged = dict(a, title=_merged_title(str(a.get("title") or ""), str(b.get("title") or "")), purpose=" ".join(
        part for part in (str(a.get("purpose") or "").strip(), f"{b.get('title') or ''}: {b.get('purpose') or ''}".strip(": "))
        if part
    ))
    requirements = []
    for requirement in plan.get("requirement_spec") or []:
        if not isinstance(requirement, dict):
            continue
        values = [v for v in (requirement.get("assigned_slide_indices") or []) if isinstance(v, int)]
        zero_based = 0 in values
        later = drop if zero_based else drop + 1
        earlier = keep if zero_based else keep + 1
        if later in values:
            requirement = dict(requirement, assigned_slide_indices=sorted({earlier if v == later else v for v in values}))
        requirements.append(requirement)
    joined = {**plan, "outline": [merged if i == keep else item for i, item in enumerate(outline)],
              "requirement_spec": requirements}
    return _without_items(joined, [drop])


def _merge_with_next(plan: Dict[str, Any], first: int) -> Dict[str, Any]:
    """Gộp mục `first` với mục ngay sau nó."""
    return _merge_items(plan, first, first + 1)


def _fit_count(plan: Any, target_slides: int, filler: Optional[List[int]] = None) -> Any:
    """Dàn ý thừa slide thì bỏ bớt mục không gánh yêu cầu nào thay vì vứt cả dàn ý; thiếu slide thì để nguyên.

    Khi slide nào cũng gánh một yêu cầu (đề có nhiều ý) thì không bỏ được mục nào; khi đó gộp từng cặp slide khái niệm
    liền nhau, giữ mọi yêu cầu của cả hai. Trước đây dàn ý thừa đúng một slide làm hỏng cả bài khi Gemini không dùng
    được. Mục tiêu, ví dụ, bài tập, câu hỏi và bìa, slide kết không bao giờ bị bỏ hay gộp.
    """
    if not isinstance(plan, dict) or not isinstance(plan.get("outline"), list):
        return plan
    plan = {**plan, "outline": [item for item in plan["outline"] if isinstance(item, dict)]}
    extra = len(plan["outline"]) - target_slides
    if extra <= 0:
        return plan
    droppable = _droppable_items(plan, filler)
    dropped = droppable[:extra]
    if dropped:
        print(f"[outline_first] outline had {extra} extra item(s); dropped items {[i + 1 for i in dropped]}")
        plan = _without_items(plan, dropped)
    while len(plan["outline"]) > target_slides:
        outline = plan["outline"]
        pairs = _mergeable_pairs(outline)
        if not pairs:
            break
        print(f"[outline_first] merged outline items {pairs[0] + 1} and {pairs[0] + 2} to meet the slide count")
        plan = _merge_with_next(plan, pairs[0])
    return plan


_FILL_SYSTEM = (
    "An outline for a presentation has fewer items than required. Write exactly the number of new items asked "
    "for. Each new item must deepen what the request asks (another worked example, more practice, or more detail "
    "on a requested topic) and must not repeat an existing item. Write titles and purposes in the language of the "
    "existing titles. after is the number of the existing item the new one follows, between 1 and the last item "
    "minus one. Return strict JSON only: {\"items\":[{\"after\":number,\"title\":string,\"purpose\":string,"
    "\"pedagogical_role\":\"concept|worked_example|practice|knowledge_check\"}]}"
)


async def _fill_count(content_extractor, plan: Any, target_slides: int, request: str) -> Any:
    """Dàn ý thiếu 1-3 mục thì hỏi AI đúng số mục còn thiếu rồi chèn vào, thay vì bỏ cả dàn ý."""
    if not isinstance(plan, dict) or not isinstance(plan.get("outline"), list):
        return plan
    outline = [item for item in plan["outline"] if isinstance(item, dict)]
    missing = target_slides - len(outline)
    if not 1 <= missing <= 3 or len(outline) < 3:
        return plan
    items = [{"index": number, "title": item.get("title"), "purpose": item.get("purpose")}
             for number, item in enumerate(outline, start=1)]
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _FILL_SYSTEM},
             {"role": "user", "content": json.dumps(
                 {"request": request[:3000], "outline": items, "new_items_needed": missing}, ensure_ascii=False)}],
            max_tokens=300 + 200 * missing,
            temperature=0.1,
            json_mode=True,
        )
    except Exception as error:
        print(f"[outline_first] fill call failed: {error}")
        return plan
    parsed = parse_json_response(raw)
    new_items = []
    for item in ((parsed or {}).get("items") or []) if isinstance(parsed, dict) else []:
        if not isinstance(item, dict) or not str(item.get("title") or "").strip() or not str(item.get("purpose") or "").strip():
            continue
        try:
            after = int(item.get("after"))
        except (TypeError, ValueError):
            after = len(outline) - 1
        role = str(item.get("pedagogical_role") or "").strip().lower()
        new_items.append((min(max(after, 1), len(outline) - 1), {
            "title": str(item["title"]).strip(), "purpose": str(item["purpose"]).strip(),
            "pedagogical_role": role if role in _SLIDE_ROLES - {"summary", "learning_objectives"} else "concept",
            "layout_hint": "text_only", "required_components": [],
        }))
    if len(new_items) != missing:
        return plan
    # Old positions in their new order, with None where a new item goes.
    order: List[Optional[int]] = []
    for old in range(len(outline)):
        order.append(old)
        order.extend(None for after, _ in new_items if after == old + 1)
    fresh = iter(item for _, item in sorted(new_items, key=lambda entry: entry[0]))
    new_outline = [dict(outline[old]) if old is not None else next(fresh) for old in order]
    new_position = {old: new for new, old in enumerate(order) if old is not None}
    requirements = []
    for requirement in plan.get("requirement_spec") or []:
        if not isinstance(requirement, dict):
            continue
        try:
            values = [int(value) for value in requirement.get("assigned_slide_indices") or []]
        except (TypeError, ValueError):
            requirements.append(requirement)
            continue
        zero_based = 0 in values
        moved = sorted({
            new_position[value if zero_based else value - 1] + (0 if zero_based else 1)
            for value in values if (value if zero_based else value - 1) in new_position
        })
        requirements.append(dict(requirement, assigned_slide_indices=moved) if values else requirement)
    for number, item in enumerate(new_outline, start=1):
        item["index"] = number
    print(f"[outline_first] outline was {missing} item(s) short; added {[item['title'] for _, item in new_items]}")
    return {**plan, "outline": new_outline, "requirement_spec": requirements}


async def _replace_extra_summaries(content_extractor, plan: Any, target_slides: int, request: str) -> Any:
    """Dàn ý vẫn còn nhiều mục tổng kết sau lần sửa: bỏ các mục thừa (giữ mục tổng kết cuối) rồi xin AI đúng số mục
    nội dung còn thiếu bằng `_fill_count`.

    Bài 50 slide kết bằng bốn slide "Tổng kết…" liền nhau dù đã báo lỗi cho planner: lần sửa duy nhất không gỡ hết,
    và code giữ bản ít lỗi hơn. Chỉ bỏ mục không gánh yêu cầu nào; không lấy được đủ mục mới thì giữ dàn ý cũ."""
    outline = plan.get("outline") if isinstance(plan, dict) else None
    if not isinstance(outline, list) or len(outline) < 6:
        return plan
    assigned = _assigned_items(plan)
    summaries = [i for i in range(1, len(outline) - 1) if _role(outline[i]) == "summary"]
    extra = [i for i in summaries if i not in assigned][-3:]
    if not extra:
        if summaries:
            print(f"[outline_first] summary items {[i + 1 for i in summaries]} kept: each holds a request")
        return plan
    filled = await _fill_count(content_extractor, _without_items(plan, extra), target_slides, request)
    if not isinstance(filled, dict) or len(filled.get("outline") or []) != len(outline):
        print(f"[outline_first] extra summary items {[i + 1 for i in extra]} kept: no replacement items came back")
        return plan
    print(f"[outline_first] replaced extra summary items {[i + 1 for i in extra]} with content items")
    return filled


async def _replace_repeated_items(content_extractor, plan: Any, target_slides: int, request: str) -> Any:
    """Mục thân bài trùng tên nhau: giữ mục đầu, bỏ các bản chép rồi xin AI đúng số mục mới bằng `_fill_count`.

    Lập 30 mục một lần, model nhỏ đủ số bằng cách chép lại mục (bài 13/12: ba slide "Kiểm tra kiến thức: Trắc nghiệm
    nhanh", ba slide "Bài tập tổng hợp"). Mỗi vòng thay tối đa 3 mục; vòng không lấy được mục mới thì dừng."""
    for _round in range(4):
        outline = plan.get("outline") if isinstance(plan, dict) else None
        if not isinstance(outline, list) or len(outline) < 6:
            return plan
        seen: set = set()
        repeated = []
        for position, item in enumerate(outline):
            title = " ".join(str(item.get("title") or "").split()).casefold() if isinstance(item, dict) else ""
            if title and title in seen and 0 < position < len(outline) - 1:
                repeated.append(position)
            seen.add(title)
        if not repeated:
            return plan
        drop = repeated[-3:]
        filled = await _fill_count(content_extractor, _without_items(plan, drop), target_slides, request)
        if not isinstance(filled, dict) or len(filled.get("outline") or []) != len(outline):
            print(f"[outline_first] repeated items {[i + 1 for i in drop]} kept: no replacement items came back")
            return plan
        print(f"[outline_first] replaced repeated items {[i + 1 for i in drop]}")
        plan = filled
    return plan


def _free_one_slot(plan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Một chỗ trống cho mục khung (mục tiêu, ví dụ, câu hỏi, slide kết) mà không mất nội dung nào: bỏ một mục không
    gánh yêu cầu (mục độn, tổng kết thừa, khái niệm không gánh yêu cầu), hoặc gộp hai mục khung liền nhau cùng vai trò
    (hai ví dụ thành một). Trả None khi không có chỗ như vậy.

    Không bao giờ gộp hai slide dạy để lấy chỗ: trước đây làm vậy, bài lịch sử 8 slide mất ba chủ đề người dùng yêu
    cầu (Huế và Sài Gòn, nguyên nhân, ý nghĩa) để có chỗ cho "Ví dụ minh hoạ" và "Câu hỏi kiểm tra" chung chung.
    Nội dung được yêu cầu luôn hơn khung; thiếu chỗ thì mục khung không được thêm."""
    droppable = _droppable_items(plan)
    if droppable:
        return _without_items(plan, [droppable[0]])
    outline = plan.get("outline") or []
    for i in range(len(outline) - 3, 0, -1):
        if _role(outline[i]) in _PROTECTED_ROLES and _role(outline[i]) == _role(outline[i + 1]):
            return _merge_with_next(plan, i)
    return None


# What every lecture of six or more slides must have, with the item code adds when the planner left it out: where it
# goes (1 = right after the cover, -1 = right before the closing slide), its role, and its title and purpose in
# Vietnamese and English.
_LESSON_ITEMS = {
    "objectives": (1, "learning_objectives", ("Mục tiêu bài học", "Learning objectives"), (
        "Nêu những gì học sinh sẽ biết và làm được sau bài học",
        "State what students will know and be able to do after the lesson")),
    "example": (-1, "worked_example", ("Ví dụ minh hoạ", "Worked example"), (
        "Một ví dụ cụ thể áp dụng nội dung vừa học vào dữ liệu của đề, đi từng bước tới kết quả",
        "A concrete example that applies what was taught to the request's data, step by step to the result")),
    "check": (-1, "knowledge_check", ("Câu hỏi kiểm tra", "Knowledge check"), (
        "Câu hỏi kiểm tra những nội dung chính vừa học; đáp án ghi trong phần ghi chú",
        "Questions on the main points just taught; the answers go in the speaker notes")),
}


def _with_lesson_item(plan: Dict[str, Any], kind: str) -> Dict[str, Any]:
    """Bài giảng còn thiếu một loại slide bắt buộc (mục tiêu, ví dụ, câu hỏi kiểm tra) sau khi AI đã sửa: lấy một chỗ
    bằng `_free_one_slot` rồi chèn mục đó vào đúng vị trí, số slide của mọi yêu cầu được dời theo. Ba loại dùng chung
    một cách làm; không lấy được chỗ (bài có ít hơn hai slide thường) thì giữ nguyên."""
    freed = _free_one_slot(plan)
    if freed is None:
        return plan
    position, role, titles, purposes = _LESSON_ITEMS[kind]
    items = list(freed.get("outline") or [])
    vietnamese = bool(re.search(r"[À-ỹ]", " ".join(str(item.get("title") or "") for item in items)))
    at = position if position >= 0 else len(items) - 1
    item = {
        "title": titles[0] if vietnamese else titles[1],
        "purpose": purposes[0] if vietnamese else purposes[1],
        "pedagogical_role": role,
        "layout_hint": "text_only",
        "required_components": [],
    }
    requirements = []
    for requirement in freed.get("requirement_spec") or []:
        values = [v for v in (requirement.get("assigned_slide_indices") or []) if isinstance(v, int)]
        zero_based = 0 in values
        first_moved = at if zero_based else at + 1
        requirements.append(
            dict(requirement, assigned_slide_indices=[v + 1 if v >= first_moved else v for v in values]) if values else requirement
        )
    items.insert(at, item)
    print(f"[outline_first] lecture had no {role} item; added one at item {at + 1}")
    return _reordered({**freed, "outline": items, "requirement_spec": requirements}, list(range(len(items))))


def _reordered(plan: Dict[str, Any], order: List[int]) -> Dict[str, Any]:
    """Xếp lại dàn ý theo `order` (vị trí cũ, đánh số từ 0) và đánh lại số slide trong `requirement_spec`."""
    outline = plan.get("outline") or []
    new_position = {old: new for new, old in enumerate(order)}
    items = [dict(outline[old], index=new + 1) for new, old in enumerate(order)]
    requirements = []
    for requirement in plan.get("requirement_spec") or []:
        if not isinstance(requirement, dict):
            continue
        values = []
        for value in requirement.get("assigned_slide_indices") or []:
            try:
                values.append(int(value))
            except (TypeError, ValueError):
                continue
        zero_based = 0 in values
        remapped = sorted({
            new_position[value if zero_based else value - 1] + (0 if zero_based else 1)
            for value in values
            if (value if zero_based else value - 1) in new_position
        })
        requirements.append(dict(requirement, assigned_slide_indices=remapped) if values else dict(requirement))
    return {**plan, "outline": items, "requirement_spec": requirements}


def _closing_summaries_last(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Dời slide tổng kết nằm giữa bài xuống ngay trước slide kết, để không có slide nội dung nào sau phần tổng kết.

    Đây là lỗi cấu trúc nên sửa bằng code: chỉ dựa vào vai trò `summary` của từng slide, không dựa vào chủ đề.
    Số slide trong `requirement_spec` được đánh lại theo vị trí mới. Dàn ý người dùng đã duyệt không đi qua đây.
    """
    outline = plan.get("outline") or []
    if len(outline) < 4:
        return plan
    body = list(range(1, len(outline) - 1))
    summaries = [i for i in body if str(outline[i].get("pedagogical_role") or "").strip().lower() == "summary"]
    if not summaries or all(
        str(outline[j].get("pedagogical_role") or "").strip().lower() == "summary"
        for j in range(summaries[0], len(outline) - 1)
    ):
        return plan
    plan = _reordered(plan, [0, *[i for i in body if i not in summaries], *summaries, len(outline) - 1])
    print(f"[outline_first] moved mid-deck summary slides {summaries} before the closing slide")
    return plan


_FILLER_SYSTEM = (
    "You review the outline of a presentation against the request it was made for. List the outline items that "
    "do not serve what the request asks: generic outlook or future slides, study tips, references, a separate "
    "question-and-answer slide, extension topics the request did not ask for, or an item that repeats another "
    "item. The cover, the learning objectives, one recap and the closing item are never filler. When the "
    "request names a topic, a slide about it is never filler. Return strict JSON only: {\"filler\":[number]} "
    "with the items' index values."
)


async def _filler_items(content_extractor, plan: Any, request: str) -> List[int]:
    """Hỏi riêng một câu hẹp: mục nào trong dàn ý là slide độn không phục vụ yêu cầu; trả lời thành lỗi cần sửa.

    Khi số slide đặt ra nhiều hơn lượng nội dung yêu cầu cần, model nhỏ hay lấp chỗ bằng slide "định hướng
    tương lai", "lời khuyên học tập", "mở rộng"; lời dặn chung trong bước lập dàn ý không đủ để nó tránh.
    """
    outline = plan.get("outline") if isinstance(plan, dict) else None
    if not request.strip() or not isinstance(outline, list) or len(outline) < 6:
        return []
    items = [
        {"index": item.get("index", number), "title": item.get("title"), "purpose": item.get("purpose")}
        for number, item in enumerate(outline, start=1)
        if isinstance(item, dict)
    ]
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _FILLER_SYSTEM},
             {"role": "user", "content": json.dumps({"request": request[:3000], "outline": items}, ensure_ascii=False)}],
            max_tokens=300,
            temperature=0.0,
            json_mode=True,
        )
    except Exception as error:
        print(f"[outline_first] filler check failed: {error}")
        return []
    parsed = parse_json_response(raw)
    filler = []
    for value in (parsed or {}).get("filler") or [] if isinstance(parsed, dict) else []:
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if 2 < number < len(outline):  # never the cover, the objectives or the closing item
            filler.append(number)
    return sorted(set(filler))


def _filler_text(filler: List[int], presentation_mode: str = "lecture") -> List[str]:
    """Câu yêu cầu AI cho nội dung thật vào các vị trí là slide độn mà yêu cầu không đòi; rỗng khi không có slide độn.

    Bài giảng được gợi ý thêm ví dụ, luyện tập; bài thuyết trình thì không, vì gợi ý đó làm planner gắn vai trò bài
    giảng (ví dụ giải mẫu, luyện tập) cho slide của bài báo cáo hay đề xuất."""
    if not filler:
        return []
    deeper = ("another worked example, more practice, or more detail on a requested topic" if presentation_mode == "lecture"
              else "more detail on a part or topic the request names, as ordinary content slides")
    return [f"items {filler} are filler the request did not ask for; give those positions content that deepens what "
            f"the request asks ({deeper})"]


_FRAME_SYSTEM = (
    "You check the frame of a slide outline against the request it was made for. Judge by meaning, never by "
    "spotting one word.\n"
    "1. cover_title: the title the cover should carry, written after understanding what the whole deck is about: a "
    "few words naming its subject, or the problem it addresses and what it brings. Write it in output_language. It "
    "is never a section label such as an introduction, a background, a current situation, an overview or a "
    "summary.\n"
    "2. teaching_requested: true only when the request itself asks for worked examples, demonstrations, exercises, "
    "practice or quiz questions. Asking to explain, report, propose, introduce or present something is not such a "
    "request.\n"
    "3. missing_parts: the parts the request says the deck must go through (for example the context, the results "
    "and the conclusion, or the current situation, the solution and the steps) that no item after the cover covers. "
    "Name each in output_language; [] when every named part is covered or the request names no parts.\n"
    "4. parts_out_of_order: true when the items after the cover take the named parts in a different order than "
    "the request gives them.\n"
    "5. empty_closing: true when the last item only thanks the audience, says goodbye or invites questions, instead "
    "of stating the conclusion, the recap or the next step.\n"
    "6. parts_listed: true when the request itself already lists the parts, topics or steps the deck goes through "
    "(a run of named topics, sections or stages), so the deck's structure comes from the request. false when it "
    "only names a subject or a purpose and leaves the structure open.\n"
    "Return strict JSON only: {\"cover_title\":string,"
    "\"teaching_requested\":true|false,\"missing_parts\":[string],\"parts_out_of_order\":true|false,"
    "\"empty_closing\":true|false,\"parts_listed\":true|false}."
)
# Roles that turn a slide into lesson material (a solved example with a result, a task, a quiz).
_TEACHING_ROLES = _EXAMPLE_ROLES | _CHECK_ROLES
_COVER_TITLE_MAX_CHARS = 120


_CLOSING_TOPIC_SYSTEM = (
    "You check one thing about the outline of a presentation: its LAST item. Return true when the last item teaches "
    "a subject of its own, one that none of the earlier items is about (a chapter, a concept, a method or a case the "
    "earlier items leave out), so that the deck ends in the middle of the material. Return false when the last item "
    "draws the earlier items together: a recap, the conclusion they lead to, review questions about them, or the "
    "next step. Judge by the subject named in the title and purpose, not by the word 'summary'. "
    "Return strict JSON only: {\"closing_own_topic\":true|false}."
)


async def _closing_own_topic(content_extractor, items: List[Dict[str, Any]], language: str) -> bool:
    """Một câu hỏi riêng cho slide kết: có dạy một chủ đề mà các mục trước không nói tới không. Nằm chung với sáu câu
    khác trong một lời gọi, model nhỏ trả lời sai câu này (bài Pro 30 slide 13/12 kết bằng "Cơ sở và số chiều của
    không gian véc tơ" mà kiểm khung báo không sao)."""
    if len(items) < 4:
        return False
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _CLOSING_TOPIC_SYSTEM},
             {"role": "user", "content": json.dumps({
                 "output_language": language,
                 "earlier_items": [{"index": i["index"], "title": i["title"]} for i in items[:-1]],
                 "last_item": items[-1],
             }, ensure_ascii=False)}],
            max_tokens=40,
            temperature=0.0,
            json_mode=True,
        )
    except Exception as error:
        print(f"[outline_first] closing check failed: {error}")
        return False
    parsed = parse_json_response(raw)
    return isinstance(parsed, dict) and parsed.get("closing_own_topic") is True


async def _frame_check(content_extractor, plan: Any, request: str, language: str) -> Dict[str, Any]:
    """Hỏi riêng AI về khung của dàn ý: bìa nên mang tên gì (hiểu cả bài rồi mới đặt, không ghép từ tiêu đề các
    slide), người dùng có thật sự xin ví dụ, bài tập không, thân bài có đi đủ, đúng thứ tự các phần mà yêu cầu nêu
    không (khung của bài thuyết trình theo mục đích), và slide kết có nêu kết luận không.

    Model nhỏ hay gắn vai trò ví dụ giải mẫu cho slide của bài thuyết trình, rồi phải bịa số liệu cho "kết quả".
    Không ai trả lời thì giữ nguyên dàn ý như trước.
    """
    answer = {"cover_title": "", "teaching_requested": True, "missing_parts": [],
              "parts_out_of_order": False, "empty_closing": False, "parts_listed": False,
              "closing_own_topic": False}
    outline = plan.get("outline") if isinstance(plan, dict) else None
    if not request.strip() or not isinstance(outline, list) or len(outline) < 3:
        return answer
    items = [
        {"index": number, "title": item.get("title"), "purpose": item.get("purpose")}
        for number, item in enumerate(outline, start=1)
        if isinstance(item, dict)
    ]
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _FRAME_SYSTEM},
             {"role": "user", "content": json.dumps({
                 "request": request[:3000],
                 "output_language": language,
                 # Không gửi tên bài của bước lập dàn ý: có nó, model chép y nguyên tên cụt ("Báo Cáo Khảo Sát Hài
                 # Lòng Sinh Viên Ký Túc Xá", 13/12); không có, model đặt tên đủ nghĩa từ lời dặn và dàn ý.
                 "outline": items[1:],
             }, ensure_ascii=False)}],
            max_tokens=360,
            temperature=0.0,
            json_mode=True,
        )
    except Exception as error:
        print(f"[outline_first] frame check failed: {error}")
        return answer
    parsed = parse_json_response(raw)
    if not isinstance(parsed, dict):
        return answer
    title = " ".join(str(parsed.get("cover_title") or "").split()).strip("\"'“”")
    # Bìa trùng y tên một slide thân bài là model chép mục đầu (bài cloud 13/12: bìa và slide 2 cùng "Why
    # Observability Matters"): giữ tên bài của bước lập dàn ý.
    copied = title.casefold() in {str(item.get("title") or "").strip().casefold() for item in items[1:]}
    if title and not copied and len(title) <= _COVER_TITLE_MAX_CHARS and not any(mark in title for mark in _TITLE_MARKUP):
        answer["cover_title"] = title
    answer["teaching_requested"] = parsed.get("teaching_requested") is not False
    parts = parsed.get("missing_parts") if isinstance(parsed.get("missing_parts"), list) else []
    answer["missing_parts"] = [" ".join(str(part).split())[:80] for part in parts if str(part or "").strip()][:4]
    answer["parts_out_of_order"] = parsed.get("parts_out_of_order") is True
    answer["empty_closing"] = parsed.get("empty_closing") is True
    answer["parts_listed"] = parsed.get("parts_listed") is True
    answer["closing_own_topic"] = await _closing_own_topic(content_extractor, items, language)
    print(f"[outline_first] frame check -> {json.dumps({k: v for k, v in answer.items() if v not in (False, [], '')}, ensure_ascii=False)}")
    return answer


def _frame_problems(plan: Dict[str, Any], frame: Dict[str, Any], presentation_mode: str) -> List[str]:
    """Các lỗi khung để gửi lại planner: slide kết chỉ cảm ơn, mời hỏi mà
    không nêu kết luận; với bài thuyết trình, còn thiếu phần nào mà yêu cầu nêu, hoặc các phần sai thứ tự. Bài giảng
    có khung riêng (`_outline_problems`)."""
    problems = []
    if frame.get("empty_closing"):
        last = len(plan.get("outline") or [])
        problems.append(
            f"item {last} only thanks the audience or invites questions; make it the closing slide that states the "
            "conclusion or the next step (fold a recap right before it into it if the two would repeat each other), "
            "and use the freed position for content the request asks for"
        )
    if frame.get("closing_own_topic"):
        # Measured 2026-12-13: 5 of 21 decks closed on a topic of their own (saving water, applications, a case study,
        # privacy, risks) because the count was tight, so the deck had no closing and that topic no proper slide.
        last = len(plan.get("outline") or [])
        problems.append(
            f"item {last} presents a topic of its own instead of closing the deck; give that topic a body slide "
            "(fold two closely related body items into one, or replace an item the request did not ask for) and make "
            f"item {last} the closing that draws the earlier items together: a recap, the conclusion, review questions "
            "about them, or the next step"
        )
    if presentation_mode != "lecture":
        if frame.get("missing_parts"):
            problems.append(
                "the request names parts the body does not cover: " + "; ".join(frame["missing_parts"]) + ". Give "
                "each its own body slide, in place of an item that repeats another or that the request did not ask for"
            )
        if frame.get("parts_out_of_order"):
            problems.append("put the body slides in the order the request gives its parts")
    return problems


def _apply_frame(plan: Dict[str, Any], frame: Dict[str, Any], presentation_mode: str) -> None:
    """Đặt tên bìa AI đã viết sau khi đọc cả dàn ý, và trong bài thuyết trình mà người dùng không xin ví dụ hay bài
    tập thì slide mang vai trò bài giảng thành slide nội dung thường."""
    outline = plan.get("outline") or []
    if frame.get("cover_title") and outline:
        plan["deck_title"] = frame["cover_title"]
        outline[0]["title"] = frame["cover_title"]
    if presentation_mode != "lecture" and not frame.get("teaching_requested", True):
        relabelled = [number for number, item in enumerate(outline[1:-1], start=2) if _role(item) in _TEACHING_ROLES]
        for number in relabelled:
            outline[number - 1]["pedagogical_role"] = "concept"
        if relabelled:
            print(f"[outline_first] presentation not asking for examples or exercises; items {relabelled} made concept")


_COVER_PURPOSE = {
    "vi": "Trang bìa: tên bài và một dòng phụ đề ngắn nêu phạm vi bài",
    "en": "Cover: the deck title and one short subtitle that previews its scope",
}


def _with_cover(plan: Any, language: str) -> Any:
    """Thêm slide bìa (mục 1) do code dựng từ `deck_title` vào trước các slide AI đã lập.

    Planner chỉ lập slide 2 đến N. Khi còn tự lập cả bìa, model 9B hay đặt phần đầu tiên của bài (bối cảnh, thực
    trạng, vấn đề) vào mục 1, và nội dung đó mất vì bìa chỉ hiện tên bài; hỏi lại AI chỉ bắt được một phần. Không
    để model lập bìa thì lỗi đó không còn chỗ xảy ra. Nếu model vẫn tự trả về bìa (mục đầu gắn layout intro) thì
    giữ dàn ý như cũ.
    """
    if not isinstance(plan, dict) or not isinstance(plan.get("outline"), list):
        return plan
    items = [item for item in plan["outline"] if isinstance(item, dict)]
    if items and str(items[0].get("layout_hint") or "").strip().lower() in _INTRO_LAYOUTS:
        print("[outline_first] the planner planned its own cover; kept it")
        return plan
    cover = {
        "index": 1,
        "title": " ".join(str(plan.get("deck_title") or "").split()),
        "purpose": _COVER_PURPOSE.get(language, _COVER_PURPOSE["en"]),
        "required_components": [],
        "pedagogical_role": "concept",
        "layout_hint": "intro",
    }
    outline = [cover, *items]
    for number, item in enumerate(outline, start=1):
        item["index"] = number
    return {**plan, "outline": outline}


def _without_cover(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Dàn ý như planner thấy nó: tên bài và slide 2 đến N (bìa do code dựng)."""
    return {**plan, "outline": list(plan.get("outline") or [])[1:]}



def _write_planner_debug(record: Dict[str, Any]) -> None:
    """Ghi lời gọi planner (đầu vào, phản hồi thô, lỗi tìm thấy, bản sửa) ra outputs/debug để xem vì sao dàn ý sai."""
    try:
        from pathlib import Path
        import time as _time
        folder = Path("outputs") / "debug"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"planner_{int(_time.time() * 1000)}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as error:   # debug only: never break planning
        print(f"[outline_first] planner debug not written: {error}")


# From this many slides on, the slides are shared out among the request's topics before the outline is written.
_TOPIC_BUDGET_FROM = 20
_TOPICS_SYSTEM = (
    "List the topics a presentation must cover to answer this request, in the order they should be presented: "
    "every topic, part or question the request names, plus only a prerequisite the audience needs first. Do not "
    "add extension, outlook, career, resource or tooling topics the request does not ask for, and do not list "
    "examples, exercises, quizzes or a summary as topics. weight is how much the topic needs: 1 light, 2 normal, "
    "3 heavy. Write titles in the language of the request. Return strict JSON only: "
    "{\"topics\":[{\"title\":string,\"weight\":1}]}"
)


def _share_slides(weights: List[int], slots: int) -> List[int]:
    """Chia `slots` slide cho các chủ đề theo độ nặng: mỗi chủ đề ít nhất 1, tổng đúng `slots` (chia theo phần dư lớn nhất)."""
    if not weights or slots < len(weights):
        return []
    total = sum(weights)
    exact = [slots * w / total for w in weights]
    shares = [max(1, int(value)) for value in exact]
    while sum(shares) > slots:
        shares[max(range(len(shares)), key=lambda i: shares[i] - exact[i])] -= 1
    while sum(shares) < slots:
        shares[max(range(len(shares)), key=lambda i: exact[i] - shares[i])] += 1
    return shares


async def _topic_budget(content_extractor, request: str, source: str, target_slides: int,
                        presentation_mode: str) -> List[Dict[str, Any]]:
    """Bài dài: chia trước số slide cho từng chủ đề của đề, để planner viết dàn ý theo phần đã chia.

    Tự chia 49 mục trong một lần, model 9B dùng khoảng 30 mục cho các chủ đề đề bài nêu rồi lấp phần còn lại bằng
    "Thực hành" về chủ đề ngoài đề (API REST, hệ phân tán, JMX) và slide tổng kết thừa (bài Java 50 slide 13/12).
    Danh sách chủ đề do AI đọc từ đề; số slide mỗi chủ đề do code tính. Không đọc được thì trả [] (lập như cũ)."""
    if target_slides < _TOPIC_BUDGET_FROM or not str(request or "").strip():
        return []
    try:
        raw = await content_extractor._llm_completion_plain_text(
            [{"role": "system", "content": _TOPICS_SYSTEM},
             {"role": "user", "content": json.dumps(
                 {"request": request[:3000], "source_excerpt": source[:4000]}, ensure_ascii=False)}],
            max_tokens=900, temperature=0.0, json_mode=True,
        )
        parsed = parse_json_response(raw)
    except Exception as error:
        print(f"[outline_first] topic budget skipped: {error}")
        return []
    topics = []
    for topic in (parsed or {}).get("topics") or [] if isinstance(parsed, dict) else []:
        title = str((topic or {}).get("title") or "").strip() if isinstance(topic, dict) else ""
        try:
            weight = min(3, max(1, int(topic.get("weight") or 2)))
        except (TypeError, ValueError):
            weight = 2
        if title and title.casefold() not in {t["title"].casefold() for t in topics}:
            topics.append({"title": title, "weight": weight})
    # Cover and closing, and the objectives slide of a lecture, are not shared out.
    first = 3 if presentation_mode == "lecture" else 2
    slots = target_slides - first
    shares = _share_slides([t["weight"] for t in topics[:slots]], slots)
    if len(topics) < 2 or not shares:
        return []
    budget, start = [], first
    for topic, count in zip(topics, shares):
        budget.append({"topic": topic["title"], "slides": count, "items": f"{start}-{start + count - 1}"})
        start += count
    print(f"[outline_first] topic budget: {json.dumps(budget, ensure_ascii=False)}")
    return budget


async def _plan_outline(
    content_extractor,
    planner_messages: List[Dict[str, str]],
    target_slides: int,
    presentation_mode: str,
    *,
    language: str = "auto",
    request: str = "",
) -> Dict[str, Any]:
    """Bước 1: nhờ AI lập dàn ý; sai hợp đồng thì gửi lại một lần kèm lý do. Trả về dàn ý đã kiểm tra."""
    # Lần 1: lập dàn ý.
    raw_plan = await content_extractor._llm_completion_plain_text(
        planner_messages,
        max_tokens=min(9000, 1800 + target_slides * 300),
        temperature=0.1,
        json_mode=True,
        json_schema=plan_schema(max(target_slides - 1, 1), _SLIDE_ROLES),
    )
    first = _with_cover(parse_json_response(raw_plan), language)
    filler = await _filler_items(content_extractor, first, request)
    plan = _fixed_ends(_fit_count(first, target_slides, filler))
    if isinstance(plan, dict) and isinstance(plan.get("outline"), list) and len(plan["outline"]) < target_slides:
        # Too few items: ask only for the missing ones (adds, never rewrites what the planner already got right).
        plan = _fixed_ends(await _fill_count(content_extractor, plan, target_slides, request))
    # The frame (objectives at item 2, an example, a knowledge check, the closing, the exact count) is fixed in code by
    # _normalize_structure and _closing_in_code. Sending those to the planner for a rewrite made the small model
    # replace teaching items to satisfy them (three topics became three knowledge checks), so only problems code
    # cannot fix go back to it.
    problems = _outline_problems(plan, target_slides, presentation_mode, language, structure=False)
    shown = str(raw_plan or "")
    if plan is first or (isinstance(plan, dict) and len(plan["outline"]) == len(first.get("outline") or [])):
        problems += _filler_text(filler, presentation_mode)
    else:
        # Extra items were dropped in code, so the planner is shown the trimmed outline its problems refer to.
        shown = json.dumps(_without_cover(plan), ensure_ascii=False)
    frame = await _frame_check(content_extractor, plan, request, language)
    problems += _frame_problems(plan, frame, presentation_mode)
    if problems:
        print(f"[outline_first] outline problems: {problems}")
        repair_messages = [
            *planner_messages,
            {"role": "assistant", "content": shown},
            {
                "role": "user",
                "content": (
                    "Your outline has these problems:\n- " + "\n- ".join(problems) + "\n"
                    f"Return the whole corrected outline as strict JSON: deck_title and exactly {target_slides - 1} "
                    f"items indexed 2 through {target_slides} (slide 1, the cover, is made in code from deck_title; "
                    "a problem with item 1 is a problem with deck_title). Fix every listed problem, keep everything "
                    "else, and preserve every "
                    "atomic requirement, updating assigned_slide_indices if slides move. Keep every title in "
                    "output_language. A question-and-answer or "
                    f"discussion slide is not practice. {_ROLE_CONTRACT}Return JSON only."
                ),
            },
        ]
        repaired_raw = await content_extractor._llm_completion_plain_text(
            repair_messages,
            max_tokens=min(9000, 1800 + target_slides * 300),
            temperature=0.0,
            json_mode=True,
            json_schema=plan_schema(max(target_slides - 1, 1), _SLIDE_ROLES),
        )
        repaired = _fixed_ends(_fit_count(_with_cover(parse_json_response(repaired_raw), language), target_slides))
        # A repair one or two items short is filled like the first plan, not thrown away for it: the water-cycle
        # lecture of 13/12 had its review questions put back by the repair, which came back 9 of 10 items, so the
        # first plan (no questions, ending on a topic nobody asked for) was kept.
        if isinstance(repaired, dict) and isinstance(repaired.get("outline"), list) and len(repaired["outline"]) < target_slides:
            repaired = _fixed_ends(await _fill_count(content_extractor, repaired, target_slides, request))
        remaining = _outline_problems(repaired, target_slides, presentation_mode, language, structure=False)
        # Keep whichever version is structurally usable and has fewer listed problems.
        candidates = [
            (len(found), order, candidate)
            for order, (candidate, found) in enumerate(((repaired, remaining), (plan, problems)))
            if _valid_outline(candidate, target_slides, presentation_mode, require_lecture_roles=False)
        ]
        if not candidates:
            # A short outline is padded with the missing items instead of being thrown away for the legacy pipeline.
            for order, candidate in enumerate((repaired, plan)):
                filled = await _fill_count(content_extractor, candidate, target_slides, request)
                if filled is not candidate and _valid_outline(filled, target_slides, presentation_mode, require_lecture_roles=False):
                    candidates.append((len(_outline_problems(filled, target_slides, presentation_mode, language, structure=False)), order, filled))
                    break
        if not candidates:
            raise ValueError("outline planner did not satisfy the exact-count structure contract after repair")
        plan = min(candidates, key=lambda entry: entry[:2])[2]
        if remaining:
            print(f"[outline_first] still after repair: {remaining}")
        _write_planner_debug({"payload": planner_messages[-1]["content"][:6000], "raw_plan": raw_plan,
                              "problems": problems, "repaired_raw": repaired_raw, "remaining": remaining})
    else:
        _write_planner_debug({"payload": planner_messages[-1]["content"][:6000], "raw_plan": raw_plan,
                              "problems": []})

    plan = await _replace_extra_summaries(content_extractor, plan, target_slides, request)
    plan = await _replace_repeated_items(content_extractor, plan, target_slides, request)
    # Sau lần sửa mà vẫn còn vai trò lạ thì coi là slide nội dung thường, để cả bài không hỏng vì một cái nhãn.
    for item in plan["outline"][:-1]:
        # A role still outside the set after repair is ordinary teaching content.
        if str(item.get("pedagogical_role") or "").strip().lower() not in _SLIDE_ROLES:
            item["pedagogical_role"] = "concept"
    _apply_frame(plan, frame, presentation_mode)
    return _normalize_structure(plan, presentation_mode, keep_request_structure=bool(frame.get("parts_listed")))


# A lecture of more than this many slides is written in groups, not in one call.
_AUTHOR_BATCH_THRESHOLD = 16
_AUTHOR_BATCH_SIZE = 10


def _batches(total: int) -> List[tuple]:
    """Các nhóm (từ, đến) gần bằng nhau, mỗi nhóm tối đa `_AUTHOR_BATCH_SIZE` mục; bìa nằm ở nhóm đầu, slide kết ở nhóm cuối."""
    count = -(-total // _AUTHOR_BATCH_SIZE)
    size = -(-total // count)
    return [(start, min(start + size, total)) for start in range(0, total, size)]


async def _author_in_batches(
    content_extractor, author_messages: List[Dict[str, str]], author_payload: Dict[str, Any], plan: Dict[str, Any]
) -> Dict[str, Any]:
    """Viết bài dài từng nhóm slide, các nhóm gọi song song.

    Mỗi nhóm chỉ nhận các mục của mình làm `locked_outline`, kèm vị trí của chúng trong cả bài và tiêu đề các mục
    khác để không lặp. Trước đây mỗi nhóm thấy cả dàn ý cùng danh sách số thứ tự cần viết, và nhóm thứ hai viết như
    mở đầu một bài mới: thêm slide giới thiệu và "Mục tiêu bài học" (bài 30 slide 13/12). Nhóm được viết thừa vài
    slide; code ghép slide với mục theo nội dung (`_align_to_outline`). Một nhóm hỏng được viết lại một lần."""
    outline = [item for item in plan["outline"] if isinstance(item, dict)]
    total = len(outline)
    system = dict(author_messages[0])
    system["content"] = (
        str(system["content"])
        + " This request writes one part of a longer deck. locked_outline lists only the items of this part, and "
        "part_position says where they sit in the whole deck. Write exactly one slide per locked_outline item, in that "
        "order, and nothing else: the first item is slide 1, the cover, only when part_position starts at 1, and the "
        "last item is the closing slide only when part_position ends at deck_slides. Never open the part with an "
        "introduction or learning objectives of its own, and never repeat the topics listed in other_slides; they are "
        "written in separate requests."
    )

    async def write(start: int, end: int) -> Dict[str, Any]:
        items = outline[start:end]
        payload = {
            **author_payload,
            "locked_outline": items,
            "part_position": {"from_slide": start + 1, "to_slide": end, "deck_slides": total},
            "other_slides": [
                {"slide": number, "title": item.get("title")}
                for number, item in enumerate(outline, start=1)
                if not start < number <= end
            ],
        }
        messages = [system, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        for attempt in (1, 2):
            raw = await content_extractor._llm_completion_plain_text(
                messages,
                max_tokens=min(10000, 2400 + (end - start + 2) * 700),
                temperature=0.18 if attempt == 1 else 0.0,
                json_mode=True,
                json_schema=author_schema(items, offset=start, deck_total=total, slack=3),
            )
            part = _align_to_outline(_unwrap_nested_deck(parse_json_response(raw)), {"outline": items})
            slides = part.get("slides") if isinstance(part, dict) else None
            if isinstance(slides, list) and len(slides) == end - start and all(isinstance(slide, dict) for slide in slides):
                return part
            got = len(slides) if isinstance(slides, list) else None
            print(f"[outline_first] author group {start + 1}-{end} unusable (attempt {attempt}): "
                  f"{got} slides back for {end - start} items, reply {len(str(raw or ''))} chars")
        if end - start >= 4:
            # A group the model cannot write whole is written as two smaller ones, not given up on with the deck.
            middle = (start + end) // 2
            first, second = await asyncio.gather(write(start, middle), write(middle, end))
            return {**first, "slides": [*first["slides"], *second["slides"]]}
        raise ValueError(f"outline author did not satisfy the locked deck contract after repair: group {start + 1}-{end}")

    parts = await asyncio.gather(*(write(start, end) for start, end in _batches(total)))
    deck = {key: value for key, value in parts[0].items() if key != "slides"}
    deck["slides"] = [slide for part in parts for slide in part["slides"]]
    print(f"[outline_first] long deck written in {len(parts)} groups: {[len(p['slides']) for p in parts]}")
    return deck


async def _author_deck(
    content_extractor,
    *,
    plan: Dict[str, Any],
    source: str,
    user_instruction: str,
    presentation_mode: str,
    language: str,
    content_plan: Optional[Dict[str, Any]],
    grounding_policy: Any,
    target_slides: int,
) -> Dict[str, Any]:
    """Bước 2: nhờ AI viết từng slide theo đúng dàn ý đã khoá; quá dày chữ hoặc có số liệu không có trong nguồn
    thì gửi lại một lần. Trả về bài đã khoá dàn ý (`_outline_locked`)."""
    reviewed_note = (
        "The user reviewed and approved locked_outline: each slide's title and purpose are the user's own words "
        "and decide what that slide covers, even where they differ from the original request. "
        if plan.get("_reviewed_by_user") else ""
    )
    sparse_document_guidance = _sparse_document_guidance(grounding_policy, source)
    author_payload = {
        "source": source,
        "user_instruction": str(user_instruction or ""),
        "presentation_mode": presentation_mode,
        "output_language": language,
        "deck_title": plan.get("deck_title"),
        "requirement_spec": plan.get("requirement_spec") or [],
        "locked_outline": plan["outline"],
        "grounding_policy": grounding_policy.to_dict(),
    }
    if isinstance(content_plan, dict) and content_plan.get("sections"):
        author_payload["content_plan"] = content_plan
    author_messages = [{
        "role": "system",
        "content": (
            "You are the slide author. Write the complete deck strictly against locked_outline; do not add, remove, "
            "merge, split, or reorder slides. Every slide must fulfill its purpose and required_components, and every "
            "requirement_spec item must be substantively covered in body content, not merely named in objectives or "
            "the conclusion. Use source as authority. Preserve output_language throughout. For technical examples, "
            "show a program in the slide's \"code\" field: its real lines, one per line, with their indentation, at most 14 "
            "lines (the bullets only explain it; never put code inside a bullet, and never describe code in words "
            "instead of showing it); put each formula, input and output on its own bullet, and include "
            "the full requested mechanism and result. Common mistakes must include corrections. Knowledge checks must contain actual questions; the "
            "slide shows only the questions and their answers go in that slide's speaker notes. A practice slide "
            "gives the learner a task with its givens and leaves the solution to the speaker notes; only a "
            "worked_example shows a solution on the slide. Those notes state the actual answers or the expected "
            "solution (for an open task, the key points a good answer contains); never defer them to a later "
            "lesson or to the teacher. Keep each slide's "
            "pedagogical_role from locked_outline. Titles are written for the audience in output_language and "
            "never name the role, such as '(knowledge check)' or '(worked example)'. "
            f"{grounding_policy.instruction_block()} "
            f"{sparse_document_guidance}"
            f"{MATH_RULE} "
            f"{reviewed_note}"
            "Honor every explicit quantity literally (for example, three questions means exactly three distinct "
            "questions). Never emit Markdown language fences or standalone language labels such as 'python'. "
            "Never prefix bullet strings with '-', '*', bullet glyphs, or manual numbering such as '1.' because the "
            "renderer supplies list markers. If a title promises plural types, categories, methods, stages, causes, "
            "or examples, substantively present at least two distinct members; otherwise use a singular title. "
            "For a table slide, provide a structured table object with title, headers, and rows; do not duplicate "
            "the table as Markdown bullets. Charts are drawn later by the system from the numbers the request or "
            "source gives: on a slide meant for a chart, the bullets say what those numbers show (the trend, the "
            "highest and lowest, the comparison), never describe the chart itself (its type, axes, legend), and "
            "never make up figures, scores, levels or percentages for a chart to plot; without given numbers, "
            "write that slide as ordinary content. A cause or reason behind the requester's own figures (a survey, "
            "results, sales) that neither the request nor the source gives is written as a possibility "
            "(may be due to ...), never as an established fact, and never with a note to the author such as 'to be "
            "checked' or '(cần kiểm tra)'. Before returning, verify every requirement_spec item against the body "
            "of its assigned slides and correct omissions without changing the locked outline. "
            f"{_density_rule(presentation_mode)} "
            "Move supporting detail into speaker notes rather than "
            "shrinking the slide text. When a slide naturally contains categories, stages, criteria, or techniques, "
            "use 2-4 concise 'Short label: explanation' bullets to expose hierarchy. Do not force labels onto a "
            "simple narrative, and never emit a long flat list of equally weighted facts. On a practice or "
            "knowledge_check slide each bullet is the task or question itself, with the data it needs, as the learner "
            "reads it (a question ends with a question mark), never a label and a description of the exercise. "
            "The final authored slide must remain a summary/closing slide and must not become a new concept or "
            "example; when its locked_outline purpose also asks for questions or an exercise (there was no room for a "
            "separate slide), it writes them out in full after the recap, never only a mention of them. Speaker notes are the presenter's ready-to-speak script for that slide: 90-130 words in "
            "output_language, short sentences, explaining the meaning and links between the points instead of "
            "repeating bullets verbatim; when the slide's own content holds two easily confused ideas or a typical "
            "mistake, add one sentence warning about it. The speaker refers to themself and to the audience the same "
            "way on every slide. Only slide 1 may greet the audience, and never describe the "
            "slide as an object ('this slide shows'). "
            f"{_ROLE_FIELDS_RULE if ROLE_FIELDS_ENABLE else ''}"
            "source_pages lists the page numbers N of the [[SOURCE_PAGE:N]] markers in source under which this "
            "slide's content stands (at most 3); it is never the slide's own number, and it is [] when the source "
            "has no such markers or the slide does not come from the source. "
            "Return strict JSON: "
            "{\"title\":string,\"presentation_mode\":\"lecture|presentation\",\"learning_objectives\":[string],"
            "\"slides\":[{\"title\":string,\"bullets\":[string],\"notes\":string,\"code\":string,"
            "\"layout\":string,\"pedagogical_role\":string,\"source_pages\":[number],"
            "\"table\":null|{\"title\":string,\"headers\":[string],\"rows\":[[string]]},"
            "\"result\":string,\"answers\":[string]}]}."
        ),
    }, {"role": "user", "content": json.dumps(author_payload, ensure_ascii=False)}]
    # Lần 2: viết nội dung theo dàn ý đã khoá. Bài dài không viết nổi trong một lời gọi (một slide cần khoảng 450 token,
    # trần mỗi lời gọi 10.000: bài 50 slide bị cắt giữa chừng và huỷ), nên được viết từng nhóm.
    batched = len(plan["outline"]) > _AUTHOR_BATCH_THRESHOLD
    raw_deck = None
    if batched:
        deck = _keep_outline_roles(await _author_in_batches(content_extractor, author_messages, author_payload, plan), plan)
    else:
        raw_deck = await content_extractor._llm_completion_plain_text(
            author_messages,
            max_tokens=min(10000, 2400 + target_slides * 700),
            temperature=0.18,
            json_mode=True,
            json_schema=author_schema(plan["outline"]),
        )
        deck = _keep_outline_roles(_align_to_outline(_unwrap_nested_deck(parse_json_response(raw_deck)), plan), plan)
    unsupported_numbers = unsupported_numeric_anchors(
        _deck_claim_texts(deck), grounding_policy
    )
    off_language = _off_language_slides((deck or {}).get("slides") or [] if isinstance(deck, dict) else [], language)
    author_problems = _authored_deck_problems(deck, target_slides)
    field_problems = _role_field_problems(deck) if ROLE_FIELDS_ENABLE else []
    if author_problems or unsupported_numbers or off_language or field_problems:
        print(f"[outline_first] authored deck problems: {author_problems} off_language={off_language} "
              f"missing_fields={field_problems}")
        grounding_repair = ""
        if author_problems:
            grounding_repair += " Problems to fix: " + "; ".join(author_problems) + "."
        if field_problems:
            grounding_repair += " Missing fields: " + "; ".join(field_problems) + "."
        if off_language:
            grounding_repair += (
                f" Slides {off_language} are not written in {_LANGUAGE_NAMES[language]}; rewrite their titles, "
                f"bullets and notes in {_LANGUAGE_NAMES[language]}, the output_language, keeping technical terms."
            )
        if unsupported_numbers:
            grounding_repair += (
                " Remove or replace these numeric claims because they are absent from authoritative source/user "
                f"evidence: {json.dumps(list(unsupported_numbers), ensure_ascii=False)}. Use only numeric anchors "
                f"from grounding_policy: {json.dumps(list(grounding_policy.numeric_anchors), ensure_ascii=False)}."
            )
        if not batched:   # a whole-deck repair is one long call, cut at the token cap on a long deck
            repair_author_messages = [
                *author_messages,
                {"role": "assistant", "content": str(raw_deck or "")},
                {
                    "role": "user",
                    "content": (
                        "Correct the authored deck without changing locked_outline count or order. Ensure every slide has "
                        "a title and bullets, fulfill every required component, and keep the final slide as a genuine "
                        "summary/closing slide with pedagogical_role=summary. "
                        f"{_density_rule(presentation_mode)} Group naturally related "
                        "facts with short semantic labels. Preserve complete meaning."
                        f"{grounding_repair} Return strict JSON only."
                    ),
                },
            ]
            repaired_deck_raw = await content_extractor._llm_completion_plain_text(
                repair_author_messages,
                max_tokens=min(10000, 2400 + target_slides * 700),
                temperature=0.0,
                json_mode=True,
                json_schema=author_schema(plan["outline"]),
            )
            first_deck = deck
            deck = _keep_outline_roles(_align_to_outline(_unwrap_nested_deck(parse_json_response(repaired_deck_raw)), plan), plan)
            # A broken repair must not throw away a first draft that was only dense, off-language or loosely grounded:
            # the later passes repair those slide by slide.
            if _authored_deck_problems(deck, target_slides, enforce_density=False) and not _authored_deck_problems(
                first_deck, target_slides, enforce_density=False
            ):
                print("[outline_first] author repair unusable; keeping the first draft for slide-level repair")
                deck = first_deck
        remaining_unsupported = unsupported_numeric_anchors(
            _deck_claim_texts(deck), grounding_policy
        )
        if remaining_unsupported:
            warnings = []
            for slide_index, slide in enumerate(deck.get("slides") or []):
                values = unsupported_numeric_anchors(
                    _deck_claim_texts({"slides": [slide]}), grounding_policy
                )
                if not values:
                    continue
                warnings.append({
                    "index": slide_index,
                    "slide_index": slide_index,
                    "type": "unsupported_numeric_claim",
                    "severity": "high",
                    "target_fields": ["bullets", "notes"],
                    "instruction": (
                        "Remove or replace numeric claims absent from authoritative evidence: "
                        + ", ".join(values)
                    ),
                    "evidence": "Allowed numeric anchors: " + ", ".join(grounding_policy.numeric_anchors),
                })
            deck["_grounding_warnings"] = warnings
        if not _valid_authored_deck(deck, target_slides):
            hard = _authored_deck_problems(deck, target_slides, enforce_density=False)
            if hard:
                raise ValueError(f"outline author did not satisfy the locked deck contract after repair: {hard}")
            print(
                "[outline_first] authored deck is structurally valid but dense; "
                "semantic rubric will refine it without discarding the outline"
            )
    if ROLE_FIELDS_ENABLE:
        deck = await _fill_role_fields(content_extractor, deck, language)
        await _show_role_fields(content_extractor, deck, language)
    from services.quality.density import condense_long_bullets
    deck = await condense_long_bullets(content_extractor, deck)
    slides = deck.get("slides") or []
    slides[0]["layout"] = "intro"
    slides[-1]["layout"] = "thankyou"
    for slide in slides[1:-1]:
        # Only the last slide closes the deck: a body slide the author gave the closing layout ("Vận dụng thực tế
        # và tổng kết" at slide 7 of 8) showed as a second ending in the middle of the lecture.
        if str(slide.get("layout") or "").strip().lower() in _CLOSING_LAYOUTS | _INTRO_LAYOUTS:
            slide["layout"] = "text_only"
    deck["presentation_mode"] = presentation_mode
    deck["requirement_spec"] = plan.get("requirement_spec") or []
    deck["locked_outline"] = plan["outline"]
    deck["_outline_locked"] = True
    if plan.get("_reviewed_by_user"):
        # The later review must not re-add slides or roles the user removed from the outline.
        deck["_outline_reviewed_by_user"] = True
    from services.deck.preview import report_preview

    await report_preview(content_extractor, slides, "draft")
    return deck
