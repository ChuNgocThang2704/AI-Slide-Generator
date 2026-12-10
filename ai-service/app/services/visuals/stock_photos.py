"""Tải hình ảnh tham chiếu/kho ảnh làm phương án dự phòng khi FLUX thất bại."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Callable, Awaitable

import asyncio
import httpx

import io
from PIL import Image

from core.config import STOCK_MAX_JUDGED_PER_SLIDE

_WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
_PEXELS_API = "https://api.pexels.com/v1/search"
_ALLOWED_MIME_PREFIXES = ("image/jpeg", "image/png", "image/webp")


def _normalize_query(query: str) -> str:
    """Gọn khoảng trắng trong từ khoá tìm ảnh."""
    return " ".join(str(query or "").strip().split())


def _guess_extension(mime: str, url: str) -> str:
    """Đoán đuôi file ảnh từ loại MIME hoặc địa chỉ."""
    mime_l = (mime or "").lower()
    url_l = (url or "").lower()
    if "png" in mime_l or url_l.endswith(".png"):
        return ".png"
    if "webp" in mime_l or url_l.endswith(".webp"):
        return ".webp"
    return ".jpg"


async def _download_image(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
) -> Optional[Dict[str, Any]]:
    """Tải một ảnh về và trả byte cùng thông tin; lỗi thì trả None."""
    if not url:
        return None
    req_headers = dict(headers) if headers else {}
    if "wikimedia.org" in url and "User-Agent" not in req_headers:
        req_headers["User-Agent"] = "DemoDoanSlideGenerator/1.0 (nguyen@demodoan.edu.vn)"
    try:
        r = await client.get(url, headers=req_headers, timeout=15.0)
    except Exception:
        return None
    if r.status_code != 200:
        return None
    mime = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    if mime and not any(mime.startswith(prefix) for prefix in _ALLOWED_MIME_PREFIXES):
        return None
    raw = r.content
    if len(raw) < 32:
        return None
    
    # Loại bỏ các ảnh thu nhỏ (thumbnails) hoặc biểu tượng (icons) quá nhỏ
    try:
        with Image.open(io.BytesIO(raw)) as img:
            w, h = img.size
            if w < 400 or h < 400:
                return None
    except Exception:
        return None

    return {
        "bytes": raw,
        "mime": mime or "image/jpeg",
        "extension": _guess_extension(mime, url),
    }


async def _search_wikimedia(
    client: httpx.AsyncClient,
    query: str,
) -> List[Dict[str, Any]]:
    """Tìm ảnh trên Wikimedia (không cần khoá)."""
    params = {
        "action": "query",
        "format": "json",
        "origin": "*",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"filetype:bitmap {query}",
        "gsrlimit": "5",
        "prop": "imageinfo|info",
        "iiprop": "url|mime|extmetadata",
        "inprop": "url",
    }
    headers = {
        "User-Agent": "DemoDoanSlideGenerator/1.0 (nguyen@demodoan.edu.vn)"
    }
    try:
        r = await client.get(_WIKIMEDIA_API, params=params, headers=headers, timeout=10.0)
        if r.status_code != 200:
            print(f"[stock_photos] Wikimedia search HTTP error: {r.status_code} for query '{query}'")
            return []
        data = r.json()
    except Exception as e:
        print(f"[stock_photos] Wikimedia search exception: {e} for query '{query}'")
        return []
    pages = (data.get("query") or {}).get("pages") or {}
    if not isinstance(pages, dict):
        return []
    
    results = []
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        image_url = str(info.get("url") or "").strip()
        mime = str(info.get("mime") or "").strip().lower()
        if not image_url or not any(mime.startswith(prefix) for prefix in _ALLOWED_MIME_PREFIXES):
            continue
        ext = info.get("extmetadata") or {}
        results.append({
            "source": "wikimedia",
            "query": query,
            "image_url": image_url,
            "mime": mime,
            "extension": _guess_extension(mime, image_url),
            "page_url": str(page.get("fullurl") or "").strip(),
            "license": str((ext.get("LicenseShortName") or {}).get("value") or "").strip(),
            "license_url": str((ext.get("LicenseUrl") or {}).get("value") or "").strip(),
            "author": str((ext.get("Artist") or {}).get("value") or "").strip(),
        })
    return results


async def _search_pexels(
    client: httpx.AsyncClient,
    query: str,
    *,
    api_key: str,
) -> List[Dict[str, Any]]:
    """Tìm ảnh trên Pexels (cần khoá PEXELS_API_KEY)."""
    if not api_key:
        return []
    params = {
        "query": query,
        "per_page": "5",
        "orientation": "landscape",
    }
    headers = {"Authorization": api_key}
    try:
        r = await client.get(_PEXELS_API, params=params, headers=headers, timeout=10.0)
        if r.status_code != 200:
            print(f"[stock_photos] Pexels search HTTP error: {r.status_code} for query '{query}', headers: {r.text[:200]}")
            return []
        data = r.json()
    except Exception as e:
        print(f"[stock_photos] Pexels search exception: {e} for query '{query}'")
        return []
    photos = data.get("photos") or []
    results = []
    for photo in photos:
        src = photo.get("src") or {}
        image_url = str(src.get("large") or src.get("large2x") or src.get("original") or "").strip()
        if not image_url:
            continue
        results.append({
            "source": "pexels",
            "query": query,
            "image_url": image_url,
            "mime": "image/jpeg",
            "extension": _guess_extension("image/jpeg", image_url),
            "page_url": str(photo.get("url") or "").strip(),
            "author": str(photo.get("photographer") or "").strip(),
            "license": "Pexels License",
            "license_url": "https://www.pexels.com/license/",
        })
    return results


async def fetch_external_image(
    client: httpx.AsyncClient,
    *,
    queries: List[str],
    providers: List[str],
    pexels_api_key: str = "",
    vlm_validate_fn: Optional[Callable[[bytes, Dict[str, Any]], Awaitable[bool]]] = None,
    taken: Optional[Set[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Thử lần lượt các nhà cung cấp bên ngoài và trả về dữ liệu nhị phân + siêu dữ liệu (metadata).

    `taken` là địa chỉ các ảnh slide khác trong bài đã lấy: bỏ qua chúng và ghi ảnh chọn được vào đó,
    để các slide chạy song song không lấy cùng một ảnh.
    """
    taken = set() if taken is None else taken
    query_list = []
    seen = set()
    for raw in queries:
        q = _normalize_query(raw)
        if not q:
            continue
        key = q.lower()
        if key in seen:
            continue
        seen.add(key)
        query_list.append(q)
    if not query_list:
        return None

    # Giới hạn ở 5 truy vấn hàng đầu để đảm bảo nhanh và hoạt động ổn định
    query_list = query_list[:5]

    # Each judged candidate is one vision call (5-10 s); a slide whose first few photos are all
    # off-topic will not get a better one from the 25th, so stop and let the slide go without.
    judge_budget = STOCK_MAX_JUDGED_PER_SLIDE
    judged = 0
    for provider in providers:
        provider_l = str(provider or "").strip().lower()
        for query in query_list:
            if vlm_validate_fn is not None and judged >= judge_budget:
                return None
            candidates: List[Dict[str, Any]] = []
            if provider_l == "wikimedia":
                candidates = await _search_wikimedia(client, query)
            elif provider_l == "pexels":
                candidates = await _search_pexels(client, query, api_key=pexels_api_key)
            
            # Giới hạn ở 3 ứng viên hàng đầu (chưa slide nào lấy) cho mỗi truy vấn để đảm bảo nhanh
            candidates = [m for m in candidates if str(m.get("image_url") or "") not in taken][:3]
            
            if vlm_validate_fn is not None:
                # The few candidates of one search are downloaded and judged side by side (the
                # judge is a vision call of several seconds each); the first one in search order
                # that passes is taken, the same photo the one-by-one loop would have chosen.
                candidates = candidates[: max(0, judge_budget - judged)]

                async def _check(meta: Dict[str, Any]):
                    """Tải một ảnh ứng viên và nhờ AI nhìn ảnh kiểm tra có hợp slide không."""
                    downloaded = await _download_image(client, str(meta.get("image_url") or ""))
                    if not downloaded:
                        return None, False
                    return downloaded, bool(await vlm_validate_fn(downloaded["bytes"], meta))

                checked = await asyncio.gather(*[_check(meta) for meta in candidates], return_exceptions=True)
                judged += sum(1 for item in checked if not isinstance(item, BaseException) and item[0] is not None)
                for meta, outcome in zip(candidates, checked):
                    if isinstance(outcome, BaseException):
                        continue
                    downloaded, is_valid = outcome
                    url = str(meta.get("image_url") or "")
                    # Slide khác có thể đã lấy ảnh này trong lúc đang chấm.
                    if downloaded is not None and is_valid and url not in taken:
                        taken.add(url)
                        return {**meta, **downloaded}
                continue

            for meta in candidates:
                url = str(meta.get("image_url") or "")
                downloaded = await _download_image(client, url)
                if not downloaded or url in taken:
                    continue
                taken.add(url)
                return {
                    **meta,
                    **downloaded,
                }
    return None


async def fetch_usable_images(
    client: httpx.AsyncClient,
    *,
    queries: List[str],
    providers: List[str],
    pexels_api_key: str = "",
    accept_fn: Optional[Callable[[bytes], bool]] = None,
    limit: int = 4,
    per_query: int = 5,
    taken: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """Bước cuối của ảnh kho: gom tối đa `limit` ảnh tải được và qua `accept_fn` (kiểm tra điểm ảnh), theo thứ tự
    từ khoá rồi nguồn; dừng ở từ khoá đầu tiên gom đủ. Không ảnh nào qua `accept_fn` thì trả ảnh đầu tiên tải được,
    để đã xuống tới ảnh kho là slide có ảnh. Danh sách rỗng chỉ khi không nguồn nào trả được ảnh.
    """
    usable: List[Dict[str, Any]] = []
    first_downloaded: Optional[Dict[str, Any]] = None
    seen_urls = set(taken or ())   # ảnh slide khác đã lấy coi như đã xem
    for query in [q for q in (_normalize_query(x) for x in queries) if q]:
        for provider in providers:
            provider_l = str(provider or "").strip().lower()
            if provider_l == "pexels":
                candidates = await _search_pexels(client, query, api_key=pexels_api_key)
            elif provider_l == "wikimedia":
                candidates = await _search_wikimedia(client, query)
            else:
                continue
            fresh = []
            for meta in candidates:
                url = str(meta.get("image_url") or "")
                if len(fresh) < per_query and url and url not in seen_urls:
                    seen_urls.add(url)
                    fresh.append(meta)
            downloads = await asyncio.gather(*[_download_image(client, str(m["image_url"])) for m in fresh],
                                             return_exceptions=True)
            for meta, downloaded in zip(fresh, downloads):
                if not isinstance(downloaded, dict):
                    continue
                found = {**meta, **downloaded}
                first_downloaded = first_downloaded or found
                if accept_fn is None or accept_fn(downloaded["bytes"]):
                    usable.append(found)
            if len(usable) >= limit:
                return usable[:limit]
        if usable:
            return usable
    return usable or ([first_downloaded] if first_downloaded else [])
