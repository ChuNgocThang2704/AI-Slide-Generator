"""Thử từng gói ở sát hạn mức của nó: hệ thống có thật sự làm được ở mức đó không, và vượt mức thì có từ chối không.

Gọi thẳng AI service với `plan=free|pro|ultra` (gói là tham số của mỗi lời gọi, nên không cần tài khoản thuộc từng gói
và không đụng dữ liệu thanh toán). Mỗi ca có kết quả mong đợi:

- "completed": tài liệu và số slide nằm trong hạn mức, bài phải ra đủ số slide;
- "rejected": vượt hạn mức (ký tự hoặc số slide), AI service phải từ chối bằng lỗi 400 nêu rõ số liệu.

Chạy trong container ai-slide-service (cổng 8000 chỉ mở trong mạng docker), chỉ dùng thư viện chuẩn:

    docker cp tier_docs ai-slide-service:/tmp/tier_docs
    docker cp run_tier_cases.py ai-slide-service:/tmp/
    docker exec ai-slide-service python /tmp/run_tier_cases.py /tmp/tier_docs /tmp/tier_out [id1,id2,...]

Tài liệu cắt sẵn từ giáo trình thật cho từng gói và số ký tự của chúng nằm trong `tier_docs/report.json`.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, Optional

BASE = "http://127.0.0.1:8000"

# id, plan, file, slides, instruction, expectation
CASES = [
    ("free_limit", "free", "free_ok.pdf", 10, "Tạo bài giảng 10 slide từ tài liệu này, có ví dụ tính toán và bài tập", "completed"),
    ("free_chars_over", "free", "free_over.pdf", 10, "Tạo bài giảng 10 slide từ tài liệu này", "rejected"),
    ("free_slides_over", "free", "free_ok.pdf", 11, "Tạo bài giảng 11 slide từ tài liệu này", "rejected"),
    ("pro_limit", "pro", "pro_ok.pdf", 30, "Tạo bài giảng 30 slide từ tài liệu này, có ví dụ tính toán và bài tập", "completed"),
    ("pro_chars_over", "pro", "pro_over.pdf", 10, "Tạo bài giảng 10 slide từ tài liệu này", "rejected"),
    ("pro_slides_over", "pro", "pro_ok.pdf", 31, "Tạo bài giảng 31 slide từ tài liệu này", "rejected"),
    ("ultra_book", "ultra", "ultra_ok.pdf", 8,
     "Bài giảng 8 slide về động học chất điểm từ giáo trình này, có ví dụ tính toán và bài tập", "completed"),
    ("ultra_limit", "ultra", "ultra_ok.pdf", 50,
     "Tạo bài giảng 50 slide từ giáo trình này, đi qua toàn bộ các chương, có ví dụ tính toán và bài tập", "completed"),
    ("ultra_chars_over", "ultra", "ultra_over.pdf", 10, "Tạo bài giảng 10 slide từ tài liệu này", "rejected"),
    ("ultra_slides_over", "ultra", "ultra_ok.pdf", 51, "Tạo bài giảng 51 slide từ giáo trình này", "rejected"),
]


def _multipart(fields: Dict[str, str], file_path: Path) -> tuple[bytes, str]:
    boundary = f"pslide-tier-{uuid.uuid4().hex}"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode("utf-8")
        for key, value in fields.items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{file_path.name}"\r\n'
        "Content-Type: application/pdf\r\n\r\n".encode("utf-8")
    )
    parts.extend([file_path.read_bytes(), f"\r\n--{boundary}--\r\n".encode("utf-8")])
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _call(url: str, data: Optional[bytes] = None, content_type: str = "") -> tuple[int, Dict[str, Any]]:
    request = urllib.request.Request(url, data=data, headers={"Content-Type": content_type} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read().decode("utf-8", "ignore"))
        except ValueError:
            return error.code, {}


def run(case: tuple, docs: Path, out: Path, timeout: int = 2400) -> Dict[str, Any]:
    case_id, plan, filename, slides, instruction, expect = case
    started = time.monotonic()
    body, content_type = _multipart(
        {"text": instruction, "slide_count": str(slides), "plan": plan, "generate_images": "false", "mode": "lecture"},
        docs / filename,
    )
    status, reply = _call(f"{BASE}/api/generate-slide-spec", body, content_type)
    result: Dict[str, Any] = {"case": case_id, "plan": plan, "file": filename, "asked_slides": slides, "expect": expect,
                              "http": status}
    if status >= 400:
        result.update(outcome="rejected", message=str(reply.get("message") or reply)[:240])
    else:
        task_id = (reply.get("data") or reply).get("task_id")
        result["task_id"] = task_id
        outcome, deck, error = "timeout", {}, None
        while time.monotonic() - started < timeout:
            _, state = _call(f"{BASE}/api/status/{task_id}")
            data = state.get("data") or state
            if data.get("status") in {"completed", "error", "cancelled"}:
                outcome = "completed" if data["status"] == "completed" else "failed"
                deck = ((data.get("result") or {}).get("deck")) or {}
                error = (data.get("result") or {}).get("error") or data.get("error")
                break
            time.sleep(5)
        result.update(outcome=outcome, slides=len(deck.get("slides") or []), error=str(error)[:240] if error else None)
        if deck:
            (out / f"{case_id}.json").write_text(json.dumps(deck, ensure_ascii=False, indent=1), encoding="utf-8")
    result["seconds"] = round(time.monotonic() - started)
    result["as_expected"] = result["outcome"] == expect and (
        expect != "completed" or result.get("slides") == slides or bool(result.get("slides"))
    )
    result["exact_slides"] = expect == "completed" and result.get("slides") == slides
    (out / f"{case_id}.result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def main() -> int:
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        return 2
    docs, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    cases = CASES
    if len(sys.argv) == 4:
        wanted = set(sys.argv[3].split(","))
        cases = [case for case in CASES if case[0] in wanted]
    with ThreadPoolExecutor(3) as pool:
        for result in pool.map(lambda case: run(case, docs, out), cases):
            print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
