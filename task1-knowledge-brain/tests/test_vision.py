"""Local vision contracts. All HTTP responses, recognized labels and captions are fixtures."""
import asyncio
import base64
import hashlib
import json
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

import local_images as images
import main
from store import connect, initialize, one
import vision_provider as provider


SITE = "https://support.brilliantdirectories.com"
ARTICLE = SITE + "/support/solutions/articles/401-test-layout"
IMAGE = SITE + "/helpdesk/attachments/401.png"
# Valid 1x1 PNG transport fixture. No test claims to infer actual UI text from it.
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/F1sAAAAASUVORK5CYII=")
HASH = hashlib.sha256(PNG).hexdigest()
CAPTION = "Test layout with a toolbar."
OCR = "Billing Console\nSaved Views\nApply Filter"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("KB_VISION_HOME", str(tmp_path / "no-weights"))
    monkeypatch.setenv("KNOWLEDGE_DAILY_SYNC", "0")
    monkeypatch.setenv("KNOWLEDGE_SITEMAP", SITE + "/support/sitemap.xml")
    monkeypatch.setenv("CRAWL_DELAY_SECONDS", "0.05")
    for key in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    initialize()


def seed(article=ARTICLE, url=IMAGE, *, state="pending", active=1, context="Test inventory context"):
    with connect() as db:
        db.execute("INSERT OR IGNORE INTO articles(url,title,hash,active,state) VALUES(?,?,?,?,?)",
                   (article, "Billing console", "fixture-article", active, "ready"))
        db.execute("INSERT INTO images(article,url,context,state) VALUES(?,?,?,?)",
                   (article, url, context, state))
    return {"article": article, "url": url, "sha256": HASH}


def reviewed(entry, **kinds):
    return {**entry, "reviewed": kinds or {"buttons": ["Apply Filter"]}}


@pytest.fixture
def worker(monkeypatch):
    calls = []

    def run(data, mime, selected, timeout):
        assert data in (PNG, PNG + b"changed") and mime == "image/png"
        calls.append(selected)
        return provider.Visual(model="Windows.Mock" if selected == "windows-ocr" else "SmolVLM.Mock",
                               description="Unreviewed fixture output.", visible_text=OCR,
                               unverified_caption=CAPTION).model_dump()

    monkeypatch.setattr(images, "analyze", run)
    return calls


def batch(entries, *, selected="windows-ocr", refresh=False, payload=PNG, mime="image/png"):
    requested = []

    def transport(request):
        requested.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        assert request.url.host == "support.brilliantdirectories.com"
        return httpx.Response(200, content=payload, headers={"content-type": mime})

    async def invoke():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            return await images.batch(entries, client, refresh=refresh, provider=selected)

    return [r["status"] for r in asyncio.run(invoke())], requested


def searchable():
    with connect() as db:
        return list(images.visual_rows(db))


def test_provenance_roundtrip_and_offline_cited_image_answer(worker):
    item = reviewed(seed(), menus=["Billing Console"], buttons=["Apply Filter"])
    statuses, _ = batch([item])
    assert statuses == ["ready"] and worker == ["windows-ocr"]
    saved = one("SELECT * FROM visual_evidence")
    assert (saved["article_id"], saved["article"], saved["url"], saved["hash"], saved["model"]) == (
        "401", ARTICLE, IMAGE, HASH, "Windows.Mock")
    assert saved["checked"] and saved["elapsed_ms"] >= 0
    assert json.loads(saved["details"])["visible_text"] == OCR
    row, = searchable()
    assert row["kind"] == "image" and row["images"] == [IMAGE] and row["url"] == ARTICLE
    assert CAPTION not in row["text"]
    with TestClient(main.app) as client:
        response = client.post("/query", json={"question":"Which buttons are visible on the Billing Console screenshot?", "mode":"offline"})
        assert response.status_code == 200
        answer = response.json()
        assert "Apply Filter" in answer["answer"] and answer["status"] == "answered"
        assert answer["evidence_ids"] == [row["id"]]
        assert answer["sources"] == [{"title":"Billing console","url":ARTICLE,"images":[IMAGE],
                                      "evidence_type":"image","model":"Windows.Mock"}]


def test_batch_deduplicates_and_resumes_review_without_second_inference(worker):
    item = seed()
    assert batch([item, item])[0] == ["review"]
    assert not searchable() and images.inventory()["image_counts"] == {"review": 1}
    states, requests = batch([reviewed(item)])
    assert states == ["ready"] and requests == []
    states, requests = batch([reviewed(item)])
    assert states == ["skipped"] and not requests and worker == ["windows-ocr"]


def test_requested_provider_is_not_satisfied_by_another_providers_cache(worker):
    item = reviewed(seed())
    assert batch([item])[0] == ["ready"]
    assert batch([item], selected="smolvlm")[0] == ["ready"]
    assert worker == ["windows-ocr", "smolvlm"]
    assert searchable()[0]["model"] == "SmolVLM.Mock"


def test_same_pixels_reused_without_inheriting_another_articles_review(worker):
    a = reviewed(seed(), menus=["Billing Console"])
    b = reviewed(seed(article=SITE + "/support/solutions/articles/402-test-export"), buttons=["Apply Filter"])
    states, _ = batch([a,b])
    assert states == ["ready","ready"] and len(worker) == 1
    result = {r["url"]:r for r in searchable()}
    assert result[a["article"]]["labels"] == ["Billing Console"]
    assert result[b["article"]]["labels"] == ["Apply Filter"]


@pytest.mark.parametrize("change", [
    "UPDATE articles SET active=0",
    "UPDATE images SET hash='different-pixels'",
    "UPDATE images SET context='different context'",
    "UPDATE images SET state='restricted'",
    "DELETE FROM images",
])
def test_inactive_or_changed_evidence_cannot_be_cited(worker, change):
    assert batch([reviewed(seed())])[0] == ["ready"]
    before, = searchable()
    with connect() as db:
        db.execute(change)
    assert not searchable()
    assert not main.citations_current([before])


def test_digest_mismatch_never_approves_old_labels_or_caption(worker):
    item = {**reviewed(seed()), "sha256":"a"*64, "verified_caption":CAPTION}
    assert batch([item])[0] == ["review"]
    assert not searchable()


def test_resume_never_rolls_back_refreshed_pixels_to_old_review(worker):
    entry = reviewed(seed())
    assert batch([entry])[0] == ["ready"]
    assert batch([entry], refresh=True, payload=PNG+b"changed")[0] == ["review"]
    assert batch([entry])[0] == ["review"]
    assert not searchable() and len(worker) == 2


def test_unread_buttons_cannot_be_inferred_from_title_or_other_labels(worker):
    assert batch([reviewed(seed(), menus=["Billing Console"])])[0] == ["ready"]
    with TestClient(main.app) as client:
        result = client.post("/query", json={"question":"Which buttons are visible on the Billing Console screenshot?", "mode":"offline"}).json()
    assert result["answer_type"]=="EXPERT_REVIEW_REQUIRED"


@pytest.mark.parametrize("label", ["Invented control","Save"])
def test_reviewer_cannot_approve_missing_or_partial_word(worker, label):
    entry = reviewed(seed(), buttons=[label])
    assert batch([entry])[0] != ["ready"]
    assert not searchable()


def test_caption_requires_exact_review_and_matching_content_hash(worker):
    item = {**reviewed(seed()),"verified_caption":"Different caption from another image."}
    assert batch([item])[0] == ["ready"]
    assert CAPTION not in searchable()[0]["text"]
    assert item["verified_caption"] not in searchable()[0]["text"]


@pytest.mark.parametrize("url,state,active", [
    (IMAGE,"restricted",1), (IMAGE,"unsupported",1), (IMAGE,"pending",0),
    ("https://example.invalid/unlisted.png","pending",1),
])
def test_restricted_or_inactive_never_requests_pixels(worker, url, state, active):
    statuses, requests = batch([seed(url=url,state=state,active=active)])
    assert statuses == ["restricted"] and requests == [] and not worker
    assert one("SELECT 1 FROM visual_evidence") is None


@pytest.mark.parametrize("payload,mime,expected", [
    (b"broken", "image/png", "INVALID_IMAGE_SIZE"),
    (b"<html>"+b"x"*80, "image/png", "INVALID_IMAGE_BYTES"),
    (PNG, "image/jpeg", "INVALID_CONTENT_TYPE"),
])
def test_corrupt_or_mismatched_payloads_are_checkpointed(worker,payload,mime,expected):
    states, _ = batch([seed()],payload=payload,mime=mime)
    assert states == ["failed"] and not worker
    assert one("SELECT error FROM visual_evidence")["error"] == expected
    assert not searchable()


@pytest.mark.parametrize("error,code", [("timeout","INFERENCE_TIMEOUT"),("oom","INSUFFICIENT_MEMORY")])
def test_model_runtime_failures_are_sanitized_and_isolated(monkeypatch, error, code):
    def fake_run(command, **opts):
        assert "GEMINI_API_KEY" not in opts["env"]
        if error == "timeout":
            raise subprocess.TimeoutExpired(command, 1)
        return subprocess.CompletedProcess(command, 1, b"", b"allocation failed: private details")

    monkeypatch.setenv("GEMINI_API_KEY","unit-fixture-only")
    monkeypatch.setattr(provider.subprocess,"run",fake_run)
    states, _ = batch([seed()], selected="smolvlm")
    assert states == ["failed"] and not searchable()
    assert one("SELECT error FROM visual_evidence")["error"] == code


def test_missing_weights_after_ocr_fails_locally_without_caption_or_search_hit(monkeypatch):
    def fake_ocr(command, timeout, **kwargs):
        assert command[0] == "powershell.exe"
        return json.dumps({"width":10,"height":10,"language":"en","lines":[{"x":0,"y":0,"text":"Apply Filter"}]})
    monkeypatch.setattr(provider,"run",fake_ocr)
    assert batch([seed()],selected="smolvlm")[0] == ["failed"]
    assert one("SELECT error FROM visual_evidence")["error"] == "WEIGHTS_UNAVAILABLE"
    assert not searchable()
