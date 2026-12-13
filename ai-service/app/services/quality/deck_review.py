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
    "from that field: in bullets and table cells it is the whole bullet or cell, in title and notes the whole "
    "sentence that holds the error, never a part of one. 'replacement' is that same bullet, cell or sentence "
    "rewritten in full, in the same language and the way the slide writes it: never Markdown; in bullets and table cells a "
    "formula is LaTeX between single dollar signs ($\\frac{a}{b}$), in titles and notes it is plain text. On a "
    "two-column slide (layout split_columns) each bullet is 'Column heading - point': the heading and its separator "
    "stay, even when the edit corrects the point. The replacement is what the audience reads: it never carries "
    "your reason, a remark or a note about the correction (no '(this belongs to ..., not ...)'); a point that is "
    "on the wrong slide or in the wrong list is removed with an empty replacement instead. "
    "Slide text is what the audience reads: never a note to the author such as 'to be checked', 'needs verification', '(cần kiểm tra)' or 'cần kiểm tra dữ liệu'."
)

_UNSUPPORTED_CLAIM_KIND = (
    "- unsupported_claim: results, progress, test outcomes, user or customer reactions or achievements stated "
    "about the requester's own project, product or organisation, when neither the request nor the source gives "
    "them. Dropping the number is not enough: a vague outcome (growing, met the requirements, tested, done) is "
    "the same invention. So is a cause or explanation of the requester's own figures stated as established when "
    "neither the request nor the source gives it. The replacement keeps the point but states it only as a "
    "possibility or as a proposal (may be due to ..., it is proposed to ...), as a "
    "complete natural sentence that reads on its own; when nothing of the point is left, the replacement is empty "
    "and the point is removed. A recommendation, solution or next step worded as a proposal is not such a claim when the request asks for "
    "proposals, solutions or a plan: keep it, and report only a figure, target, date or achievement in it that "
    "is presented as agreed or already true.\n"
)

_REVIEW_RUBRIC = (
    "You are a subject-matter expert and a careful editor reviewing a finished slide deck before it is shown. "
    "Report only what is actually wrong, as exact edits. Most decks have few problems; an empty list is a "
    "normal answer. Do not improve style, shorten, or rephrase text that is merely not how you would write it.\n"
    "Kinds of problem to report:\n"
    "- wrong_fact: a statement that is false, or a term used for something it does not mean, or a title that "
    "names something other than what its slide explains, or a given figure stated with another status than it "
    "has (a measured result called expected or planned, a target called achieved) or for another subject. Read the titles as critically as the bullets, and when "
    "a wrong term appears in several places give an edit for each.\n"
    + _UNSUPPORTED_CLAIM_KIND
    + "- overstated: an absolute or a superlative that goes beyond what is true.\n"
    "- audience: addressing or pitching to a different audience than the request names.\n"
    "- language: titles, column headings and table headers must follow the capitalisation of the language they "
    "are written in (Vietnamese capitalises only the first word and proper names; decide what is a proper name "
    "from what the words mean). Also a phrase that is a word-for-word translation and not natural in that "
    "language, a word glossed with itself, or a heading repeated inside its own point. Never change which language "
    "a slide is written in: a slide in another language than the rest or than the request is left in its language.\n"
    "- cover: a cover subtitle that lists internal slide names such as objectives, instead of saying what the "
    "deck covers.\n"
    "Rules: when a source is given it is the authority on what it states, including its dates and figures; never "
    "correct the source from memory. A reference (encyclopedia articles on the topic) is the authority on the "
    "names, dates, places and figures it states: a slide that contradicts it is a wrong_fact, corrected to what "
    "the reference says; a statement it does not mention is not wrong for that reason. What the request itself states is not to be corrected either. "
    "When a source or reference is given, a wrong_fact edit to bullets, notes or a table must carry 'evidence': "
    "the sentence of the source or reference that states the correct fact, copied character for character; an "
    "error you cannot show from them is not reported. Do not report "
    "dates only because they seem future or past. Do not check "
    "calculations or program output: another check recomputes those. Report only what you are certain of, with "
    "no new facts beyond what the correction needs. The same error in another field needs its own edit. "
    + _EDIT_FORMAT + "\n"
    "First go through each slide in plain text, title and terms included, asking of each statement whether a "
    "subject expert would accept it; be brief about what is fine. Keep this reasoning short, under 150 words in "
    "all: name only the statements you doubt and why. Then end with one fenced ```json block: "
    "{\"edits\":[{\"index\":number,\"field\":string,\"kind\":string,\"quote\":string,\"replacement\":string,"
    "\"evidence\":string,\"reason\":string}]}"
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
    "The problem may be written in any language (Vietnamese, English or another); read it in that language. "
    "Compute every result from the givens; never type a result in as a literal. Use only these standard modules: "
    "math, cmath, fractions, decimal, statistics, itertools, functools, operator; no input() and no files. Without numpy, "
    "write matrices as nested lists and code their products, powers, determinants and row reduction (rank) yourself, "
    "with fractions.Fraction so no rounding creeps in. If the "
    "problem asks for the output of a Python program, the program is that code as written. Print each result the "
    "problem asks for on its own line with a short label. Reply with one ```python block only. A problem that names "
    "its values and what to work out from them (a difference, a sum, a share, a change) is complete. Only when the "
    "problem lacks a value, formula or line of code its answer depends on, do not fill the gap: reply with the single "
    "word INCOMPLETE."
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
        # An empty replacement removes the point; the bullet it leaves empty goes with it.
        slide["bullets"] = [
            item for item in (swap(value) for value in slide["bullets"])
            if not isinstance(item, str) or item.strip(" .;,-")
        ]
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
    field = str(edit.get("field") or "").strip().lower()
    # Bullets and table cells may carry a formula as $...$ (drawn by KaTeX); a bare command outside the dollars, or
    # any markup in a title or notes, would show as text.
    shown = re.sub(r"\$[^$]+\$", "", replacement) if field in ("bullets", "table") else replacement
    if _MARKUP.search(shown) and not _MARKUP.search(quote):
        return False
    # An edit corrects a passage; a much longer replacement would be the model rewriting the slide.
    return len(replacement) <= len(quote) * 3 + 80




def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


_TOKEN = re.compile(r"[^\W_]+")


def _tokens(text: Any) -> Set[str]:
    return {token for token in _TOKEN.findall(str(text or "").lower())}


def _grounded(edit: Dict[str, Any], authority: str) -> bool:
    """Một chỉnh sửa "sai sự thật" khi có tài liệu hay bài tham khảo phải dẫn được câu của chính tài liệu đó, chép
    nguyên văn, và câu đó phải nói về đúng điều đang sửa: có phần lớn các chữ mà câu gốc và bản sửa cùng giữ, có
    mọi chữ mới của bản sửa, và không chứa đủ những chữ bản sửa bỏ đi (câu dẫn ghi đúng điều cũ thì điều cũ đúng).

    Bài Cách mạng tháng Tám 13/12: lượt soát "sửa" Huế 23/8 thành 24/8 và "Mặt trận Quốc gia Việt Nam Thống nhất"
    thành "Mặt trận Việt Nam Độc lập Đồng minh", dẫn câu có thật trong bài Wikipedia nhưng nói về chuyện khác. Lỗi
    tiêu đề và các loại khác không cần câu dẫn."""
    if not authority or edit.get("kind") != "wrong_fact":
        return True
    if str(edit.get("field") or "").strip().lower() == "title":
        return True
    evidence = _flat(edit.get("evidence"))
    whole = _flat(authority)
    pieces = [piece.strip(" .") for piece in re.split(r"\.\.\.|…", evidence) if piece.strip(" .")]
    if not pieces or any(len(piece) < 12 or piece not in whole for piece in pieces):
        return False
    quote, replacement, cited = _tokens(edit.get("quote")), _tokens(edit.get("replacement")), _tokens(evidence)
    kept, added, removed = quote & replacement, replacement - quote, quote - replacement
    if added - cited:
        return False
    if removed and removed <= cited:
        return False
    return not kept or len(kept & cited) >= 0.5 * len(kept)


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


def _edits_block(reply: str) -> Optional[Dict[str, Any]]:
    """Khối JSON cuối câu trả lời có suy luận. Đọc bằng bộ đọc chung (chịu được LaTeX như \\frac trong chuỗi); khối
    không có rào ```json thì lấy đối tượng chứa "edits" cuối cùng. Trước đây đọc bằng json.loads trần: một công thức
    hay một khối quên rào làm cả lượt soát bị bỏ qua ("no edits block", 26 lần trong 3 ngày log)."""
    blocks = _JSON_BLOCK.findall(reply)
    candidates = list(reversed(blocks))
    key = reply.rfind('"edits"')
    if key >= 0 and reply.rfind("{", 0, key) >= 0:
        candidates.append(reply[reply.rfind("{", 0, key):])
    for text in candidates:
        parsed = parse_json_response(text, clean_result_text=lambda value: str(value).strip())
        if isinstance(parsed, dict) and "edits" in parsed:
            return parsed
    return None


async def _edits_after_reasoning(extractor: Any, system: str, payload: Dict[str, Any], *, max_tokens: int) -> List[Dict[str, Any]]:
    """Cho AI suy luận tự do rồi kết thúc bằng một khối JSON, chỉ đọc khối JSON đó; thử lại một lần nếu hỏng."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    for attempt in (1, 2):
        try:
            raw = await extractor._llm_completion_plain_text(messages, max_tokens=max_tokens, temperature=0.0)
            parsed = _edits_block(str(raw or ""))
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

    Đề bài thiếu dữ kiện thì trả về _INCOMPLETE: chương trình khi đó chỉ là phỏng đoán, kết quả chạy không đáng tin,
    nên bài đó được giải lại bằng mô hình (hai lời giải phải khớp nhau mới sửa slide).
    """
    async with gate:
        text = await extractor._llm_completion_plain_text(
            [{"role": "system", "content": _WRITE_CODE}, {"role": "user", "content": problem["problem"]}],
            max_tokens=2000,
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
    # A problem the program writer calls incomplete still goes to the two model solves: the writer can misjudge a
    # complete problem (seen with a Vietnamese percentage-point gap), and the solves change a slide only when they
    # agree with each other, so a truly incomplete problem is left alone there too.
    unsolved = [problem for problem, output in zip(problems, outputs)
                if not (isinstance(output, str) and output) or output == _INCOMPLETE]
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
    extractor: Any, views: List[Dict[str, Any]], outline: List[str], request: str, source: str, *, lecture: bool = False,
    reference: str = "",
) -> List[Dict[str, Any]]:
    """Cho AI soát từng slide theo bảng tiêu chí lỗi, nhiều slide cùng lúc (có giới hạn số lượt chạy song song), và gom các chỉnh sửa."""
    context: Dict[str, Any] = {"request": request, "deck_outline": outline}
    if source:
        context["source"] = source[:_SOURCE_LIMIT]
    elif reference:
        context["reference"] = reference[:_SOURCE_LIMIT]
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


_TOP_UP_BELOW = 3
_TOP_UP_SYSTEM = (
    "One slide of a deck has too few points and leaves most of the slide empty. Write the missing bullets for "
    "it, in the language of the slide, one line of at most 18 words each, on exactly its title's subject. When a "
    "request with figures or a source is given, use only what they state: compare or rank their figures, say what "
    "a figure means or what is left over, or, when the request asks for proposals, give a concrete suggestion "
    "worded as a proposal. For a general subject with no such data, add established explanation or a short "
    "example (for programming, a few lines of code as one bullet). Never add a statistic, survey result, cause or "
    "achievement, and do not repeat the bullets the slide already has or the other slide titles. "
    'Return strict JSON only: {"bullets":[string]}.'
)
_FIGURE = re.compile(r"\d+(?:[.,]\d+)?(?=\s*%)")


def _known_figures(text: str) -> Set[str]:
    """Các số có trong đề và nguồn, cùng phần còn lại của mỗi tỷ lệ phần trăm (62% hài lòng thì 38% chưa)."""
    known = set(_FIGURE.findall(text))
    for percent in re.findall(r"(\d+)\s*%", text):
        if 0 <= int(percent) <= 100:
            known.add(str(100 - int(percent)))
    return known


async def top_up_thin_slides(extractor: Any, deck: Dict[str, Any], *, request: str, source: str) -> Dict[str, Any]:
    """Slide thân bài bị lượt soát cắt còn dưới 3 ý thì viết bù từ đề và nguồn (bài khảo sát 13/12: slide an ninh
    còn đúng một câu "55% hài lòng"). Ý mang số không có trong đề hay nguồn bị bỏ."""
    if not isinstance(deck, dict) or not isinstance(deck.get("slides"), list):
        return deck
    after = copy.deepcopy(deck)
    slides = after["slides"]
    outline = [str(slide.get("title") or "") for slide in slides if isinstance(slide, dict)]
    known = _known_figures(f"{request}\n{source}")
    topped = False
    for index in range(1, len(slides) - 1):
        slide = slides[index]
        if not isinstance(slide, dict) or slide.get("table") or slide.get("chart"):
            continue
        kept = [b for b in slide.get("bullets") or [] if str(b).strip()]
        # Any body slide left with fewer than three points, whether the review cut it or it was written that way
        # (bài vòng lặp: slide "Nested Loops" hai ý, nửa dưới trống), and one the review emptied (bài Cách mạng tháng
        # Tám: slide 7 không còn ý nào). A slide with a picture keeps its few points.
        if len(kept) >= _TOP_UP_BELOW or (kept and (slide.get("image_url") or slide.get("imageUrl"))):
            continue
        payload = {"request": request, "slide_title": slide.get("title"), "bullets": kept, "deck_outline": outline}
        if source:
            payload["source"] = source[:_SOURCE_LIMIT]
        try:
            added = (await _ask(extractor, _TOP_UP_SYSTEM, payload, max_tokens=400)).get("bullets") or []
        except Exception as error:  # a thin slide is still a valid slide
            print(f"[deck_review] top-up skipped: {error}")
            continue
        fresh = [
            str(b).strip() for b in added
            if isinstance(b, str) and b.strip() and b.strip() not in kept and set(_FIGURE.findall(b)) <= known
        ][: 4 - len(kept)]
        if fresh:
            slide["bullets"] = [*kept, *fresh]
            topped = True
            print(f"[deck_review] topped up slide {index + 1} with {len(fresh)} bullet(s)")
    return after if topped else deck


async def review_deck(
    extractor: Any,
    deck: Dict[str, Any],
    *,
    request: str = "",
    source: str = "",
    only_indices: Optional[Iterable[int]] = None,
    reference: str = "",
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
        _reviewed_edits(extractor, views, outline, request, source, lecture=lecture, reference=reference),
        return_exceptions=True,
    )
    allowed = {view["index"] for view in views}
    # What the reviewer was shown as authority: a wrong_fact it reports must be shown from it (_grounded).
    authority = (source or reference)[:_SOURCE_LIMIT]
    edits: List[Dict[str, Any]] = []
    ungrounded = 0
    for position, outcome in enumerate(outcomes):
        if isinstance(outcome, BaseException):  # a failed check must never block the deck
            print(f"[deck_review] check skipped: {outcome}")
            continue
        for edit in outcome:
            if not _usable(edit, allowed) or (lecture and edit.get("kind") == "unsupported_claim"):
                continue
            # Recomputed results are worked out by code; only the reviewer's own corrections need a cited sentence.
            if position == 1 and not _grounded(edit, authority):
                ungrounded += 1
                continue
            edits.append(edit)
    if ungrounded:
        print(f"[deck_review] {ungrounded} wrong_fact edit(s) without a sentence of the source or reference dropped")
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
            applied.append({"index": index, "kind": edit.get("kind"), "reason": str(edit.get("reason") or "")[:160],
                            "evidence": str(edit.get("evidence") or "")[:160]})
    print(
        "[deck_review] "
        + json.dumps({"applied": applied, "quote_not_found": missed, "rejected": rejected}, ensure_ascii=False)
    )
    return reviewed if applied else deck
