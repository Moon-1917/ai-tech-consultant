"""Local meeting logic on synthetic inputs. No provider or network calls."""
from pathlib import Path

import pytest

import offline
from models import Capability, Document, Estimate, Scope, Source
from workflow import compare, validate_plan


def draft(transcript, previous=None, agreed=None, cited=()):
    before = previous.scope if previous else None
    scope = offline.reconcile(offline.read(transcript), before)
    changes = compare(scope, before, transcript)
    capabilities = [
        Capability(requirement_id=r.id, status="answered" if r.id in cited else "escalated",
                   answer="Fixture evidence" if r.id in cited else "Unverified",
                   sources=[Source(url="https://example.invalid/fixture", title="Fixture")] if r.id in cited else [])
        for r in scope.requirements
    ]
    estimate = offline.estimate(scope, capabilities, previous)
    checks = offline.validate(scope, capabilities, estimate, changes, agreed)
    validate_plan(scope, capabilities, estimate, checks)
    return Document(scope=scope, capabilities=capabilities, changes=changes, estimate=estimate,
                    validation=checks, proposal=offline.proposal(scope, estimate, checks))


def test_discovery_separates_real_requests_from_questions_limits_and_exclusions():
    text = """[10:20] Owner: Our goal is to help residents discover local shops.
    Requirements:
    - Free and paid membership plans
    - The directory must meet WCAG requirements.
    Budget: To be confirmed.
    Client: Don't add recurring payments yet. Maybe a mobile app later.
    Consultant: Who will approve shop profiles?"""
    value = draft(text, cited={"R-1"})
    assert len(value.scope.requirements) == 2
    assert all(r.quote in text for r in value.scope.requirements)
    assert value.scope.requirements[1].kind == "nonfunctional"
    assert value.scope.objectives == ["Our goal is to help residents discover local shops."]
    assert value.scope.exclusions == ["Don't add recurring payments yet."]
    assert len(value.scope.questions) == 2
    assert value.scope.constraints == ["Budget: To be confirmed."]
    assert value.validation.quote_extra == []
    assert "Offline" in value.proposal.business_summary
    a, b, c = value.estimate.tasks
    assert a.approach == "configuration" and a.requirements == ["R-1"]
    assert b.approach == "discovery" and c.approach == "custom" and c.dependencies == [b.id]
    assert "conditional" in c.description.lower()
    assert not value.capabilities[1].sources
    assert value == draft(text, cited={"R-1"})


def test_additive_followup_retains_prior_scope_and_exact_estimates():
    first = draft("We need member profiles. Add a search page.")
    snapshot = first.model_dump_json()
    second = draft("We need member profiles. Also add a CRM integration.", first, first)
    assert first.model_dump_json() == snapshot
    assert second.scope.requirements[:2] == first.scope.requirements
    assert second.estimate.tasks[:4] == first.estimate.tasks
    assert second.changes.unchanged == ["R-1", "R-2"]
    assert second.changes.new == second.validation.quote_extra == ["R-3"]
    assert "16–36 person-hours" in second.proposal.timeline_assumptions
    assert "separate quote" in second.proposal.timeline_assumptions
    assert second.proposal != first.proposal
    third = draft("Add vendor ratings.", second, first)
    assert third.changes.new == ["R-4"]
    assert third.validation.quote_extra == ["R-3", "R-4"]


def test_coordinated_requests_do_not_convert_optional_or_declined_work_into_commitments():
    text = ("The client does not want a mobile application. The owner doesn't need a loyalty scheme. "
            "We need a searchable directory and add a premium tier. "
            "If approved, add multilingual listings. Optional SMS alerts would be nice.")
    result = draft(text)
    assert [r.description for r in result.scope.requirements] == ["a searchable directory", "add a premium tier"]
    assert all(r.quote in text for r in result.scope.requirements)
    assert len(result.scope.exclusions) == len(result.scope.questions) == 2


def test_imported_plan_with_a_shared_task_and_nonsequential_ids():
    prior = draft("Build a listings page. We need a bookings page.")
    task = prior.estimate.tasks[0]
    task.id = "T-29"
    task.requirements = ["R-1", "R-2"]
    prior.estimate.tasks = [task]
    revised = draft("Add CSV import.", prior, prior)
    assert revised.estimate.tasks[0] == task
    assert [item.id for item in revised.estimate.tasks] == ["T-29", "T-30", "T-31"]
    assert revised.estimate.tasks[-1].dependencies == ["T-30"]


def test_ambiguous_change_or_negative_instruction_never_removes_prior_work():
    first = draft("Add member category filter. Add shop category filter.")
    second = draft("Change the category filter to accept two categories. Don't remove R-2.", first, first)
    assert second.scope.requirements == first.scope.requirements
    assert second.changes.removed == second.changes.modified == second.validation.quote_extra == []
    assert second.scope.questions and "Confirm" in second.scope.questions[0]


def test_identified_change_and_withdrawal_need_transcript_evidence():
    prior = draft("Add a checkout button. Add an account page.")
    revised = draft("Change R-1 to allow guest payments. Remove R-2. Include email receipts.", prior, prior)
    assert revised.changes.modified == ["R-1"]
    assert revised.changes.removed == ["R-2"]
    assert revised.changes.new == ["R-3"]
    assert revised.validation.quote_extra == ["R-1", "R-3"]
    assert revised.scope.removals[0].quote == "Remove R-2."
    assert all("R-2" not in t.requirements for t in revised.estimate.tasks)
    assert len(prior.scope.requirements) == 2


def test_bundled_examples_record_station_change_and_newly_requested_sponsorship():
    fixtures = Path(__file__).resolve().parents[1] / "fixtures"
    prior = draft((fixtures / "01-market-discovery.txt").read_text(encoding="utf-8"))
    revised = draft((fixtures / "02-market-followup.txt").read_text(encoding="utf-8"), prior, prior)
    changed, = revised.changes.modified
    new, = revised.changes.new
    lookup = {r.id:r for r in revised.scope.requirements}
    assert "two stations" in lookup[changed].description
    assert "either station" in lookup[changed].acceptance
    assert "sponsor banners" in lookup[new].description
    assert set(revised.validation.quote_extra) == {new, changed}
    assert revised.validation.contradictions


@pytest.mark.parametrize("text", ["Thanks for joining.", "Maybe a payment gateway?", "No payments.",
                                  "Remove R-1.", "Add " + "x" * 3000,
                                  "\n".join(f"Add feature {n}." for n in range(41))])
def test_unsafe_empty_or_overfull_scope_stops_for_review(text):
    with pytest.raises(ValueError) as exc:
        offline.reconcile(offline.read(text), None)
    assert text not in str(exc.value)


def test_offline_followup_can_add_to_full_scope_without_relaxing_live_validation():
    first = draft("\n".join(f"Add feature {n}." for n in range(39)))
    second = draft("\n".join(f"Add report {n}." for n in range(30)), first, first)
    assert second.scope.requirements[:39] == first.scope.requirements
    assert second.estimate.tasks[:78] == first.estimate.tasks
    assert len(second.estimate.tasks) == 138
    assert len(second.changes.new) == len(second.validation.quote_extra) == 30
    assert Document.model_validate_json(second.model_dump_json()) == second
    with pytest.raises(ValueError):
        Scope.model_validate(second.scope.model_dump())
    with pytest.raises(ValueError):
        Estimate.model_validate(second.estimate.model_dump())


def test_assumptions_clarifications_and_spoken_recaps_do_not_become_paid_tasks():
    result = draft("""Assumptions:
    - The owner supplies sample records.
    Client: Add member search.
    Consultant: Let me summarize what we need. Users should be able to search for members.
    Client: We need to confirm whether to enable ratings.
    Client: We assume test access will be available.""")
    assert [r.description for r in result.scope.requirements] == ["Add member search"]
    assert len(result.scope.assumptions) == 2
    assert set(result.scope.assumptions) <= set(result.proposal.commercial_assumptions)
    assert any("ratings" in q for q in result.scope.questions)
