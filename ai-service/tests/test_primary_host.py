"""Kiểm tra gọi máy tự host: tắt chế độ suy nghĩ, chuyển dự phòng khi lỗi, bỏ qua máy không với tới được."""

import asyncio

import httpx

import services.content.extractor as extractor_module
import services.llm.client as client_module
from services.content.extractor import ContentExtractor


class _FakeClient:
    """Stands in for httpx.AsyncClient: records each request body and answers with the scripted outcome."""

    outcomes: list = []
    bodies: list = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, json=None, headers=None, auth=None):
        _FakeClient.bodies.append(dict(json))
        outcome = _FakeClient.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        request = httpx.Request("POST", url)
        return httpx.Response(outcome[0], json=outcome[1], request=request)


def _setup(monkeypatch, outcomes):
    monkeypatch.setenv("LLM_PRIMARY_BASE_URL", "http://gpu-host:8000")
    monkeypatch.setenv("LLM_PRIMARY_MODEL", "Qwen3.5-9B")
    monkeypatch.setattr(client_module.httpx, "AsyncClient", _FakeClient)
    monkeypatch.setattr(client_module, "_PRIMARY_HOST_DOWN_UNTIL", [0.0])
    monkeypatch.setattr(client_module, "_PRIMARY_HOST_FAILURES", [0])
    _FakeClient.outcomes = list(outcomes)
    _FakeClient.bodies = []


def _answer(text):
    return (200, {"choices": [{"message": {"content": text}}]})


def test_the_self_hosted_model_is_asked_with_thinking_off(monkeypatch):
    _setup(monkeypatch, [_answer("{\"ok\": true}")])
    text = asyncio.run(client_module._primary_host_completion({"model": "other-name", "messages": []}))
    assert text == "{\"ok\": true}"
    body = _FakeClient.bodies[0]
    assert body["model"] == "Qwen3.5-9B"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_a_failed_call_falls_back_without_benching_the_host(monkeypatch):
    _setup(monkeypatch, [httpx.ReadTimeout("slow"), _answer("later")])
    assert asyncio.run(client_module._primary_host_completion({"messages": []})) is None
    assert client_module.primary_host_ready()
    assert asyncio.run(client_module._primary_host_completion({"messages": []})) == "later"


def test_an_unreachable_host_is_skipped_for_a_while(monkeypatch):
    # The connection is tried twice; only when both fail is the host skipped for a while.
    _setup(monkeypatch, [httpx.ConnectError("refused"), httpx.ConnectError("refused")])

    async def no_sleep(_):
        return None

    monkeypatch.setattr(client_module.asyncio, "sleep", no_sleep)
    assert asyncio.run(client_module._primary_host_completion({"messages": []})) is None
    assert not client_module.primary_host_ready()
    assert asyncio.run(client_module._primary_host_completion({"messages": []})) is None
    assert len(_FakeClient.bodies) == 2


def test_a_rejected_json_schema_is_retried_as_plain_json(monkeypatch):
    _setup(monkeypatch, [(400, {"error": "no schema"}), _answer("{\"a\": 1}")])
    payload = {"messages": [], "response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": {}}}}
    assert asyncio.run(client_module._primary_host_completion(payload)) == "{\"a\": 1}"
    assert _FakeClient.bodies[1]["response_format"] == {"type": "json_object"}


def test_structured_json_calls_go_to_the_self_hosted_model_first(monkeypatch):
    async def primary(payload, **_kwargs):
        primary.payload = payload
        return "{\"slides\": []}"

    monkeypatch.setattr(extractor_module, "_primary_host_completion", primary)
    extractor = ContentExtractor()
    extractor.gemini_available = True
    result = asyncio.run(extractor._request_json_dict([{"role": "user", "content": "x"}], target_slides=1))
    assert result == {"slides": []}
    assert primary.payload["response_format"]["type"] in {"json_object", "json_schema"}
