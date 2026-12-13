"""AI soát cả mạch bài (trùng ý, lạc đề, thiếu tiền đề, ví dụ chưa đủ) và kiểm tra bài đã đáp ứng từng yêu cầu của
người dùng chưa; sửa slide có lỗi. `improve_locked_outline_deck` là lượt dùng cho đường chính: không đổi số slide.
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from core.config import (
    DECK_COHERENCE_JUDGE_ENABLE,
    DECK_COHERENCE_MAX_REFINES,
    DECK_COHERENCE_SOURCE_MAX_CHARS,
    DECK_COHERENCE_VALIDATE_REFINES,
)
from services.llm.json_utils import parse_json_response
from services.quality.issues import normalize_quality_issue
from services.quality.math_text import MATH_RULE

_ENABLED = DECK_COHERENCE_JUDGE_ENABLE
_MAX_REFINES = DECK_COHERENCE_MAX_REFINES
_VALIDATE_REFINES = DECK_COHERENCE_VALIDATE_REFINES
_SOURCE_EVIDENCE_MAX_CHARS = DECK_COHERENCE_SOURCE_MAX_CHARS
_DEBUG_DIR = Path("outputs") / "debug"
_TEACHING_SUPPORT_ROLES = {
    "worked_example",
    "demonstration",
    "practice",
    "knowledge_check",
}
_ALLOWED_LECTURE_ROLES = {
    "learning_objectives",
    "concept",
    *_TEACHING_SUPPORT_ROLES,
    "summary",
}
def _slide_summary(slide: Dict[str, Any], index: int) -> Dict[str, Any]:
    """Tóm tắt một slide (tiêu đề, ý chính, bảng, biểu đồ, vai trò) để đưa cho AI đánh giá mạch bài."""
    bullets = slide.get("bullets") or slide.get("content") or []
    if not isinstance(bullets, list):
        bullets = [bullets]
    table = slide.get("table") if isinstance(slide.get("table"), dict) else None
    chart = slide.get("chart") if isinstance(slide.get("chart"), dict) else None
    return {
        "index": index,
        "title": str(slide.get("title") or "").strip(),
        "bullets": [str(value or "").strip() for value in bullets[:12] if str(value or "").strip()],
        "notes": str(slide.get("notes") or slide.get("script") or "").strip()[:1200],
        "layout": str(slide.get("layout") or "text_only"),
        "has_table": isinstance(slide.get("table"), dict),
        "has_chart": isinstance(slide.get("chart"), dict),
        "has_image": bool(slide.get("image") or slide.get("image_url")),
        "table": ({
            "title": str(table.get("title") or "")[:180],
            "headers": [str(value or "")[:120] for value in (table.get("headers") or [])[:8]],
            "rows": [
                [str(value or "")[:180] for value in row[:8]]
                for row in (table.get("rows") or [])[:10]
                if isinstance(row, list)
            ],
        } if table else None),
        "chart": ({
            "title": str(chart.get("title") or "")[:180],
            "type": str(chart.get("chart_type") or chart.get("type") or ""),
            "labels": [str(value or "")[:100] for value in (chart.get("labels") or chart.get("categories") or [])[:12]],
            "values": (chart.get("values") or [])[:12],
        } if chart else None),
        "pedagogical_role": str(slide.get("pedagogical_role") or ""),
    }


def _deck_profile(structured: Dict[str, Any]) -> Dict[str, Any]:
    """Tóm tắt cả bài (chế độ, vai trò các slide, vị trí slide hỗ trợ) làm bối cảnh cho AI."""
    slides = [slide for slide in (structured.get("slides") or []) if isinstance(slide, dict)]
    roles = [str(slide.get("pedagogical_role") or "").strip().lower() for slide in slides]
    support_indices = [
        index
        for index, slide in enumerate(slides)
        if str(slide.get("pedagogical_role") or "").strip().lower() in _TEACHING_SUPPORT_ROLES
    ]
    evidence_indices = [
        index
        for index, slide in enumerate(slides)
        if (
            isinstance(slide.get("table"), dict)
            or isinstance(slide.get("chart"), dict)
            or str(slide.get("pedagogical_role") or "").strip().lower()
            in {"worked_example", "demonstration"}
        )
    ]
    return {
        "slide_count": len(slides),
        "role_counts": {role: roles.count(role) for role in sorted(set(roles)) if role},
        "teaching_support_indices": support_indices,
        "teaching_support_count": len(support_indices),
        "evidence_indices": evidence_indices,
        "evidence_count": len(evidence_indices),
    }


def _normalized_locked_outline(structured: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Đưa dàn ý của người lập (đánh số từ 1) về cách đánh số của bài (từ 0) để AI soát đối chiếu đúng slide."""
    normalized: List[Dict[str, Any]] = []
    for index, raw in enumerate(structured.get("locked_outline") or []):
        if not isinstance(raw, dict):
            continue
        item = copy.deepcopy(raw)
        item["index"] = index
        normalized.append(item)
    return normalized


def _normalized_requirement_spec(structured: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Chuẩn hoá danh sách yêu cầu: số slide được giao nếu đánh số từ 1 thì đổi về đánh số từ 0 như bài."""
    normalized: List[Dict[str, Any]] = []
    slide_count = len(structured.get("slides") or [])
    for raw in structured.get("requirement_spec") or []:
        if not isinstance(raw, dict):
            continue
        item = copy.deepcopy(raw)
        values = item.get("assigned_slide_indices") or []
        parsed: List[int] = []
        for value in values:
            try:
                parsed.append(int(value))
            except (TypeError, ValueError):
                continue
        one_based = bool(parsed) and 0 not in parsed and all(1 <= value <= slide_count for value in parsed)
        item["assigned_slide_indices"] = [value - 1 if one_based else value for value in parsed]
        normalized.append(item)
    return normalized


async def _no_issues() -> List[Dict[str, Any]]:
    """Chỗ giữ chỗ khi không cần kiểm tra lời dặn: trả về danh sách lỗi rỗng."""
    return []


async def _no_rejudge() -> Tuple[float, List[Dict[str, Any]]]:
    """Chỗ giữ chỗ khi không chấm lại sau khi sửa: coi như đạt, nên không có lần sửa thứ hai vì điểm mạch bài."""
    return 10.0, []


def _clean_issue(item: Any, slide_count: int, allowed_indices: Optional[Set[int]]) -> Optional[Dict[str, Any]]:
    """Chỉ giữ lỗi mức cao hoặc trung bình, đúng dạng và đúng slide được phép sửa."""
    issue = normalize_quality_issue(
        item, slide_count=slide_count, allowed_indices=allowed_indices
    )
    if issue is None or issue.severity.value not in {"high", "medium"}:
        return None
    return issue.to_dict()


async def _judge(
    content_extractor,
    structured: Dict[str, Any],
    allowed_indices: Optional[Set[int]],
) -> Tuple[float, List[Dict[str, Any]]]:
    """Cho AI chấm cả mạch bài theo bảng tiêu chí và trả về điểm cùng danh sách lỗi."""
    slides = structured.get("slides") or []
    payload = {
        "deck_title": str(structured.get("title") or ""),
        "presentation_mode": str(structured.get("presentation_mode") or "presentation"),
        "user_instruction": str(getattr(content_extractor, "_user_instruction", "") or ""),
        "learning_objectives": structured.get("learning_objectives") or [],
        "source_evidence": str(
            getattr(content_extractor, "_focused_source_content", "")
            or getattr(content_extractor, "_source_content", "")
            or ""
        )[:_SOURCE_EVIDENCE_MAX_CHARS],
        "deck_profile": _deck_profile(structured),
        "locked_requirement_spec": _normalized_requirement_spec(structured),
        "locked_outline": _normalized_locked_outline(structured),
        "outline_reviewed_by_user": bool(structured.get("_outline_reviewed_by_user")),
        "slides": [_slide_summary(slide, idx) for idx, slide in enumerate(slides) if isinstance(slide, dict)],
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are a presentation deck coherence judge. Evaluate the deck as one narrative. "
                "When outline_reviewed_by_user is true, the user approved locked_outline slide by slide: judge each "
                "slide against its approved title and purpose, never report missing_requirement, missing_example or "
                "role_mismatch for a topic or teaching device the approved outline leaves out, and never ask to turn "
                "a slide into a different kind of slide. Its slide titles are the user's: when a title and its body "
                "disagree, instruct rewriting the body to fit the title, never changing the title. "
                "Report only material issues: duplicated ideas, off-topic slides, contradictions, weak progression, "
                "missing transitions, omitted explicit user requirements, or a table/chart/image layout that does "
                "not support the slide claim. Compare factual and technical claims against source_evidence when it "
                "is available; flag incorrect statements, lost exceptions, unsupported absolutes, and invented facts. "
                "Treat dates and chronology in source_evidence as authoritative. Never change or flag a date merely "
                "because it appears future or past relative to an assumed current date; report it only when the deck "
                "disagrees with the supplied source. "
                "Treat the explicit user instruction as mandatory. In lecture mode, verify that concepts follow "
                "prerequisite order, learning objectives are fulfilled, and abstract or technical concepts have a "
                "source-grounded worked example, demonstration, exact code/input-output trace, formula, or check. "
                "Do not require these teaching devices in ordinary presentation mode; there, prioritize a clear "
                "claim-evidence-conclusion narrative appropriate to the user's purpose. "
                "When locked_outline is present, compare every authored slide with the outline item at the same "
                "index. Judge the actual title and bullets, not the pedagogical_role label. A worked example must "
                "show concrete inputs or starting conditions, meaningful steps or mechanism, and a result/output. "
                "A code example must be complete enough to understand or run and must not compress an entire block "
                "into an unreadable pseudo-line. A practice slide must give the learner an actionable task. A "
                "knowledge_check must contain actual questions or prompts that can be answered from the slides "
                "that come before it; a question whose answer was never taught in the deck is a role_mismatch, and so is "
                "a knowledge_check or practice slide that shows its answers or solution on the slide instead of in the speaker notes, "
                "and so is one whose speaker notes do not actually give those answers or the expected solution (for an open task, "
                "the key points of a good answer), for example by deferring them to later; target its notes. A summary must "
                "synthesize prior content and must not introduce the final new lesson topic. Report role_mismatch, "
                "incomplete_example, or weak_closing when these semantic contracts fail. "
                "Check title-body fidelity: when a title promises plural types, categories, stages, methods, causes, "
                "examples, or a complete framework, the body must substantively provide at least two distinct members "
                "or the complete promised set. Report list_title_mismatch otherwise. Report format_artifact for "
                "visible Markdown fences, language labels, manual list numbering inside bullet strings, duplicated "
                "table serialization, or other internal formatting leakage. "
                "Report overloaded_slide when visible content is not presentation-ready: more than 4 bullets on a "
                "cover, more than 6 on a closing slide, more than 8 on an ordinary slide, or more than 10 concise "
                "lines on a worked example/check. Structured table rows do not count as bullets. The repair must "
                "preserve all required meaning while grouping or tightening details. "
                "Treat locked_requirement_spec as authoritative and verify its assigned components in substantive "
                "body content rather than objectives or summary mentions. Mandatory requirements must be fulfilled. "
                "Supporting requirements improve depth but must not by themselves force a score below 8. When older "
                "specs omit priority, compare them with user_instruction: explicit or scope-essential requirements "
                "are mandatory; optional source enrichment is supporting. "
                "Never report missing_requirement solely for a detail that is absent from user_instruction and is "
                "not necessary to satisfy its requested scope. The user instruction outranks generated source "
                "enrichment and planner embellishment. "
                "Do not penalize a missing image, chart, or table solely because locked_outline has a visual "
                "layout_hint: visual assets are attached after this text review. Only judge structured visual data "
                "already present in the slide payload, or an explicit visual requirement from user_instruction. "
                "Use deck_profile as a deterministic coverage signal. In lecture mode, when "
                "required_teaching_devices lists a device that is absent from the actual slide content, report "
                "missing_requirement and convert a lower-priority middle slide to satisfy it. If teaching_support_count is "
                "zero, you MUST report missing_example and target a redundant or lower-priority middle slide for "
                "conversion into a source-grounded worked example, demonstration, practice, or knowledge check. "
                "In ordinary presentation mode, do not require a teaching activity, but flag a major conclusion or "
                "recommendation with no concrete example, comparison, data, or source-backed rationale as weak_support. "
                "For every mode, compare headings and declared frameworks, classifications, stages, rule sets, or "
                "named lists with source_evidence. If a slide promises the whole set but omits a material component, "
                "report incomplete_coverage. Judge semantic completeness in any domain; never rely on a hard-coded "
                "topic, acronym, language, or expected list. "
                "For research reports, analytical reports, and case studies, identify the source's indispensable "
                "findings before scoring: primary measured results, decisive comparisons, evaluation metrics, "
                "sample/class coverage, limitations, and the evidence supporting the conclusion. Report "
                "incomplete_coverage when the deck spends space on metadata or description but omits a central "
                "result. Also report weak_progression when conclusions appear before their supporting results or "
                "when substantive slides follow what is presented as the final conclusion. "
                "Learning-objective and summary slides are protected roles: never target either one to repair a "
                "different missing lecture component. If practice or a knowledge check is missing, target a "
                "redundant or lower-priority middle concept/example slide and explicitly instruct replacing it "
                "with a source-grounded activity. Do not propose adding a new slide when slide count is fixed. "
                "When the user explicitly requests an exercise, practice, activity, or knowledge check, preserve "
                "at least one such slide through every repair. Never write internal retrieval, evidence, source "
                "support, validation, or grounding messages as user-facing slide content. "
                "Do not penalize style preferences and do not invent facts. Use zero-based slide indices. "
                "The type must be exactly one of: duplicate_content, off_topic, weak_progression, "
                "missing_transition, contradiction, visual_mismatch, missing_requirement, factual_accuracy, "
                "missing_example, objective_mismatch, unsupported_claim. "
                "The remaining allowed types are incomplete_coverage, weak_support, role_mismatch, "
                "incomplete_example, list_title_mismatch, format_artifact, and weak_closing. "
                "overloaded_slide is also allowed. "
                "For a missing requirement, target the most redundant or lowest-priority slide that should be "
                "replaced or adapted to satisfy it. A score below 8 must include at least one "
                "high or medium issue with a concrete repair instruction. "
                "Return strict JSON only: {\"score\": number from 0 to 10, "
                "\"issues\":[{\"index\":number,\"type\":string,\"severity\":\"high|medium|low\","
                "\"instruction\":string}]}"
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    raw = await content_extractor._llm_completion_plain_text(
        messages,
        max_tokens=min(2600, 700 + len(slides) * 160),
        temperature=0.1,
        json_mode=True,
    )
    parsed = parse_json_response(raw)
    if not isinstance(parsed, dict):
        return 0.0, []
    try:
        score = max(0.0, min(10.0, float(parsed.get("score") or 0.0)))
    except (TypeError, ValueError):
        score = 0.0
    issues = []
    for raw_issue in parsed.get("issues") or []:
        issue = _clean_issue(raw_issue, len(slides), allowed_indices)
        if issue:
            issues.append(issue)
    severity_rank = {"high": 0, "medium": 1}
    issues.sort(key=lambda value: (severity_rank.get(value["severity"], 2), value["index"]))
    unique: Dict[int, Dict[str, Any]] = {}
    for issue in issues:
        unique.setdefault(issue["index"], issue)
    return score, list(unique.values())[:_MAX_REFINES]


_ACTIVITY_ROLES = {"practice", "knowledge_check"}
_EXAMPLE_CONTRACT_ROLES = {"worked_example", "demonstration"}
_CONTRACT_ROLES = _ACTIVITY_ROLES | _EXAMPLE_CONTRACT_ROLES

_ACTIVITY_QUESTION = (
    "You check one practice or knowledge-check slide from a presentation. taught_before lists the earlier slides. "
    "List every question, exercise, or task the slide asks the learner to do. For each one decide three things. "
    "has_needed_data: the slide gives everything needed to do it (the numbers, inputs, code, or situation it "
    "refers to); a task that refers to data, processes, or a case the slide never states has no data. "
    "taught: the task can be answered with what taught_before covers plus what the audience is assumed to know; "
    "a task that needs a concept, formula or method the earlier slides never introduce is not taught. "
    "answered_in_notes: the speaker notes actually give its answer or worked solution (for an open-ended task, the "
    "key points of a good answer); a note that only defers the answer (to the end, to later, to the teacher, or to "
    "the learners) does not count. Copy each task briefly in the slide's language. Return strict JSON only: "
    "{\"tasks\":[{\"task\":string,\"has_needed_data\":boolean,\"taught\":boolean,\"answered_in_notes\":boolean}]}"
)
_EXAMPLE_QUESTION = (
    "You check one worked-example or demonstration slide from a presentation, reading its title, bullets, table "
    "and speaker notes together. Decide three things. has_concrete_inputs: it states the specific starting data, "
    "input, code, or situation. shows_steps: it walks through the steps or mechanism in order, not just names "
    "them (\"compute the waiting time\" or \"simulate each step\" is not a step). states_result: it gives the "
    "concrete final result or output. Also report raw_code_or_markup: true when program code or markup is squeezed "
    "into a sentence or bullet instead of being shown as readable code, and code_only_described: true when the "
    "example is about a program (its variables, loops, functions or output) but the slide never shows the "
    "program's own lines of code. Return strict JSON only: "
    "{\"has_concrete_inputs\":boolean,\"shows_steps\":boolean,\"states_result\":boolean,"
    "\"raw_code_or_markup\":boolean,\"code_only_described\":boolean}"
)
_DEFERRAL_QUESTION = (
    "You check one slide from a presentation, reading its title, bullets, table and speaker notes together. "
    "Decide three things. works_a_case: the slide works through a specific calculation, analysis, trace or "
    "procedure on concrete data (not just a definition or a general description). leaves_result_out: the slide "
    "names, sets up or promises a result, value or conclusion and then does not state it, for example by saying it "
    "will be computed, shown, or presented later or by the learners. contradictions: each place where the speaker "
    "notes state a different fact from the bullets or table (a different number, date, name, place, order or "
    "claim about the same thing); quote both sides briefly, and list nothing when they agree or the notes only add "
    "detail. Return strict JSON only: {\"works_a_case\":boolean,\"leaves_result_out\":boolean,"
    "\"contradictions\":[{\"slide_says\":string,\"notes_say\":string}]}"
)
_ANSWER_TASKS = (
    "You are the teacher preparing the answer key for one practice or check slide. taught_before lists what the "
    "lesson taught. Solve every listed task from the slide's data and that content, checking each result. Write "
    "in the slide's language. First work through the tasks in plain text, then end with one fenced ```json block: "
    "{\"answers\":[{\"task\":string,\"answer\":string}]} where each answer is the final answer with the key step, "
    "in one or two sentences."
)
_JSON_TAIL = re.compile(r"```json\s*(.*?)```", re.DOTALL)
_VIETNAMESE = re.compile(r"[À-ỹ]")


def _taught_before(slides: List[Any], index: int) -> List[Dict[str, Any]]:
    """Tóm tắt các slide trước một slide (tiêu đề và vài ý) để kiểm bài tập chỉ hỏi những gì đã dạy."""
    taught = []
    for slide in slides[:index]:
        if not isinstance(slide, dict):
            continue
        bullets = slide.get("bullets") or slide.get("content") or []
        taught.append({
            "title": str(slide.get("title") or "")[:120],
            "bullets": [str(value)[:160] for value in (bullets if isinstance(bullets, list) else [bullets])[:6]],
        })
    return taught


async def _role_contract_gaps(
    content_extractor, slide: Dict[str, Any], index: int, taught: Optional[List[Dict[str, Any]]] = None
) -> Optional[Dict[str, Any]]:
    """Hỏi riêng một slide ví dụ, luyện tập hoặc kiểm tra xem nó làm đúng việc của vai trò đó chưa.

    Câu hỏi hẹp, một slide một lời gọi, nên model nhỏ cũng trả lời chắc; còn bảng tiêu chí chung của `_judge` dài
    và phải đọc cả bài, model nhỏ hay bỏ sót. AI chỉ trả lời có/không từng ý; có lỗi hay không và lời dặn sửa do
    code rút ra. Lỗi trả về mang thêm `unanswered`: các câu còn thiếu đáp án, để bước cuối tự viết đáp án.
    """
    role = str(slide.get("pedagogical_role") or "").strip().lower()
    summary = _slide_summary(slide, index)
    activity = role not in _EXAMPLE_CONTRACT_ROLES
    payload = {key: summary[key] for key in ("title", "bullets", "notes", "table")}
    if activity:
        payload["taught_before"] = taught or []
    raw = await content_extractor._llm_completion_plain_text(
        [
            {"role": "system", "content": _ACTIVITY_QUESTION if activity else _EXAMPLE_QUESTION},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        max_tokens=900,
        temperature=0.0,
        json_mode=True,
    )
    parsed = parse_json_response(raw)
    if not isinstance(parsed, dict):
        return None
    if not activity:
        missing = [
            text
            for key, text in (
                ("has_concrete_inputs", "state the concrete starting data or input"),
                ("shows_steps", "walk through the actual steps in order, each with its intermediate value"),
                ("states_result", "give the concrete final result"),
            )
            if parsed.get(key) is False
        ]
        if parsed.get("code_only_described") is True:
            missing.append("show the program itself as readable code, one multiline bullet that keeps its "
                           "indentation, and trace it to the output it really prints")
        if parsed.get("raw_code_or_markup") is True:
            missing.append("lay out code or markup squeezed into a sentence as readable code, one multiline bullet that keeps its indentation")
        if not missing:
            return None
        return {
            "index": index,
            "type": "incomplete_example",
            "severity": "high",
            "instruction": (
                "This worked example is incomplete. Using the same example, " + "; ".join(missing) + ". Put the "
                "key steps and the result on the slide and the full walkthrough in the speaker notes; compute every "
                "value instead of describing what would be computed."
            ),
            "target_fields": ["bullets", "notes"],
        }
    tasks = parsed.get("tasks")
    if not isinstance(tasks, list):
        return None
    tasks = [item for item in tasks if isinstance(item, dict) and str(item.get("task") or "").strip()]
    if not tasks:
        # A practice or check slide with no task at all (only statements) fails its role outright.
        return {
            "index": index,
            "type": "role_mismatch",
            "severity": "high",
            "instruction": (
                "This slide must give the learner actual questions or tasks about what the earlier slides taught, "
                "each answerable from them, with the answers or expected solution in the speaker notes."
            ),
            "target_fields": ["title", "bullets", "notes"],
            "unanswered": [],
        }
    no_data = [str(item["task"]).strip()[:200] for item in tasks if item.get("has_needed_data") is False]
    untaught = [str(item["task"]).strip()[:200] for item in tasks if item.get("taught") is False]
    unanswered = [str(item["task"]).strip()[:200] for item in tasks if item.get("answered_in_notes") is False]
    if not no_data and not unanswered and not untaught:
        return None
    parts = []
    fields = ["notes"]
    if untaught:
        parts.append(
            "Replace each of these tasks with one of the same kind about what the earlier slides taught, because "
            "it needs something the lesson never introduced: " + "; ".join(untaught) + "."
        )
        fields = ["bullets", "notes"]
    if no_data:
        parts.append(
            "Give each of these tasks the concrete data it needs on the slide (numbers, inputs, or the situation), "
            "kept short: " + "; ".join(no_data) + "."
        )
        fields = ["bullets", "notes"]
    parts.append(
        "The speaker notes must give the answer or worked solution for every task on this slide, computed from the "
        "slide's data and the content taught earlier, and must not defer them. Keep the visible bullets as tasks "
        "without answers."
        + (" Tasks still unanswered in the notes: " + "; ".join(unanswered) + "." if unanswered else "")
    )
    return {
        "index": index,
        "type": "role_mismatch",
        "severity": "high",
        "instruction": " ".join(parts),
        "target_fields": fields,
        "unanswered": unanswered,
    }


async def _deferred_result_gap(
    content_extractor, slide: Dict[str, Any], index: int, *, check_result: bool = True
) -> Optional[Dict[str, Any]]:
    """Hỏi riêng một slide: nó có hứa một kết quả (sẽ tính, sẽ trình bày) mà không nêu ra không, và ghi chú có nói
    khác slide không (khác số, năm, tên, thứ tự).

    Slide khái niệm có phép tính hay quy trình không mang nhãn "ví dụ", nên kiểm tra ví dụ không xét tới; model nhỏ
    hay viết "kết quả sẽ được trình bày" rồi thôi, và viết ghi chú lệch với chữ trên slide. Code ra lời dặn sửa từ
    câu trả lời. `check_result=False` cho slide đã có kiểm tra theo vai trò riêng: chỉ xét mâu thuẫn.
    """
    summary = _slide_summary(slide, index)
    if not str(summary.get("notes") or "").strip() and not check_result:
        return None
    raw = await content_extractor._llm_completion_plain_text(
        [
            {"role": "system", "content": _DEFERRAL_QUESTION},
            {"role": "user", "content": json.dumps({key: summary[key] for key in ("title", "bullets", "notes", "table")},
                                                   ensure_ascii=False)},
        ],
        max_tokens=500,
        temperature=0.0,
        json_mode=True,
    )
    parsed = parse_json_response(raw)
    if not isinstance(parsed, dict):
        return None
    parts = []
    if check_result and parsed.get("leaves_result_out") is True:
        parts.append(
            "This slide sets up a result and never states it. Work it out from the slide's own data and state the "
            "concrete result: the key steps and the result on the slide, the full working in the speaker notes. "
            "Do not say it will be shown, computed or presented later."
            if parsed.get("works_a_case") is True else
            "This slide promises a result or conclusion and never states it. State it concretely on the slide and "
            "explain it in the speaker notes instead of saying it will be shown or presented later."
        )
    clashes = [
        f"the slide says \"{str(item.get('slide_says') or '').strip()[:160]}\" but the notes say "
        f"\"{str(item.get('notes_say') or '').strip()[:160]}\""
        for item in parsed.get("contradictions") or []
        if isinstance(item, dict) and str(item.get("slide_says") or "").strip() and str(item.get("notes_say") or "").strip()
        and str(item.get("slide_says")).strip().casefold() != str(item.get("notes_say")).strip().casefold()
    ]
    if clashes:
        parts.append(
            "The speaker notes and the slide disagree: " + "; ".join(clashes[:4]) + ". Decide which version is "
            "correct and make the slide and the notes state the same correct fact."
        )
    if not parts:
        return None
    return {
        "index": index,
        "type": "incomplete_example" if check_result and parsed.get("leaves_result_out") is True else "contradiction",
        "severity": "high",
        "instruction": " ".join(parts),
        "target_fields": ["bullets", "notes"],
    }


async def _audit_role_contracts(
    content_extractor,
    structured: Dict[str, Any],
    allowed_indices: Optional[Set[int]],
    body_indices: Optional[Set[int]] = None,
) -> List[Dict[str, Any]]:
    """Chạy song song `_role_contract_gaps` cho mọi slide ví dụ, luyện tập, kiểm tra được phép sửa.

    `body_indices`: nếu có, câu hỏi "hứa kết quả mà không nêu, ghi chú mâu thuẫn" chỉ hỏi cho các slide này (những
    slide đã đổi từ lần hỏi trước); kiểm tra theo vai trò vẫn chạy cho mọi slide ví dụ, luyện tập, kiểm tra.
    """
    slides = structured.get("slides") or []
    targets = [
        (index, slide)
        for index, slide in enumerate(slides)
        if isinstance(slide, dict)
        and str(slide.get("pedagogical_role") or "").strip().lower() in _CONTRACT_ROLES
        and (allowed_indices is None or index in allowed_indices)
    ]
    # Every body slide is also checked for notes that contradict it; in a lecture, plain teaching slides are
    # checked for a result they set up and leave out (contract slides have their own example and answer checks).
    lecture = str(structured.get("presentation_mode") or "").strip().lower() == "lecture"
    contract_indices = {index for index, _ in targets}
    body = [
        (index, slide)
        for index, slide in enumerate(slides[1:-1], start=1)
        if isinstance(slide, dict) and (allowed_indices is None or index in allowed_indices)
        and (body_indices is None or index in body_indices)
    ]
    if not targets and not body:
        return []
    results = await asyncio.gather(
        *(
            _role_contract_gaps(content_extractor, slide, index, _taught_before(slides, index))
            for index, slide in targets
        ),
        *(
            _deferred_result_gap(content_extractor, slide, index, check_result=lecture and index not in contract_indices)
            for index, slide in body
        ),
        return_exceptions=True,
    )
    by_index: Dict[int, Dict[str, Any]] = {}
    for result in results:
        if isinstance(result, BaseException):
            print(f"[deck_coherence] role contract check failed: {result}")
            continue
        if not result:
            continue
        found = by_index.get(result["index"])
        if found is None:
            by_index[result["index"]] = result
            continue
        # One repair per slide: merge what both checks found.
        found["instruction"] = f"{found['instruction']} {result['instruction']}"
        found["target_fields"] = sorted(set(found.get("target_fields") or []) | set(result.get("target_fields") or []))
    return [by_index[index] for index in sorted(by_index)]


async def _refine_one_by_one(
    content_extractor, structured: Dict[str, Any], issues: List[Dict[str, Any]]
) -> Tuple[Dict[str, Any], List[int]]:
    """Sửa mỗi slide bằng một lời gọi riêng, chạy song song, rồi ghép lại.

    Gộp nhiều slide vào một lời sửa làm câu trả lời dài vượt giới hạn token và hỏng cả lượt (một bài có 5 slide
    thiếu đáp án đã không sửa được slide nào); mỗi slide một lời gọi thì một lời hỏng chỉ mất một slide.
    """
    results = await asyncio.gather(
        *(_refine(content_extractor, structured, [issue]) for issue in issues), return_exceptions=True
    )
    merged = copy.deepcopy(structured)
    changed: List[int] = []
    for issue, result in zip(issues, results):
        if isinstance(result, BaseException):
            print(f"[deck_coherence] refine of slide {issue['index']} failed: {result}")
            continue
        improved, indices = result
        for index in indices:
            merged["slides"][index] = improved["slides"][index]
            changed.append(index)
    return merged, sorted(set(changed))


async def _append_answer_key(content_extractor, slides: List[Any], index: int, tasks: List[str]) -> bool:
    """Giải các câu còn thiếu đáp án của một slide và ghi đáp án vào cuối ghi chú; trả True nếu đã ghi."""
    slide = slides[index]
    payload = {
        "slide": {key: _slide_summary(slide, index)[key] for key in ("title", "bullets", "table")},
        "tasks": tasks,
        "taught_before": _taught_before(slides, index),
    }
    raw = await content_extractor._llm_completion_plain_text(
        [{"role": "system", "content": _ANSWER_TASKS}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        max_tokens=3000,
        temperature=0.0,
    )
    blocks = _JSON_TAIL.findall(str(raw or ""))
    parsed = parse_json_response(blocks[-1]) if blocks else parse_json_response(str(raw or ""))
    answers = [
        str(item.get("answer") or "").strip()
        for item in ((parsed or {}).get("answers") or [] if isinstance(parsed, dict) else [])
        if isinstance(item, dict) and str(item.get("answer") or "").strip()
    ]
    if not answers:
        return False
    text = " ".join([str(slide.get("title") or ""), " ".join(map(str, slide.get("bullets") or []))])
    label = "Đáp án" if _VIETNAMESE.search(text) else "Answers"
    key = "; ".join(f"{number}) {answer}" for number, answer in enumerate(answers, start=1))
    slide["notes"] = f"{str(slide.get('notes') or '').strip()}\n{label}: {key}".strip()
    return True


async def enforce_role_contracts(
    content_extractor, structured: Dict[str, Any], recheck_body: Optional[Set[int]] = None
) -> Dict[str, Any]:
    """Lượt cuối sau khi ghi chú đã được viết lại: slide ví dụ, luyện tập, kiểm tra còn thiếu dữ kiện, lời giải
    hay đáp án thì sửa đúng các trường đó, mỗi slide một lời gọi. Câu nào sau đó vẫn chưa có đáp án thì AI giải riêng
    và code ghi "Đáp án: …" vào ghi chú, để một bài tập không bao giờ thiếu đáp án vì lời sửa bị bỏ qua.

    `recheck_body`: các slide đã đổi kể từ lượt soát mạch lạc (lượt đó đã hỏi câu "hứa kết quả, ghi chú mâu thuẫn"
    cho mọi slide); chỉ những slide này được hỏi lại câu đó. Để None thì hỏi mọi slide như trước."""
    if not _ENABLED or not isinstance(structured, dict) or not hasattr(content_extractor, "_llm_completion_plain_text"):
        return structured
    try:
        issues = await _audit_role_contracts(content_extractor, structured, None, recheck_body)
        if not issues:
            return structured
        improved, changed = await _refine_one_by_one(content_extractor, structured, issues)
        recheck = await _audit_role_contracts(content_extractor, improved, set(changed)) if changed else []
        still = {issue["index"]: issue.get("unanswered") or [] for issue in recheck if issue.get("unanswered")}
        for issue in issues:
            if issue["index"] not in changed and issue.get("unanswered"):
                still[issue["index"]] = issue["unanswered"]
        keyed = await asyncio.gather(
            *(_append_answer_key(content_extractor, improved["slides"], index, tasks) for index, tasks in still.items()),
            return_exceptions=True,
        )
        written = [index for index, ok in zip(still, keyed) if ok is True]
        print(
            f"[deck_coherence] role contracts issues={[issue['index'] for issue in issues]} refined={changed} "
            f"answer_keys={written}"
        )
        return improved
    except Exception as error:
        print(f"[deck_coherence] role contract pass failed: {error}")
        return structured


async def _audit_instruction_coverage(
    content_extractor,
    structured: Dict[str, Any],
    allowed_indices: Optional[Set[int]],
) -> List[Dict[str, Any]]:
    """Tìm các chủ đề người dùng yêu cầu rõ nhưng chưa có trong phần thân của bài."""
    instruction = str(getattr(content_extractor, "_user_instruction", "") or "").strip()
    slides = structured.get("slides") or []
    if not instruction or len(slides) < 3:
        return []

    payload = {
        "user_instruction": instruction,
        "locked_requirement_spec": structured.get("requirement_spec") or [],
        "locked_outline": structured.get("locked_outline") or [],
        "presentation_mode": str(structured.get("presentation_mode") or "presentation"),
        "slides": [
            _slide_summary(slide, index)
            for index, slide in enumerate(slides)
            if isinstance(slide, dict)
        ],
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are a strict requirement-coverage auditor for presentation decks. "
                "First identify the atomic CONTENT topics explicitly required by the user, in any language. "
                "When locked_requirement_spec is present, treat it as the authoritative decomposition of the prompt "
                "and audit every listed component; do not silently reinterpret or drop it. "
                "Ignore slide count, output language, audience, tone, formatting, and visual-style instructions. "
                "Preserve every explicitly named list as a requirement group with separate required_components. "
                "For example, a request naming A, B, and C is not satisfied by a slide about only A or by an "
                "umbrella title. Never collapse named components into one broad topic. "
                "Then verify that every required topic is substantively taught or explained in a BODY slide. "
                "A mention in a title/cover, agenda, learning-objectives slide, or final summary is only a promise "
                "and does NOT count as coverage. A topic needs its own meaningful explanation, example, comparison, "
                "data, process, or exercise in the body. Detect semantically equivalent wording across languages. "
                "Check requested depth and mechanics, not keyword presence. If the user requests a complete example, "
                "a returned result, an error with its correction, a comparison criterion, a formula derivation, or "
                "any other concrete detail, that detail must appear substantively in a body slide. Merely naming it "
                "in objectives or conclusions is missing coverage. Apply this rule to every subject and language. "
                "When an example is explicitly requested alongside named central concepts or mechanics, verify that "
                "at least one example demonstrates those concepts together where pedagogically meaningful; separate "
                "definition-only slides do not make an unrelated example complete. "
                "Also identify body slides that substantially duplicate another slide. "
                "For each genuinely missing topic, target the most redundant or lowest-priority BODY slide that "
                "can be replaced. Never target the cover, learning objectives, or closing summary. "
                "Do not request a new slide and do not hard-code any domain vocabulary. "
                "For every requirement group, return required_components, covered_components, missing_components, "
                "and target_index. target_index must be a redundant or lowest-priority body slide when components "
                "are missing, otherwise null. Return no issue when all explicit content requirements are covered. "
                "Return strict JSON only: "
                "{\"requirements\":[{\"topic\":string,\"required_components\":[string],"
                "\"covered_components\":[string],\"missing_components\":[string],"
                "\"covered_by\":[number],\"target_index\":number|null}],"
                "\"issues\":[{\"index\":number,\"type\":\"missing_requirement\","
                "\"severity\":\"high|medium\",\"instruction\":string}]}."
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    raw = await content_extractor._llm_completion_plain_text(
        messages,
        max_tokens=min(2200, 800 + len(slides) * 120),
        temperature=0.05,
        json_mode=True,
    )
    parsed = parse_json_response(raw)
    if not isinstance(parsed, dict):
        return []
    content_extractor._last_coverage_requirements = parsed.get("requirements") or []
    issues: List[Dict[str, Any]] = []

    protected_indices = {
        index
        for index, slide in enumerate(slides)
        if isinstance(slide, dict)
        and (
            str(slide.get("layout") or "").strip().lower()
            in {"intro", "title", "thankyou", "thank_you"}
            or str(slide.get("pedagogical_role") or "").strip().lower()
            in {"learning_objectives", "summary"}
        )
    }
    for requirement in parsed.get("requirements") or []:
        if not isinstance(requirement, dict):
            continue
        # What is missing is the model's judgement by meaning. Diffing the component names it lists as covered against
        # the required ones by text would call a part missing whenever the model words its name differently.
        missing = [
            str(value or "").strip()
            for value in (requirement.get("missing_components") or [])
            if str(value or "").strip()
        ]
        if not missing:
            continue
        valid_targets = [
            index
            for index, slide in enumerate(slides)
            if isinstance(slide, dict)
            and index not in protected_indices
            and (allowed_indices is None or index in allowed_indices)
        ]
        try:
            target_index = int(requirement.get("target_index"))
        except (TypeError, ValueError):
            target_index = -1
        if target_index not in valid_targets:
            covered_by: List[int] = []
            for value in requirement.get("covered_by") or []:
                try:
                    index = int(value)
                except (TypeError, ValueError):
                    continue
                if index in valid_targets:
                    covered_by.append(index)
            if covered_by:
                # Expand the slide that already teaches part of the same
                # requirement group instead of scattering the classification.
                target_index = covered_by[0]
            elif valid_targets:
                # When the auditor identifies missing content but cannot name a
                # redundant target, replace the thinnest body slide. Never
                # silently discard an explicit user requirement.
                target_index = min(
                    valid_targets,
                    key=lambda index: (
                        len(slides[index].get("bullets") or slides[index].get("content") or []),
                        -index,
                    ),
                )
            else:
                continue
        topic = str(requirement.get("topic") or "requested content").strip()
        issues.append({
            "index": target_index,
            "type": "missing_requirement",
            "severity": "high",
            "instruction": (
                f"Replace this redundant or lower-priority slide so the deck fully covers {topic}. "
                f"The replacement must substantively explain every missing component: {', '.join(missing)}. "
                "Keep all named components together when they form one requested classification or framework."
            )[:500],
        })

    for raw_issue in parsed.get("issues") or []:
        issue = _clean_issue(raw_issue, len(slides), allowed_indices)
        if (
            issue
            and issue["type"] in {"missing_requirement", "incomplete_coverage"}
            and issue["index"] not in protected_indices
        ):
            issues.append(issue)
    unique: Dict[int, Dict[str, Any]] = {}
    for issue in issues:
        unique.setdefault(issue["index"], issue)
    return list(unique.values())[:_MAX_REFINES]


def _restates_table(bullets: List[str], table: Any) -> bool:
    """Gạch đầu dòng mới phần lớn chỉ chép lại ô của bảng trên cùng slide (bài Hệ Mặt Trời 12/12: bảng so sánh bị
    chép thành "Đặc điểm: Gồm", "Đặc điểm: Kích thước"...). Bảng đã hiện dữ liệu đó; chữ trên slide phải nói ý nghĩa."""
    if not isinstance(table, dict) or not bullets:
        return False
    cells = {
        " ".join(str(cell or "").split()).casefold()
        for row in [table.get("headers") or [], *(table.get("rows") or [])] if isinstance(row, list)
        for cell in row if len(str(cell or "").strip()) >= 2
    }
    if not cells:
        return False

    def from_table(bullet: str) -> bool:
        parts = [" ".join(part.split()).casefold() for part in re.split(r"[:;|]", bullet) if part.strip()]
        return bool(parts) and sum(part in cells for part in parts) >= max(1, len(parts) - 1)

    copied = sum(from_table(bullet) for bullet in bullets)
    return copied * 2 >= len(bullets)


async def _refine(
    content_extractor,
    structured: Dict[str, Any],
    issues: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], List[int]]:
    """Cho AI viết lại các slide có lỗi theo từng lỗi; trả về bài đã sửa và danh sách lỗi còn lại."""
    if not issues:
        return structured, []
    slides = structured.get("slides") or []
    targets = []
    target_fields_by_index: Dict[int, Set[str]] = {}
    for issue in issues:
        index = issue["index"]
        if 0 <= index < len(slides) and isinstance(slides[index], dict):
            fields = {
                str(field)
                for field in (issue.get("target_fields") or ["title", "bullets", "notes"])
            }
            target_fields_by_index.setdefault(index, set()).update(fields)
            targets.append({
                **_slide_summary(slides[index], index),
                "issue": {
                    "type": issue.get("type"),
                    "instruction": issue["instruction"],
                    "target_fields": sorted(fields),
                },
            })
    payload = {
        "deck_title": str(structured.get("title") or ""),
        "presentation_mode": str(structured.get("presentation_mode") or "presentation"),
        "deck_outline": [{"index": idx, "title": str(slide.get("title") or "")} for idx, slide in enumerate(slides) if isinstance(slide, dict)],
        "locked_outline": _normalized_locked_outline(structured),
        "locked_requirement_spec": _normalized_requirement_spec(structured),
        "source_evidence": str(
            getattr(content_extractor, "_focused_source_content", "")
            or getattr(content_extractor, "_source_content", "")
            or ""
        )[:_SOURCE_EVIDENCE_MAX_CHARS],
        "targets": targets,
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You refine only the listed presentation slides to resolve the supplied coherence instruction. "
                "Write every returned field in the same language as the target slide, whatever language the instruction is in. "
                "Use source_evidence as the authority: correct inaccurate claims, retain exceptions and scope, and "
                "copy source-supported dates and years exactly; never rewrite them based on an assumed current date. "
                "add a concrete example only when it is directly supported by that evidence. In lecture mode, make "
                "the target teachable with exact terminology and a concise worked example, code/input-output trace, "
                "formula, process step, or knowledge check when requested by the issue. In presentation mode, preserve "
                "the user's communication purpose and strengthen claim-to-evidence flow. Do not invent claims or numbers. "
                "When repairing incomplete_coverage, restore every material missing component supported by the source "
                "without padding the slide with unrelated detail. "
                "Never put messages about missing source support, evidence, retrieval, validation, or grounding "
                "inside a slide. If direct support is limited, use stable foundational explanation or a clearly "
                "illustrative example without inventing document-specific facts. "
                "For a requested chart, preserve each supported label-value pair as a separate bullet in the exact "
                "form 'Label: number'. You may create an illustrative numeric series only when user_instruction "
                "explicitly permits illustrative, sample, simulated, or hypothetical data; then clearly label one "
                "bullet as illustrative. Otherwise never invent chart values. A slide that already has a table or "
                "chart (has_table, has_chart) shows its data there: never restate its rows, cells or values as "
                "bullets; the bullets say what the data means. "
                "Do not change slide count, layout, table, chart, or image. For each target, change only fields named "
                "in issue.target_fields; copy every other returned field exactly from the supplied target. "
                "Fulfill the corresponding locked_outline purpose, required_components, and semantic role in the "
                "actual replacement content. Do not merely change the pedagogical_role label. Remove manual bullet "
                "markers and Markdown artifacts. A plural classification title requires multiple substantive members; "
                "a worked example requires a complete mechanism and result; a knowledge check requires answerable "
                "questions; and a closing slide must synthesize instead of introducing a new topic. "
                "In lecture mode you may also return pedagogical_role when the target is genuinely converted into a "
                "worked_example, demonstration, practice, or knowledge_check. In presentation mode omit that field. "
                f"{MATH_RULE} Use zero-based indices and strict JSON: "
                "{\"slides\":[{\"index\":number,\"title\":string,\"bullets\":[string],\"notes\":string,"
                "\"pedagogical_role\":\"optional\"}]}"
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    raw = await content_extractor._llm_completion_plain_text(
        messages,
        max_tokens=min(4000, 900 + len(targets) * 700),
        temperature=0.15,
        json_mode=True,
    )
    parsed = parse_json_response(raw)
    returned = parsed.get("slides") if isinstance(parsed, dict) else None
    if not isinstance(returned, list):
        return structured, []

    improved = copy.deepcopy(structured)
    improved_slides = improved.get("slides") or []
    target_indices = {item["index"] for item in issues}
    changed: List[int] = []
    for item in returned:
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("index"))
        except (TypeError, ValueError):
            continue
        if index not in target_indices or not (0 <= index < len(improved_slides)):
            continue
        title = str(item.get("title") or "").strip()
        bullets = item.get("bullets") or []
        notes = str(item.get("notes") or "").strip()
        new_role = str(item.get("pedagogical_role") or "").strip().lower()
        if not title or not isinstance(bullets, list):
            continue
        clean_bullets = [str(value or "").strip() for value in bullets if str(value or "").strip()]
        old_bullets = improved_slides[index].get("bullets") or []
        if not clean_bullets or (old_bullets and len(clean_bullets) < min(2, len(old_bullets))):
            continue
        if _restates_table(clean_bullets, improved_slides[index].get("table")):
            print(f"[deck_coherence] refine of slide {index + 1} only restated its table; kept the slide")
            continue
        allowed_fields = target_fields_by_index.get(index, {"title", "bullets", "notes"})
        # The cover and the closing slide frame the deck: a repair may improve their wording but never turn them
        # into another kind of slide (a 9B reviewer once rewrote the closing slide into a quiz).
        frame = index in {0, len(improved_slides) - 1}
        old_role = str(improved_slides[index].get("pedagogical_role") or "").strip().lower()
        if frame and new_role and old_role and new_role != old_role:
            continue
        if frame:
            allowed_fields = set(allowed_fields) - {"pedagogical_role"}
        if "title" in allowed_fields:
            improved_slides[index]["title"] = title[:160]
        role = str(improved_slides[index].get("pedagogical_role") or "").strip().lower()
        layout = str(improved_slides[index].get("layout") or "").strip().lower()
        if layout in {"intro", "title"}:
            bullet_limit = 4
        elif layout in {"thankyou", "thank_you", "closing"} or role == "summary":
            bullet_limit = 6
        elif role in _TEACHING_SUPPORT_ROLES:
            bullet_limit = 10
        else:
            bullet_limit = 8
        if "bullets" in allowed_fields:
            improved_slides[index]["bullets"] = clean_bullets[:bullet_limit]
        if "notes" in allowed_fields and notes:
            improved_slides[index]["notes"] = notes
        if (
            "pedagogical_role" in allowed_fields
            and str(improved.get("presentation_mode") or "").strip().lower() == "lecture"
            and new_role in _ALLOWED_LECTURE_ROLES
        ):
            improved_slides[index]["pedagogical_role"] = new_role
        changed.append(index)
    return improved, sorted(set(changed))


def _write_report(task_id: str, report: Dict[str, Any]) -> None:
    """Ghi báo cáo của lượt soát ra file debug theo task_id."""
    if not task_id:
        return
    try:
        _DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        (_DEBUG_DIR / f"{task_id}_deck_coherence.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as error:
        print(f"[deck_coherence] report error: {error}")


async def improve_deck_coherence(
    content_extractor,
    structured: Dict[str, Any],
    *,
    task_id: str = "",
    allowed_indices: Optional[List[int]] = None,
    precomputed_issues: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Chấm cả mạch bài rồi chỉ sửa chọn lọc vài slide có lỗi (luồng dự phòng cũ)."""
    if not _ENABLED or _MAX_REFINES <= 0 or not isinstance(structured, dict):
        return structured


    slides = structured.get("slides") or []
    if len(slides) < 2 or not hasattr(content_extractor, "_llm_completion_plain_text"):
        return structured
    allowed = set(allowed_indices) if allowed_indices is not None else None
    try:
        coverage_issues = await _audit_instruction_coverage(
            content_extractor,
            structured,
            allowed,
        )
        score, issues = await _judge(content_extractor, structured, allowed)
        merged_issues: List[Dict[str, Any]] = []
        seen_indices: Set[int] = set()
        technical_issues = []
        for raw_issue in precomputed_issues or []:
            cleaned = _clean_issue(raw_issue, len(slides), allowed)
            if cleaned:
                technical_issues.append(cleaned)
        for issue in [*technical_issues, *coverage_issues, *issues]:
            if issue["index"] in seen_indices:
                continue
            seen_indices.add(issue["index"])
            merged_issues.append(issue)
            if len(merged_issues) >= _MAX_REFINES:
                break
        issues = merged_issues
        improved, changed = await _refine(content_extractor, structured, issues)
        report: Dict[str, Any] = {
            "score": score,
            "coverage_requirements": getattr(content_extractor, "_last_coverage_requirements", []),
            "coverage_issues": coverage_issues,
            "technical_issues": technical_issues,
            "issues": issues,
            "refined_slide_indices": changed,
        }
        if _VALIDATE_REFINES and changed:
            try:
                validation_score, remaining = await _judge(
                    content_extractor,
                    improved,
                    set(changed),
                )
                report["validation_score"] = validation_score
                report["remaining_issues"] = remaining
                if remaining:
                    improved, second_changed = await _refine(
                        content_extractor,
                        improved,
                        remaining,
                    )
                    report["second_refined_slide_indices"] = second_changed
            except Exception as validation_error:
                # Keep the first verified improvement if the optional validation
                # call is unavailable; provider failure must not roll it back.
                report["validation_error"] = str(validation_error)
        _write_report(task_id, report)
        print(
            f"[deck_coherence] score={score:.1f} issues={len(issues)} "
            f"refined={changed} validation={report.get('validation_score')}"
        )
        return improved
    except Exception as error:
        _write_report(task_id, {"error": str(error), "issues": [], "refined_slide_indices": []})
        print(f"[deck_coherence] judge failed: {error}")
        return structured


# What the free-form judge may send to a rewrite on a locked deck: claims that can be checked against the source,
# the request or the deck itself (a title that promises what the body does not give is checked against the slide).
# Its taste calls (overloaded_slide, weak_closing, weak_progression, ...) and its
# frame calls (missing_example, role_mismatch, ...) are left out: read from before/after dumps of seven decks
# (12/12), they invented limits ("at most 3 bullets"), asked to delete answers from the notes, turned a requested
# topic into a forced example, and each rewrite risked new errors (a wrong matrix result, a date changed to 1941).
# The frame is kept in code, and examples and checks have their own contract checks (_audit_role_contracts).
_CHECKABLE_ISSUES = {
    "factual_accuracy", "unsupported_claim", "contradiction", "missing_requirement", "incomplete_coverage",
    "off_topic", "duplicate_content", "format_artifact", "list_title_mismatch",
}


def _checkable(issues: Any) -> List[Dict[str, Any]]:
    """Chỉ giữ những lỗi AI chấm nêu mà đối chiếu được (với nguồn, đề hoặc chính bài)."""
    kept = [issue for issue in issues or [] if isinstance(issue, dict) and issue.get("type") in _CHECKABLE_ISSUES]
    dropped = sorted({str(issue.get("type")) for issue in issues or [] if isinstance(issue, dict)} - _CHECKABLE_ISSUES)
    if dropped:
        print(f"[deck_coherence] judge issues not sent to a rewrite: {dropped}")
    return kept


async def improve_locked_outline_deck(
    content_extractor,
    structured: Dict[str, Any],
    *,
    task_id: str = "",
    precomputed_issues: Optional[List[Dict[str, Any]]] = None,
    check_instruction: bool = True,
) -> Dict[str, Any]:
    """Chấm bài đã khoá dàn ý theo một bảng tiêu chí, kiểm tra luôn lời dặn của người dùng, rồi chỉ sửa chữ ở slide có lỗi; không đổi số slide hay thứ tự."""
    if not _ENABLED or not isinstance(structured, dict):
        return structured
    slides = structured.get("slides") or []
    if len(slides) < 2 or not hasattr(content_extractor, "_llm_completion_plain_text"):
        return structured
    try:
        allowed = set(range(len(slides)))
        # Chấm mạch bài và kiểm tra lời dặn cùng đọc một bản bài, nên chạy song song rồi sửa chung một lần
        # (trước đây kiểm tra lời dặn là một lượt riêng chạy sau, chờ thêm một lần chấm và một lần sửa).
        # Kiểm tra đáp án của slide luyện tập/kiểm tra là một lượt hỏi hẹp riêng, chạy cùng lúc.
        judged, coverage, activity = await asyncio.gather(
            _judge(content_extractor, structured, allowed),
            _audit_instruction_coverage(content_extractor, structured, allowed) if check_instruction else _no_issues(),
            _audit_role_contracts(content_extractor, structured, allowed),
            return_exceptions=True,
        )
        if isinstance(judged, BaseException):
            raise judged
        score, semantic_issues = judged
        semantic_issues = _checkable(semantic_issues)
        if isinstance(coverage, BaseException):
            print(f"[deck_coherence] instruction coverage audit failed: {coverage}")
            coverage = []
        if isinstance(activity, BaseException):
            print(f"[deck_coherence] activity answer audit failed: {activity}")
            activity = []
        activity_issues = list(activity or [])
        coverage_issues = list(coverage or [])
        issues: List[Dict[str, Any]] = []
        by_index: Dict[int, Dict[str, Any]] = {}
        # Thiếu yêu cầu của người dùng được ưu tiên trước. Cùng một slide có nhiều lỗi thì gộp lời dặn sửa,
        # không bỏ lỗi nào.
        limit = _MAX_REFINES + len(coverage_issues) + len(activity_issues)
        for raw_issue in [*coverage_issues, *activity_issues, *(precomputed_issues or []), *semantic_issues]:
            cleaned = _clean_issue(raw_issue, len(slides), allowed)
            if not cleaned:
                continue
            existing = by_index.get(cleaned["index"])
            if existing is not None:
                if cleaned["instruction"] not in existing["instruction"]:
                    existing["instruction"] = f"{existing['instruction']} Also: {cleaned['instruction']}"
                existing["target_fields"] = list(dict.fromkeys(
                    [*existing.get("target_fields", []), *cleaned.get("target_fields", [])]
                ))
                continue
            if len(issues) >= limit:
                continue
            by_index[cleaned["index"]] = cleaned
            issues.append(cleaned)
        improved, changed = await _refine(content_extractor, structured, issues)
        report = {
            "mode": "locked_outline_semantic_rubric",
            "score": score,
            "coverage_issues": coverage_issues,
            "activity_issues": activity_issues,
            "technical_issues": precomputed_issues or [],
            "semantic_issues": semantic_issues,
            "issues": issues,
            "refined_slide_indices": changed,
        }
        if changed:
            try:
                # Đáp án luyện tập luôn được kiểm lại; chấm lại điểm mạch bài thì tuỳ _VALIDATE_REFINES.
                judged_again, activity_again = await asyncio.gather(
                    _judge(content_extractor, improved, set(changed)) if _VALIDATE_REFINES else _no_rejudge(),
                    _audit_role_contracts(content_extractor, improved, set(changed)),
                    return_exceptions=True,
                )
                if isinstance(judged_again, BaseException):
                    raise judged_again
                validation_score, remaining = judged_again
                remaining = _checkable(remaining)
                activity_left = [] if isinstance(activity_again, BaseException) else list(activity_again or [])
                report["validation_score"] = validation_score
                report["remaining_issues"] = remaining
                report["remaining_activity_issues"] = activity_left
                second_pass_issues = [
                    issue
                    for issue in remaining
                    if issue.get("severity") in {"high", "medium"}
                    and issue["index"] not in {item["index"] for item in activity_left}
                ][:_MAX_REFINES] if validation_score < 8.0 else []
                # Ghi chú vẫn thiếu đáp án thì sửa tiếp dù điểm chung đã cao: điểm đó không đo được lỗi này.
                second_pass_issues = [*activity_left, *second_pass_issues]
                if second_pass_issues:
                    improved, second_changed = await _refine(
                        content_extractor,
                        improved,
                        second_pass_issues,
                    )
                    report["second_pass_issues"] = second_pass_issues
                    report["second_pass_refined_slide_indices"] = second_changed
                    changed = list(dict.fromkeys([*changed, *second_changed]))
                    # Không chấm lại sau lần sửa thứ hai: điểm đó trước đây chỉ ghi vào báo cáo, không dùng để sửa gì.
            except Exception as validation_error:
                report["validation_error"] = str(validation_error)
        _write_report(task_id, report)
        print(
            f"[deck_coherence] locked rubric score={score:.1f} issues={len(issues)} "
            f"refined={changed} validation={report.get('validation_score')}"
        )
        return improved
    except Exception as error:
        _write_report(task_id, {
            "mode": "locked_outline_semantic_rubric",
            "error": str(error),
            "issues": [],
            "refined_slide_indices": [],
        })
        print(f"[deck_coherence] locked audit failed: {error}")
        return structured


async def enforce_user_instruction_coverage(
    content_extractor,
    structured: Dict[str, Any],
    *,
    max_passes: int = 2,
) -> Dict[str, Any]:
    """Kiểm tra lời dặn của người dùng đã được đáp ứng đủ chưa, thiếu thì sửa, tối đa vài lượt, sau khi số slide và thứ tự đã ổn định."""
    if not _ENABLED or not isinstance(structured, dict):
        return structured
    current = copy.deepcopy(structured)
    all_indices = set(range(len(current.get("slides") or [])))
    for pass_index in range(max(1, min(3, int(max_passes)))):
        try:
            issues = await _audit_instruction_coverage(content_extractor, current, all_indices)
            if not issues:
                break
            current, changed = await _refine(content_extractor, current, issues)
            print(
                f"[finalize] final prompt coverage pass={pass_index + 1} "
                f"issues={len(issues)} refined={changed}"
            )
            if not changed:
                break
        except Exception as error:
            print(f"[finalize] final prompt coverage audit failed: {error}")
            break
    return current
