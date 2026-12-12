"""SQLite project versions and optimistic, audited human reviews."""
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException

from models import Capability, Document, Intake, Review
from workflow import compare, validate_plan, WorkflowError


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connection(write=False):
    path = Path(os.environ.get("DATA_DIR", "./data"))
    path.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path / "meetings.sqlite3", timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize():
    with connection(write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS meetings (
          id TEXT PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL,
          transcript TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL, stage TEXT, error TEXT,
          revision INTEGER NOT NULL DEFAULT 0, document TEXT, lease TEXT, base_document TEXT,
          UNIQUE(project, version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS history (
          meeting_id TEXT REFERENCES meetings(id), revision INTEGER, action TEXT NOT NULL,
          at TEXT NOT NULL, note TEXT NOT NULL, snapshot TEXT,
          PRIMARY KEY(meeting_id, revision))""")


def require(db, mid):
    row = db.execute("SELECT * FROM meetings WHERE id=?", (mid,)).fetchone()
    if not row:
        raise HTTPException(404, "Meeting not found")
    return row


SUMMARY = "id, project, title, version, revision, status, stage, error, created_at, updated_at"


def list_meetings():
    with connection() as db:
        return [dict(row) for row in db.execute(f"SELECT {SUMMARY} FROM meetings ORDER BY created_at DESC")]


def detail(mid):
    with connection() as db:
        row = require(db, mid)
        item = {key: row[key] for key in SUMMARY.split(", ")}
        item["transcript"] = row["transcript"]
        item["document"] = json.loads(row["document"]) if row["document"] else None
        item["previous_requirements"] = (json.loads(row["base_document"])["scope"]["requirements"]
                                         if row["base_document"] else [])
        item["history"] = [dict(h) for h in db.execute(
            "SELECT revision,action,at,note FROM history WHERE meeting_id=? ORDER BY revision", (mid,))]
        return item


def snapshot(mid, revision):
    with connection() as db:
        row = db.execute("SELECT snapshot FROM history WHERE meeting_id=? AND revision=?",
                         (mid, revision)).fetchone()
        if not row or not row["snapshot"]:
            raise HTTPException(404, "No document at that revision")
        return json.loads(row["snapshot"])


def create(data: Intake):
    mid, at = uuid.uuid4().hex, now()
    with connection(write=True) as db:
        version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM meetings WHERE project=?",
                             (data.project,)).fetchone()[0]
        db.execute("""INSERT INTO meetings(id,project,title,transcript,version,status,created_at,updated_at)
                      VALUES(?,?,?,?,?,'received',?,?)""",
                   (mid, data.project, data.title, data.transcript, version, at, at))
        db.execute("INSERT INTO history VALUES(?,0,'received',?,'',NULL)", (mid, at))
    return detail(mid)


def begin(mid):
    with connection(write=True) as db:
        row = require(db, mid)
        stale = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
        retry = row["status"] == "processing" and row["updated_at"] < stale
        if row["status"] not in ("received", "blocked", "failed") and not retry:
            raise HTTPException(409, "Meeting is running or already has a draft")
        previous = db.execute("""SELECT * FROM meetings WHERE project=? AND version=?
                              """, (row["project"], row["version"] - 1)).fetchone()
        if previous and not previous["document"]:
            raise HTTPException(409, "Process the preceding meeting in this project first")
        # Editing returns a meeting to draft. The previous sign-off still defines
        # agreed work until a newer project version or revision is approved.
        approved = db.execute("""SELECT h.snapshot AS document FROM meetings m
                              JOIN history h ON h.meeting_id=m.id
                              WHERE m.project=? AND m.version<? AND h.action='approve'
                              AND h.snapshot IS NOT NULL
                              ORDER BY m.version DESC, h.revision DESC LIMIT 1""",
                              (row["project"], row["version"])).fetchone()
        base = previous["document"] if previous else None
        lease = uuid.uuid4().hex
        db.execute("""UPDATE meetings SET status='processing',stage='Starting',lease=?,updated_at=?,
                      base_document=?,error=NULL WHERE id=?""", (lease, now(), base, mid))
        return (row["transcript"], Document.model_validate_json(base) if base else None,
                Document.model_validate_json(approved["document"]) if approved else None, lease)


def progress(mid, lease, label):
    with connection(write=True) as db:
        changed = db.execute("UPDATE meetings SET stage=?,updated_at=? WHERE id=? AND lease=?",
                             (label, now(), mid, lease)).rowcount
        if not changed:
            raise HTTPException(409, "A newer processing attempt owns this meeting")


def finish(mid, lease, status, document=None, error=None):
    with connection(write=True) as db:
        row = require(db, mid)
        if lease != row["lease"]:
            return False
        rev, at = row["revision"] + 1, now()
        value = document.model_dump_json() if document else None
        stage = row["stage"] if status in ("blocked", "failed") else None
        note = f"{stage}: {error}" if stage and error else error or ""
        db.execute("""UPDATE meetings SET status=?,document=?,error=?,revision=?,updated_at=?,
                   stage=?,lease=NULL WHERE id=?""", (status, value, error, rev, at, stage, mid))
        db.execute("INSERT INTO history VALUES(?,?,?,?,?,?)", (mid, rev, status, at, note, value))
        return True


def review(mid, change: Review):
    with connection(write=True) as db:
        row = require(db, mid)
        if row["revision"] != change.revision:
            raise HTTPException(409, "This meeting changed. Refresh before reviewing.")
        status = row["status"]
        transitions = {"submit": ({"draft"}, "review"), "approve": ({"review"}, "approved"),
                       "reject": ({"review"}, "rejected"),
                       "edit": ({"draft", "rejected", "approved", "review"}, "draft")}
        allowed, target = transitions[change.action]
        if status not in allowed:
            raise HTTPException(409, f"Cannot {change.action} a meeting in {status}")
        document = Document.model_validate_json(row["document"])
        if change.action == "edit":
            revised = change.document
            if not revised:
                raise HTTPException(422, "An edit requires the complete revised document")
            if revised.capabilities != document.capabilities:
                raise HTTPException(422, "Retrieved evidence cannot be edited")
            # Preserve citations only for the requirement that was actually checked.
            original = {r.id: r for r in document.scope.requirements}
            capabilities = {c.requirement_id: c for c in document.capabilities}
            revised.capabilities = [
                capabilities[r.id] if original.get(r.id) == r else Capability(
                    requirement_id=r.id, status="escalated",
                    answer="A reviewer changed this requirement. Product fit needs verification.",
                    sources=[])
                for r in revised.scope.requirements]
            base = Document.model_validate_json(row["base_document"]) if row["base_document"] else None
            try:
                revised.changes = compare(revised.scope, base.scope if base else None, row["transcript"])
                validate_plan(revised.scope, revised.capabilities, revised.estimate, revised.validation)
            except WorkflowError as exc:
                raise HTTPException(422, str(exc)) from exc
            document = revised
        elif change.document is not None:
            raise HTTPException(422, "Use Edit to change document contents")
        rev, at, value = row["revision"] + 1, now(), document.model_dump_json()
        db.execute("UPDATE meetings SET revision=?,updated_at=?,document=?,status=? WHERE id=?",
                   (rev, at, value, target, mid))
        db.execute("INSERT INTO history VALUES(?,?,?,?,?,?)", (mid, rev, change.action, at, change.note, value))
    return detail(mid)
