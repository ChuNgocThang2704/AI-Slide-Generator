"""Chạy bộ đề web_cases.json qua web thật (đăng nhập, tải tài liệu, lập dàn ý, sinh bài) và lưu từng bài để chấm.

Có gọi AI và tạo ảnh như người dùng thật, tốn thời gian (2-4 phút mỗi bài) và hạn mức. Không ghi địa chỉ hay mật khẩu
vào code: lấy từ biến môi trường.

    PSLIDE_API_BASE=https://.../api  PSLIDE_EMAIL=...  PSLIDE_PASSWORD=...  [PSLIDE_PARALLEL=3]
    python benchmarks/run_web_cases.py THU_MUC_LUU THU_MUC_TAI_LIEU [id1,id2,...]

Sau đó: python benchmarks/score_web_decks.py THU_MUC_LUU [THU_MUC_LAN_TRUOC]
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, Optional

# PSLIDE_TEMPLATE fixes one built-in template for every deck (e.g. soft-blue, to compare runs); empty means the
# template is generated from the prompt exactly as the web page does it.
TEMPLATE = os.environ.get("PSLIDE_TEMPLATE", "")
_FRONT = Path(__file__).resolve().parents[2] / "front-end" / "src" / "utils" / "generatedTheme.js"


def _theme_code(prompt: str, brief: dict | None = None) -> str:
    """The theme code the web page makes for this prompt (generatedTheme.js run in Node)."""
    import subprocess
    script = ("const m = await import(process.argv[1]); const [p, b] = JSON.parse(process.argv[2]);"
              "console.log(b ? m.codeFromBrief(b, p) : m.makeThemeCode(p));")
    out = subprocess.run(["node", "--input-type=module", "-e", script, _FRONT.as_uri(), json.dumps([prompt, brief])],
                         capture_output=True, text=True, encoding="utf-8", timeout=30)
    return out.stdout.strip() or "soft-blue"


HERE = Path(__file__).resolve().parent
_MODE = {"auto": "auto", "teaching": "lecture", "report": "presentation", "product": "presentation",
         "proposal": "presentation"}


class Web:
    """Gọi API web với token đăng nhập; token hết hạn thì đăng nhập lại."""

    def __init__(self) -> None:
        self.base = os.environ["PSLIDE_API_BASE"].rstrip("/")
        self.token = ""
        self.token = self.call("POST", "/auth/login", {"email": os.environ["PSLIDE_EMAIL"],
                                                        "password": os.environ["PSLIDE_PASSWORD"]})["data"]["token"]

    def call(self, method: str, path: str, body: Any = None, raw: Optional[bytes] = None,
             ctype: str = "application/json", retry: bool = True) -> Dict[str, Any]:
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        headers = {"Content-Type": ctype, "User-Agent": "pslide-benchmark"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        request = urllib.request.Request(self.base + path, method=method, data=data, headers=headers)
        try:
            return json.loads(urllib.request.urlopen(request, timeout=180).read())
        except urllib.error.HTTPError as error:
            if error.code == 401 and retry and path != "/auth/login":
                self.__init__()
                return self.call(method, path, body, raw, ctype, retry=False)
            return {"code": error.code, "err": error.read()[:300].decode("utf8", "ignore")}

    def upload(self, path: Path) -> Optional[str]:
        boundary = uuid.uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + \
            f"\r\n--{boundary}--\r\n".encode()
        answer = self.call("POST", "/document/source-documents/upload", raw=body,
                           ctype=f"multipart/form-data; boundary={boundary}")
        return (answer.get("data") or {}).get("id")

    def wait(self, path: str, done, tries: int) -> Dict[str, Any]:
        state: Dict[str, Any] = {}
        for _ in range(tries):
            time.sleep(4)
            state = self.call("GET", path).get("data") or {}
            if done(state):
                break
        return state


def run(web: Web, case: Dict[str, Any], files: Path) -> Dict[str, Any]:
    """Một đề: dàn ý, rồi bài theo dàn ý đó (như người dùng bấm duyệt ngay), trả về các trang của bài."""
    mode = _MODE[case["purpose"]]
    doc_id = web.upload(files / case["file"]) if case.get("file") else None
    started = time.time()
    outline = web.call("POST", "/document/outline", {"prompt": case["prompt"], "presentationMode": mode,
                                                      "sourceDocId": doc_id})
    task = (outline.get("data") or {}).get("taskId")
    if not task:
        return {"fail": outline}
    state = web.wait(f"/document/outline/{task}", lambda s: s.get("status") in ("completed", "error", "failed", "cancelled"), 600)
    if state.get("status") != "completed":
        return {"fail": state}
    items = [{"source_index": x.get("source_index"), "title": x["title"], "purpose": x.get("purpose", "")}
             for x in state["outline"]]
    outline_s = round(time.time() - started)
    project = web.call("POST", "/document/projects", {"templateId": TEMPLATE or _theme_code(case["prompt"]), "prompt": case["prompt"],
                                                       "presentationMode": mode, "sourceDocId": doc_id,
                                                       "outlineTaskId": task, "outline": items})
    pid = (project.get("data") or {}).get("id")
    if not pid:
        return {"fail": project}
    if not TEMPLATE:
        # As the web page does: the AI's design for the subject replaces the keyword theme while slides are written.
        brief = (web.call("POST", "/document/theme-brief", {"subject": case["prompt"]}).get("data") or {})
        if brief.get("ok") and brief.get("brief"):
            web.call("POST", f"/document/projects/{pid}", {"templateId": _theme_code(case["prompt"], brief["brief"])})
    progress = web.wait(f"/document/projects/{pid}/progress",
                        lambda g: g.get("projectStatus") in (1, 2) or str(g.get("aiStatus")) in ("failed", "error", "cancelled"), 900)
    return {"id": pid, "outline": state["outline"], "outline_s": outline_s, "deck_s": round(time.time() - started) - outline_s,
            "status": [progress.get("projectStatus"), progress.get("aiStatus"), progress.get("errorMessage")],
            "pages": web.call("GET", f"/document/projects/{pid}/pages").get("data") or []}


def main() -> int:
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        return 2
    out, files = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    cases = json.loads((HERE / os.environ.get("PSLIDE_CASES", "web_cases.json")).read_text(encoding="utf-8"))
    if len(sys.argv) == 4:
        wanted = set(sys.argv[3].split(","))
        cases = [case for case in cases if case["id"] in wanted]
    def one(case: Dict[str, Any]) -> None:
        result = run(Web(), case, files)   # one login per case, so cases can run side by side
        (out / f"{case['id']}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(case["id"], "outline", result.get("outline_s"), "s | deck", result.get("deck_s"), "s |",
              len(result.get("pages") or []), "slides", "FAIL" if result.get("fail") else "", flush=True)

    # PSLIDE_PARALLEL=3 runs three decks at once (the worker takes three tasks at a time): the whole set finishes
    # sooner, but each deck is slower than alone, so read per-deck timings from a run with PSLIDE_PARALLEL=1.
    workers = max(1, int(os.environ.get("PSLIDE_PARALLEL", "1")))
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, cases))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
