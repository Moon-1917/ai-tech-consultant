import copy
import json

import httpx
import pytest
from fastapi.testclient import TestClient

import main
import consultant_ai
import store
import workflow
from models import Estimate, Scope


INPUT = {"project": "Fixture Garden", "title": "Discovery", "transcript": "Please add a city filter."}
REQUIREMENT = {"id": "R-1", "description": "Filter results by city", "kind": "functional",
               "acceptance": "Selecting a city limits results.", "quote": INPUT["transcript"]}
SCOPE = {"objectives": ["Improve discovery"], "requirements": [REQUIREMENT], "deliverables": ["City filter"],
         "exclusions": [], "constraints": [], "assumptions": [], "questions": [], "removals": []}
TASK = {"id": "T-1", "description": "Configure city filter", "requirements": ["R-1"], "approach": "configuration",
        "low_hours": 2, "high_hours": 4, "dependencies": [], "complexity": "low", "assumptions": ["Clean city data"]}
VALIDATION = {"contradictions": [], "missing_information": [], "unverified_claims": [], "quote_extra": []}
PROPOSAL = {"business_summary": "Improve discovery", "solution": "Add the filter", "deliverables": ["Filter"],
            "timeline_assumptions": "Allow review time", "commercial_assumptions": [], "next_steps": ["Confirm"]}
BRAIN = {"status": "answered", "answer": "A city filter is documented in this test.",
         "sources": [{"title": "Test fixture", "url": "https://example.org/test-city-filter"}]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def mocked(monkeypatch):
    log = []
    outputs = {"scope": copy.deepcopy(SCOPE), "estimate": {"tasks": [copy.deepcopy(TASK)]},
               "validate": copy.deepcopy(VALIDATION), "proposal": copy.deepcopy(PROPOSAL)}

    async def generate(*, task, payload, schema, **kwargs):
        role = task.split(".")[1]
        log.append((role, payload))
        if role == "analyst":
            text = payload["passage"][:100]
            return schema.model_validate({"facts": [{"observation": text, "quote": text}], "questions": []})
        return schema.model_validate(outputs[role])

    def brain(request):
        log.append(("knowledge", str(request.url)))
        assert request.method == "POST" and request.url.path == "/query"
        return httpx.Response(200, json=BRAIN)

    original = httpx.AsyncClient
    monkeypatch.setattr(workflow, "generate", generate)
    monkeypatch.setattr(workflow.httpx, "AsyncClient",
                        lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(brain)))
    return outputs, log


def create(client, **fields):
    response = client.post("/meetings", json={**INPUT, **fields})
    assert response.status_code == 201
    return response.json()["id"]


def draft(client, mid):
    response = client.post(f"/meetings/{mid}/process")
    assert response.status_code == 200, response.text
    return response.json()


def review(client, mid, action, rev, **fields):
    return client.post(f"/meetings/{mid}/review", json={"action": action, "revision": rev, **fields})


def test_intake_and_missing_key(client):
    assert client.get("/health").json() == {"status": "ok"}
    mid = create(client)
    assert client.get("/meetings").json()[0]["id"] == mid
    assert client.post(f"/meetings/{mid}/process").status_code == 503
    saved = client.get(f"/meetings/{mid}").json()
    assert saved["status"] == "blocked" and saved["transcript"] == INPUT["transcript"]
    assert saved["stage"] == "Reading transcript"
    assert saved["document"] is None


def test_gemini_estimate_rejection_then_saved_meeting_retry(client, monkeypatch, caplog):
    """Exercise the actual Gemini adapter and SQLite history with an offline HTTP transport."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    monkeypatch.setenv("MEETING_MODEL", "gemini-2.5-flash")
    outputs = {
        "Findings": {"facts": [{"observation": "City filter", "quote": INPUT["transcript"]}], "questions": []},
        "Scope": SCOPE, "Estimate": {"tasks": [TASK]}, "Validation": VALIDATION, "Proposal": PROPOSAL,
    }
    estimates = []

    def respond(request):
        if request.url.path == "/query":
            return httpx.Response(200, json=BRAIN)
        assert request.url.path == "/v1beta/models/gemini-2.5-flash:generateContent"
        body = json.loads(request.content)
        config = body["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        schema = config["responseJsonSchema"]
        name = schema["title"]
        if name == "Estimate":
            estimates.append(schema)
            if len(estimates) == 1:
                return httpx.Response(400, json={"error": {
                    "status": "INVALID_ARGUMENT",
                    "message": "The specified schema produces too many states. test-secret private-data",
                    "details": [{"fieldViolations": [{"field": "generation_config.response_json_schema",
                                                       "description": "test-secret private-data"}]}],
                }})
        return httpx.Response(200, json={"candidates": [
            {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(outputs[name])}]}}
        ]})

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs))
    mid = create(client)
    failed = client.post(f"/meetings/{mid}/process")
    assert failed.status_code == 502 and len(estimates) == 1
    assert "Estimate" in failed.text and "INVALID_ARGUMENT" in failed.text
    assert "complexity" in failed.text and "responsejsonschema" in caplog.text
    saved = client.get(f"/meetings/{mid}").json()
    assert saved["status"] == "failed" and saved["transcript"] == INPUT["transcript"]
    assert saved["stage"] == "Estimating effort"
    assert "Estimating effort" in saved["history"][-1]["note"]
    for output in (failed.text, caplog.text, json.dumps(saved["history"])):
        assert "test-secret" not in output and "private-data" not in output
    retried = draft(client, mid)
    assert retried["revision"] == 2 and retried["transcript"] == INPUT["transcript"]
    assert retried["stage"] is None
    assert retried["document"]["estimate"]["tasks"] == [TASK]
    assert [h["action"] for h in retried["history"]] == ["received", "failed", "draft"]
    assert len(estimates) == 2
    for schema in estimates:
        assert schema["required"] == ["tasks"]
        assert "maxItems" not in schema["properties"]["tasks"]
        item = schema["$defs"]["WorkItem"]
        assert "minItems" not in item["properties"]["requirements"]
        assert "maximum" not in item["properties"]["high_hours"]
        assert "low_hours" in item["required"]


def test_estimate_bounds_stay_local():
    original = Estimate.model_json_schema()
    assert original["properties"]["tasks"]["maxItems"] == 120
    assert consultant_ai.gemini_schema(original)["properties"]["tasks"]["maxItems"] == 120
    with pytest.raises(ValueError):
        Estimate.model_validate({"tasks": [{**TASK, "id": f"T-{i}"} for i in range(1, 122)]})
    for invalid in ({"low_hours": 0}, {"high_hours": 10001}, {"requirements": []}):
        with pytest.raises(ValueError):
            Estimate.model_validate({"tasks": [{**TASK, **invalid}]})


def test_draft_handoffs_and_approval(client, mocked, monkeypatch):
    mid = create(client)
    stages = []
    original = store.progress

    def observe(mid, lease, label):
        original(mid, lease, label)
        saved = store.detail(mid)
        assert saved["status"] == "processing"
        stages.append(saved["stage"])

    monkeypatch.setattr(store, "progress", observe)
    d = draft(client, mid)
    assert d["status"] == "draft"
    assert stages == ["Reading transcript", "Reconciling scope", "Checking product documentation",
                      "Estimating effort", "Validating changes", "Drafting proposal"]
    assert [role for role, _ in mocked[1]] == ["analyst", "scope", "knowledge", "estimate", "validate", "proposal"]
    doc = d["document"]
    assert doc["changes"] == {"new": ["R-1"], "modified": [], "removed": [], "unchanged": []}
    for kind in ("scope", "estimate"):
        assert client.get(f"/meetings/{mid}/export/{kind}").status_code == 200
    export = f"/meetings/{mid}/export/proposal"
    assert client.get(export).status_code == 409
    assert review(client, mid, "approve", 1).status_code == 409
    assert review(client, mid, "submit", 1).json()["status"] == "review"
    assert review(client, mid, "approve", 1).status_code == 409
    assert review(client, mid, "approve", 2).json()["status"] == "approved"
    assert "Improve discovery" in client.get(export).text
    doc["proposal"]["next_steps"] = ["Review city data"]
    assert review(client, mid, "edit", 3, document=doc).json()["status"] == "draft"
    assert client.get(export).status_code == 409
    assert client.get(f"/meetings/{mid}/history/1").json()["proposal"]["next_steps"] == ["Confirm"]


def test_followup_keeps_prior_and_agreed_scope(client, mocked):
    first = create(client)
    draft(client, first)
    review(client, first, "submit", 1)
    review(client, first, "approve", 2)
    second = create(client, title="Change request", transcript="Switch from cities to regions.")
    mocked[0]["scope"]["requirements"][0].update(quote="Switch from cities to regions.", description="Filter by region")
    d = draft(client, second)
    assert d["version"] == 2 and d["document"]["changes"]["modified"] == ["R-1"]
    payload = [p for role, p in mocked[1] if role == "validate"][-1]
    assert payload["last_approved_scope"]["requirements"][0]["description"] == "Filter results by city"
    assert client.get(f"/meetings/{first}").json()["status"] == "approved"


def test_followup_distinguishes_draft_from_approved_baseline(client, mocked):
    first = create(client)
    doc = draft(client, first)["document"]
    review(client, first, "submit", 1)
    approved = review(client, first, "approve", 2).json()
    doc["scope"]["objectives"] = ["Explore additional filters"]
    assert review(client, first, "edit", 3, document=doc).json()["status"] == "draft"
    assert client.get(f"/meetings/{first}/export/proposal").status_code == 409
    second = create(client, title="Follow-up", transcript="Keep the city filter. Add a language filter.")
    outputs, log = mocked
    outputs["scope"]["requirements"].append({
        **REQUIREMENT, "id": "R-2", "description": "Filter by language", "quote": "Add a language filter.",
        "acceptance": "Selected languages limit results."})
    outputs["estimate"]["tasks"].append({
        **TASK, "id": "T-2", "description": "Investigate language filters", "requirements": ["R-2"],
        "approach": "discovery", "dependencies": ["T-1"]})
    outputs["validate"]["quote_extra"] = ["R-2"]
    result = draft(client, second)
    assert result["previous_requirements"] == [REQUIREMENT]
    assert result["document"]["changes"] == {"unchanged": ["R-1"], "modified": [], "new": ["R-2"], "removed": []}
    assert [p for role, p in log if role == "scope"][-1]["previous_scope"] == doc["scope"]
    baseline = [p for role, p in log if role == "validate"][-1]["last_approved_scope"]
    assert baseline == approved["document"]["scope"]
    assert client.get(f"/meetings/{first}/history/3").json() == approved["document"]
    review(client, second, "submit", 1)
    review(client, second, "approve", 2)
    assert "R-2. Filter by language" in client.get(f"/meetings/{second}/export/proposal").text


def test_followup_requoting_same_requirement_does_not_expand_scope(client, mocked):
    first = create(client)
    draft(client, first)
    transcript = "Keep that city filter as discussed."
    second = create(client, transcript=transcript)
    mocked[0]["scope"]["requirements"][0]["quote"] = transcript
    doc = draft(client, second)["document"]
    assert doc["changes"]["unchanged"] == ["R-1"]
    assert doc["changes"]["modified"] == []


def test_refuse_removed_requirement_without_evidence(client, mocked):
    first = create(client)
    draft(client, first)
    mid = create(client, transcript="Can I see a preview?")
    mocked[0]["scope"]["requirements"] = []
    response = client.post(f"/meetings/{mid}/process")
    assert response.status_code == 502 and "removal" in response.text
    assert client.get(f"/meetings/{mid}").json()["document"] is None


def test_adversarial_edit_rejected(client, mocked):
    mid = create(client)
    doc = draft(client, mid)["document"]
    doc["capabilities"][0]["answer"] = "Uncited human override"
    assert review(client, mid, "edit", 1, document=doc).status_code == 422
    assert review(client, mid, "submit", 1).status_code == 200
    assert review(client, mid, "reject", 2, note="Budget uncertain").json()["status"] == "rejected"
    assert client.get(f"/meetings/{mid}/export/proposal").status_code == 409


def test_cross_project_and_ordering(client, mocked):
    unfinished = create(client)
    second = create(client, title="Follow-up")
    assert client.post(f"/meetings/{second}/process").status_code == 409
    other = create(client, project="Another client")
    assert draft(client, other)["version"] == 1
    assert client.post(f"/meetings/{other}/process").status_code == 409
    assert client.get(f"/meetings/{unfinished}").json()["status"] == "received"


def test_revised_requirement_requires_fresh_grounding(client, mocked):
    mid = create(client)
    doc = draft(client, mid)["document"]
    doc["scope"]["requirements"][0]["description"] = "Discover filtering options for cities"
    assert review(client, mid, "edit", 1, document=doc).status_code == 422
    doc["estimate"]["tasks"][0]["approach"] = "discovery"
    result = review(client, mid, "edit", 1, document=doc)
    assert result.status_code == 200
    assert result.json()["document"]["capabilities"][0]["status"] == "escalated"


def test_long_chunking(client, mocked):
    transcript = "Discussed details.\n" * 800 + INPUT["transcript"]
    mid = create(client, transcript=transcript)
    draft(client, mid)
    seen = [payload["passage"] for role, payload in mocked[1] if role == "analyst"]
    assert len(seen) == 2 and seen[-1].endswith(INPUT["transcript"])
    assert max(map(len, seen)) <= 10000


def test_estimate_consistency(client, mocked):
    mocked[0]["estimate"]["tasks"][0]["requirements"] = ["R-2"]
    mid = create(client)
    assert client.post(f"/meetings/{mid}/process").status_code == 502
    saved = client.get(f"/meetings/{mid}").json()
    assert saved["status"] == "failed" and saved["stage"] == "Estimating effort"
    assert [role for role, _ in mocked[1]][-1] == "estimate"


def test_transcript_format_survives_failed_followup_and_retry(client, mocked):
    first = create(client)
    original = draft(client, first)
    transcript = "\r\n  Keep the city filter.\n\n"
    mid = create(client, title="Follow-up", transcript=transcript)
    mocked[0]["validate"]["quote_extra"] = ["R-999"]
    assert client.post(f"/meetings/{mid}/process").status_code == 502
    failed = client.get(f"/meetings/{mid}").json()
    assert failed["transcript"] == transcript and failed["stage"] == "Validating changes"
    assert failed["document"] is None
    mocked[0]["validate"]["quote_extra"] = []
    retried = draft(client, mid)
    assert retried["transcript"] == transcript and retried["version"] == 2
    assert client.get(f"/meetings/{first}").json() == original
    assert client.get(f"/meetings/{first}/history/1").json() == original["document"]


@pytest.mark.parametrize("invalid", ["", " ", "a" * 240001])
def test_transcript_bounds(client, invalid):
    assert client.post("/meetings", json={**INPUT, "transcript": invalid}).status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("response", [
    httpx.Response(429), httpx.Response(503), httpx.Response(200, json={"status": "answered", "answer": "Maybe", "sources": []}),
    httpx.Response(200, json={**BRAIN, "sources": [{"title": "Test", "url": ""}]}),
    httpx.Response(200, json={**BRAIN, "sources": [{"title": "Test", "url": "javascript:void(0)"}]}),
    httpx.Response(200, text="Malformed")])
async def test_brain_failure_aborts_estimate(response):
    async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(lambda _: response)) as c:
        with pytest.raises(workflow.WorkflowError) as error:
            await workflow.lookup(c, Scope.model_validate(SCOPE).requirements[0])
        assert error.value.status_code == (response.status_code if response.is_error else 502)


def test_dependency_cycle_and_range_rejected():
    with pytest.raises(ValueError):
        Estimate.model_validate({"tasks": [{**TASK, "dependencies": ["T-1"]}]})
    with pytest.raises(ValueError):
        Estimate.model_validate({"tasks": [{**TASK, "high_hours": 1}]})
    with pytest.raises(ValueError):
        Estimate.model_validate({"tasks": [{**TASK, "low_hours": True}]})


def test_ungrounded_configuration_blocked():
    s = Scope.model_validate(SCOPE)
    e = Estimate.model_validate({"tasks": [TASK]})
    with pytest.raises(workflow.WorkflowError, match="lacks cited evidence"):
        workflow.validate_plan(s, [], e, workflow.Validation.model_validate(VALIDATION))


def test_leases_prevent_duplicate_execution(client):
    mid = create(client)
    *_, lease = store.begin(mid)
    assert client.post(f"/meetings/{mid}/process").status_code == 409
    assert not store.finish(mid, "expired-lease", "failed", error="outdated")
    store.finish(mid, lease, "failed", error="test")
    assert client.get(f"/meetings/{mid}").json()["status"] == "failed"


def test_retry_reclaims_stale_lease_and_rejects_late_failure(client, mocked):
    mid = create(client)
    *_, old_lease = store.begin(mid)
    with store.connection(write=True) as db:
        db.execute("UPDATE meetings SET updated_at='2000-01-01T00:00:00+00:00' WHERE id=?", (mid,))
    recovered = draft(client, mid)
    assert not store.finish(mid, old_lease, "failed", error="Late timeout")
    assert client.get(f"/meetings/{mid}").json() == recovered
