import asyncio
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

import crawler
import main
from store import database, many, one

SITE = "https://support.brilliantdirectories.com"
URL = SITE + "/support/solutions/articles/101-mailbox"
MAP = SITE + "/support/sitemap.xml"
IMG = SITE + "/helpdesk/attachments/101.png"
HTML = f"""<div class="breadcrumb"><a href="/support/solutions/1">Email</a>
<a href="/support/solutions/folders/1">Hosting</a></div>
<article><h1>Mailbox accounts</h1><h2>Settings</h2><p>Open Domain Manager to create a mailbox.</p>
<p><img src="{IMG}" alt="Mailboxes tab"></p><table><tr><td>Storage</td><td>1024</td></tr></table></article>"""


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("KNOWLEDGE_DAILY_SYNC", "0")
    monkeypatch.setenv("CRAWL_DELAY_SECONDS", "0.05")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("KNOWLEDGE_VISION", raising=False)
    with TestClient(main.app) as client:
        yield client


def sitemap(urls):
    return "<urlset>" + "".join(f"<url><loc>{u}</loc><lastmod>{mod}</lastmod></url>" for u, mod in urls) + "</urlset>"


def crawl(pages, inventory=None, *, extra=None, limit=None):
    inventory = sitemap([(u, "2026-01-02") for u in pages]) if inventory is None else inventory
    routes = {MAP: inventory, SITE + "/robots.txt":"User-agent: *\nDisallow: /private/", **pages, **(extra or {})}
    requests = []
    def handle(request):
        address = str(request.url)
        requests.append(address)
        value = routes.get(address, 404)
        if isinstance(value, int):
            return httpx.Response(value)
        if isinstance(value, bytes):
            return httpx.Response(200,content=value,headers={"Content-Type":"image/png"})
        return httpx.Response(200,text=value)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await crawler.synchronize(limit,client=client)
    return asyncio.run(run()), requests


def test_manifest_resume_and_incremental_update(api):
    two = URL + "-second"
    pages = {URL:HTML,two:HTML}
    assert crawl(pages, limit=1)[0]["processed"] == 1
    first = many("SELECT id FROM chunks ORDER BY id")
    run, req = crawl(pages)
    assert run["processed"] == 1 and two in req and URL not in req
    run, req = crawl(pages)
    assert run["processed"] == 0 and URL not in req and two not in req
    assert all(row in many("SELECT id FROM chunks") for row in first)
    changed = HTML.replace("Domain Manager","New panel")
    run, _ = crawl({URL:changed}, sitemap([(URL, "2026-01-03")]))
    assert run["processed"] == run["removed"] == 1
    assert one("SELECT active FROM articles WHERE url=?", (two,))["active"] == 0
    assert "New panel" in " ".join(r["text"] for r in main.index.search("panel"))
    assert all(r["url"] == URL for r in main.index.search("mailbox"))
    assert api.get("/ingestion/status").json()["pending_images"] == 1
    assert api.get("/articles").json()[0]["folder"] == "Hosting"


def test_partial_sitemap_never_deletes(api):
    crawl({URL:HTML})
    child = SITE + "/missing-map.xml"
    run, _ = crawl({},f"<sitemapindex><sitemap><loc>{child}</loc></sitemap></sitemapindex>")
    assert run["state"] == "failed"
    assert one("SELECT active FROM articles WHERE url=?", (URL,))["active"] == 1
    assert crawl({}, "<some-error/>")[0]["state"] == "failed"
    assert crawl({}, "<urlset/>")[0]["state"] == "failed"


def test_nested_map_is_deduplicated_and_robots_checked(api):
    child = SITE + "/nested.xml"
    denied = SITE + "/private/articles/secret"
    run, req = crawl({URL:HTML}, f"<sitemapindex><sitemap><loc>{child}</loc></sitemap></sitemapindex>",
                     extra={child:sitemap([(URL,"a"),(URL,"a"),(denied,"b")])})
    assert run["processed"] == 1 and run["failed"] == 1
    assert req.count(URL) == 1 and denied not in req


def test_missing_key_and_unanswerable_are_separate(api):
    assert api.post("/query",json={"question":"   "}).status_code == 422
    r = api.post("/query", json={"question":"What is the launch code?"}).json()
    assert r["status"] == "escalated" and r["escalation_id"] == 1
    assert api.post("/query", json={"question":"What is the launch code?"}).json()["escalation_id"] == 1
    crawl({URL:HTML})
    r = api.post("/query",json={"question":"How do I create a mailbox?"})
    assert r.status_code == 503 and "GEMINI_API_KEY" in r.json()["detail"]


@pytest.mark.parametrize("outcome", ["grounded","wrong-id","wrong-quote","insufficient"])
def test_citation_contract(api, monkeypatch, outcome):
    crawl({URL:HTML})
    async def generate(**args):
        chunk = next(e for e in args["payload"]["evidence"] if "Domain Manager" in e["text"])
        return args["schema"].model_validate({
            "sufficient":outcome != "insufficient","reason":"Test fixture",
            "claims":[{"text":"Open Domain Manager.","citations":[{
                "chunk":chunk["id"] if outcome != "wrong-id" else "invented",
                "quote":"Open Domain Manager" if outcome != "wrong-quote" else "Not present in evidence"
            }]}]
        })
    monkeypatch.setattr(main,"generate",generate)
    result = api.post("/query",json={"question":"Where do I create a mailbox?"}).json()
    if outcome == "grounded":
        assert result["status"] == "answered"
        assert result["sources"][0]["url"] == URL and IMG in result["sources"][0]["images"]
    else:
        assert result["status"] == "escalated" and result["sources"] == []


def test_expert_review_and_immutable_history(api):
    q = "How does the email migration work?"
    issue = api.post("/escalations",json={"question":q}).json()["id"]
    route = f"/escalations/{issue}/resolve"
    api.post(route,json={"answer":"Request a manual transfer.","approved":False}).raise_for_status()
    assert not main.index.search(q) and not api.get("/evaluation/expert-cases").json()
    first = {"answer":"Request a manual transfer.","approved":True}
    assert api.post(route,json=first).json()["version"] == 1
    assert api.post(route,json=first).json()["version"] == 1
    assert main.index.search(q)[0]["url"].endswith("/versions/1")
    api.post(route,json={"answer":"Schedule a migration.","approved":True})
    assert main.index.search(q)[0]["url"].endswith("/versions/2")
    assert api.get(f"/escalations/{issue}/versions/1").json()["answer"] == first["answer"]
    assert len(api.get("/evaluation/expert-cases").json()) == 1


@pytest.mark.parametrize("provider_name,key", [("gemini","GEMINI_API_KEY"), ("gemini","GOOGLE_API_KEY"), ("anthropic","ANTHROPIC_API_KEY")])
def test_vision_is_opt_in_and_reindexes_descriptions(api, monkeypatch, provider_name, key):
    monkeypatch.setenv("LLM_PROVIDER",provider_name)
    monkeypatch.setenv(key,"mock-test-only")
    status = api.get("/health").json()
    assert status["provider"] == provider_name and status["model_configured"]
    calls = []
    async def vision(**args):
        assert args["images"][0]["source"]["media_type"] == "image/png"
        calls.append(1)
        return crawler.Screenshot(description="The fixture shows a violet storage indicator.",uncertainty="")
    monkeypatch.setattr(crawler,"generate",vision)
    crawl({URL:HTML},extra={IMG:b"fixture bytes"})
    assert not calls
    monkeypatch.setenv("KNOWLEDGE_VISION","1")
    crawl({URL:HTML},extra={IMG:b"fixture bytes"})
    assert calls == [1] and main.index.search("violet")[0]["images"] == [IMG]
    # Change only the image bytes, as on the next daily pass.
    with sqlite3.connect(database()) as db:
        db.execute("UPDATE articles SET checked='2026-01-01'")
    crawl({URL:HTML},extra={IMG:b"updated fixture bytes"})
    assert calls == [1,1]


def test_offsite_images_are_never_fetched(api, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY","mock-test-only")
    monkeypatch.setenv("KNOWLEDGE_VISION","1")
    other = "https://untrusted.invalid/tracker.jpg"
    result, req = crawl({URL:HTML.replace(IMG,other)})
    assert result["processed"] == 1 and other not in req
    assert one("SELECT state FROM images")["state"] == "restricted"

