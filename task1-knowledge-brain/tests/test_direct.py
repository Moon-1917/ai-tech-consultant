"""Offline /query contracts. All passages, reviewer decisions and model calls are fixtures."""
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import main
from store import connect, replace_chunks


URL = "https://help.invalid/articles/42-member-search"
QUESTION = "How do I manage members?"
STEPS = "Navigate to My Members in the fixture dashboard. Click Search Members."
PASSAGE = "Access the section. It provides access to 25 member entries. " + STEPS


@pytest.fixture
def api(tmp_path, monkeypatch):
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("KNOWLEDGE_DAILY_SYNC", "0")
    monkeypatch.setenv("KNOWLEDGE_VISION", "0")
    monkeypatch.setenv("KNOWLEDGE_PUBLIC_URL", "http://expert.invalid")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr(main, "generate", AsyncMock(side_effect=AssertionError("Unexpected generation")))
    with TestClient(main.app) as client:
        yield client


def article(text=PASSAGE, *, title="Search Members Overview", url=URL, images=()):
    with connect() as db:
        db.execute("INSERT INTO articles(url,title,hash,state) VALUES(?,?,'fixture','ready')", (url, title))
        replace_chunks(db, url, [(text, list(images))])
        return db.execute("SELECT id FROM chunks WHERE url=?", (url,)).fetchone()["id"]


def query(api, question=QUESTION, **options):
    return api.post("/query", json={"question": question, **options}).raise_for_status().json()


def test_meeting_evidence_is_extractive_read_only_and_does_not_create_cases(api):
    chunk = article()
    path = "/evidence/offline"
    reply = api.post(path, json={"requirement":"Manage members"}).raise_for_status().json()
    assert reply["answer_type"] == "OFFLINE_EXTRACTIVE_ANSWER"
    assert reply["evidence_ids"] == [chunk] and reply["sources"][0]["url"] == URL
    assert "Search Members" in reply["answer"]
    unsupported = api.post(path, json={"requirement":"Import lunar teleport records."}).json()
    assert unsupported["status"]=="escalated" and not unsupported["sources"]
    assert not api.get("/escalations").json()


def test_related_passage_alone_cannot_authorize_configuration(api):
    article()
    reply = api.post("/evidence/offline",json={"requirement":"Search members by satellite"}).json()
    assert reply["status"] == "escalated" and reply["answer_type"] == "PARTIAL_SUPPORTED_ANSWER"
    assert reply["sources"][0]["url"] == URL and reply["escalation_id"] is None
    assert not api.get("/escalations").json()


def test_offline_steps_come_from_current_document_and_canonical_citation(api):
    chunk = article()
    canonical = "https://help.invalid/articles/42"
    with connect() as db:
        db.execute("INSERT INTO article_fetch(url,citation_url) VALUES(?,?)", (URL, canonical))
    reply = query(api, mode="offline")
    assert reply["status"] == "answered" and reply["answer_type"] == "OFFLINE_EXTRACTIVE_ANSWER"
    assert reply["answer"].splitlines() == [
        "It provides access to 25 member entries.",
        "1. Navigate to My Members in the fixture dashboard.", "2. Click Search Members."]
    assert reply["evidence_ids"] == [chunk]
    assert [(s["url"], s["evidence_type"]) for s in reply["sources"]] == [(canonical, "text")]
    assert not api.get("/escalations").json()


def test_missing_procedure_step_is_not_invented(api):
    article(PASSAGE.replace("Click Search Members.", ""))
    reply = query(api, mode="offline")
    assert reply["answer_type"] == "EXPERT_REVIEW_REQUIRED"
    assert reply["reason_code"] == "INSUFFICIENT_EVIDENCE"
    assert not reply["sources"] and "Click Search Members" not in reply["answer"]


def test_role_specific_membership_steps_do_not_extend_to_unsupported_requests(api):
    chunk = article(
        "Members can change their own plan. The Change Membership Plan button only appears when plans are set up. "
        "1. Click the fixture Dashboard: "
        "2. Select the new membership plan in the fixture list (2). "
        "3. Select a payment option and Click Change Membership Plan (3). "
        "4. An Order Summary compares costs with the current plan. "
        "How the amount is calculated depends on the fixture terms.",
        title="Membership Upgrades — Members Perspective")
    reply = query(api, "How do I change my own membership plan as a member?", mode="offline")
    assert reply["answer_type"] == "OFFLINE_EXTRACTIVE_ANSWER" and reply["evidence_ids"] == [chunk]
    assert reply["answer"].splitlines()[1:5] == [
        "1. Click the fixture Dashboard", "2. Select the new membership plan in the fixture list (2).",
        "3. Select a payment option and Click Change Membership Plan (3).",
        "4. An Order Summary compares costs with the current plan."]
    assert "depends on the fixture terms" in reply["answer"]
    extra = query(api, "How do I change my own membership plan and force a refund?", mode="offline")
    assert extra["answer_type"] == "EXPERT_REVIEW_REQUIRED" and not extra["sources"]


def test_partial_procedure_preserves_steps_but_cannot_unlock_downstream_automation(api):
    steps = "1. Open the fixture panel. 2. Select member notices."
    chunk = article(steps, title="Configure member notices")
    reply = query(api, "How do I configure member notices?", mode="offline")
    assert reply["answer_type"] == "PARTIAL_SUPPORTED_ANSWER" and reply["status"] == "escalated"
    assert " ".join(reply["answer"].split()) == steps
    assert reply["evidence_ids"] == [chunk] and reply["sources"][0]["url"] == URL


@pytest.mark.parametrize("question, hints", [
    ("How do I change my membership plan?", ("administrator", "member", "subscription")),
    ("How do I manage member permissions?", ("publishing", "role")),
    ("How do I troubleshoot a membership issue?", ("billing", "login")),
])
def test_clarification_precedes_generation_without_creating_expert_cases(api, question, hints):
    article()
    reply = query(api, question)
    assert reply["answer_type"] == "CLARIFICATION_REQUIRED" and reply["status"] == "escalated"
    assert all(hint in reply["answer"].lower() for hint in hints)
    assert not reply["sources"] and reply["escalation_id"] is None
    assert not api.get("/escalations").json()


def test_approved_expert_precedes_clarification_and_generation_in_each_mode(api):
    question = "How do I change my membership plan?"
    case = api.post("/escalations", json={"question": question}).raise_for_status().json()["id"]
    route = f"/escalations/{case}/resolve"
    api.post(route, json={"approved": False, "answer": "Private draft"}).raise_for_status()
    assert query(api, question)["answer_type"] == "CLARIFICATION_REQUIRED"
    for version, answer in enumerate(("Contact the coordinator.", "Ask your account manager."), 1):
        api.post(route, json={"approved": True, "answer": answer}).raise_for_status()
        for mode in ("provider", "offline", "auto"):
            reply = query(api, question, mode=mode)
            assert reply["answer_type"] == "APPROVED_EXPERT_ANSWER" and reply["answer"] == answer
            assert reply["sources"][0]["evidence_type"] == "expert"
            assert reply["sources"][0]["url"] == f"http://expert.invalid/escalations/{case}/versions/{version}"


def test_unsupported_questions_have_a_persisted_reason_and_one_open_case(api):
    article()
    first = query(api, "Can telescopes teleport?")
    again = query(api, "CAN   telescopes teleport?", mode="offline")
    assert first["answer_type"] == "EXPERT_REVIEW_REQUIRED" and first["status"] == "escalated"
    assert first["reason_code"] == "NO_RELEVANT_DOCUMENTS"
    assert first["escalation_id"] == again["escalation_id"] and not first["sources"]
    case, = api.get("/escalations").json()
    assert case["id"] == first["escalation_id"] and case["reason_code"] == first["reason_code"]


def test_weak_match_is_distinct_from_missing_evidence(api, monkeypatch):
    article()
    row = main.index.search(QUESTION)[0]
    monkeypatch.setattr(main.index, "search", lambda question: [{**row, "score": 0.1}])
    reply = query(api, "Where is the member export setting?", mode="offline")
    assert reply["reason_code"] == "LOW_RETRIEVAL_CONFIDENCE"
    assert reply["escalation_id"] and not reply["sources"]


def test_pending_screenshot_cannot_be_answered_using_article_text_alone(api):
    img = "https://help.invalid/image.png"
    article(images=[img])
    with connect() as db:
        db.execute("INSERT INTO images(article,url,state) VALUES(?,?,'pending')", (URL, img))
    reply = query(api, "Which buttons are visible on the Search Members screenshot?")
    assert reply["reason_code"] == "IMAGE_CONTEXT_PENDING"
    assert reply["answer_type"] == "EXPERT_REVIEW_REQUIRED" and not reply["sources"]


@pytest.mark.parametrize("status, code", [(503, "MODEL_UNAVAILABLE"), (429, "MODEL_UNAVAILABLE"),
                                           (502, "MODEL_REQUEST_FAILED")])
def test_provider_error_falls_back_only_in_auto_and_never_leaks_details(api, monkeypatch, caplog, status, code):
    article()
    secret = "private-failure-fixture"
    generate = AsyncMock(side_effect=main.ClaudeError(secret, status))
    monkeypatch.setattr(main, "generate", generate)
    offline = query(api, mode="offline")
    generate.assert_not_awaited()
    fallback = query(api)
    assert fallback["answer"] == offline["answer"] and fallback["answer_type"] == "OFFLINE_EXTRACTIVE_ANSWER"
    assert fallback["reason_code"] == code and fallback["sources"] == offline["sources"]
    forced = api.post("/query", json={"question": QUESTION, "mode": "provider"})
    assert forced.status_code == status and forced.headers["X-Knowledge-Reason"] == code
    assert generate.await_count == 2 and not api.get("/escalations").json()
    assert secret not in forced.text + caplog.text + str(fallback)


def test_auto_cannot_disguise_provider_failure_when_extraction_is_unsupported(api, monkeypatch):
    article("Only a title, without the documented steps.")
    monkeypatch.setattr(main, "generate", AsyncMock(side_effect=main.ClaudeError("fixture failure", 503)))
    response = api.post("/query", json={"question": QUESTION, "mode": "auto"})
    assert response.status_code == 503 and response.headers["X-Knowledge-Reason"] == "MODEL_UNAVAILABLE"
    assert not api.get("/escalations").json()


@pytest.mark.parametrize("case", ["valid", "unrelated", "unsupported-number", "number-fragment",
                                  "invented-label", "added-action", "invented-link", "stale", "insufficient"])
def test_generated_answer_requires_current_and_specific_citation(api, monkeypatch, case):
    chunk = article()

    async def generate(*, task, payload, schema, **kwargs):
        assert task == "knowledge" and payload["evidence"][0]["id"] == chunk
        if case == "stale":
            with connect() as db:
                db.execute("UPDATE articles SET active=0 WHERE url=?", (URL,))
        claim = {
            "unrelated": "Refunds arrive automatically.",
            "unsupported-number": "Access 90 member entries.",
            "number-fragment": "Access 5 member entries.",  # The passage says 25.
            "invented-label": 'Click Search Members, then "Bulk Delete".',
            "added-action": "Click Search Members, then Bulk Delete.",
            "invented-link": "Click Search Members at https://invented.invalid.",
        }.get(case, "Click Search Members.")
        return schema.model_validate({"sufficient": case != "insufficient", "reason": "Fixture",
                                      "claims": [{"text": claim, "citations": [{"chunk": chunk, "quote": PASSAGE}]}]})

    monkeypatch.setattr(main, "generate", generate)
    reply = query(api, mode="provider")
    if case == "valid":
        assert reply["answer_type"] == "GROUNDED_GENERATED_ANSWER"
        assert reply["answer"] == "Click Search Members." and reply["evidence_ids"] == [chunk]
        assert reply["sources"][0]["url"] == URL and not api.get("/escalations").json()
    else:
        assert reply["answer_type"] == "EXPERT_REVIEW_REQUIRED" and not reply["sources"]
        expected = "INSUFFICIENT_EVIDENCE" if case == "insufficient" else "CITATION_VALIDATION_FAILED"
        assert reply["reason_code"] == expected and api.get("/escalations").json()[0]["reason_code"] == expected
