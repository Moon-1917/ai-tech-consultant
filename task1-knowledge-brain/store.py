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
        CREATE TABLE IF NOT EXISTS article_fetch(
            url TEXT PRIMARY KEY REFERENCES articles(url), citation_url TEXT NOT NULL,
            misses INTEGER NOT NULL DEFAULT 0, lastmod TEXT, checked TEXT);
        CREATE TABLE IF NOT EXISTS visual_evidence(
            article TEXT NOT NULL REFERENCES articles(url), url TEXT NOT NULL, article_id TEXT NOT NULL,
            state TEXT NOT NULL, model TEXT NOT NULL, checked TEXT NOT NULL, hash TEXT,
            context TEXT, details TEXT, error TEXT, elapsed_ms INTEGER,
            PRIMARY KEY(article,url));
        CREATE TABLE IF NOT EXISTS issue_diagnostics(
            case_id INTEGER PRIMARY KEY REFERENCES escalations(id), code TEXT NOT NULL, checked TEXT NOT NULL);
        INSERT INTO corpus SELECT 0 WHERE NOT EXISTS(SELECT 1 FROM corpus);
        """)


def one(sql: str, args=()):
    with connect() as db:
        row = db.execute(sql, args).fetchone()
        return dict(row) if row else None


def many(sql: str, args=()):
    with connect() as db:
        return [dict(r) for r in db.execute(sql, args)]


def question_key(question: str) -> str:
    # Keep punctuation, numbers and word order. Different products, limits and
    # settings can be just one token apart.
    return " ".join(question.split()).casefold()


def record_issue(question: str, evidence: list[dict], reason: str) -> int:
    key = question_key(question)
    with connect() as db:
        # Serialize lookup and insertion so parallel requests cannot create two
        # cases. Keep the original evidence, wording and any draft intact.
        db.execute("BEGIN IMMEDIATE")
        unresolved = db.execute(
            """SELECT id,question FROM escalations WHERE status IN ('open','draft')
               ORDER BY status='draft' DESC, id DESC"""
        )
        for case in unresolved:
            if question_key(case["question"]) == key:
                return case["id"]
        return db.execute(
            "INSERT INTO escalations(question,evidence,reason,created) VALUES(?,?,?,?)",
            (question, json.dumps(evidence), reason, now()),
        ).lastrowid


def approved_answer(question: str) -> dict | None:
    """Reuse a verbatim human decision only when current approvals agree."""
    matches = many(
        """SELECT p.answer, a.title, a.url
           FROM escalations e JOIN approvals p ON p.case_id=e.id AND p.version=e.version
           JOIN articles a ON a.source='expert:' || e.id AND a.active=1
           WHERE e.status='approved' AND p.question=?
           ORDER BY p.approved_at DESC""", (question,)
    )
    if len({row["answer"] for row in matches}) == 1:
        return matches[0]
    return None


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

