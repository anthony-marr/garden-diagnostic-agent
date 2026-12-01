"""Tests for the Hugging Face chat client: request shape and error handling."""
import json

import httpx
import pytest

from garden_mcp.hf import HuggingFaceChat, HuggingFaceError

OK_BODY = {"choices": [{"message": {"role": "assistant", "content": "hi"}}]}


def make_chat(handler, **kwargs):
    return HuggingFaceChat(token="tok", transport=httpx.MockTransport(handler),
                           **kwargs)


def test_token_is_read_from_environment(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "env-token")
    assert HuggingFaceChat().token == "env-token"


def test_request_has_auth_header_model_and_no_tools_by_default():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=OK_BODY)

    chat = make_chat(handler, model="m1")
    resp = chat.chat([{"role": "user", "content": "hello"}])
    assert resp.choices[0].message.content == "hi"
    assert seen["url"].endswith("/chat/completions")
    assert seen["auth"] == "Bearer tok"
    assert seen["body"]["model"] == "m1"
    assert seen["body"]["messages"] == [{"role": "user", "content": "hello"}]
    assert "tools" not in seen["body"]
    assert "tool_choice" not in seen["body"]


def test_tools_are_sent_with_auto_tool_choice():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=OK_BODY)

    tools = [{"type": "function", "function": {"name": "f"}}]
    make_chat(handler).chat([], tools=tools)
    assert seen["body"]["tools"] == tools
    assert seen["body"]["tool_choice"] == "auto"


def test_base_url_trailing_slash_is_normalized():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json=OK_BODY)

    make_chat(handler, base_url="https://example.test/v1/").chat([])
    assert seen["url"] == "https://example.test/v1/chat/completions"


def test_error_text_in_http_failure_is_truncated():
    def handler(request):
        return httpx.Response(500, text="x" * 1000)

    with pytest.raises(HuggingFaceError) as exc:
        make_chat(handler).chat([])
    assert "500" in str(exc.value)
    assert len(str(exc.value)) < 400


def test_error_field_in_200_response_raises():
    def handler(request):
        return httpx.Response(200, json={"error": "model loading"})

    with pytest.raises(HuggingFaceError, match="model loading"):
        make_chat(handler).chat([])


def test_tool_calls_are_parsed():
    body = {"choices": [{"message": {
        "role": "assistant", "content": None,
        "tool_calls": [{"id": "c1", "function": {
            "name": "list_plantings", "arguments": "{}"}}]}}]}

    def handler(request):
        return httpx.Response(200, json=body)

    msg = make_chat(handler).chat([]).choices[0].message
    assert msg.content is None
    assert msg.tool_calls[0].id == "c1"
    assert msg.tool_calls[0].function.name == "list_plantings"
