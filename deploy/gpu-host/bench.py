"""Đo máy chủ mô hình (vLLM tự host hoặc bất kỳ API chuẩn OpenAI nào) để ghi vào báo cáo (so sánh các GPU hoặc nhà cung cấp).

Đo bốn thứ trên cùng một bộ lời gọi giống việc thật của hệ thống (viết một slide tiếng Việt dạng JSON):
  1. Thời gian ra token đầu (TTFT) và tốc độ sinh (token/giây), gọi lần lượt từng lời gọi.
  2. Độ trễ và thông lượng khi nhiều lời gọi chạy cùng lúc (1, 5, 10).
  3. Tỉ lệ JSON không hợp lệ, có và không có ràng buộc lược đồ JSON.
  4. (Tuỳ chọn) Thời gian chấm một ảnh, nếu truyền --image.

Cách chạy (cần Python 3.10+ và httpx: pip install httpx):
  python bench.py --base http://GPU_IP:8000 --model Qwen3.5-9B --key $API_KEY
  python bench.py --base https://api.example.com --model some-model --key ... --label "Gemini Flash"
Kết quả in ra dạng bảng Markdown và lưu vào bench-<label>.json.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import statistics
import time

import httpx

TOPICS = [
    "Vòng lặp for trong Python", "Định luật Ôm", "Quang hợp ở thực vật", "Cấu trúc dữ liệu ngăn xếp",
    "Chiến tranh thế giới thứ nhất", "Phương trình bậc hai", "Mô hình OSI", "Thì hiện tại hoàn thành",
    "Tế bào nhân thực", "Thuật toán sắp xếp nhanh",
]

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "bullets": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5},
        "notes": {"type": "string"},
    },
    "required": ["title", "bullets", "notes"],
}


def messages(topic: str) -> list[dict]:
    return [
        {"role": "system", "content": "Bạn viết một slide bài giảng bằng tiếng Việt. Chỉ trả về JSON có các khoá "
                                      "title, bullets (3-5 ý ngắn) và notes (lời giảng viên nói, khoảng 80 từ)."},
        {"role": "user", "content": f"Chủ đề: {topic}"},
    ]


class Bench:
    def __init__(self, base: str, model: str, key: str):
        self.url = base.rstrip("/") + "/v1/chat/completions"
        self.model = model
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=10.0))

    def body(self, msgs, **extra) -> dict:
        body = {"model": self.model, "messages": msgs, "temperature": 0.2, "max_tokens": 600, **extra}
        if "qwen3" in self.model.lower():
            body["chat_template_kwargs"] = {"enable_thinking": False}
        return body

    async def streamed(self, topic: str) -> dict:
        """Một lời gọi dạng stream: đo thời gian ra token đầu và tốc độ sinh."""
        body = self.body(messages(topic), stream=True, stream_options={"include_usage": True})
        start = time.perf_counter()
        first = None
        tokens = 0
        async with self.client.stream("POST", self.url, json=body, headers=self.headers) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                chunk = json.loads(line[6:])
                delta = ((chunk.get("choices") or [{}])[0].get("delta") or {}).get("content")
                if delta and first is None:
                    first = time.perf_counter()
                if chunk.get("usage"):
                    tokens = int(chunk["usage"].get("completion_tokens") or 0)
        end = time.perf_counter()
        first = first or end
        return {"ttft": first - start, "tok_s": tokens / max(end - first, 1e-6), "total": end - start}

    async def plain(self, topic: str, *, schema: bool) -> tuple[float, bool]:
        """Một lời gọi thường: trả về (thời gian, JSON có hợp lệ và đủ khoá không)."""
        extra = ({"response_format": {"type": "json_schema", "json_schema": {"name": "slide", "schema": SCHEMA}}}
                 if schema else {})
        start = time.perf_counter()
        resp = await self.client.post(self.url, json=self.body(messages(topic), **extra), headers=self.headers)
        elapsed = time.perf_counter() - start
        resp.raise_for_status()
        text = ((resp.json().get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            data = json.loads(text)
            valid = isinstance(data, dict) and all(k in data for k in ("title", "bullets", "notes"))
        except ValueError:
            valid = False
        return elapsed, valid

    async def image(self, path: str) -> float:
        """Một lời gọi chấm ảnh giống bước kiểm duyệt ảnh minh hoạ."""
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")
        msgs = [{"role": "user", "content": [
            {"type": "text", "text": "Ảnh này có hợp làm minh hoạ cho slide 'Quang hợp ở thực vật' không? Trả JSON "
                                     "{\"relevance_score\":0-1,\"artifact_score\":0-1,\"reasons\":[...]}."},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}},
        ]}]
        start = time.perf_counter()
        resp = await self.client.post(self.url, json=self.body(msgs, max_tokens=200), headers=self.headers)
        resp.raise_for_status()
        return time.perf_counter() - start


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--key", default="")
    ap.add_argument("--label", default="")
    ap.add_argument("--rounds", type=int, default=20, help="số lời gọi cho phần 1 và phần 3")
    ap.add_argument("--image", default="")
    args = ap.parse_args()
    label = args.label or args.model
    bench = Bench(args.base, args.model, args.key)
    result: dict = {"label": label, "model": args.model}

    await bench.streamed(TOPICS[0])  # khởi động (nạp CUDA graph, cache), không tính

    runs = [await bench.streamed(TOPICS[i % len(TOPICS)]) for i in range(args.rounds)]
    result["ttft_p50_s"] = statistics.median(r["ttft"] for r in runs)
    result["tok_per_s_mean"] = statistics.mean(r["tok_s"] for r in runs)

    result["concurrency"] = {}
    for users in (1, 5, 10):
        start = time.perf_counter()
        times = await asyncio.gather(*(bench.plain(TOPICS[i % len(TOPICS)], schema=False) for i in range(users)))
        wall = time.perf_counter() - start
        lat = [t for t, _ in times]
        result["concurrency"][users] = {"p50_s": statistics.median(lat), "p95_s": pct(lat, 0.95),
                                        "requests_per_min": users / wall * 60}

    for schema in (False, True):
        checks = [await bench.plain(TOPICS[i % len(TOPICS)], schema=schema) for i in range(args.rounds)]
        result[f"json_invalid_{'schema' if schema else 'free'}"] = sum(not ok for _, ok in checks) / len(checks)

    if args.image:
        result["image_judge_s"] = statistics.median([await bench.image(args.image) for _ in range(5)])

    await bench.client.aclose()
    with open(f"bench-{label.replace(' ', '_').replace('/', '_')}.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\n| Chỉ số | {label} |\n|---|---|")
    print(f"| Thời gian ra token đầu (trung vị) | {result['ttft_p50_s']:.2f} s |")
    print(f"| Tốc độ sinh (trung bình) | {result['tok_per_s_mean']:.1f} token/s |")
    for users, row in result["concurrency"].items():
        print(f"| {users} lời gọi cùng lúc: độ trễ p50 / p95 | {row['p50_s']:.1f} s / {row['p95_s']:.1f} s "
              f"({row['requests_per_min']:.0f} lời gọi/phút) |")
    print(f"| JSON không hợp lệ: không ràng buộc / có lược đồ | {result['json_invalid_free']:.0%} / "
          f"{result['json_invalid_schema']:.0%} |")
    if "image_judge_s" in result:
        print(f"| Chấm một ảnh (trung vị) | {result['image_judge_s']:.2f} s |")


if __name__ == "__main__":
    asyncio.run(main())
