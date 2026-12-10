"""Soát độc lập một bài đã hoàn thành: những gì bài nói có đúng không.

Các lượt viết chỉ trau chuốt câu chữ của mô hình, không lượt nào nghi ngờ nội dung, và bài không có tài liệu nguồn
thì không có gì để đối chiếu. Lượt này đọc bài như một chuyên gia của môn học và trả các sửa đổi dưới dạng cặp
"câu trích nguyên văn -> câu thay thế", nên phần không có gì sai được giữ nguyên từng chữ.

Kết quả tính lại được thì không chấm bằng cách đọc. Đề bài được chép lại không kèm đáp án, kể cả phép tính slide đặt ra
mà không ghi kết quả; mô hình viết một chương trình Python tính từ các giá trị đã cho, máy chạy chương trình trong môi
trường cách ly (compute_runner.py) và kết quả chạy là kết quả tin cậy: slide ghi khác hoặc bỏ trống thì được sửa theo
đó. Mô hình đoán chữ chứ không tính, nên số do nó tính có thể sai; số do máy tính thì không. Bài nào không viết được
chương trình chạy được (ví dụ code Java) thì giải lại hai lần độc lập như trước; slide chỉ bị sửa khi cả hai lời giải
khớp nhau và cùng khác slide.

Bộ tiêu chí nêu các loại lỗi, không nêu lỗi cụ thể: benchmarks/review_defects.json đo nó trên các ca không dùng
để viết tiêu chí. Gặp lỗi mới thì thêm ca vào đó, không thêm luật riêng ở đây.
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Set

from core.config import DECK_REVIEW_MAX_TOKENS
from services.llm.client import primary_host_ready
from services.llm.json_utils import parse_json_response
from services.quality.compute_runner import run_python

_BATCH_SIZE = 4
_SOURCE_LIMIT = 20000
_MAX_PROBLEMS = 12
_SOLVER_CONCURRENCY = 4
_REVIEW_CONCURRENCY = 4
# The self-hosted vLLM server batches parallel calls on one GPU, so the per-slide review can run more at once.
_REVIEW_CONCURRENCY_SELF_HOSTED = 8
_COLUMN_SEPARATORS = (" — ", " – ", " - ")
_MARKUP = re.compile(r"\\[a-zA-Z]+|\$[^$]+\$")
_JSON_BLOCK = re.compile(r"```json\s*(.*?)```", re.DOTALL)

_EDIT_FORMAT = (
    "'field' says where the quote is: title, bullets, notes or table. 'quote' is copied character for character "
    "from that field, as short as still identifies the error. 'replacement' is the corrected text for exactly that "
    "quote, in the same language and the way the slide writes it: plain text with Unicode math symbols (∛, ², ≈), "
    "never LaTeX or Markdown. On a "
    "two-column slide (layout split_columns) each bullet is 'Column heading - point': the heading and its separator "
    "stay, even when the edit corrects the point."
)

_UNSUPPORTED_CLAIM_KIND = (
    "- unsupported_claim: results, progress, test outcomes, user or customer reactions or achievements stated "
    "about the requester's own project, product or organisation, when neither the request nor the source gives "
    "them. Dropping the number is not enough: a vague outcome (growing, met the requirements, tested, done) is "
    "the same invention. The replacement must assert no outcome at all and only name what is to be reported.\n"
)

_REVIEW_RUBRIC = (
    "You are a subject-matter expert and a careful editor reviewing a finished slide deck before it is shown. "
    "Report only what is actually wrong, as exact edits. Most decks have few problems; an empty list is a "
    "normal answer. Do not improve style, shorten, or rephrase text that is merely not how you would write it.\n"
    "Kinds of problem to report:\n"
    "- wrong_fact: a statement that is false, or a term used for something it does not mean, or a title that "
    "names something other than what its slide explains. Read the titles as critically as the bullets, and when "
    "a wrong term appears in several places give an edit for each.\n"
    + _UNSUPPORTED_CLAIM_KIND
    + "- overstated: an absolute or a superlative that goes beyond what is true.\n"
    "- audience: addressing or pitching to a different audience than the request names.\n"
    "- language: titles, column headings and table headers must follow the capitalisation of the language they "
    "are written in (Vietnamese capitalises only the first word and proper names; decide what is a proper name "
    "from what the words mean). Also a phrase that is a word-for-word translation and not natural in that "
    "language, a word glossed with itself, or a heading repeated inside its own point.\n"
    "- cover: a cover subtitle that lists internal slide names such as objectives, instead of saying what the "
    "deck covers.\n"
    "Rules: when a source is given it is the authority on what it states, including its dates and figures; never "
    "correct the source from memory. What the request itself states is not to be corrected either. Do not report "
    "dates only because they seem future or past. Do not check "
    "calculations or program output: another check recomputes those. Report only what you are certain of, with "
    "no new facts beyond what the correction needs. The same error in another field needs its own edit. "
    + _EDIT_FORMAT + "\n"
    "First go through each slide in plain text, title and terms included, asking of each statement whether a "
    "subject expert would accept it; be brief about what is fine. Keep this reasoning short, under 150 words in "
    "all: name only the statements you doubt and why. Then end with one fenced ```json block: "
    "{\"edits\":[{\"index\":number,\"field\":string,\"kind\":string,\"quote\":string,\"replacement\":string,"
    "\"reason\":string}]}"
)

# A lecture teaches a subject, not the requester's own project: there the kind only made a small model strip the
# givens of exercises and examples as "invented". Asking for fewer kinds also keeps its attention on the rest.
_LECTURE_REVIEW_RUBRIC = _REVIEW_RUBRIC.replace(_UNSUPPORTED_CLAIM_KIND, "")

_EXTRACT_PROBLEMS = (
    "Find every result in these slides that the slide itself works out from given values and that can be recomputed "
    "or traced independently: a calculation, a formula applied to values, a limit, an optimum, a unit conversion, a "
    "percentage or change computed from other numbers, the output of a program. Include a computation the slide or its "
    "notes set up with all its givens but never finish (\"compute the average\", \"add the two numbers\"). For each, "
    "write ONLY the problem, as "
    "a self-contained statement with every given value and any code in full, in the slide's language. Never include "
    "the slide's result, a solution step or a conclusion. Skip statements that cannot be computed, and skip figures "
    "that are only stated or quoted (a statistic, a reported rate or share, a value read from a table, chart or "
    "source): they have no givens to recompute them from. "
    "Return strict JSON: {\"items\":[{\"index\":number,\"problem\":string}]}"
)

# A solver answers in free text on purpose: asked for a JSON field holding only the result, a model has
# nowhere to work and recalls the textbook answer of a similar problem instead.
_SOLVE = (
    "Solve the problem from scratch, step by step, and check the result by substituting it back or by tracing "
    "the code line by line. Keep exact values alongside any rounded ones. End with one line: RESULT: ..."
)

_SOLVE_OTHER_WAY = (
    "Solve the problem from scratch, by a different method from the most obvious one where one exists (for an "
    "equation, test the candidate values; for code, write out every iteration). Keep exact values alongside any "
    "rounded ones. End with one line: RESULT: ..."
)

_WRITE_CODE = (
    "Write a short Python 3 program that works out the answer to the problem from its given values and prints it. "
    "Compute every result from the givens; never type a result in as a literal. Use only these standard modules: "
    "math, cmath, fractions, decimal, statistics, itertools, functools, operator; no input() and no files. If the "
    "problem asks for the output of a Python program, the program is that code as written. Print each result the "
    "problem asks for on its own line with a short label. Reply with one ```python block only. When the problem does "
    "not itself contain every value, formula or line of code its answer depends on, do not fill the gap: reply with the "
    "single word INCOMPLETE."
)
_INCOMPLETE = "INCOMPLETE"

_APPLY_COMPUTED = (
    "Each problem below comes with its result worked out by running a program, which is reliable. Compare it with "
    "what the slide and its notes state for that problem. Equivalent forms and rounding are a match: report nothing "
    "for it. If the slide states a different result, report edits that correct it and anything derived from it on that "
    "slide, including its notes. If the slide sets the problem up but never states its result, report an edit that adds "
    "the result to the bullet that sets it up, and one that adds the key working to the notes. "
    + _EDIT_FORMAT + " First compare each problem in plain text, then end with one fenced ```json block: "
    "{\"edits\":[{\"index\":number,\"field\":string,\"quote\":string,\"replacement\":string,\"reason\":string}]}"
)

_PYTHON_BLOCK = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)

_SCREEN = (
    "Each problem below was solved once by someone who did not see the slide. For each problem, compare the final "
    "result of its solution with the result the slide states for it. Equivalent forms and rounding are a match. "
    "List the id of every problem whose results differ, or that the slide answers while the solution does not "
    "reach a result. Return strict JSON only: {\"differs\":[number]}"
)

_COMPARE = (
    "Each problem below was solved twice, independently, by people who did not see the slide. Compare with what "
    "the slide states. If the two solutions disagree with each other, the problem is inconclusive: report nothing "
    "for it. Equivalent forms and rounding are a match. If both solutions agree and the slide states a different "
    "result, report edits that correct the result and anything derived from it on that slide, including its notes. "
    + _EDIT_FORMAT + " First compare each problem in plain text, then end with one fenced ```json block: "
    "{\"edits\":[{\"index\":number,\"field\":string,\"quote\":string,\"replacement\":string,\"reason\":string}]}"
)


def _slide_view(slide: Dict[str, Any], index: int) -> Dict[str, Any]:
    """Rút gọn một slide thành dữ liệu gửi cho AI soát (vị trí, bố cục, tiêu đề, gạch đầu dòng, ghi chú...)."""
    view: Dict[str, Any] = {
        "index": index,
        "layout": slide.get("layout") or "",
        "title": slide.get("title"),
        "bullets": slide.get("bullets") or [],
        "notes": slide.get("notes") or "",
    }
    if slide.get("table"):
        view["table"] = slide["table"]
    if slide.get("chart"):
        view["chart"] = slide["chart"]
    return view


def apply_edit(slide: Dict[str, Any], quote: str, replacement: str, field: str = "") -> bool:
    """Thay đoạn trích (quote) bằng bản sửa trong đúng trường được nêu, hoặc mọi trường nếu không nêu; trả True nếu có thay."""
    changed = False
    field = (field or "").strip().lower()

    def swap(value: Any) -> Any:
        """Thay đoạn trích trong một giá trị chữ, đồng thời ghi nhận là đã có thay đổi."""
        nonlocal changed
        if isinstance(value, str) and quote in value:
            changed = True
            return value.replace(quote, replacement)
        return value

    for name in ("title", "notes"):
        if name in slide and field in ("", name):
            slide[name] = swap(slide[name])
    if field in ("", "bullets") and isinstance(slide.get("bullets"), list):
        slide["bullets"] = [swap(item) for item in slide["bullets"]]
    table = slide.get("table")
    if field in ("", "table") and isinstance(table, dict):
        table["title"] = swap(table.get("title"))
        if isinstance(table.get("headers"), list):
            table["headers"] = [swap(item) for item in table["headers"]]
        if isinstance(table.get("rows"), list):
            table["rows"] = [
                [swap(cell) for cell in row] if isinstance(row, list) else row for row in table["rows"]
            ]
    return changed


def _keeps_columns(before: Dict[str, Any], after: Dict[str, Any]) -> bool:
    """Slide hai cột được dựng từ nhãn đầu mỗi ý; bản sửa không được làm mất các nhãn đó."""
    if str(before.get("layout") or "").lower() != "split_columns":
        return True

    def has_heading(bullet: Any) -> bool:
        """Một ý có nhãn cột đứng đầu hay không."""
        return any(separator in str(bullet) for separator in _COLUMN_SEPARATORS)

    old, new = before.get("bullets") or [], after.get("bullets") or []
    return len(old) == len(new) and all(has_heading(b) or not has_heading(a) for a, b in zip(old, new))


def _usable(edit: Any, allowed: Set[int]) -> bool:
    """Kiểm tra một chỉnh sửa AI đề xuất có hợp lệ không (đúng dạng, đúng slide được phép, có đoạn trích và bản thay)."""
    if not isinstance(edit, dict):
        return False
    try:
        index = int(edit.get("index"))
    except (TypeError, ValueError):
        return False
    quote = str(edit.get("quote") or "")
    replacement = str(edit.get("replacement") or "")
    if index not in allowed or not quote.strip() or quote == replacement:
        return False
    if _MARKUP.search(replacement) and not _MARKUP.search(quote):
        return False  # the slide would show the markup as text
    # An edit corrects a passage; a much longer replacement would be the model rewriting the slide.
    return len(replacement) <= len(quote) * 3 + 80


async def _ask(extractor: Any, system: str, payload: Dict[str, Any], *, max_tokens: int) -> Dict[str, Any]:
    """Gửi một câu hỏi cho AI và đọc câu trả lời dạng JSON."""
    raw = await extractor._llm_completion_plain_text(
        [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        max_tokens=max_tokens,
        temperature=0.0,
        json_mode=True,
    )
    parsed = parse_json_response(raw, clean_result_text=lambda value: str(value).strip())
    return parsed if isinstance(parsed, dict) else {}


async def _edits_after_reasoning(extractor: Any, system: str, payload: Dict[str, Any], *, max_tokens: int) -> List[Dict[str, Any]]:
    """Cho AI suy luận tự do rồi kết thúc bằng một khối JSON, chỉ đọc khối JSON đó; thử lại một lần nếu hỏng."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    for attempt in (1, 2):
        try:
            raw = await extractor._llm_completion_plain_text(messages, max_tokens=max_tokens, temperature=0.0)
            blocks = _JSON_BLOCK.findall(str(raw or ""))
            parsed = json.loads(blocks[-1]) if blocks else None
            if isinstance(parsed, dict) and isinstance(parsed.get("edits"), list):
                return [edit for edit in parsed["edits"] if isinstance(edit, dict)]
            print(f"[deck_review] no edits block in reply (attempt {attempt})")
        except Exception as error:
            print(f"[deck_review] batch failed (attempt {attempt}): {type(error).__name__}: {error}")
    return []


def _batches(items: List[Dict[str, Any]]) -> Iterable[List[Dict[str, Any]]]:
    """Chia các slide thành nhóm nhỏ để gửi AI từng nhóm."""
    for start in range(0, len(items), _BATCH_SIZE):
        yield items[start : start + _BATCH_SIZE]


async def _computed_by_code(extractor: Any, problem: Dict[str, Any], gate: asyncio.Semaphore) -> Optional[str]:
    """Nhờ mô hình viết chương trình tính một bài toán rồi chạy nó; trả về những gì chương trình in ra, hoặc None.

    Đề bài thiếu dữ kiện thì trả về _INCOMPLETE: chương trình khi đó chỉ là phỏng đoán, kết quả chạy không đáng tin.
    """
    async with gate:
        text = await extractor._llm_completion_plain_text(
            [{"role": "system", "content": _WRITE_CODE}, {"role": "user", "content": problem["problem"]}],
            max_tokens=1200,
            temperature=0.0,
        )
    blocks = _PYTHON_BLOCK.findall(str(text or ""))
    code = blocks[-1] if blocks else ""
    if _INCOMPLETE in (code or str(text or "")).upper():
        return _INCOMPLETE
    return await asyncio.to_thread(run_python, code) if code else None


async def _recomputed_edits(extractor: Any, views: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Trích các phép tính trong slide (kể cả phép tính đặt ra mà chưa ghi kết quả), tính bằng code, rồi sửa chỗ slide
    ghi khác hoặc bỏ trống; bài toán không viết được code chạy được thì giải lại hai lần bằng mô hình như trước."""
    found = await asyncio.gather(*(
        _ask(extractor, _EXTRACT_PROBLEMS, {"slides": batch}, max_tokens=2500) for batch in _batches(views)
    ), return_exceptions=True)
    allowed = {view["index"] for view in views}
    problems: List[Dict[str, Any]] = []
    for reply in found:
        if isinstance(reply, BaseException):
            print(f"[deck_review] problem extraction failed: {type(reply).__name__}: {reply}")
            continue
        for item in reply.get("items") or []:
            if not isinstance(item, dict) or not str(item.get("problem") or "").strip():
                continue
            try:
                index = int(item.get("index"))
            except (TypeError, ValueError):
                continue
            if index in allowed:
                problems.append({"id": len(problems), "index": index, "problem": str(item["problem"]).strip()})
    problems = problems[:_MAX_PROBLEMS]
    if not problems:
        return []
    gate = asyncio.Semaphore(_SOLVER_CONCURRENCY)
    outputs = await asyncio.gather(*(_computed_by_code(extractor, problem, gate) for problem in problems),
                                   return_exceptions=True)
    computed = [dict(problem, computed_result=output) for problem, output in zip(problems, outputs)
                if isinstance(output, str) and output and output != _INCOMPLETE]
    unsolved = [problem for problem, output in zip(problems, outputs) if not (isinstance(output, str) and output)]
    print(f"[deck_review] recompute: {len(problems)} problems, {len(computed)} computed by code")
    edits: List[Dict[str, Any]] = []
    if computed:
        posed = {problem["index"] for problem in computed}
        edits += await _edits_after_reasoning(
            extractor,
            _APPLY_COMPUTED,
            {"problems": computed, "slides": [view for view in views if view["index"] in posed]},
            max_tokens=5000,
        )
    if unsolved:
        edits += await _recomputed_by_model(extractor, views, unsolved, gate)
    return [dict(edit, kind="wrong_result") for edit in edits]


async def _recomputed_by_model(
    extractor: Any, views: List[Dict[str, Any]], problems: List[Dict[str, Any]], gate: asyncio.Semaphore
) -> List[Dict[str, Any]]:
    """Giải lại bằng mô hình những bài toán không tính được bằng code: giải một lần, so với slide, bài nào lệch thì giải
    lần hai theo cách khác; slide chỉ bị sửa khi hai lời giải khớp nhau và cùng khác slide."""

    async def solve(system: str, problem: Dict[str, Any]) -> Dict[str, Any]:
        """Nhờ AI giải một bài toán độc lập, không cho xem đáp số trên slide."""
        async with gate:
            text = await extractor._llm_completion_plain_text(
                [{"role": "system", "content": system}, {"role": "user", "content": problem["problem"]}],
                max_tokens=3000,
                temperature=0.0,
            )
        return {"id": problem["id"], "solution_end": str(text or "").strip()[-700:]}

    # A slide changes only when two independent solutions agree with each other and not with it, so a problem
    # whose first solution already matches the slide is settled: the second solve is asked only for the rest.
    first = await asyncio.gather(*(solve(_SOLVE, problem) for problem in problems))
    screen = await _ask(
        extractor,
        _SCREEN,
        {
            "problems": problems,
            "solutions": list(first),
            "slides": [view for view in views if view["index"] in {problem["index"] for problem in problems}],
        },
        max_tokens=600,
    )
    flagged = set()
    for value in screen.get("differs") or [] if isinstance(screen.get("differs"), list) else []:
        try:
            flagged.add(int(value))
        except (TypeError, ValueError):
            continue
    print(f"[deck_review] model recompute: {len(problems)} problems, {len(flagged)} differ from the slide after one solve")
    problems = [problem for problem in problems if problem["id"] in flagged]
    if not problems:
        return []
    first = [solution for solution in first if solution["id"] in flagged]
    second = await asyncio.gather(*(solve(_SOLVE_OTHER_WAY, problem) for problem in problems))
    posed = {problem["index"] for problem in problems}
    return await _edits_after_reasoning(
        extractor,
        _COMPARE,
        {
            "problems": problems,
            "first_solutions": list(first),
            "second_solutions": list(second),
            "slides": [view for view in views if view["index"] in posed],
        },
        max_tokens=5000,
    )


async def _reviewed_edits(
    extractor: Any, views: List[Dict[str, Any]], outline: List[str], request: str, source: str, *, lecture: bool = False
) -> List[Dict[str, Any]]:
    """Cho AI soát từng slide theo bảng tiêu chí lỗi, nhiều slide cùng lúc (có giới hạn số lượt chạy song song), và gom các chỉnh sửa."""
    context: Dict[str, Any] = {"request": request, "deck_outline": outline}
    if source:
        context["source"] = source[:_SOURCE_LIMIT]
    # One slide per call: given several, the model stops at the first problems it finds, and claims it
    # flags on a slide alone go unreported beside other slides. The outline keeps the deck in view.
    gate = asyncio.Semaphore(_REVIEW_CONCURRENCY_SELF_HOSTED if primary_host_ready() else _REVIEW_CONCURRENCY)

    async def review_slide(view: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Soát một slide, trả về danh sách chỉnh sửa đề xuất."""
        async with gate:
            return await _edits_after_reasoning(
                extractor, _LECTURE_REVIEW_RUBRIC if lecture else _REVIEW_RUBRIC, {**context, "slides": [view]}, max_tokens=DECK_REVIEW_MAX_TOKENS
            )

    replies = await asyncio.gather(*(review_slide(view) for view in views))
    return [edit for reply in replies for edit in reply]


async def review_deck(
    extractor: Any,
    deck: Dict[str, Any],
    *,
    request: str = "",
    source: str = "",
    only_indices: Optional[Iterable[int]] = None,
) -> Dict[str, Any]:
    """Soát cả bài theo loại lỗi và sửa đúng chỗ sai, giữ nguyên chữ đúng. Trả về bài đã sửa, hoặc chính bài đó nếu không có gì cần sửa."""
    if not isinstance(deck, dict) or not isinstance(deck.get("slides"), list):
        return deck
    wanted = set(only_indices) if only_indices is not None else None
    views = [
        _slide_view(slide, index)
        for index, slide in enumerate(deck["slides"])
        if isinstance(slide, dict) and (wanted is None or index in wanted)
    ]
    if not views:
        return deck
    outline = [str(slide.get("title") or "") for slide in deck["slides"] if isinstance(slide, dict)]
    lecture = str(deck.get("presentation_mode") or "").strip().lower() == "lecture"
    outcomes = await asyncio.gather(
        _recomputed_edits(extractor, views),
        _reviewed_edits(extractor, views, outline, request, source, lecture=lecture),
        return_exceptions=True,
    )
    allowed = {view["index"] for view in views}
    edits: List[Dict[str, Any]] = []
    for outcome in outcomes:
        if isinstance(outcome, BaseException):  # a failed check must never block the deck
            print(f"[deck_review] check skipped: {outcome}")
            continue
        edits.extend(
            edit for edit in outcome
            if _usable(edit, allowed) and not (lecture and edit.get("kind") == "unsupported_claim")
        )
    reviewed = copy.deepcopy(deck)
    applied, missed, rejected = [], 0, 0
    for edit in edits:
        index = int(edit["index"])
        candidate = copy.deepcopy(reviewed["slides"][index])
        if not apply_edit(candidate, str(edit["quote"]), str(edit["replacement"]), str(edit.get("field") or "")):
            missed += 1
        elif not _keeps_columns(reviewed["slides"][index], candidate):
            rejected += 1
        else:
            reviewed["slides"][index] = candidate
            applied.append({"index": index, "kind": edit.get("kind"), "reason": str(edit.get("reason") or "")[:160]})
    print(
        "[deck_review] "
        + json.dumps({"applied": applied, "quote_not_found": missed, "rejected": rejected}, ensure_ascii=False)
    )
    return reviewed if applied else deck
