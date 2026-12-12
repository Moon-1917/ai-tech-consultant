"""SQLite owns source state. Article and chunk updates commit atomically."""
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path


def now() -> str:
    return datetime.now(UTC).isoformat()


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def database() -> Path:
    return Path(os.getenv("DATA_DIR", "data")) / "knowledge.sqlite3"


@contextmanager
def connect():
    db = sqlite3.connect(database(), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize():
    database().parent.mkdir(exist_ok=True, parents=True)
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS articles(
            url TEXT PRIMARY KEY, source TEXT NOT NULL DEFAULT 'web', title TEXT NOT NULL DEFAULT '',
            category TEXT DEFAULT '', folder TEXT DEFAULT '', lastmod TEXT, hash TEXT,
            active INTEGER DEFAULT 1, state TEXT DEFAULT 'queued', attempts INTEGER DEFAULT 0,
            error TEXT, checked TEXT, ingested TEXT);
        CREATE TABLE IF NOT EXISTS chunks(
            id TEXT PRIMARY KEY, url TEXT REFERENCES articles(url), text TEXT NOT NULL,
            images TEXT NOT NULL DEFAULT '[]');
        CREATE INDEX IF NOT EXISTS chunks_url ON chunks(url);
        CREATE TABLE IF NOT EXISTS images(
            url TEXT, article TEXT REFERENCES articles(url), context TEXT, hash TEXT,
            description TEXT, state TEXT, checked TEXT, PRIMARY KEY(article,url));
        CREATE TABLE IF NOT EXISTS runs(
            id INTEGER PRIMARY KEY, started TEXT, finished TEXT, state TEXT, total INTEGER DEFAULT 0,
            processed INTEGER DEFAULT 0, removed INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, error TEXT);
        CREATE TABLE IF NOT EXISTS escalations(
            id INTEGER PRIMARY KEY, question TEXT NOT NULL, evidence TEXT NOT NULL,
            reason TEXT NOT NULL, status TEXT DEFAULT 'open', answer TEXT DEFAULT '',
            version INTEGER DEFAULT 0, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS approvals(
            case_id INTEGER REFERENCES escalations(id), version INTEGER, question TEXT,
            answer TEXT, approved_at TEXT, PRIMARY KEY(case_id,version));
        CREATE TABLE IF NOT EXISTS corpus(version INTEGER NOT NULL);
        INSERT INTO corpus SELECT 0 WHERE NOT EXISTS(SELECT 1 FROM corpus);
        """)


def one(sql: str, args=()):
    with connect() as db:
        row = db.execute(sql, args).fetchone()
        return dict(row) if row else None


def many(sql: str, args=()):
    with connect() as db:
        return [dict(r) for r in db.execute(sql, args)]


def record_issue(question, evidence, reason):
    data = json.dumps(evidence)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT id FROM escalations WHERE question=? AND evidence=? AND reason=? AND status IN ('open','draft')",
            (question, data, reason),
        ).fetchone()
        if existing:
            return existing["id"]
        return db.execute(
            "INSERT INTO escalations(question,evidence,reason,created) VALUES(?,?,?,?)",
            (question, data, reason, now()),
        ).lastrowid


def replace_chunks(db, url, sections):
    db.execute("DELETE FROM chunks WHERE url=?", (url,))
    for i, (text, images) in enumerate(sections):
        db.execute("INSERT INTO chunks VALUES(?,?,?,?)",
                   (digest(f"{url}|{i}|{text}"), url, text, json.dumps(images)))
    db.execute("UPDATE corpus SET version=version+1")


def resolve(case_id: int, answer: str, approved: bool):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        case = db.execute("SELECT * FROM escalations WHERE id=?", (case_id,)).fetchone()
        if not case:
            raise KeyError(case_id)
        version = case["version"]
        status = "approved" if approved else "draft"
        if case["status"] == status and case["answer"] == answer:
            return {"id": case_id, "status": status, "version": version}
        if approved:
            version += 1
            db.execute("INSERT INTO approvals VALUES(?,?,?,?,?)",
                       (case_id, version, case["question"], answer, now()))
            base = os.getenv("KNOWLEDGE_PUBLIC_URL", "http://localhost:8001").rstrip("/")
            # Cite an immutable approval, including after a subsequent edit.
            url = f"{base}/escalations/{case_id}/versions/{version}"
            db.execute("UPDATE articles SET active=0 WHERE source=?",(f"expert:{case_id}",))
            db.execute("INSERT INTO articles(url,source,title,state,checked,ingested) VALUES(?,?,?,'ready',?,?)",
                       (url, f"expert:{case_id}", case["question"], now(), now()))
            replace_chunks(db, url, [(case["question"] + "\n" + answer, [])])
        db.execute("UPDATE escalations SET answer=?,status=?,version=? WHERE id=?",
                   (answer, status, version, case_id))
        return {"id": case_id, "status": status, "version": version}

