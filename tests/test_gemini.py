"""Deterministic generateContent HTTP contract tests; credentials never leave MockTransport."""
import json
import sqlite3

import httpx
import pytest
from pydantic import BaseModel, Field

import consultant_ai as ai


class Reply(BaseModel):
    answer: str = Field(min_length=2)


IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA=="}}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for key in ("LLM_PROVIDER", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_MODEL",
                "KNOWLEDGE_MODEL", "MEETING_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-only")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_INPUT_USD_PER_MTOK", "1")
    monkeypatch.setenv("GEMINI_OUTPUT_USD_PER_MTOK", "5")


def message(text='{"answer":"fixture"}', finish="STOP"):
    return {"modelVersion": "fixture-resolved-version", "usageMetadata": {
        "promptTokenCount": 7, "candidatesTokenCount": 2, "thoughtsTokenCount": 3},
        "candidates": [{"finishReason": finish, "content": {"parts": [
            {"thought": True, "text": "test-only ignored block"}, {"text": text}]}}]}


def mock_http(monkeypatch, *responses):
    original = httpx.AsyncClient
    calls, todo = [], iter(responses)

    def handle(request):
        calls.append(request)
        return next(todo)

    async def no_delay(seconds):
        pass

    monkeypatch.setattr(ai.asyncio, "sleep", no_delay)
    monkeypatch.setattr(ai.httpx, "AsyncClient",
                        lambda **options: original(**options, transport=httpx.MockTransport(handle)))
    return calls


async def generate():
    return await ai.generate(task="vision", system="Caption", payload={"id": 2}, images=[IMAGE], schema=Reply)


@pytest.mark.asyncio
async def test_gemini_multimodal_and_usage(monkeypatch, tmp_path):
    calls = mock_http(monkeypatch, httpx.Response(200, json=message()))
    reply = await generate()
    assert reply.answer == "fixture"
    request, = calls
    assert str(request.url).endswith("/v1beta/models/gemini-2.5-flash:generateContent")
    assert request.headers["x-goog-api-key"] == "unit-test-only" and not request.url.query
    data = json.loads(request.content)
    assert data["contents"][0]["parts"][1]["inlineData"] == {"mimeType": "image/png", "data": "AA=="}
    assert data["generationConfig"]["responseJsonSchema"]["required"] == ["answer"]
    with sqlite3.connect(tmp_path / "usage.sqlite3") as db:
        assert db.execute("SELECT model,provider,input_tokens,output_tokens,estimated_usd,valid FROM calls").fetchone() == (
            "fixture-resolved-version", "gemini", 7, 5, 0.000032, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("data", [message(finish="MAX_TOKENS"), message(text="malformed"),
                                  message(text='{"answer":"a"}'), {"promptFeedback": {"blockReason": "SAFETY"}}])
async def test_incomplete_or_invalid_output(monkeypatch, data):
    mock_http(monkeypatch, httpx.Response(200, json=data))
    with pytest.raises(ai.ModelError) as caught:
        await generate()
    assert caught.value.status_code == 502


@pytest.mark.asyncio
async def test_rate_limit_retried_and_nonretryable_sanitized(monkeypatch):
    calls = mock_http(monkeypatch, httpx.Response(429), httpx.Response(200, json=message()),
                      httpx.Response(403, json={"detail": "sensitive provider body"}))
    await generate()
    assert len(calls) == 2
    with pytest.raises(ai.ModelError, match="rejected") as caught:
        await generate()
    assert "sensitive" not in str(caught.value) and len(calls) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(("error", "expected_code", "diagnosis"), [
    ({"status": "INVALID_ARGUMENT", "message": "Invalid JSON schema"}, 502, "schema"),
    ({"status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}, 503, "credential"),
    ({"status": "INVALID_ARGUMENT", "message": "Invalid request"}, 502, "invalid generation"),
])
async def test_gemini_bad_request_is_actionable_and_safe(monkeypatch, caplog, error, expected_code, diagnosis):
    error["message"] = error.get("message", "") + " key=unit-test-only PRIVATE-MEETING-TEXT"
    calls = mock_http(monkeypatch, httpx.Response(400, json={"error": error}))
    with pytest.raises(ai.ModelError) as caught:
        await ai.generate(task="meeting.estimate", system="Estimate", payload={"data": "PRIVATE-MEETING-TEXT"},
                          schema=Reply)
    assert len(calls) == 1
    assert caught.value.status_code == expected_code
    for output in [str(caught.value), caplog.text]:
        assert "HTTP 400" in output and "INVALID_ARGUMENT" in output and diagnosis in output
        assert "unit-test-only" not in output and "PRIVATE-MEETING-TEXT" not in output
    assert "task=meeting.estimate" in caplog.text and "model=gemini-2.5-flash" in caplog.text


@pytest.mark.asyncio
async def test_provider_selection_and_missing_credentials(monkeypatch):
    assert ai.provider() == "gemini" and ai.configured()
    monkeypatch.delenv("GEMINI_API_KEY")
    assert not ai.configured()
    with pytest.raises(ai.ModelError, match="GEMINI_API_KEY"):
        await generate()
    monkeypatch.setenv("GOOGLE_API_KEY", "fixture")
    assert ai.configured()
    monkeypatch.setenv("GEMINI_MODEL", "example-model")
    monkeypatch.setenv("MEETING_MODEL", "example-meeting-model")
    assert ai.selected_model("vision") == "example-model"
    assert ai.selected_model("meeting.analyst") == "example-meeting-model"
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    assert not ai.configured()
    with pytest.raises(ai.ModelError, match="ANTHROPIC_API_KEY"):
        await generate()
    monkeypatch.setenv("LLM_PROVIDER", "unknown")
    with pytest.raises(ai.ModelError, match="LLM_PROVIDER"):
        ai.provider()


@pytest.mark.asyncio
async def test_unknown_usage_stays_null_and_legacy_ledger_is_preserved(monkeypatch, tmp_path):
    ledger = tmp_path / "usage.sqlite3"
    with sqlite3.connect(ledger) as db:
        db.execute("""CREATE TABLE calls(seq INTEGER PRIMARY KEY,task TEXT,model TEXT,
                   input_tokens INTEGER,output_tokens INTEGER,seconds REAL,estimated_usd REAL,valid INTEGER)""")
        db.execute("INSERT INTO calls(model) VALUES('old-claude-call')")
    data = message()
    data.pop("usageMetadata")
    mock_http(monkeypatch, httpx.Response(200, json=data))
    assert (await generate()).answer == "fixture"
    with sqlite3.connect(ledger) as db:
        rows = db.execute("SELECT provider,input_tokens,output_tokens,estimated_usd FROM calls ORDER BY seq").fetchall()
        assert rows == [("anthropic", None, None, None), ("gemini", None, None, None)]
