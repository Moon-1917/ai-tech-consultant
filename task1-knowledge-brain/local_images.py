"""Run a bounded, explicit local screenshot batch, independently of the web process."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

from filelock import FileLock, Timeout
import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawler import MAX_IMAGE, Network, SITEMAP, SourceError, article_identity
from store import connect, database, digest, initialize, now, one
from vision_provider import Visual, VisionFailure, analyze


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    article: str
    url: str
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    reviewed: dict[str, list[str]] | None = None
    verified_caption: str = Field(default="",max_length=220)


def image_mime(data):
    if len(data) > MAX_IMAGE or len(data) < 30:
        raise VisionFailure("INVALID_IMAGE_SIZE")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    raise VisionFailure("INVALID_IMAGE_BYTES")


# Joining the live inventory prevents deleted or changed images resurfacing from the cache.
VISUAL_JOIN = """LEFT JOIN visual_evidence v ON v.article=i.article AND v.url=i.url
    AND v.context IS i.context AND (i.hash IS NULL OR i.hash=v.hash)
    AND i.state NOT IN ('restricted','unsupported')"""


def visual_id(row):
    return "image:" + digest(row["article"] + "|" + row["url"] + "|" + row["hash"] + "|" + row["details"])


def visual_rows(db):
    """Only checked labels from the same pixels enter retrieval, never free-form captions."""
    for row in db.execute(f"""SELECT v.*, a.title, COALESCE(f.citation_url,a.url) citation
        FROM images i JOIN articles a ON a.url=i.article {VISUAL_JOIN}
        LEFT JOIN article_fetch f ON f.url=a.url WHERE a.active=1 AND v.state='ready'"""):
        data = json.loads(row["details"])
        yield {"id":visual_id(row), "url":row["citation"], "title":row["title"],
               "text":data["description"], "images":[row["url"]], "kind":"image",
               "model":row["model"], "labels":sum((data[k] for k in LABELS), []),
               "categories":[k for k in LABELS if data[k]]}


def inventory():
    with connect() as db:
        rows = list(db.execute(f"""SELECT CASE
            WHEN i.state='ready' THEN 'ready' WHEN i.state IN ('restricted','unsupported') THEN i.state
            WHEN v.state IS NOT NULL THEN v.state WHEN i.state LIKE 'failed%' THEN 'failed'
            ELSE i.state END s, count(*) n
            FROM images i JOIN articles a ON i.article=a.url {VISUAL_JOIN} WHERE a.active GROUP BY s"""))
        recent = db.execute(f"""SELECT a.title, v.article,v.article_id,v.url,v.state,v.model,v.checked,
            v.elapsed_ms,v.error,v.details FROM images i JOIN articles a ON i.article=a.url {VISUAL_JOIN}
            WHERE a.active AND v.state IS NOT NULL ORDER BY v.checked DESC LIMIT 10""")
        previews = [{**{k:r[k] for k in r.keys() if k != 'details'},
                     "description":json.loads(r["details"])["description"] if r["state"]=="ready" else ""}
                    for r in recent]
    counts = {r["s"]:r["n"] for r in rows}
    return {"image_counts":counts,"recent_images":previews,"pending_images":counts.get("pending",0)}


LABELS = ("menus", "settings", "fields", "buttons", "errors")


def review(item, checksum, visual):
    """A visual check is bound to the image digest and to actual OCR spans."""
    for kind in LABELS:
        setattr(visual, kind, [])
    if not item.reviewed or item.sha256 != checksum:
        return "review"
    text = " ".join(visual.visible_text.lower().split())
    labels = []
    for kind, values in item.reviewed.items():
        if kind not in LABELS:
            raise VisionFailure("INVALID_LABEL_CATEGORY")
        for v in values:
            label = " ".join(v.lower().split())
            if not 3 <= len(label) <= 100 or not re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", text):
                raise VisionFailure("REVIEW_LABEL_NOT_RECOGNIZED")
        setattr(visual, kind, values)
        if values:
            labels.append(kind.capitalize() + ": " + ", ".join(values) + ".")
    if not labels:
        return "review"
    # Only retain a VLM observation when it exactly matches the checked caption
    # for this digest. A different model output never inherits an earlier review.
    caption = item.verified_caption if item.verified_caption == visual.unverified_caption else ""
    visual.description = " ".join(([caption] if caption else []) + labels)
    return "ready"


def persist(item, state, context, *, checksum=None, visual=None, error=None, elapsed=0, provider="smolvlm", checked=None):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT OR REPLACE INTO visual_evidence
            (article,url,article_id,state,model,checked,hash,context,details,error,elapsed_ms)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (item.article,item.url,article_identity(item.article),state,visual.model if visual else provider,
             checked or now(),checksum,context,visual.model_dump_json() if visual else None,error,elapsed))
        db.execute("UPDATE corpus SET version=version+1")


async def process(net, item, provider, timeout, refresh, cache):
    source = one("""SELECT i.* FROM images i JOIN articles a ON i.article=a.url
                 WHERE a.active AND a.source='web' AND i.article=? AND i.url=?""", (item.article,item.url))
    if (not source or not article_identity(item.article) or not net.permitted_url(item.article)
            or not net.permitted_url(item.url, images=True) or source["state"] in ("restricted","unsupported")):
        return "restricted"
    previous = one("SELECT * FROM visual_evidence WHERE article=? AND url=?", (item.article,item.url))
    same = (previous and previous["context"] == source["context"]
            and (not source["hash"] or previous["hash"] == source["hash"]))
    model_prefix = "SmolVLM" if provider == "smolvlm" else "Windows"
    if (same and not refresh and previous["state"] in ("ready","review")
            and previous["model"].startswith(model_prefix)):
        if previous["state"] == "review" and item.reviewed:
            visual = Visual.model_validate_json(previous["details"])
            state = review(item, previous["hash"], visual)
            persist(item,state,source["context"],checksum=previous["hash"],visual=visual,elapsed=previous["elapsed_ms"])
            return state
        return "skipped"
    started = time.monotonic()
    checksum = None
    try:
        # Never trust a path from the manifest. Cache bytes by verified content hash.
        # A manifest attests to a past review. It cannot roll back newer pixels.
        expected = source["hash"] or (same and previous["hash"])
        path = cache / str(expected)
        if not refresh and expected and path.is_file() and path.stat().st_size <= MAX_IMAGE:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise VisionFailure("CACHE_CHECKSUM_FAILED")
            mime = image_mime(data)
        else:
            data, mime = await net.fetch(item.url, images=True)
            if image_mime(data) != mime:
                raise VisionFailure("INVALID_CONTENT_TYPE")
            path = cache / hashlib.sha256(data).hexdigest()
            path.write_bytes(data)
        checksum = hashlib.sha256(data).hexdigest()
        if same and previous["hash"] == checksum and previous["state"] == "ready" and previous["model"].startswith(model_prefix):
            return "skipped"
        cached = one("""SELECT details FROM visual_evidence WHERE hash=? AND state IN ('ready','review')
                     AND model LIKE ? LIMIT 1""",(checksum,model_prefix+"%"))
        if cached and not refresh:
            raw = json.loads(cached["details"])
        else:
            raw = await asyncio.to_thread(analyze,data,mime,provider,timeout)
        visual = Visual.model_validate(raw)
        state = review(item,checksum,visual)
        persist(item,state,source["context"],checksum=checksum,visual=visual,
                elapsed=round((time.monotonic()-started)*1000))
        return state
    except (VisionFailure, SourceError, OSError, ValueError, httpx.HTTPError, KeyError, TypeError) as err:
        code = str(err) if isinstance(err, VisionFailure) else type(err).__name__
        if same and previous["state"]=="ready" and (not checksum or checksum==previous["hash"]):
            with connect() as db:
                db.execute("UPDATE visual_evidence SET error=? WHERE article=? AND url=?",
                           (code,item.article,item.url))
            return "failed"
        persist(item,"failed",source["context"],checksum=checksum,error=code,provider=provider)
        return "failed"


async def batch(selection, client, *, limit=5, provider="smolvlm", timeout=120, refresh=False):
    if not 1 <= limit <= 10 or not 1 <= timeout <= 300:
        raise ValueError("Limit must be 1–10 and timeout must be 1–300 seconds.")
    cache = database().parent / "screen-cache"
    cache.mkdir(exist_ok=True)
    net = Network(client, os.getenv("KNOWLEDGE_SITEMAP", SITEMAP))
    results = []
    with FileLock(str(cache / "worker.lock"), timeout=0):
        seen = set()
        for entry in selection:
            item = Selection.model_validate(entry)
            if (item.article,item.url) in seen:
                continue
            seen.add((item.article,item.url))
            try:
                state = await process(net,item,provider,timeout,refresh,cache)
            except VisionFailure:
                state = "review"
            results.append({"article_id":article_identity(item.article),"status":state})
            if sum(row["status"] != "skipped" for row in results) >= limit:
                break
    return results


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--provider", choices=("windows-ocr","smolvlm"), default="smolvlm")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    initialize()
    selection = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    async with httpx.AsyncClient(timeout=20) as client:
        rows = await batch(selection,client,limit=args.limit,provider=args.provider,
                           timeout=args.timeout,refresh=args.refresh)
        print(json.dumps(rows,indent=2))
        return int(any(r["status"] in ("restricted","failed") for r in rows))


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except (KeyboardInterrupt, Timeout, ValidationError):
        raise SystemExit("Local batch stopped, locked or invalid. Completed items are saved.") from None
