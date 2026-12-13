"""Tra Wikipedia cho bài không kèm tài liệu, để tên, ngày tháng, số liệu lấy từ bài viết có nguồn thay vì trí nhớ model.

Model 9B nhớ sai kiến thức phổ thông: qua khoảng 20 lần sinh bài Cách mạng tháng Tám (13/12), ngày khởi nghĩa ở Hà Nội
khi là 13, 14, 15 hay 16/8, gần như không lần nào đúng 19/8; lượt soát dùng chính model đó nên không sửa được.
Đề về dự án, khảo sát hay tổ chức của chính người dùng thì không tra: Wikipedia không biết gì về chúng.

Chỉ gửi đi tên bài cần tra (AI rút ra từ đề), không gửi nguyên lời người dùng. Lỗi mạng hay không tìm thấy thì trả
chuỗi rỗng: bài vẫn được viết như trước.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
from typing import Any, Dict, List

import httpx

from core.config import REFERENCE_LOOKUP_ENABLE
from services.llm.json_utils import llm_flag, parse_json_response

_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
_HEADERS = {"User-Agent": "PSlide/1.0 (educational slide generator)"}
_MAX_ARTICLES = 2
# The main article is read far enough to reach its account of events (Cách mạng Tháng Tám: the uprising dates
# start at character 9,000 and Sài Gòn's at 12,000); a second article only adds background.
_ARTICLE_CHARS = (18000, 5000)

_SYSTEM = (
    "You decide whether a request for slides needs an encyclopedia lookup. needs_lookup is true when the deck "
    "teaches or presents established public knowledge whose names, dates, places or figures must be right: a "
    "historical event or person, a scientific concept, a place, a well-known technology. It is false when the "
    "subject is the requester's own project, product, organisation, class or survey, when every fact needed is "
    "given in the request, or when the topic is skills, advice or opinion. articles are up to two encyclopedia "
    "articles to read, the main subject first: title is the article's title in the request's language (a "
    "Vietnamese request gets a Vietnamese title, as Vietnamese Wikipedia names it), english is the same article's "
    "English title. Return strict JSON only: "
    "{\"needs_lookup\":true|false,\"articles\":[{\"title\":string,\"english\":string}]}."
)


def _words(text: str) -> set:
    return {word for word in re.findall(r"\w+", str(text or "").casefold()) if len(word) > 1}


def _matching_title(query: str, titles: List[str]) -> str:
    """Tên bài chứa đủ các từ của tên cần tra. Bài chỉ gần nghĩa thì không nhận (13/12: tra "Water cycle" ra
    "Trái Đất", "August Revolution" ra "Xung đột đảng phái tại Việt Nam", "Chu trình nước" ra "Chu trình ure")."""
    wanted = _words(query)
    matches = [title for title in titles if wanted and wanted <= _words(title)]
    return min(matches, key=len, default="")


async def _article(client: httpx.AsyncClient, language: str, query: str, limit: int) -> Dict[str, str]:
    """Bài Wikipedia có tên khớp `query` trong một ngôn ngữ: {"title", "text"}, hoặc {} khi không có."""
    api = f"https://{language}.wikipedia.org/w/api.php"
    found = await client.get(api, params={
        "action": "query", "list": "search", "srsearch": query, "srlimit": 5, "format": "json",
    })
    found.raise_for_status()
    hits = (found.json().get("query") or {}).get("search") or []
    title = _matching_title(query, [hit.get("title", "") for hit in hits])
    if not title:
        return {}
    page = await client.get(api, params={
        "action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1, "titles": title, "format": "json",
    })
    page.raise_for_status()
    pages = (page.json().get("query") or {}).get("pages") or {}
    text = next(iter(pages.values()), {}).get("extract") or ""
    return {"title": title, "text": text[:limit].strip()} if len(text) > 200 else {}


async def _article_or_retry(client: httpx.AsyncClient, language: str, query: str, limit: int) -> Dict[str, str]:
    """`_article`, thử lại một lần khi Wikipedia trả lỗi hay trả trang không phải JSON (thường do bị giới hạn
    lượt gọi); vẫn lỗi thì bỏ riêng bài này, các bài khác vẫn giữ."""
    for attempt in range(2):
        try:
            return await _article(client, language, query, limit)
        except (httpx.HTTPError, ValueError, asyncio.TimeoutError) as error:
            print(f"[reference_lookup] {language}:{query} failed ({type(error).__name__}), attempt {attempt + 1}")
            if attempt == 0:
                await asyncio.sleep(1.0 + 2.0 * random.random())
    return {}


async def wikipedia_reference(extractor: Any, request: str, language: str) -> str:
    """Bài Wikipedia về chủ đề của đề (nối lại, có tên bài), hoặc "" khi đề không cần tra hay không tra được."""
    if not REFERENCE_LOOKUP_ENABLE or not str(request or "").strip():
        return ""
    try:
        raw = await extractor._llm_completion_plain_text(
            [{"role": "system", "content": _SYSTEM},
             {"role": "user", "content": json.dumps({"request": str(request)[:3000]}, ensure_ascii=False)}],
            max_tokens=120, temperature=0.0, json_mode=True,
        )
        answer = parse_json_response(raw, clean_result_text=lambda value: str(value or "").strip())
    except Exception as error:
        print(f"[reference_lookup] could not decide: {type(error).__name__}")
        return ""
    if not isinstance(answer, dict) or llm_flag(answer.get("needs_lookup")) is not True:
        return ""
    articles = [a for a in answer.get("articles") or [] if isinstance(a, dict)][:_MAX_ARTICLES]
    queries: List[str] = [str(a.get("title") or a.get("english") or "").strip() for a in articles]
    own = "en" if language == "en" else "vi"
    parts: List[str] = []
    async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS) as client:
        for position, entry in enumerate(articles):
            tries = [(own, str(entry.get("title") or "").strip())]
            if own != "en":
                tries.append(("en", str(entry.get("english") or "").strip()))
            for lang, query in tries:
                limit = _ARTICLE_CHARS[min(position, len(_ARTICLE_CHARS) - 1)]
                article = await _article_or_retry(client, lang, query, limit) if query else {}
                if article:
                    parts.append(f"## Wikipedia ({lang}): {article['title']}\n{article['text']}")
                    break
    print(f"[reference_lookup] {json.dumps({'queries': queries, 'found': [p.splitlines()[0] for p in parts]}, ensure_ascii=False)}")
    return "\n\n".join(parts)
