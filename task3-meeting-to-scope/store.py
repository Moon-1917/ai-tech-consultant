"""SQLite project versions and optimistic, audited human reviews."""
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException

from models import Capability, Document, Intake, ProcessingMode, Review
from workflow import compare, validate_plan, WorkflowError, required_quotes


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
        # Existing histories stay immutable. Old runs have unknown provenance.
        db.execute("""CREATE TABLE IF NOT EXISTS processing_modes (
          meeting_id TEXT REFERENCES meetings(id), revision INTEGER NOT NULL,
          mode TEXT NOT NULL CHECK (mode IN ('offline','live')),
          PRIMARY KEY(meeting_id, revision))""")
        db.execute("""CREATE TABLE IF NOT EXISTS live_checkpoints (
          meeting_id TEXT REFERENCES meetings(id), signature TEXT NOT NULL,
          value TEXT NOT NULL, PRIMARY KEY(meeting_id, signature))""")
        # Keep visibility separate from the signed version and its revision history.
        db.execute("""CREATE TABLE IF NOT EXISTS meeting_trash (
          meeting_id TEXT PRIMARY KEY REFERENCES meetings(id), deleted_at TEXT NOT NULL)""")


class Checkpoints:
    """Private, validated handoffs for a live retry. Never cache raw model responses."""
    def __init__(self, mid, lease):
        self.mid, self.lease = mid, lease

    def get(self, signature):
        with connection() as db:
            row = db.execute("SELECT value FROM live_checkpoints WHERE meeting_id=? AND signature=?",
                             (self.mid, signature)).fetchone()
            return row[0] if row else None

    def put(self, signature, value):
        with connection(write=True) as db:
            if require(db, self.mid)["lease"] != self.lease:
                raise HTTPException(409, "A newer processing attempt owns this meeting")
            db.execute("INSERT OR REPLACE INTO live_checkpoints VALUES(?,?,?)",
                       (self.mid, signature, value))


def require(db, mid, *, include_deleted=False):
    row = db.execute("""SELECT meetings.*, deleted_at FROM meetings
                        LEFT JOIN meeting_trash ON meeting_id=id WHERE id=?""", (mid,)).fetchone()
    if not row or (row["deleted_at"] and not include_deleted):
        raise HTTPException(404, "Meeting not found")
    return row


SUMMARY = "id, project, title, version, revision, status, stage, error, created_at, updated_at"
MODE = """(SELECT mode FROM processing_modes WHERE meeting_id=meetings.id
           ORDER BY revision DESC LIMIT 1) AS mode"""


SUMMARY_QUERY = f"""SELECT {SUMMARY}, {MODE}, deleted_at FROM meetings
                    LEFT JOIN meeting_trash ON meeting_id=id"""


def list_meetings(include_deleted=False):
    with connection() as db:
        active = "" if include_deleted else " WHERE deleted_at IS NULL"
        return [dict(row) for row in db.execute(SUMMARY_QUERY + active + " ORDER BY created_at DESC")]


def set_deleted(mid, revision, *, deleted):
    with connection(write=True) as db:
        row = require(db, mid, include_deleted=True)
        if row["revision"] != revision or bool(row["deleted_at"]) == deleted:
            raise HTTPException(409, "This meeting changed. Refresh the list before continuing.")
        if row["status"] == "processing":
            raise HTTPException(409, "Wait for processing to finish before deleting a meeting.")
        if deleted:
            db.execute("INSERT INTO meeting_trash VALUES(?,?)", (mid, now()))
        else:
            db.execute("DELETE FROM meeting_trash WHERE meeting_id=?", (mid,))
        return dict(db.execute(SUMMARY_QUERY + " WHERE id=?", (mid,)).fetchone())


def detail(mid):
    with connection() as db:
        row = require(db, mid)
        item = {key: row[key] for key in SUMMARY.split(", ")}
        item["mode"] = db.execute(f"SELECT {MODE} FROM meetings WHERE id=?", (mid,)).fetchone()[0]
        item["transcript"] = row["transcript"]
        item["document"] = json.loads(row["document"]) if row["document"] else None
        item["previous_requirements"] = (json.loads(row["base_document"])["scope"]["requirements"]
                                         if row["base_document"] else [])
        item["history"] = [dict(h) for h in db.execute(
            """SELECT revision,action,at,note,
              (SELECT mode FROM processing_modes p WHERE p.meeting_id=h.meeting_id
               AND p.revision<=h.revision ORDER BY p.revision DESC LIMIT 1) AS mode
              FROM history h WHERE meeting_id=? ORDER BY revision""", (mid,))]
        return item


def snapshot(mid, revision):
    with connection() as db:
        require(db, mid)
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
        if data.expected_version is not None and data.expected_version != version:
            raise HTTPException(409, "The project's meeting list changed. Refresh and check the next version.")
        db.execute("""INSERT INTO meetings(id,project,title,transcript,version,status,created_at,updated_at)
                      VALUES(?,?,?,?,?,'received',?,?)""",
                   (mid, data.project, data.title, data.transcript, version, at, at))
        db.execute("INSERT INTO history VALUES(?,0,'received',?,'',NULL)", (mid, at))
    return detail(mid)


def approved_baseline(db, row):
    # Editing returns a meeting to draft. An earlier sign-off remains binding.
    approved = db.execute("""SELECT h.snapshot FROM meetings m
                          JOIN history h ON h.meeting_id=m.id
                          WHERE m.project=? AND m.version<? AND h.action='approve'
                          AND h.snapshot IS NOT NULL
                          ORDER BY m.version DESC, h.revision DESC LIMIT 1""",
                          (row["project"], row["version"])).fetchone()
    return Document.model_validate_json(approved["snapshot"]) if approved else None


def project_inputs(db, row):
    """Resolve the exact project predecessor, separately from the signed baseline."""
    prior = row["version"] - 1
    if not prior:
        return None, None
    previous = db.execute("""SELECT meetings.*, deleted_at FROM meetings
                           LEFT JOIN meeting_trash ON meeting_id=id WHERE project=? AND version=?""",
                          (row["project"], prior)).fetchone()
    if previous is None:
        raise HTTPException(409, f"Missing version {prior} in this project. Check project history.")
    if previous["status"] not in {"draft", "review", "approved", "rejected"} or not previous["document"]:
        if previous["deleted_at"]:
            raise HTTPException(409, f"Restore and process the preceding meeting (version {prior}) first.")
        raise HTTPException(409, f"Process the preceding meeting in this project first (version {prior}).")
    return previous["document"], approved_baseline(db, row)


def regeneration_inputs(db, mid, revision):
    row = require(db, mid)
    if row["revision"] != revision or row["status"] not in {"draft", "review", "approved", "rejected"}:
        raise HTTPException(409, "Regeneration requires the current completed revision. Refresh this meeting.")
    snapshot = db.execute("SELECT snapshot FROM history WHERE meeting_id=? AND revision=?",
                          (mid, revision)).fetchone()
    if not row["document"] or not snapshot or snapshot[0] != row["document"]:
        raise HTTPException(409, "The current revision has no matching archived document.")
    return row["transcript"], row["version"], *project_inputs(db, row)


def save_regeneration(mid, revision, inputs, document):
    # Perform all I/O before this short transaction. Recheck both the target and
    # its sources so a concurrent edit, approval or deletion wins over stale work.
    with connection(write=True) as db:
        if regeneration_inputs(db, mid, revision) != inputs:
            raise HTTPException(409, "Project history changed. Check the preceding scope and retry.")
        value, at, rev = document.model_dump_json(), now(), revision + 1
        db.execute("""UPDATE meetings SET status='draft',document=?,revision=?,updated_at=?,
                      base_document=?,error=NULL,stage=NULL,lease=NULL WHERE id=?""",
                   (value, rev, at, inputs[2], mid))
        db.execute("INSERT INTO history VALUES(?,?,'regenerate',?,?,?)",
                   (mid, rev, at, f"Offline draft regenerated from revision {revision}.", value))
        db.execute("INSERT INTO processing_modes VALUES(?,?,'offline')", (mid, rev))
    return detail(mid)


def begin(mid, mode: ProcessingMode = "live"):
    with connection(write=True) as db:
        row = require(db, mid)
        stale = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
        retry = row["status"] == "processing" and row["updated_at"] < stale
        if row["status"] not in ("received", "blocked", "failed") and not retry:
            raise HTTPException(409, "Meeting is running or already has a draft")
        base, approved = project_inputs(db, row)
        baseline = Document.model_validate_json(base) if base else None
        if mode == "live" and baseline and len(baseline.scope.requirements) > 40:
            raise HTTPException(409, "This baseline exceeds 40 requirements. Use Offline demonstration to preserve it.")
        lease = uuid.uuid4().hex
        db.execute("INSERT OR REPLACE INTO processing_modes VALUES(?,?,?)",
                   (mid, row["revision"] + 1, mode))
        db.execute("""UPDATE meetings SET status='processing',stage='Starting',lease=?,updated_at=?,
                      base_document=?,error=NULL WHERE id=?""", (lease, now(), base, mid))
        return row["transcript"], baseline, approved, row["version"], lease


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
        if document:
            db.execute("DELETE FROM live_checkpoints WHERE meeting_id=?", (mid,))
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
            if (len(revised.scope.requirements) > max(40, len(document.scope.requirements))
                    or len(revised.estimate.tasks) > max(120, len(document.estimate.tasks))):
                raise HTTPException(422, "Add large scope expansions in a follow-up meeting.")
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
                original_flags = set(document.validation.quote_extra)
                retained = {r.id for r in revised.scope.requirements}
                if not (original_flags & retained) <= set(revised.validation.quote_extra):
                    raise WorkflowError("A separate quote cannot be cleared by editing the draft")
            except WorkflowError as exc:
                raise HTTPException(422, str(exc)) from exc
            document = revised
        elif change.document is not None:
            raise HTTPException(422, "Use Edit to change document contents")
        if change.action != "reject":
            missing = set(required_quotes(document.scope, approved_baseline(db, row))) - set(document.validation.quote_extra)
            if missing:
                raise HTTPException(422, "Mark changed work for separate quotation before approval: "
                                    + ", ".join(sorted(missing)))
        rev, at, value = row["revision"] + 1, now(), document.model_dump_json()
        db.execute("UPDATE meetings SET revision=?,updated_at=?,document=?,status=? WHERE id=?",
                   (rev, at, value, target, mid))
        db.execute("INSERT INTO history VALUES(?,?,?,?,?,?)", (mid, rev, change.action, at, change.note, value))
    return detail(mid)
