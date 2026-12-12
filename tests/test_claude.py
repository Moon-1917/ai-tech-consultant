import json
import sqlite3

import anthropic
import httpx
import pytest
from pydantic import BaseModel
import consultant_ai as ai


class Answer(BaseModel):
    answer: str


@pytest.fixture(autouse=True)
def claude_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")


@pytest.fixture
def wire(monkeypatch, tmp_path):
    original = anthropic.AsyncAnthropic
    monkeypatch.setenv("ANTHROPIC_API_KEY", "offline-unit-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_INPUT_USD_PER_MTOK", "1")
    monkeypatch.setenv("ANTHROPIC_OUTPUT_USD_PER_MTOK", "5")

    def install(body, status=200):
        calls = []
        def handle(request):
            calls.append(json.loads(request.content))
            return httpx.Response(status, json=body)
        monkeypatch.setattr(anthropic, "AsyncAnthropic", lambda **kwargs: original(
            **kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle))))
        return calls
    return install


def fixture_response(value):
    return {"id":"msg_test","type":"message","role":"assistant","model":"test-model",
            "content":[{"type":"tool_use","id":"tool_test","name":"respond","input":value}],
            "stop_reason":"tool_use","stop_sequence":None,"usage":{"input_tokens":12,"output_tokens":3}}


@pytest.mark.asyncio
async def test_sdk_wire_and_accounting(wire, tmp_path):
    calls = wire(fixture_response({"answer":"unit fixture"}))
    image = {"type":"image","source":{"type":"base64","media_type":"image/png","data":"AA=="}}
    answer = await ai.generate(system="test", payload={"question":"fixture"}, schema=Answer, task="vision", images=[image])
    assert answer.answer == "unit fixture"
    assert calls[0]["messages"][0]["content"][1] == image
    assert calls[0]["tools"][0]["input_schema"]["required"] == ["answer"]
    with sqlite3.connect(tmp_path/"usage.sqlite3") as db:
        assert db.execute("SELECT input_tokens,output_tokens,valid,estimated_usd FROM calls").fetchone() == (12, 3, 1, 0.000027)


@pytest.mark.asyncio
async def test_rejects_invalid_output(wire):
    wire(fixture_response({"unexpected":True}))
    with pytest.raises(ai.ClaudeError, match="schema"):
        await ai.generate(system="test",payload={},schema=Answer,task="test")


@pytest.mark.asyncio
async def test_provider_authentication_failure(wire):
    wire({"type":"error","error":{"type":"authentication_error","message":"denied"}}, 401)
    with pytest.raises(ai.ClaudeError, match="rejected"):
        await ai.generate(system="test",payload={},schema=Answer,task="test")


@pytest.mark.asyncio
async def test_missing_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ai.ClaudeError, match="ANTHROPIC_API_KEY"):
        await ai.generate(system="test",payload={},schema=Answer,task="test")

