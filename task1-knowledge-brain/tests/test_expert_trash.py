"""Reversible expert review on disposable SQLite stores only."""
import pytest

import main
from store import initialize, many, one
from test_knowledge import api


QUESTION = "How do we configure the orchid picker?"


def open_case(api, question=QUESTION):
    return api.post("/escalations", json={"question": question}).raise_for_status().json()["id"]


def change(api, case_id, action):
    return api.post(f"/escalations/{case_id}/{action}", json={}).raise_for_status().json()


def publish(api, case_id, answer, approved=True):
    return api.post(f"/escalations/{case_id}/resolve", json={"answer": answer, "approved": approved})


def test_deletion_hides_only_current_expert_evidence_and_preserves_version_citations(api):
    case_id = open_case(api)
    publish(api, case_id, "Earlier fixture guidance.").raise_for_status()
    publish(api, case_id, "Current fixture guidance.").raise_for_status()
    query = {"question": QUESTION, "mode": "offline"}
    approved = api.post("/query", json=query).json()
    assert approved["answer_type"] == "APPROVED_EXPERT_ANSWER"
    hit, = main.index.search(QUESTION)
    assert main.citations_current([hit])
    articles = many("SELECT url,active FROM articles ORDER BY url")
    approvals = api.get("/evaluation/expert-cases").json()
    versions = [f"/escalations/{case_id}/versions/{n}" for n in (1, 2)]
    history = [api.get(path).raise_for_status().json() for path in versions]
    original = api.get("/escalations").json()[0]

    assert change(api, case_id, "delete")["deleted"]
    trashed, = api.get("/escalations?deleted=true").json()
    assert trashed["deleted_at"] and {**trashed, "deleted_at": None} == original
    assert not api.get("/escalations").json()
    assert not main.index.search(QUESTION) and not main.citations_current([hit])
    assert not api.get("/evaluation/expert-cases").json()
    assert [api.get(path).raise_for_status().json() for path in versions] == history
    assert api.post("/query", json=query).json()["answer_type"] == "EXPERT_REVIEW_REQUIRED"
    assert publish(api, case_id, "Stale edit.", approved=False).status_code == 409
    assert publish(api, case_id, "Stale publication.").status_code == 409
    initialize()
    change(api, case_id, "delete")
    assert api.get("/escalations?deleted=true").json() == [trashed]

    assert not change(api, case_id, "restore")["deleted"]
    change(api, case_id, "restore")
    assert not api.get("/escalations?deleted=true").json()
    assert api.post("/query", json=query).json() == approved
    assert main.index.search(QUESTION) == [hit] and main.citations_current([hit])
    assert many("SELECT url,active FROM articles ORDER BY url") == articles
    assert api.get("/evaluation/expert-cases").json() == approvals
    assert publish(api, case_id, "Later guidance.").json()["version"] == 3
    assert [api.get(path).raise_for_status().json() for path in versions] == history


@pytest.mark.parametrize("status", ["open", "draft"])
def test_hidden_open_or_draft_case_is_not_reused_or_published(api, status):
    case_id = open_case(api)
    if status == "draft":
        publish(api, case_id, "Private fixture.", approved=False).raise_for_status()
    original = api.get("/escalations").json()[0]
    change(api, case_id, "delete")
    new_id = open_case(api)
    assert new_id != case_id
    other, = api.get("/escalations").json()
    assert other["id"] == new_id and other["status"] == "open"
    assert not main.index.search(QUESTION)
    assert change(api, case_id, "restore")["status"] == status
    assert api.get("/escalations").json() == [other, original]
    assert not main.index.search(QUESTION) and not api.get("/evaluation/expert-cases").json()


def test_edited_draft_restores_prior_approval_without_publishing_edits(api):
    case_id = open_case(api)
    publish(api, case_id, "Published guidance.").raise_for_status()
    publish(api, case_id, "Unapproved changes.", approved=False).raise_for_status()
    evidence = main.index.search(QUESTION)
    change(api, case_id, "delete")
    assert not main.index.search(QUESTION)
    change(api, case_id, "restore")
    assert main.index.search(QUESTION) == evidence
    assert "Unapproved" not in evidence[0]["text"]
    assert api.get("/escalations").json()[0]["answer"] == "Unapproved changes."
    assert one("SELECT count(*) n FROM approvals")["n"] == 1


def test_unknown_case_cannot_create_visibility_records(api):
    for action in ("delete", "restore"):
        assert api.post("/escalations/99/" + action, json={}).status_code == 404
    assert not many("SELECT * FROM expert_trash")
