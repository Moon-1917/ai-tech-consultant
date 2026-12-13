"""Meeting HTTP and storage contracts. Model and Brain replies here are synthetic."""
import json

import httpx
import pytest

import store
import workflow
from test_meetings import client, create, review, SCOPE, VALIDATION, PROPOSAL, TASK, INPUT, BRAIN


def response(transport, monkeypatch):
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(transport), **kw))


@pytest.fixture
def local(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "unused-fixture")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unused-fixture")
    monkeypatch.setenv("KNOWLEDGE_URL", "http://127.0.0.1:8001")
    calls = []

    async def forbidden(**kwargs):
        pytest.fail("Offline processing attempted a model call")

    def evidence(request):
        assert request.url.host == "127.0.0.1" and request.url.path == "/evidence/offline"
        assert set(json.loads(request.content)) == {"requirement"}
        calls.append(request.url.path)
        return httpx.Response(200, json={**BRAIN, "answer_type":"OFFLINE_EXTRACTIVE_ANSWER",
                                         "evidence_ids":["fixture"]})

    monkeypatch.setattr(workflow, "generate", forbidden)
    response(evidence, monkeypatch)
    return client, calls


def test_offline_meeting_then_new_work_requires_fresh_review(local, monkeypatch):
    client, calls = local
    stages = []
    original = store.progress

    def progress(mid, lease, stage):
        stages.append(stage)
        original(mid, lease, stage)

    monkeypatch.setattr(store, "progress", progress)
    first = create(client, transcript="Owner: Create membership plans. Please manage members.")
    assert client.get("/processing-modes").json()["processing_modes"] == ["offline","live"]
    initial = client.post(f"/meetings/{first}/process", json={"mode":"offline"}).raise_for_status().json()
    assert stages == ["Reading transcript", "Reconciling scope", "Checking product documentation",
                      "Estimating effort", "Validating changes", "Drafting proposal"]
    assert len(calls) == 2 and initial["status"] == "draft"
    assert initial["mode"] == "offline" and initial["history"][0]["mode"] is None
    assert initial["history"][-1]["mode"] == "offline"
    assert client.get(f"/meetings/{first}/export/proposal").status_code == 409
    review(client, first, "submit", 1).raise_for_status()
    approved = review(client, first, "approve", 2).raise_for_status().json()
    assert "Offline demonstration" in client.get(f"/meetings/{first}/export/proposal").text
    second = create(client, transcript="Owner: Add automated CRM sync. Include a payment gateway.")
    path = f"/meetings/{second}"
    later = client.post(path+"/process?mode=offline").raise_for_status().json()
    doc = later["document"]
    assert later["mode"] == "offline" and later["status"] == "draft"
    assert later["previous_requirements"] == approved["document"]["scope"]["requirements"]
    assert doc["changes"]["unchanged"] == ["R-1", "R-2"]
    assert doc["changes"]["new"] == doc["validation"]["quote_extra"] == ["R-3","R-4"]
    assert doc["proposal"] != approved["document"]["proposal"]
    assert doc["estimate"]["tasks"][:2] == approved["document"]["estimate"]["tasks"]
    assert client.get(path+"/export/proposal").status_code == 409
    assert review(client, second, "approve", 1).status_code == 409
    doc["validation"]["quote_extra"] = []
    assert review(client, second, "edit", 1, document=doc).status_code == 422
    review(client, second, "submit", 1).raise_for_status()
    review(client, second, "approve", 2).raise_for_status()
    assert "R-4." in client.get(path+"/export/proposal").text
    assert client.get(f"/meetings/{first}").json() == approved
    assert client.get(f"/meetings/{first}/history/3").json() == approved["document"]


def test_offline_refuses_remote_brain_and_retries_without_corrupting_history(local, monkeypatch):
    client, calls = local
    path = "/meetings/"+create(client)
    monkeypatch.setenv("KNOWLEDGE_URL", "https://example.invalid")
    assert client.post(path+"/process", json={"mode":"offline"}).status_code == 503
    record = client.get(path).json()
    assert record["stage"]=="Checking product documentation" and not calls
    assert record["status"]=="blocked" and record["mode"]=="offline"
    monkeypatch.setenv("KNOWLEDGE_URL", "http://127.0.0.1:8001")
    retry = client.post(path+"/process",json={"mode":"offline"}).raise_for_status().json()
    assert retry["transcript"] == record["transcript"] and retry["history"][:-1] == record["history"]


@pytest.mark.parametrize("body", [{"mode":"free"}, {"mode":None}, {"provider":"offline"}, {"mode":"offline","live":True}])
def test_invalid_mode_cannot_fall_through_to_generation(local, body):
    client, calls = local
    path = "/meetings/"+create(client)
    assert client.post(path+"/process",json=body).status_code == 422
    assert client.post(path+"/process?mode=live",json={"mode":"offline"}).status_code == 422
    assert client.get(path).json()["status"]=="received" and not calls


def test_no_supported_request_cannot_invent_a_proposal(local):
    client, calls = local
    path = "/meetings/"+create(client, transcript="Hello everyone. Is the meeting over?")
    assert client.post(path+"/process", json={"mode":"offline"}).status_code == 422
    saved = client.get(path).json()
    assert not calls and saved["document"] is None and saved["stage"]=="Reconciling scope"


@pytest.mark.parametrize("status", [404, 307, 200])
def test_offline_never_falls_back_to_legacy_query_or_provider(client, monkeypatch, status):
    def transport(request):
        assert request.url.path == "/evidence/offline"
        return httpx.Response(status, json=BRAIN, headers={"location":"/query"})
    monkeypatch.setenv("KNOWLEDGE_URL","http://127.0.0.1:8001")
    response(transport, monkeypatch)
    path = "/meetings/"+create(client)
    assert client.post(path+"/process", json={"mode":"offline"}).status_code in (502,503)
    assert client.get(path).json()["stage"]=="Checking product documentation"


def test_gemini_validation_failure_is_safe_and_resumes_reconciliation(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret")
    monkeypatch.setenv("MEETING_MODEL", "gemini-3.5-flash-lite")
    outputs = {
        "Findings":{"facts":[{"observation":"City filter","quote":INPUT["transcript"]}],"questions":[]},
        "Scope":SCOPE, "Estimate":{"tasks":[TASK]}, "Validation":VALIDATION, "Proposal":PROPOSAL,
    }
    calls = []

    def transport(request):
        if request.url.path == "/query":
            return httpx.Response(200, json=BRAIN)
        name = json.loads(request.content)["generationConfig"]["responseJsonSchema"]["title"]
        calls.append(name)
        data = json.loads(json.dumps(outputs[name]))
        if name == "Scope":
            if calls.count("Scope")==1:
                del data["requirements"][0]["acceptance"]
            else:
                data["requirements"][0]["id"]="R1"
        return httpx.Response(200,json={"candidates":[{"finishReason":"STOP",
            "content":{"parts":[{"text":json.dumps(data)}]}}]})

    response(transport,monkeypatch)
    path = "/meetings/"+create(client)
    failed = client.post(path+"/process", json={"mode":"live"})
    assert failed.status_code==502 and "requirements[0].acceptance" in failed.text
    saved = client.get(path).json()
    assert saved["stage"] == "Reconciling scope" and saved["document"] is None
    note = saved["history"][-1]["note"]
    assert "missing" in note and "fixture-secret" not in note and INPUT["transcript"] not in note
    retry = client.post(path+"/process",json={"mode":"live"}).raise_for_status().json()
    assert retry["document"]["scope"] == SCOPE
    assert calls == ["Findings","Scope","Scope","Estimate","Validation","Proposal"]
    assert retry["history"][:-1] == saved["history"]
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM live_checkpoints").fetchone()[0] == 0
