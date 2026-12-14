"""Project isolation and legacy SQLite compatibility with the offline HTTP fixture."""
import pytest

import store
from test_meetings import client, create, review
from test_processing_modes import local


def process(api, mid):
    return api.post(f"/meetings/{mid}/process", json={"mode": "offline"})


def rows(mid):
    """Compare private snapshots and working rows, including bytes omitted by the API."""
    with store.connection() as db:
        return (
            tuple(db.execute("SELECT * FROM meetings WHERE id=?", (mid,)).fetchone()),
            [tuple(r) for r in db.execute("SELECT * FROM history WHERE meeting_id=? ORDER BY revision", (mid,))],
        )


@pytest.mark.parametrize("state", ["received", "failed"])
def test_unfinished_predecessor_blocks_only_its_exact_project(local, state):
    api, calls = local
    predecessor = create(api, project="demo_project", transcript="Thanks for joining.")
    if state == "failed":
        assert process(api, predecessor).status_code == 422
    assert api.get(f"/meetings/{predecessor}").json()["status"] == state
    next_id = create(api, project="demo_project", transcript="Add event listings.")
    saved = {mid: rows(mid) for mid in (predecessor, next_id)}
    assert process(api, next_id).status_code == 409
    assert api.get(f"/meetings/{next_id}").json()["mode"] is None
    assert not calls

    other = create(api, project="demo_project_new", transcript="Create membership plans.")
    draft = process(api, other).raise_for_status().json()
    assert draft["version"] == 1 and draft["status"] == "draft"
    assert not draft["previous_requirements"] and not draft["document"]["validation"]["quote_extra"]
    assert calls == ["/evidence/offline"]
    assert all(rows(mid) == source for mid, source in saved.items())


def test_fresh_approval_and_followup_leave_other_projects_and_history_intact(local):
    api, _ = local
    unrelated = create(api, project="market demo", transcript="Add a vendor map.")
    process(api, unrelated).raise_for_status()
    saved = rows(unrelated)
    first = create(api, project="market", transcript="Create membership plans.")
    process(api, first).raise_for_status()
    review(api, first, "submit", 1).raise_for_status()
    approved = review(api, first, "approve", 2).raise_for_status().json()
    signed = rows(first)

    followup = create(api, project="market", transcript="Add a payment gateway.")
    later = process(api, followup).raise_for_status().json()
    assert later["version"] == 2 and later["status"] == "draft"
    assert later["previous_requirements"] == approved["document"]["scope"]["requirements"]
    assert later["document"]["validation"]["quote_extra"] == ["R-2"]
    assert api.get(f"/meetings/{followup}/export/proposal").status_code == 409
    assert rows(first) == signed and rows(unrelated) == saved
    assert api.get(f"/meetings/{first}/history/3").json() == approved["document"]


def test_legacy_two_table_database_is_extended_without_rewriting_history(local, tmp_path, monkeypatch):
    api, _ = local
    mid = create(api, project="Legacy", transcript="  Create membership plans.\n")
    process(api, mid).raise_for_status()
    review(api, mid, "submit", 1).raise_for_status()
    signed = review(api, mid, "approve", 2).raise_for_status().json()
    original, history = rows(mid)

    # Original database predates processing mode and checkpoint tracking.
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "legacy"))
    with store.connection(write=True) as db:
        db.execute("""CREATE TABLE meetings (
            id TEXT PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL,
            transcript TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, stage TEXT, error TEXT,
            revision INTEGER NOT NULL DEFAULT 0, document TEXT, lease TEXT, base_document TEXT,
            UNIQUE(project,version))""")
        db.execute("""CREATE TABLE history (
            meeting_id TEXT REFERENCES meetings(id), revision INTEGER, action TEXT NOT NULL,
            at TEXT NOT NULL, note TEXT NOT NULL, snapshot TEXT,
            PRIMARY KEY(meeting_id,revision))""")
        db.execute("INSERT INTO meetings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", original)
        db.executemany("INSERT INTO history VALUES(?,?,?,?,?,?)", history)

    store.initialize()
    store.initialize()
    prior = api.get(f"/meetings/{mid}").raise_for_status().json()
    assert prior["mode"] is None and all(h["mode"] is None for h in prior["history"])
    assert prior["document"] == signed["document"] and prior["transcript"] == signed["transcript"]
    assert api.get(f"/meetings/{mid}/history/3").json() == signed["document"]
    next_id = create(api, project="Legacy", transcript="Add a category filter.")
    later = process(api, next_id).raise_for_status().json()
    assert later["mode"] == "offline" and later["document"]["validation"]["quote_extra"] == ["R-2"]
    with store.connection() as db:
        assert not db.execute("SELECT * FROM live_checkpoints").fetchall()
        assert db.execute("SELECT count(*) FROM processing_modes").fetchone()[0] == 1
    assert rows(mid) == (original, history)


def test_stale_project_choice_does_not_append_or_replace_a_version(local):
    api, _ = local
    assert api.get("/processing-modes").json()["expected_version"]
    body = dict(project="Market", title="Initial", transcript="Add member search.", expected_version=1)
    saved = api.post("/meetings", json=body).raise_for_status().json()
    assert api.post("/meetings", json=body).status_code == 409
    assert api.post("/meetings", json={**body, "expected_version": True}).status_code == 422
    assert len(api.get("/meetings").json()) == 1
    assert api.get("/meetings/" + saved["id"]).json() == saved


def test_trash_and_restore_preserve_signed_history_and_quotation_rules(local):
    api, _ = local
    mid = create(api, transcript="Build a directory.")
    path = "/meetings/" + mid
    process(api, mid).raise_for_status()
    review(api, mid, "submit", 1).raise_for_status()
    signed = review(api, mid, "approve", 2).raise_for_status().json()
    original = rows(mid)
    assert api.get("/processing-modes").json()["trash"]
    assert api.post(path + "/delete", json={"revision": 1}).status_code == 409
    body = {"revision": 3}
    deleted = api.post(path + "/delete", json=body).raise_for_status().json()
    assert deleted["deleted_at"] and deleted["status"] == "approved"
    assert api.get("/meetings").json() == []
    assert api.get("/meetings?include_deleted=true").json() == [deleted]
    for suffix in ("", "/export/proposal", "/history/3"):
        assert api.get(path + suffix).status_code == 404
    assert process(api, mid).status_code == 404
    assert review(api, mid, "edit", 3, document=signed["document"]).status_code == 404
    assert rows(mid) == original
    later = create(api, transcript="Add a CRM integration.", expected_version=2)
    draft = process(api, later).raise_for_status().json()
    assert draft["document"]["changes"]["unchanged"] == ["R-1"]
    assert draft["document"]["validation"]["quote_extra"] == ["R-2"]
    assert api.post(path + "/restore", json=body).raise_for_status().json()["deleted_at"] is None
    assert api.get(path).json() == signed and rows(mid) == original
    assert api.post(path + "/restore", json=body).status_code == 409


def test_incomplete_deleted_meeting_and_processing_lease_cannot_be_bypassed(local):
    api, calls = local
    mid = create(api, transcript="Add contact details.")
    later = create(api, transcript="Add bookings.")
    path = "/meetings/" + mid
    body = {"revision": 0}
    api.post(path + "/delete", json=body).raise_for_status()
    response = process(api, later)
    assert response.status_code == 409 and "Restore" in response.json()["detail"]
    assert not calls
    api.post(path + "/restore", json=body).raise_for_status()
    *_, lease = store.begin(mid, "offline")
    assert api.post(path + "/delete", json=body).status_code == 409
    assert store.finish(mid, lease, "failed", error="Fixture")
    process(api, mid).raise_for_status()
    process(api, later).raise_for_status()


def test_large_offline_baseline_does_not_invoke_a_smaller_live_contract(local):
    api, _ = local
    first = create(api, transcript="\n".join(f"Add filter {i}." for i in range(39)))
    process(api, first).raise_for_status()
    second = create(api, transcript="Add member search. Add map search.")
    draft = process(api, second).raise_for_status().json()
    assert len(draft["document"]["scope"]["requirements"]) == 41
    assert "4–10 person-hours for this meeting's additions" in draft["document"]["proposal"]["timeline_assumptions"]
    assert not draft["document"]["validation"]["quote_extra"]
    third = create(api, transcript="Add partner search.")
    assert api.post(f"/meetings/{third}/process", json={"mode": "live"}).status_code == 409
    assert process(api, third).raise_for_status().json()["document"]["changes"]["new"] == ["R-42"]
