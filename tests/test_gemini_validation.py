"""Mocked Gemini responses with the real Meeting-to-Scope contract. No network calls."""
from importlib import import_module
import json
import sqlite3

import pytest
from pydantic import ValidationError

import consultant_ai as ai


Scope = import_module("task3-meeting-to-scope.models").Scope
PRIVATE = "private-transcript-fixture"
KEY = "local-key-fixture"
FLASH_LITE = "gemini-3.5-flash-lite"


@pytest.fixture
def scope():
    return {
        "objectives": ["Make search easier"], "deliverables": ["City filter"],
        "requirements": [{"id": "R-1", "description": "Filter results by city", "kind": "functional",
                          "acceptance": "Results match the selected city.", "quote": PRIVATE}],
        "exclusions": [], "assumptions": [], "questions": [], "constraints": [], "removals": [],
    }


@pytest.fixture
def reply(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    requests = []

    async def run(text=None, envelope=None, *, model="gemini-2.5-flash"):
        monkeypatch.setenv("MEETING_MODEL", model)

        async def send(url, key, body):
            requests.append(body)
            assert key == KEY
            assert url.endswith(f"/v1beta/models/{model}:generateContent")
            if envelope is not None:
                return envelope
            parts = [{"thought": True, "text": PRIVATE}, {"text": text[:5]}, {"text": text[5:]}]
            return {"candidates": [{"finishReason": "STOP", "content": {"parts": parts}}]}

        monkeypatch.setattr(ai, "gemini_request", send)
        return await ai.generate(system="Reconcile scope.", payload={"notes": PRIVATE},
                                 task="meeting.scope", schema=Scope)

    run.requests = requests
    return run


@pytest.mark.asyncio
async def test_scope_wire_instructions_and_equivalent_forms(reply, scope):
    scope["requirements"][0].update(id="R1", kind="Non-Functional")
    scope["removals"] = [{"requirement_id": "r2", "quote": "Remove the map."}]
    # This output passes the simple wire string type but fails the old strict parser.
    with pytest.raises(ValidationError):
        Scope.model_validate_json(json.dumps(scope))
    parsed = await reply(json.dumps(scope))
    assert parsed.requirements[0].id == "R-1" and parsed.requirements[0].kind == "nonfunctional"
    assert parsed.requirements[0].quote == PRIVATE and parsed.removals[0].requirement_id == "R-2"
    request, = reply.requests
    config = request["generationConfig"]
    wire = config["responseJsonSchema"]
    assert config["responseMimeType"] == "application/json"
    assert set(wire["required"]) == set(scope) and wire["additionalProperties"] is False
    requirement = wire["$defs"]["Requirement"]["properties"]
    assert requirement["kind"]["enum"] == ["functional", "nonfunctional"]
    assert "R-1" in requirement["id"]["description"]
    assert "R-1" in wire["$defs"]["Removal"]["properties"]["requirement_id"]["description"]
    instructions = request["systemInstruction"]["parts"][0]["text"]
    assert "nonfunctional" in instructions and "1 to 3000" in instructions
    assert "0 to 40" in instructions and wire["properties"]["requirements"]["maxItems"] == 40
    for obj in (wire, wire["$defs"]["Requirement"], wire["$defs"]["Removal"]):
        assert set(obj["required"]) == set(obj["properties"])
        assert all(field in instructions for field in obj["required"])


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["NON_FUNCTIONAL", "non  functional", "Non\u2011Functional"])
async def test_flash_lite_scope_normalizes_spelling_without_retry(reply, scope, kind):
    scope["requirements"][0].update(id=" R - 1 ", kind=kind)
    scope["removals"] = [{"requirement_id": "r\t- 2", "quote": "Remove the map."}]
    parsed = await reply(json.dumps(scope), model=FLASH_LITE)
    assert len(reply.requests) == 1
    scope["requirements"][0].update(id="R-1", kind="nonfunctional")
    scope["removals"][0]["requirement_id"] = "R-2"
    assert parsed.model_dump() == scope


@pytest.mark.asyncio
@pytest.mark.parametrize("identifier", ["1", 1, "R-0", "R-001", "R-1\u0662", "R-1 2", "R--2"])
async def test_flash_lite_scope_rejects_ambiguous_ids(reply, scope, identifier):
    scope["requirements"][0]["id"] = identifier
    with pytest.raises(ai.ModelError) as caught:
        await reply(json.dumps(scope), model=FLASH_LITE)
    assert "requirements[0].id" in str(caught.value)
    assert len(reply.requests) == 1


@pytest.mark.asyncio
async def test_flash_lite_scope_rejects_conflicting_spaced_removal(reply, scope):
    scope["removals"] = [{"requirement_id": "r - 1", "quote": PRIVATE}]
    with pytest.raises(ai.ModelError, match=r"conflicting ID at removals\[0\].requirement_id"):
        await reply(json.dumps(scope), model=FLASH_LITE)
    assert len(reply.requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("failure, expected", [
    ("missing", "requirements[0].quote (missing)"),
    ("extra", "requirements[0].<unknown> (extra_forbidden)"),
    ("kind", "requirements[0].kind (literal_error)"),
    ("id", "requirements[0].id (string_pattern_mismatch)"),
    ("number", "requirements[0].id (string_type)"),
    ("empty", "requirements[0].acceptance (string_too_short)"),
    ("array", "questions (list_type)"),
    ("collision", "conflicting ID at requirements[1].id"),
    ("remove", "conflicting ID at removals[0].requirement_id"),
    ("json", "invalid JSON"),
    ("duplicate", "duplicate JSON fields"),
])
async def test_bad_scope_is_actionable_and_value_free(reply, scope, failure, expected, caplog, tmp_path):
    item = scope["requirements"][0]
    if failure == "missing":
        del item["quote"]
    elif failure == "extra":
        item[PRIVATE] = KEY
    elif failure in ("kind", "id"):
        item[failure] = PRIVATE
    elif failure == "number":
        item["id"] = 1
    elif failure == "empty":
        item["acceptance"] = " "
    elif failure == "array":
        scope["questions"] = None
    elif failure == "collision":
        scope["requirements"].append({**item, "id": "R1"})
    elif failure == "remove":
        scope["removals"] = [{"requirement_id": "R1", "quote": PRIVATE}]
    text = json.dumps(scope)
    if failure == "json":
        text = text[:-1]
    if failure == "duplicate":
        text = '{"questions": ["' + PRIVATE + '"], ' + text[1:]
    with pytest.raises(ai.ModelError) as caught:
        await reply(text)
    assert len(reply.requests) == 1 and caught.value.status_code == 502
    for channel in (str(caught.value), caplog.text):
        assert expected in channel and "Scope" in channel
        assert KEY not in channel and PRIVATE not in channel
    assert "task=meeting.scope" in caplog.text
    with sqlite3.connect(tmp_path / "usage.sqlite3") as db:
        assert db.execute("SELECT valid FROM calls").fetchall() == [(0,)]


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate, reason", [
    (None, "candidate"),
    ({"finishReason": "MAX_TOKENS"}, "did not complete.*MAX_TOKENS"),
    ({"finishReason": PRIVATE}, "blocked or did not complete"),
    ({"finishReason": "STOP", "content": PRIVATE}, "content parts"),
    ({"finishReason": "STOP", "content": {"parts": [{"text": [PRIVATE]}]}}, "structured text"),
])
async def test_malformed_envelope_is_distinct_from_invalid_scope(reply, candidate, reason, caplog):
    with pytest.raises(ai.ModelError, match=reason) as caught:
        await reply(envelope={"candidates": [candidate]})
    assert caught.value.status_code == 502
    assert PRIVATE not in caplog.text and KEY not in caplog.text
