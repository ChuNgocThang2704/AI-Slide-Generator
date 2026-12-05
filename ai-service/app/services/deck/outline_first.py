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

from core.config import ROLE_FIELDS_ENABLE
from services.llm.json_utils import parse_json_response
from services.quality.grounding_policy import policy_for_extractor, unsupported_numeric_anchors
from services.quality.text_review import _detect_language_issues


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
_MAX_OUTLINE_SLIDES = 40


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
            limit = 12
        else:
            limit = 8
        if len(bullets) > limit:
            problems.append(f"slide {number} has {len(bullets)} bullets; keep at most {limit} and move detail to notes")
    return problems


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
        if not _carries(" ".join(map(str, bullets)), result):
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


def _show_role_fields(deck: Any, language: str) -> None:
    """Đưa kết quả lên slide và đáp án vào ghi chú khi chúng chưa có ở đó, bỏ hai trường phụ khỏi slide, và ghi lại
    chúng ở cấp bài (`_role_fields`) để `restore_role_fields` đặt lại nếu một lượt soát sau làm mất."""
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
            _place_role_fields(slide, entry)
            kept[str(index)] = entry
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
            return deck
        kept.append(match)
        position = match + 1
    dropped = [index + 1 for index in range(len(slides)) if index not in kept]
    print(f"[outline_first] authored deck had extra slides {dropped}; kept one slide per outline item")
    return {**deck, "slides": [slides[index] for index in kept]}


def _keep_outline_roles(deck: Any, plan: Dict[str, Any]) -> Any:
    """Dàn ý đã khoá thì vai trò từng slide lấy theo dàn ý: model viết bài hay đổi nhãn vai trò (nhất là slide cuối)
    dù nội dung vẫn đúng dàn ý, và một cái nhãn sai không đáng để viết lại cả bài."""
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
) -> Dict[str, Any]:
    """Lập dàn ý đúng `target_slides` slide, khoá nó, rồi viết nội dung bám theo dàn ý.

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
    source = str(source_text or "")[:30000]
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
            "requirement_spec must contain the user's explicit requirements and requirements necessarily implied by "
            "the requested scope. Do not promote every optional source detail into a mandatory requirement. Put "
            "useful source enrichment in outline.required_components instead. "
            "deck_title names the subject of the whole deck in a few words, so it can be told apart from other decks "
            "in a list; it is never a section label (an introduction, an overview, a summary). The first outline "
            "item's title is deck_title. "
            "The first outline item must use layout_hint=intro and plan one short cover subtitle that previews the deck scope, "
            "never a definition, factual detail, title repetition, label, or colon. The last must use layout_hint=thankyou and "
            "pedagogical_role=summary; it may synthesize, recommend a next step, or invite questions, but must not "
            "introduce a new lesson topic or exercise. In lecture mode with at least six slides, include a separate "
            "learning_objectives item after the introduction (never merge objectives into the cover), at least one "
            "worked_example/demonstration/practice item, and a knowledge_check "
            "or practice item after its prerequisite concepts. Allocate one clear purpose per slide. "
            f"{_ROLE_CONTRACT}"
            "In presentation mode, do not add a learning-objectives slide, knowledge check, practice, or worked "
            "example unless the user explicitly requests it. Allocate the available body slides to every named "
            "analysis topic, comparison, roadmap, metric, and recommendation before adding enrichment. Never merge "
            "two explicitly requested major sections merely to make room for an unrequested teaching device. "
            "Ensure every atomic requirement is assigned to at least one slide index. "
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
        plan = await _plan_outline(
            content_extractor, planner_messages, target_slides, presentation_mode, language=language,
            request=str(user_instruction or ""),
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


def _outline_problems(plan: Any, target_slides: int, presentation_mode: str, language: str = "auto") -> List[str]:
    """Liệt kê từng lỗi cấu trúc của dàn ý bằng lời cụ thể, để gửi lại cho AI sửa đúng chỗ.

    Ngoài hợp đồng cứng của `_valid_outline` còn kiểm: slide mục tiêu phải ngay sau bìa, chỉ một slide kết, không
    quá một slide tổng kết trước slide kết, tiêu đề không chứa ký hiệu định dạng. Model nhỏ hay bỏ qua các quy tắc
    nằm giữa lời dặn dài, nhưng sửa tốt khi được chỉ ra đúng slide sai.
    """
    if not isinstance(plan, dict) or not isinstance(plan.get("outline"), list):
        return ["the reply is not a JSON object with an outline list"]
    outline = [item for item in plan["outline"] if isinstance(item, dict)]
    problems: List[str] = []
    if len(outline) != target_slides:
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
    if layout(outline[0]) not in _INTRO_LAYOUTS:
        problems.append("item 1 must be the cover with layout_hint=intro")
    if layout(outline[-1]) not in _CLOSING_LAYOUTS and role(outline[-1]) != "summary":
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
    if len(body_summaries) > 1:
        problems.append(
            f"items {body_summaries} are all summaries; keep at most one recap before the closing "
            "slide and give the other positions real content"
        )
    if presentation_mode == "lecture" and target_slides >= 6:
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


def _normalize_structure(plan: Dict[str, Any], presentation_mode: str) -> Dict[str, Any]:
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
    if _role(outline[0]) in _OBJECTIVE_ROLES or _role(outline[0]) not in _SLIDE_ROLES:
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
        elif not objectives and presentation_mode == "lecture" and len(outline) >= 6:
            plan = _with_lesson_item(plan, "objectives")
    if presentation_mode == "lecture" and len(plan.get("outline") or []) >= 6:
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
    outline[0]["layout_hint"] = "intro"
    outline[-1]["layout_hint"] = "thankyou"
    outline[-1]["pedagogical_role"] = "summary"
    return plan


def _merge_items(plan: Dict[str, Any], keep: int, drop: int) -> Dict[str, Any]:
    """Gộp mục `drop` vào mục `keep` (keep < drop): một slide nói cả hai ý, các yêu cầu giao cho mục bị gộp chuyển sang
    mục giữ lại, rồi bỏ mục bị gộp."""
    outline = plan.get("outline") or []
    a, b = outline[keep], outline[drop]
    merged = dict(a, purpose=" ".join(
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


def _free_one_slot(plan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Bớt một mục giữa bài mà không mất yêu cầu nào: bỏ một mục không gánh yêu cầu; không có thì gộp hai slide thường
    liền nhau; không có cặp liền nhau thì gộp hai slide thường gần nhau nhất; bài có ít hơn hai slide thường thì gộp hai
    slide liền nhau cùng vai trò (hai ví dụ thành một). Vai trò được giữ (mục tiêu, ví dụ, bài tập, câu hỏi, tổng kết)
    không bao giờ mất khỏi bài. Trả None khi không còn cách nào."""
    droppable = _droppable_items(plan)
    if droppable:
        return _without_items(plan, [droppable[0]])
    outline = plan.get("outline") or []
    pairs = _mergeable_pairs(outline)
    if pairs:
        return _merge_with_next(plan, pairs[0])
    # No two adjacent ordinary items: merge the two closest ordinary items, the later one into the earlier, so a
    # lecture whose ordinary slides are separated by an example still makes room.
    ordinary = [i for i in range(1, len(outline) - 1) if _role(outline[i]) not in _PROTECTED_ROLES]
    if len(ordinary) >= 2:
        gaps = sorted(zip(ordinary, ordinary[1:]), key=lambda pair: (pair[1] - pair[0], -pair[1]))
        keep, drop = gaps[0]
        return _merge_items(plan, keep, drop)
    # Fewer than two ordinary slides: what is protected is the role, not each slide. Two adjacent slides with the same
    # role (two worked examples) become one, which keeps the role and frees a slot for the missing one.
    for i in range(len(outline) - 3, 0, -1):
        if _role(outline[i]) and _role(outline[i]) == _role(outline[i + 1]):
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


def _filler_text(filler: List[int]) -> List[str]:
    """Câu yêu cầu AI cho nội dung thật vào các vị trí là slide độn mà yêu cầu không đòi; rỗng khi không có slide độn."""
    if not filler:
        return []
    return [
        f"items {filler} are filler the request did not ask for; give those positions content that "
        "deepens what the request asks (another worked example, more practice, or more detail on a requested topic)"
    ]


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
    )
    first = parse_json_response(raw_plan)
    filler = await _filler_items(content_extractor, first, request)
    plan = _fixed_ends(_fit_count(first, target_slides, filler))
    problems = _outline_problems(plan, target_slides, presentation_mode, language)
    shown = str(raw_plan or "")
    if plan is first or (isinstance(plan, dict) and len(plan["outline"]) == len(first.get("outline") or [])):
        problems += _filler_text(filler)
    else:
        # Extra items were dropped in code, so the planner is shown the trimmed outline its problems refer to.
        shown = json.dumps(plan, ensure_ascii=False)
    if problems:
        print(f"[outline_first] outline problems: {problems}")
        repair_messages = [
            *planner_messages,
            {"role": "assistant", "content": shown},
            {
                "role": "user",
                "content": (
                    "Your outline has these problems:\n- " + "\n- ".join(problems) + "\n"
                    f"Return the whole corrected outline as strict JSON with exactly {target_slides} items indexed 1 "
                    f"through {target_slides}. Fix every listed problem, keep everything else, and preserve every "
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
        )
        repaired = _fixed_ends(_fit_count(parse_json_response(repaired_raw), target_slides))
        remaining = _outline_problems(repaired, target_slides, presentation_mode, language)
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
                    candidates.append((len(_outline_problems(filled, target_slides, presentation_mode, language)), order, filled))
                    break
        if not candidates:
            raise ValueError("outline planner did not satisfy the exact-count structure contract after repair")
        plan = min(candidates, key=lambda entry: entry[:2])[2]
        if remaining:
            print(f"[outline_first] still after repair: {remaining}")

    # Sau lần sửa mà vẫn còn vai trò lạ thì coi là slide nội dung thường, để cả bài không hỏng vì một cái nhãn.
    for item in plan["outline"][:-1]:
        # A role still outside the set after repair is ordinary teaching content.
        if str(item.get("pedagogical_role") or "").strip().lower() not in _SLIDE_ROLES:
            item["pedagogical_role"] = "concept"
    return _normalize_structure(plan, presentation_mode)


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
            "put each code/formula/input/output line in its own bullet and include the full requested mechanism and "
            "result. Common mistakes must include corrections. Knowledge checks must contain actual questions; the "
            "slide shows only the questions and their answers go in that slide's speaker notes. A practice slide "
            "gives the learner a task with its givens and leaves the solution to the speaker notes; only a "
            "worked_example shows a solution on the slide. Those notes state the actual answers or the expected "
            "solution (for an open task, the key points a good answer contains); never defer them to a later "
            "lesson or to the teacher. Keep each slide's "
            "pedagogical_role from locked_outline. Titles are written for the audience in output_language and "
            "never name the role, such as '(knowledge check)' or '(worked example)'. "
            f"{grounding_policy.instruction_block()} "
            f"{sparse_document_guidance}"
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
            "write that slide as ordinary content. Before returning, verify every requirement_spec item against the body "
            "of its assigned slides and correct omissions without changing the locked outline. "
            "Keep visual density presentation-ready: cover 1-3 bullets, ordinary slides 3-6 bullets, closing 2-5 "
            "bullets, example/check slides 3-6 visible prompts, and code slides at most 10 concise lines. Never dump a long document "
            "or full program into one slide. Keep ordinary visible content near 500 characters and never exceed "
            "about 760 characters when an image is useful. Every bullet is ONE line of at most 18 words (a "
            "'Label: explanation' bullet counts its label); the reasoning, examples and second clauses belong "
            "in speaker notes. Move supporting detail into speaker notes rather than "
            "shrinking the slide text. When a slide naturally contains categories, stages, criteria, or techniques, "
            "use 2-4 concise 'Short label: explanation' bullets to expose hierarchy. Do not force labels onto a "
            "simple narrative, and never emit a long flat list of equally weighted facts. "
            "The final authored slide must remain a summary/closing slide and must not become a new concept, example, "
            "or exercise. Speaker notes are the presenter's ready-to-speak script for that slide: 90-130 words in "
            "output_language, short sentences, explaining the meaning and links between the points instead of "
            "repeating bullets verbatim; when the slide's own content holds two easily confused ideas or a typical "
            "mistake, add one sentence warning about it. The speaker refers to themself and to the audience the same "
            "way on every slide. Only slide 1 may greet the audience, and never describe the "
            "slide as an object ('this slide shows'). "
            f"{_ROLE_FIELDS_RULE if ROLE_FIELDS_ENABLE else ''}"
            "Return strict JSON: "
            "{\"title\":string,\"presentation_mode\":\"lecture|presentation\",\"learning_objectives\":[string],"
            "\"slides\":[{\"title\":string,\"bullets\":[string],\"notes\":string,"
            "\"layout\":string,\"pedagogical_role\":string,\"source_pages\":[number],"
            "\"table\":null|{\"title\":string,\"headers\":[string],\"rows\":[[string]]},"
            "\"result\":string,\"answers\":[string]}]}."
        ),
    }, {"role": "user", "content": json.dumps(author_payload, ensure_ascii=False)}]
    # Lần 2: viết nội dung theo dàn ý đã khoá.
    raw_deck = await content_extractor._llm_completion_plain_text(
        author_messages,
        max_tokens=min(10000, 2400 + target_slides * 700),
        temperature=0.18,
        json_mode=True,
    )
    deck = _keep_outline_roles(_align_to_outline(parse_json_response(raw_deck), plan), plan)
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
        repair_author_messages = [
            *author_messages,
            {"role": "assistant", "content": str(raw_deck or "")},
            {
                "role": "user",
                "content": (
                    "Correct the authored deck without changing locked_outline count or order. Ensure every slide has "
                    "a title and bullets, fulfill every required component, and keep the final slide as a genuine "
                    "summary/closing slide with pedagogical_role=summary. Enforce presentation density: cover 1-3 "
                    "bullets, ordinary slides 3-6, closing 2-5, and example/check slides no more than 8 concise "
                    "lines. Keep image-oriented slides below roughly 760 visible characters. Group naturally related "
                    "facts with short semantic labels and move secondary detail to notes. Preserve complete meaning "
                    f"while removing excess detail.{grounding_repair} Return strict JSON only."
                ),
            },
        ]
        repaired_deck_raw = await content_extractor._llm_completion_plain_text(
            repair_author_messages,
            max_tokens=min(10000, 2400 + target_slides * 700),
            temperature=0.0,
            json_mode=True,
        )
        first_deck = deck
        deck = _keep_outline_roles(_align_to_outline(parse_json_response(repaired_deck_raw), plan), plan)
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
        _show_role_fields(deck, language)
    from services.quality.density import condense_long_bullets
    deck = await condense_long_bullets(content_extractor, deck)
    slides = deck.get("slides") or []
    slides[0]["layout"] = "intro"
    slides[-1]["layout"] = "thankyou"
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
