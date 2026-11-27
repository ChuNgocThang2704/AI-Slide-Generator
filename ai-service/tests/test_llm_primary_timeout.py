"""Lời gọi tới máy AI tự host chờ đúng thời gian trong cấu hình, không phải một con số cứng trong code."""

import asyncio

import httpx

from core import config
from services.llm import client


def test_primary_calls_wait_as_long_as_the_config_says(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, timeout=None, **_):
            seen["read"] = timeout.read

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def post(self, *_args, **_kwargs):
            raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(client, "llm_primary_base_url", lambda: "http://gpu:18000")
    monkeypatch.setattr(client, "primary_host_ready", lambda: True)
    monkeypatch.setattr(client.httpx, "AsyncClient", FakeClient)
    asyncio.run(client._primary_host_completion({"messages": []}, purpose="_plan_outline"))
    assert seen["read"] == float(config.LLM_PRIMARY_TIMEOUT_SEC)
