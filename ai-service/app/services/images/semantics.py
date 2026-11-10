"""AI đọc từng slide để hiểu ảnh cần minh hoạ gì: loại nội dung, cảnh, độ nhạy cảm, vùng và thời kỳ, tâm trạng.
Kết quả (semantic) quyết định prompt, phong cách và cách kiểm tra ảnh; code ở đây không đoán nghĩa bằng từ khoá.
"""
from __future__ import annotations
import re
from typing import Any, Dict, List, Optional


_SOFT_REPLACEMENTS = {
    "diagram": "engineers discussing system on screens",
    "diagrams": "engineers discussing system on screens",
    "chart": "people analyzing data on screens",
    "charts": "people analyzing data on screens",
    "infographic": "documents and visuals on desk",
    "infographics": "documents and visuals on desk",
    "map of vietnam": "documents and regional records on table",
    "vietnam map": "documents and regional records on table",
    "world map": "world globe and documents",
    "map": "documents on table",
    "maps": "documents on table",
}


def _is_mostly_ascii(text: str) -> bool:
    """Bộ chấm CLIP hiểu tốt nhất các token chữ Latinh; từ chối bất kỳ chuỗi nào
    chứa dấu tiếng Việt hoặc các chữ cái không thuộc bảng mã ASCII khác.

    Chữ số, khoảng trắng, dấu gạch ngang và một số ký tự dấu câu phổ biến được phép dùng
    (chẳng hạn "UNFCCC 1992" hoặc "CO2/CH4" vẫn vượt qua) nhưng chỉ một chữ cái có dấu
    như 'á', 'đ' là đủ để loại chuỗi đó.
    """
    s = str(text or "").strip()
    if not s:
        return False
    for ch in s:
        if ch.isalpha() and not ("a" <= ch.lower() <= "z"):
            return False
    return any(("a" <= ch.lower() <= "z") for ch in s)


def _vlm_has_severe_failure(reasons: List[str]) -> bool:
    """Trả về true đối với các lỗi nghiêm trọng làm bác bỏ cả những hình ảnh có độ liên quan cao.

    VLM thường đánh giá điểm artifact cao cho các lỗi nhỏ như ngón tay
    hoặc bàn phím ảo trong khi vẫn nhận định hình ảnh phù hợp. Những lỗi đó không nên ép
    phải dùng ảnh dự phòng. Các trường hợp không khớp nội dung nghiêm trọng, hình ảnh quá nhiều chữ,
    giải phẫu bị lỗi, và các kết quả đầu ra không thể đọc được/bị hỏng vẫn sẽ bị từ chối.
    """
    severe_terms = (
        "unrelated",
        "wrong subject",
        "off topic",
        "not related",
        "does not match",
        "irrelevant",
        "text dominates",
        "large text",
        "prominent text",
        "watermark",
        "logo",
        "caption",
        "diagram",
        "infographic",
        "flowchart",
        "screenshot",
        "ui interface",
        "severe",
        "major artifact",
        "significant artifact",
        "heavily distorted",
        "unusable",
        "unreadable",
        "corrupt",
        "multiple faces distorted",
        "repeated faces",
        "duplicated faces",
        "duplicate faces",
        "cloned faces",
        "cloned-looking people",
        "same face repeated",
        "synthetic collage",
        "invented documentary",
        "modern setting",
        "contemporary setting",
        "broad thematic proxy",
        "generic proxy",
        "doesn't specifically depict",
        "does not specifically depict",
        "not period-correct",
        "crowded",
        "visually cluttered",
        "too many people",
        "no clear focal subject",
        "extra limbs",
        "missing limb",
    )
    combined = " ".join(str(r) for r in reasons or []).lower()
    for term in severe_terms:
        # Khớp các mẫu phủ định đứng trước thuật ngữ (có thể có các từ tùy chọn ở giữa, ví dụ: "free of glitches or watermarks")
        pattern = r"\b(?:no|not|without|free of|clear of|clean of|doesn't|does not|avoid|avoids)\b[a-zA-Z0-9\s,]*?\b" + re.escape(term) + r"s?\b"
        combined = re.sub(pattern, " ", combined)
        
    return any(term in combined for term in severe_terms)


# Định tuyến, xử lý rủi ro và bối cảnh lịch sử.

def _classify_risk(semantic: Dict[str, Any]) -> Optional[str]:
    """Mức nhạy cảm do AI đánh giá từ nghĩa của slide (người thật cần bảo vệ, lịch sử...), không phải từ khoá; không có thì trả None."""
    risk = str(semantic.get("sensitivity") or "").strip().lower()
    if risk in _RISK_STYLE_OVERRIDES:
        return risk
    if str(semantic.get("content_type") or "").strip().lower() == "historical":
        return "historical"
    return None


def _slide_type(semantic: Dict[str, Any]) -> str:
    """Họ bố cục của slide, lấy từ loại nội dung AI đã nhận ra (slide kết thành "conclusion")."""
    content_type = str(semantic.get("content_type") or "").strip().lower()
    if content_type == "outro":
        return "conclusion"
    return content_type if content_type in _SLIDE_TYPE_HINTS else "default"


def _risk_style_override(risk: Optional[str]) -> Optional[str]:
    """Phong cách ảnh phải dùng cho mức nhạy cảm đó (ví dụ vẽ minh hoạ thay vì ảnh thật), nếu có."""
    if not risk:
        return None
    return _RISK_STYLE_OVERRIDES.get(risk)


def _semantic_context(slide: Dict[str, Any], max_chars: int = 220) -> str:
    """Ghép tiêu đề và vài ý đầu của slide thành một đoạn ngắn đưa vào câu hỏi gửi AI."""
    title = str(slide.get("title") or "").strip()
    bullets = slide.get("bullets") or slide.get("content") or []
    if isinstance(bullets, list):
        points = [str(b).strip() for b in bullets[:4] if str(b).strip()]
    else:
        points = [str(bullets).strip()]
    combined = ". ".join(filter(None, [title] + points))
    combined = re.sub(r"\s+", " ", combined).strip(" .")
    return combined[:max_chars]


def _slide_prompt_context(slide: Dict[str, Any], max_chars: int = 900) -> str:
    """Ghép chữ của slide cho prompt tạo cảnh, có giới hạn độ dài."""
    title = str(slide.get("title") or "").strip()
    bullets = slide.get("bullets") or slide.get("content") or []
    if isinstance(bullets, str):
        points = [bullets.strip()]
    else:
        points = [str(b).strip() for b in bullets[:5] if str(b).strip()]

    lines = []
    if title:
        lines.append(f"SLIDE TITLE: {title}")
    if points:
        lines.append("SLIDE BULLETS:")
        lines.extend(f"- {p}" for p in points)
    image_instruction = str(slide.get("_image_revision_instruction") or "").strip()
    if image_instruction:
        lines.append("IMAGE REVISION INSTRUCTION:")
        lines.append(image_instruction)
    return "\n".join(lines)[:max_chars]


def _extract_semantic(slide: Dict[str, Any]) -> Dict[str, Any]:
    """Khai thác ngữ nghĩa dự phòng khi LLM thất bại hoàn toàn hoặc không khả dụng."""
    return {
        "source": "rule",
        "content_type": "normal",
        "domain": "general",
        "main_topic": str(slide.get("title") or "").strip()[:50] or "presentation slide",
        "action": "default",
        "object": "default",
        "context": "default",
        "actions": "default",
        "objects": "default",
        "contexts": "default",
        "entities": [],
        "visual_objects": [],
        "visual_intent": "",
        "visual_source": "either",
        "requires_exact_identity": False,
        "requires_exact_location": False,
        "requires_exact_event": False,
        "requires_scientific_accuracy": False,
        "must_show": [],
        "must_avoid": [],
        "stock_queries": [],
        "sensitivity": "none",
        "region": "",
        "period_setting": "",
        "mood": "",
        "confidence": 0.0,
    }


def _semantic_list(value: Any) -> List[str]:
    """Đổi giá trị thành danh sách chuỗi (nhận cả danh sách lẫn chuỗi cách nhau bằng dấu phẩy)."""
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str):
        return [x.strip() for x in value.split(",") if x.strip()]
    return []


def _semantic_bool(value: Any) -> bool:
    """Đổi giá trị thành đúng hoặc sai (nhận 1, true, yes)."""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes"}


def _normalize_llm_semantic(raw: Dict[str, Any], fallback: Dict[str, Any]) -> Dict[str, Any]:
    """Kiểm tra và chuẩn hoá kết quả hiểu slide của AI; sai dạng thì dùng bản dự phòng."""
    if not isinstance(raw, dict):
        return fallback
    try:
        confidence = float(raw.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    if confidence < 0.30:
        return fallback

    content_type = str(raw.get("content_type") or "normal").strip().lower()
    domain = str(raw.get("domain") or "general").strip().lower()
    action = str(raw.get("action") or "default").strip().lower()
    context = str(raw.get("context") or "default").strip().lower()

    objects = _semantic_list(raw.get("objects"))[:3]
    raw_visual_objects = _semantic_list(raw.get("visual_objects"))[:3]
    visual_objects = raw_visual_objects if raw_visual_objects else objects
    object_label = ", ".join(objects) if objects else "default"

    stock_queries = _semantic_list(raw.get("stock_queries"))[:4]
    visual_source = str(raw.get("visual_source") or "either").strip().lower()
    if visual_source not in {"generated", "stock", "scientific_reference", "either"}:
        visual_source = "either"

    normalized = dict(fallback)
    normalized.update(
        {
            "source": "llm",
            "content_type": content_type,
            "domain": domain,
            "main_topic": str(raw.get("main_topic") or fallback.get("main_topic") or "").strip()[:120],
            "action": action,
            "object": object_label,
            "context": context,
            "actions": action,
            "objects": object_label,
            "contexts": context,
            "entities": _semantic_list(raw.get("entities"))[:3],
            "visual_objects": visual_objects,
            "visual_intent": str(raw.get("visual_intent") or "").strip()[:160],
            "visual_source": visual_source,
            "requires_exact_identity": _semantic_bool(raw.get("requires_exact_identity")),
            "requires_exact_location": _semantic_bool(raw.get("requires_exact_location")),
            "requires_exact_event": _semantic_bool(raw.get("requires_exact_event")),
            "requires_scientific_accuracy": _semantic_bool(raw.get("requires_scientific_accuracy")),
            "must_show": _semantic_list(raw.get("must_show"))[:3],
            "must_avoid": _semantic_list(raw.get("must_avoid"))[:3],
            "stock_queries": stock_queries,
            "sensitivity": str(raw.get("sensitivity") or "none").strip().lower(),
            "region": str(raw.get("region") or "").strip()[:60],
            "period_setting": str(raw.get("period_setting") or "").strip()[:160],
            "mood": str(raw.get("mood") or "").strip()[:60],
            "confidence": confidence,
        }
    )
    return normalized


def _scene_from_semantic(semantic: Dict[str, Any]) -> str:
    """Dựng mô tả cảnh từ các khoá hành động, đồ vật, bối cảnh trong kết quả hiểu slide."""
    action_keys = [x.strip() for x in str(semantic.get("actions") or "default").split(",") if x.strip()]
    object_keys = [x.strip() for x in str(semantic.get("objects") or "default").split(",") if x.strip()]
    context_keys = [x.strip() for x in str(semantic.get("contexts") or "default").split(",") if x.strip()]
    action_visual = ", ".join(
        _ACTION_VISUAL_MAP.get(a, _ACTION_VISUAL_MAP["default"])
        for a in (action_keys[:2] or ["default"])
    )
    visual_objects = _semantic_list(semantic.get("visual_objects"))[:2]
    object_visual = (
        ", ".join(visual_objects)
        if visual_objects
        else ", ".join(
            _OBJECT_VISUAL_MAP.get(o, _OBJECT_VISUAL_MAP["default"])
            for o in (object_keys[:2] or ["default"])
        )
    )
    context_visual = ", ".join(
        _CONTEXT_VISUAL_MAP.get(c, _CONTEXT_VISUAL_MAP["default"])
        for c in (context_keys[:2] or ["default"])
    )
    visual_intent = str(semantic.get("visual_intent") or "").strip()
    scene = f"{action_visual}, {object_visual}, in {context_visual}"
    if visual_intent:
        scene = f"{scene}, {visual_intent}"
    return scene


def _clean_entity_candidate(text: str) -> str:
    """Làm sạch một cụm tên (bỏ nhãn như "Chủ đề:" và dấu câu thừa)."""
    candidate = re.sub(r"\s+", " ", (text or "")).strip(" -–—:;,.\"'()[]")
    candidate = re.sub(
        r"^(title|slide|chủ đề|chu de|bài|bai|phần|phan)\s*[:.-]\s*",
        "",
        candidate,
        flags=re.IGNORECASE,
    )
    return candidate[:90].strip(" -–—:;,.\"'")


def _extract_historical_entity(text: str) -> Optional[str]:
    """Tìm tên sự kiện hay nhân vật lịch sử trong chữ của slide, không giới hạn trong danh sách có sẵn."""
    raw = re.sub(r"\s+", " ", (text or "")).strip()
    if not raw:
        return None

    quoted = re.findall(r"[\"“']([^\"”']{4,90})[\"”']", raw)
    for item in quoted:
        candidate = _clean_entity_candidate(item)
        if len(candidate.split()) >= 2:
            return candidate

    year_re = r"(?:1[5-9]\d{2}|20\d{2})(?:\s*[-–]\s*(?:1[5-9]\d{2}|20\d{2}))?"
    words = re.findall(r"[\wÀ-ỹ.-]+", raw, flags=re.UNICODE)
    for i, word in enumerate(words):
        if re.fullmatch(year_re, word):
            start = max(0, i - 8)
            end = min(len(words), i + 5)
            candidate = _clean_entity_candidate(" ".join(words[start:end]))
            if len(candidate.split()) >= 3:
                return candidate

    proper_phrases = re.findall(
        r"\b(?:[A-ZÀ-Ỹ][\wÀ-ỹ-]+(?:\s+|$)){2,8}",
        raw,
        flags=re.UNICODE,
    )
    for phrase in proper_phrases:
        candidate = _clean_entity_candidate(phrase)
        if len(candidate.split()) >= 3:
            return candidate

    first_clause = re.split(r"[.;\n]", raw, maxsplit=1)[0]
    candidate = _clean_entity_candidate(first_clause)
    if len(candidate.split()) >= 3:
        return candidate
    return None


def _extract_year_token(text: str) -> Optional[str]:
    """Lấy năm (từ 1500 đến 2099) đầu tiên trong chữ."""
    match = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", text or "")
    return match.group(1) if match else None


def _override_scene_by_content_type(
    content_type: str,
    title: str,
    source_text: str,
    semantic: Dict[str, Any],
    base_scene: str,
) -> str:
    """Ghi đè scene theo content type trong khi vẫn bảo toàn chủ đề/thực thể ở phía trước."""
    topic = (str(semantic.get("main_topic") or title or "the topic")).strip()
    full_text = f"{title}. {source_text}"
    base_scene_clean = (base_scene or "").strip()
    has_usable_scene = len(base_scene_clean) >= 30 and len(base_scene_clean.split()) >= 6

    if content_type == "historical":
        entities = _semantic_list(semantic.get("entities"))
        entity = entities[0] if entities else _extract_historical_entity(f"{title}. {source_text}")
        if entity and len(entity.split()) < 3:
            entity = None
        anchor = entity or topic

        year = _extract_year_token(f"{full_text}. {anchor}")
        region = str(semantic.get("region") or "").strip()
        setting = str(semantic.get("period_setting") or "").strip()
        has_person = semantic.get("sensitivity") == "person_protected"

        bits = []
        if has_usable_scene:
            bits.append(base_scene_clean)
        elif has_person:
            bits.append(
                f"historical scene about {topic}, era of period clothing and traditional setting, "
                "no specific identifiable person rendered, generic crowd or symbolic depiction"
            )
        else:
            bits.append(anchor)
        if year:
            bits.append(f"year {year}")
        if setting:
            bits.append(setting)
        elif region:
            bits.append(f"period historical setting in {region}")
        bits.extend([
            "documentary historical scene",
            "period-correct environment",
        ])
        return ", ".join(bits)

    if content_type == "comparison":
        if has_usable_scene:
            return (
                f"{base_scene_clean}, split into two contrasting scenarios side by side, "
                "clear difference between left and right"
            )
        return (
            f"{topic}, split screen showing two contrasting scenarios, "
            "left and right comparison, clear difference"
        )
    if content_type == "definition":
        if has_usable_scene:
            return base_scene_clean
        if semantic.get("action", "default") == "default":
            return f"{topic}, people explaining concept using real-world example, practical objects, clear environment"
        return f"{topic}, people demonstrating concept in real-life situation, concrete objects and setting"
    if content_type == "process":
        if has_usable_scene:
            return f"{base_scene_clean}, sequential workflow in real setting"
        return f"{topic}, people performing clear process steps, tools in use, sequential workflow in real setting"
    if content_type == "data":
        if has_usable_scene:
            return base_scene_clean
        return f"{topic}, people analyzing with printed reports and dashboards in a real workspace"
    return base_scene


def _visual_policy(content_type: str) -> Dict[str, str]:
    """Quy định về hình theo loại nội dung: cần chủ thể gì, bố cục nào."""
    return _VISUAL_POLICIES.get(content_type, _VISUAL_POLICIES["normal"])


_GENERIC_TERMS = {
    "introduction", "intro", "overview", "agenda", "outline", "summary", "conclusion",
    "topic", "subject", "concept", "definition", "background", "context", "objective",
    "purpose", "scope", "method", "approach", "result", "discussion", "example",
    "title", "slide", "presentation", "section", "chapter", "part", "report",
    "gioi", "thieu", "tong", "quan", "noi", "dung", "ket", "luan", "muc", "tieu",
    "khai", "niem", "dinh", "nghia", "chu", "de", "phan", "chuong", "trinh", "bay",
    "tom", "tat", "vi", "du", "ban", "chat", "dac", "diem",
    "giới", "thiệu", "tổng", "quán", "nội", "dùng", "kết", "luận", "mục", "tiêu",
    "khái", "niệm", "định", "nghĩa", "chủ", "đề", "phần", "chương", "trình", "bày",
    "tóm", "tắt", "ví", "dụ", "bản", "chất", "đặc", "điểm",
}


_STOPWORDS = {
    "the", "and", "for", "with", "about", "into", "from", "that", "this",
    "have", "has", "are", "was", "were", "will", "shall", "can", "may", "might",
    "more", "most", "less", "very", "much", "many", "some", "other", "another",
    "what", "when", "where", "which", "who", "how", "why",
    "cua", "cho", "voi", "cac", "nhung", "mot", "trong", "ngoai", "khi", "neu",
    "nhu", "den", "tu", "ve", "tren", "duoi", "boi", "bang", "qua", "lai", "se",
    "đã", "sẽ", "đang", "được", "phải", "có", "không", "là", "và", "hay",
    "của", "cho", "với", "các", "những", "một", "trong", "ngoài", "khi", "nếu",
}


def _meaningful_terms(text: str, limit: int = 6, keep_generic: bool = False) -> List[str]:
    """Lấy các từ có nghĩa (bỏ từ chung chung) từ một đoạn chữ."""
    words = re.findall(r"[\wÀ-ỹ-]+", (text or "").lower(), flags=re.UNICODE)
    terms = []
    for word in words:
        cleaned = word.strip("-_")
        if len(cleaned) < 3 or cleaned.isdigit():
            continue
        if cleaned in _STOPWORDS:
            continue
        if not keep_generic and cleaned in _GENERIC_TERMS:
            continue
        if cleaned not in terms:
            terms.append(cleaned)
        if len(terms) >= limit:
            break
    return terms


def _semantic_anchors(semantic: Dict[str, Any], slide: Dict[str, Any]) -> List[str]:
    """Xây dựng các neo nội dung với độ ưu tiên: entities > topic tail > visual objects > bullet nouns > deck title.

    Neo là các khái niệm *bắt buộc phải xuất hiện* để gắn kết prompt với nội dung slide.
    Các từ chung chung (tổng quan, giới thiệu, ...) được lọc bỏ theo mặc định.

    Đối với các slide rất ngắn (ít đầu dòng, ít từ), sẽ chuyển sang sử dụng các từ từ tiêu đề slide (deck title)
    để các neo không bao giờ bị thu hẹp về một từ duy nhất.
    """
    anchors: List[str] = []

    for entity in _semantic_list(semantic.get("entities"))[:2]:
        cleaned = str(entity or "").strip()
        if cleaned and len(cleaned) >= 3 and cleaned not in anchors:
            anchors.append(cleaned)

    topic = str(semantic.get("main_topic") or slide.get("title") or "").strip()
    topic_terms = _meaningful_terms(topic, limit=6)
    for term in topic_terms[-3:]:
        if term not in anchors:
            anchors.append(term)

    for obj in _semantic_list(semantic.get("visual_objects"))[:2]:
        for term in _meaningful_terms(obj, limit=2):
            if term not in anchors:
                anchors.append(term)

    if len(anchors) < 2:
        bullets = slide.get("bullets") or slide.get("content") or []
        if isinstance(bullets, list):
            bullet_text = " ".join(str(b) for b in bullets[:2])
        else:
            bullet_text = str(bullets or "")
        for term in _meaningful_terms(bullet_text, limit=4):
            if term not in anchors:
                anchors.append(term)
            if len(anchors) >= 4:
                break

    if len(anchors) < 2:
        deck_title = str(slide.get("_deck_title") or "").strip()
        if deck_title:
            for term in _meaningful_terms(deck_title, limit=4):
                if term not in anchors:
                    anchors.append(term)
                if len(anchors) >= 3:
                    break

    return anchors[:6]


def _scoreable_anchors(anchors: List[str]) -> List[str]:
    """Kiểm tra độ bao phủ chỉ với các neo tiếng Anh/ASCII mà model ảnh đọc ổn định.

    Các neo tiếng Việt được cố ý loại trừ khỏi việc chấm điểm prompt vì chúng không thể tồn tại
    trong prompt (chúng tôi lọc bỏ các token tiếng Việt khỏi bản thân prompt) và sẽ tạo ra
    các lỗi đánh giá độ bao phủ sai (false-negative).
    """
    ascii_anchors = [a for a in anchors if _is_mostly_ascii(str(a))]
    return ascii_anchors if ascii_anchors else anchors


def _score_prompt_quality(prompt: str, anchors: List[str]) -> float:
    """Chấm prompt theo tỉ lệ các neo nội dung quan trọng của slide có xuất hiện trong prompt."""
    scoreable = _scoreable_anchors(anchors)
    if not scoreable:
        return 1.0
    prompt_l = (prompt or "").lower()
    hits = 0
    for anchor in scoreable:
        terms = _meaningful_terms(anchor, limit=4) or [str(anchor).lower()]
        if any(term in prompt_l for term in terms):
            hits += 1
    return round(hits / max(1, len(scoreable)), 3)


def _coverage_threshold(content_type: str) -> float:
    """Ngưỡng tỉ lệ neo phải có trong prompt, theo loại nội dung."""
    return _COVERAGE_THRESHOLD.get(content_type, 0.5)


def _missed_anchors(prompt: str, anchors: List[str]) -> List[str]:
    """Các neo nội dung của slide còn thiếu trong prompt."""
    prompt_l = (prompt or "").lower()
    missed: List[str] = []
    for anchor in _scoreable_anchors(anchors):
        terms = _meaningful_terms(anchor, limit=4) or [str(anchor).lower()]
        if not any(term in prompt_l for term in terms):
            missed.append(anchor)
    return missed


# Pattern-based detector: nhóm đặc trưng thay vì liệt kê từng cụm.
# Bắt được biến thể chưa xuất hiện mà không cần thêm tay.
_METAPHOR_VISUAL_RE = re.compile(
    r"(?i)"
    # Nhóm 1: Nhãn trừu tượng rõ ràng — "abstract X", "concept of X", "notion of X"
    r"\babstract\s+\w+"
    r"|\b(?:concept|notion|idea|principle|philosophy|ideology|paradigm)\b"
    # Nhóm 2: Standalone single-word metaphors LLM hay đề xuất.
    # Dùng ^ / $ hoặc word-boundary để không chặn cụm cụ thể hơn
    # (vd. "harmony hotel" không bị chặn vì "hotel" theo sau).
    r"|^(?:balance|harmony|synergy|equilibrium|imbalance|flow|cycle"
    r"|unity|diversity|integration|transformation|evolution|revolution"
    r"|innovation|alignment|momentum|resilience|sustainability"
    r"|empowerment|disruption|ecosystem|globalization|interconnection)$"
    # Nhóm 3: Biểu tượng hành tinh / vũ trụ khi là chủ thể chínhhính
    r"|\bthe\s+(?:world|earth|globe|planet|universe|society|humanity|civilization)\b"
    r"|^(?:the\s+)?(?:world|earth|globe|planet)$"
    # Nhóm 4: Ẩn dụ quy trình "X of Y" — "cycle of life", "flow of information"
    r"|\b(?:cycle|flow|web|wheel|fabric|thread|tapestry)\s+of\b"
    # Nhóm 5: "global/universal + danh từ trừu tượng" — "global initiative", "universal value"
    r"|\b(?:global|universal)\s+(?:initiative|concept|approach|movement|vision|mission)\b"
    # Nhóm 6: Hình ảnh cái cân / sự cân bằng (tránh việc vẽ ra cái cân không liên quan)
    r"|\bscales?\s+of\b|\bbalance\s+scale\b",
)


async def _get_image_semantic(content_extractor, slide: Dict[str, Any]) -> Dict[str, Any]:
    """Nhờ AI hiểu slide cần ảnh gì; AI không trả lời được thì dùng bản dự phòng đơn giản."""
    fallback = _extract_semantic(slide)
    if not hasattr(content_extractor, "extract_image_semantic"):
        return fallback
    try:
        raw = await content_extractor.extract_image_semantic(
            {"context": _slide_prompt_context(slide, max_chars=900), "slide": slide}
        )
        semantic = _normalize_llm_semantic(raw, fallback)
        print(
            "[slide_images] semantic "
            f"source={semantic.get('source')} confidence={semantic.get('confidence')} "
            f"type={semantic.get('content_type')} topic={str(semantic.get('main_topic'))[:80]}"
        )
        return semantic
    except Exception as e:
        print(f"[slide_images] semantic error: {e}")
        return fallback


def _build_deck_context(slides: List[Any], idx: int, deck_title: str) -> str:
    """Build a short context string from deck title + adjacent slides.

    Giúp LLM hiểu presentation tổng thể là về chủ đề gì và slide này
    nằm ở vị trí nào trong luồng nội dung, tránh sinh scene trùng lặp
    hoặc quá chung chung khi chỉ nhìn 1 slide đơn lẻ.
    """
    parts: List[str] = []
    if deck_title:
        parts.append(f"Presentation title: {deck_title}")
    if idx > 0:
        prev = slides[idx - 1]
        if isinstance(prev, dict):
            prev_title = str(prev.get("title") or "").strip()
            prev_bullets = prev.get("bullets") or prev.get("content") or []
            prev_first = (
                str(prev_bullets[0]).strip()
                if isinstance(prev_bullets, list) and prev_bullets
                else ""
            )
            if prev_title:
                parts.append(
                    f"Previous slide: {prev_title}"
                    + (f" — {prev_first[:80]}" if prev_first else "")
                )
    if idx < len(slides) - 1:
        nxt = slides[idx + 1]
        if isinstance(nxt, dict):
            nxt_title = str(nxt.get("title") or "").strip()
            nxt_bullets = nxt.get("bullets") or nxt.get("content") or []
            nxt_first = (
                str(nxt_bullets[0]).strip()
                if isinstance(nxt_bullets, list) and nxt_bullets
                else ""
            )
            if nxt_title:
                parts.append(
                    f"Next slide: {nxt_title}"
                    + (f" — {nxt_first[:80]}" if nxt_first else "")
                )
    return "\n".join(parts)


_SLIDE_TYPE_HINTS: Dict[str, str] = {
    "intro": "wide establishing shot, confident atmosphere, bold composition",
    "data": "focused person analyzing documents or screens in a clean workspace",
    "process": "hands-on activity in progress, clear tools and step-by-step action",
    "benefit": "positive outcome moment, bright natural light, satisfied people",
    "problem": "visible obstacle or concern, tense but realistic mood",
    "solution": "resolution moment with clarity, clean professional environment",
    "conclusion": "wrap-up moment, aligned team, forward-looking tone",
    "default": "specific real-world scene, clear subject, realistic environment",
}


_DOMAIN_OBJECT_HINTS: Dict[str, str] = {
    "ui_product": "smartphone mockup and wireframe printouts on desk",
    "startup_business": "pitch deck printouts and team discussion around laptop",
    "data_analytics": "performance report documents and analytics screens",
    "education_training": "notebooks, lesson materials, and instructor guiding learners",
    "general": "documents and tools relevant to the topic",
}


_ACTION_VISUAL_MAP: Dict[str, str] = {
    "analysis": "people analyzing information together",
    "design": "designer working on an interface concept",
    "discussion": "team discussing ideas around a table",
    "learning": "people learning with guidance from an instructor",
    "planning": "team planning next steps with clear priorities",
    "default": "people interacting with clear purpose",
}

_OBJECT_VISUAL_MAP: Dict[str, str] = {
    "app": "mobile app mockups and interface printouts",
    "data": "performance reports and analytics screens",
    "product": "prototype sample and supporting materials",
    "document": "documents and practical working tools",
    "default": "documents and tools related to the topic",
}

_CONTEXT_VISUAL_MAP: Dict[str, str] = {
    "business": "modern professional office",
    "education": "classroom or training space",
    "technology": "workspace with computers and technical equipment",
    "community": "real-world community setting",
    "default": "real-world professional environment",
}

_ACTION_DETAIL_MAP: Dict[str, str] = {
    "analysis": "looking at reports and comparing key results",
    "design": "sketching and reviewing interface options",
    "discussion": "talking together and aligning decisions",
    "learning": "following guidance and practicing new skills",
    "planning": "organizing tasks and setting clear milestones",
    "default": "collaborating naturally",
}

_EMOTION_MAP: Dict[str, str] = {
    "problem": "concerned expressions, tense atmosphere",
    "benefit": "happy and satisfied expressions, warm light",
    "historical": "serious and focused expressions, solemn mood",
    "comparison": "contrasting expressions on each side",
    "definition": "curious and attentive expressions",
    "process": "focused expressions with hands actively working",
    "intro": "confident and welcoming expressions",
    "solution": "relieved and confident expressions",
    "conclusion": "thoughtful and forward-looking expressions",
    "joy": "joyful expressions, bright atmosphere",
    "hope": "hopeful expressions, soft uplifting light",
    "struggle": "determined expressions in difficult conditions",
    "determination": "focused determined expressions, intense mood",
    "sorrow": "sorrowful expressions, somber dim atmosphere",
    "pride": "proud and dignified expressions",
    "awe": "expressions of awe and wonder",
    "fear": "anxious cautious expressions, dim mood",
    "gratitude": "warm grateful expressions",
    "calm": "calm focused expressions, serene atmosphere",
    "default": "natural expressions",
}


_VISUAL_POLICIES: Dict[str, Dict[str, str]] = {
    "historical": {
        "composition": "documentary historical realism",
        "required": "period clothing, period-correct objects, archival atmosphere",
        "negative": (
            "modern laptop, smartphone, modern office, neon lights, futuristic device, "
            "modern suit, glass office, conference room, projector, presentation screen, "
            "sunglasses, sneakers, contemporary clothing"
        ),
    },
    "comparison": {
        "composition": "clear left and right split composition",
        "required": "clear left-right split composition, two separate scenes, visible contrast, balanced layout",
        "negative": "single subject only, mixed unclear scene, blended background, one-sided framing",
    },
    "definition": {
        "composition": "simple demonstration scene",
        "required": "real-world example, one clear concept, practical objects",
        "negative": "abstract symbols only, floating icons, decorative typography, conceptual diagram",
    },
    "process": {
        "composition": "sequential action scene",
        "required": "step-by-step activity, tools in use, visible progress",
        "negative": "static pose, unclear action, posed photo, frozen subject",
    },
    "normal": {
        "composition": "real-world professional scene",
        "required": "clear subject, concrete objects, natural interaction",
        "negative": "generic stock pose, empty background, plain studio backdrop",
    },
}

_COVERAGE_THRESHOLD: Dict[str, float] = {
    "historical": 0.6,
    "comparison": 0.55,
    "process": 0.55,
    "definition": 0.5,
    "normal": 0.5,
    "data": 0.0,
}

_RISK_STYLE_OVERRIDES: Dict[str, str] = {
    "historical": "vintage watercolor illustration, soft brush strokes, archival hand-painted look, warm sepia tones",
    "person_protected": "stylized vintage poster illustration, hand-drawn look, soft palette",
    "religious": "respectful illustration style, soft watercolor, calm hand-painted look",
    "cultural": "traditional folk illustration style, hand-painted look, warm hues",
    "medical_diagram": "clean educational illustration, flat hand-drawn style, soft palette",
    "political_sensitive": "neutral documentary editorial photography style",
    "crisis_sensitive": "respectful documentary editorial photography style, non-graphic",
    "legal_sensitive": "neutral professional documentary photography style",
    "identity_sensitive": "respectful documentary photography style, dignified representation",
    "child_sensitive": "safe educational stock photography style",
    "map_symbol_sensitive": "neutral documentary reference image style",
    "finance_sensitive": "neutral professional business photography style",
}
