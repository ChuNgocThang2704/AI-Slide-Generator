"""Kiểm tra cơ chế ngắt mạch: chỉ lỗi kết nối mới tạm bỏ máy tự host, trả lời chậm hay lỗi thì không."""

import httpx

from services.llm.health import host_is_unreachable


def test_only_a_failure_to_connect_counts_as_the_host_being_unreachable():
    assert host_is_unreachable(httpx.ConnectError("refused"))
    assert host_is_unreachable(httpx.ConnectTimeout("no route"))


def test_a_slow_or_failing_answer_does_not_take_the_host_out_of_use():
    assert not host_is_unreachable(httpx.ReadTimeout(""))
    assert not host_is_unreachable(RuntimeError("connection reset by the review step"))
    request = httpx.Request("POST", "http://gpu-host/v1/chat/completions")
    assert not host_is_unreachable(httpx.HTTPStatusError("429", request=request, response=httpx.Response(429, request=request)))
