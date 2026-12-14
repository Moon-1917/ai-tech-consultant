"""Offline regression checks. Private transcripts are replayed separately on a database copy."""
import pytest

import offline
from criteria import acceptance
from test_offline import draft
from test_meetings import client, create, review
from test_processing_modes import local


def test_interview_speakers_and_acceptance():
    doc = draft("""Consultant: Before we conclude, I'd like to summarize a few areas that still require decisions.
Consultant: I recommend a mobile application.
Client: That's exactly what we need.
Consultant: Would you like students to receive certificates?
Client: Yes. Students should receive certificates after completing the course.
Consultant: Should students be able to download receipts?
Client: Yes.
Transcript note: The timestamps are approximate and should be updated after recording.""")
    first, second = doc.scope.requirements
    assert "certificates" in first.description and "download receipts" in second.description
    assert first.source_version == 1 and first.evidence == [first.quote]
    assert first.phase and first.confirmation and first.acceptance != second.acceptance
    assert "Yes." in second.evidence


def test_named_speakers_and_continuations_without_personal_identifiers():
    doc = draft("""A: Do you have a preferred platform?
I would suggest monthly billing.
B: We need a searchable directory.
A: Should visitors log in?
B: We haven't decided.
A: What about payment?
B: We don't want online service payments during the initial launch.
A: Which capabilities can wait?
B: We may add AI recommendations in the future.""")
    assert len(doc.scope.requirements) == 1 and doc.scope.future and doc.scope.questions
    assert doc.scope.exclusions and not doc.validation.contradictions


def test_capability_deduplication_keeps_both_quotes_and_other_actions():
    doc = draft("""Students should see their enrolled courses.
Students need a dashboard listing their courses.
Students can enroll in courses.
Students should complete quizzes.""")
    assert len(doc.scope.requirements) == 3
    assert len(doc.scope.requirements[0].evidence) == 2
    assert not any("Demonstrate the stated outcome" in r.acceptance for r in doc.scope.requirements)


@pytest.mark.parametrize("text", ["We want a responsive website.", "We need strong data security.",
    "We need high availability.", "We need accessibility.", "We need scalability.",
    "We need faster performance."])
def test_nonfunctional_requirements(text):
    assert draft(text).scope.requirements[0].kind == "nonfunctional"


def test_registration_is_not_a_conflicting_exclusion():
    doc = draft("""We should keep registration simple because we don't want learners to leave the sign-up form.
We need quizzes. We need payments. We need certificates.
Instructors should have a dashboard showing quiz performance.
We haven't decided the exact quiz retake limit.
We may add AI recommendations in the future.""")
    assert not doc.scope.exclusions and not doc.validation.contradictions
    assert len(doc.scope.future) == len(doc.scope.questions) == 1
    assert doc.scope.requirements[-1].kind == "functional"
    assert len(doc.scope.requirements) == 5


@pytest.mark.parametrize("pair", [
    ("Online payments are excluded from launch.", "Online payments are mandatory for launch."),
    ("Users must log in before viewing courses.", "Visitors should browse courses without logging in.")])
def test_conflicts_require_both_sources(pair):
    doc = draft(" ".join(pair))
    assert len(doc.validation.contradictions) == 1
    assert all(q in doc.validation.contradictions[0] for q in pair)


def test_work_packages_exclude_optional_work_and_reuse_discovery():
    text = "Add appointment booking. Allow booking cancellation. Enable booking approval."
    initial = draft(text)
    later = draft(text + " We may add a mobile app in the future. Add appointment booking.")
    assert len(initial.scope.requirements) == 3
    assert len(initial.estimate.tasks) == 2
    assert initial.estimate.tasks == later.estimate.tasks
    assert "future" in later.proposal.sections["Future phases"][0]
    assert "mobile" not in str(later.proposal.deliverables)


def test_acceptance_checks_are_testable():
    assert "50%" in acceptance("Students can track course progress.")
    assert "approved" in acceptance("Customers search businesses by category and location.")
    assert "delivery" in acceptance("Customers receive booking confirmations.")
    assert "Clarification" in acceptance("A specialized service.")


def test_lms_skips_directory_and_regeneration_is_explicit_and_non_destructive(local, monkeypatch):
    api, calls = local
    mid = create(api, project="Teaching", transcript="Students should browse courses. Add quizzes.")
    path = "/meetings/" + mid
    first = api.post(path + "/process", json={"mode": "offline"}).raise_for_status().json()
    assert not calls and all(not c["sources"] for c in first["document"]["capabilities"])
    assert "learning management" in first["document"]["proposal"]["solution"]
    review(api, mid, "submit", 1).raise_for_status()
    signed = review(api, mid, "approve", 2).raise_for_status().json()
    assert api.post(path + "/regenerate", json={"revision": 2}).status_code == 409
    updated = api.post(path + "/regenerate", json={"revision": 3}).raise_for_status().json()
    assert updated["revision"] == 4 and updated["status"] == "draft"
    assert updated["transcript"] == signed["transcript"] and updated["history"][:-1] == signed["history"]
    assert api.get(path + "/history/3").json() == signed["document"]
    assert api.get(path + "/export/proposal").status_code == 409
    monkeypatch.setattr(offline, "read", lambda _: [])
    assert api.post(path + "/regenerate", json={"revision": 4}).status_code == 422
    assert api.get(path).json() == updated


def test_project_version_evidence_and_followup_pricing(local):
    api, calls = local
    first = create(api, transcript="Add directory search. English is essential.")
    original = api.post(f"/meetings/{first}/process", json={"mode": "offline"}).raise_for_status().json()
    second = create(api, transcript="We would now like both English and Tamil available at launch. Add appointment booking.")
    doc = api.post(f"/meetings/{second}/process", json={"mode": "offline"}).raise_for_status().json()["document"]
    assert [r["source_version"] for r in doc["scope"]["requirements"]] == [1, 2, 2]
    assert doc["changes"]["modified"] == ["R-2"] and doc["changes"]["unchanged"] == ["R-1"]
    assert doc["changes"]["new"] == ["R-3"] and doc["changes"]["details"]
    assert doc["proposal"]["sections"]["Changes for approval"]
    assert api.get(f"/meetings/{first}").json() == original


def test_deferred_baseline_work_stops_costing_without_becoming_a_withdrawal():
    initial = draft("Add calendar search. Add profile photos.")
    revision = draft("Defer R-1 until phase two.", initial)
    assert revision.changes.deferred == ["R-1"] and not revision.changes.removed
    assert all("R-1" not in t.requirements for t in revision.estimate.tasks)
    assert initial.scope.requirements[0].id == "R-1"


def test_pricing_decision_updates_existing_plan_only():
    initial = draft("Offer free and paid membership plans.")
    revision = draft("The Standard plan will cost 10 per month.", initial)
    assert revision.changes.modified == ["R-1"] and not revision.changes.new
    assert offline.evidence_query("Offer free and paid membership plans") == "Create membership plans"
    complex_text = "Offer free and paid membership plans and custom payouts"
    assert offline.evidence_query(complex_text) == complex_text
