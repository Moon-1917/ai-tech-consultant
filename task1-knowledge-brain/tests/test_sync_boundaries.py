import asyncio

import httpx
import pytest

from crawler import Network, SourceError, retry_delay, sync_lock
from test_knowledge import HTML, SITE, URL, api, crawl, sitemap
from retrieval import index
from store import connect


def test_new_version_failure_excludes_previous_evidence_until_recovered(api):
    crawl({URL:HTML})
    assert index.search("mailbox")
    updated = sitemap([(URL,"2026-02-01")])
    assert crawl({URL:404},updated)[0]["failed"] == 1
    assert not index.search("mailbox")
    assert api.get("/ingestion/status").json()["failed"] == 1
    assert crawl({URL:HTML},updated)[0]["processed"] == 1
    assert index.search("mailbox")


@pytest.mark.parametrize("code", [404, 410])
def test_disappeared_undated_article_rechecks_visibility_and_recovers(api, code):
    undated = f"<urlset><url><loc>{URL}</loc></url></urlset>"
    crawl({URL: HTML}, undated)
    assert index.search("mailbox")
    with connect() as db:
        db.execute("UPDATE articles SET checked='2000-01-01'")
    assert crawl({URL: code}, undated)[0]["state"] == "partial"
    assert not index.search("mailbox")
    assert api.get("/ingestion/status").json()["failures"] == [{"url": URL, "error": f"source returned HTTP {code}"}]
    assert crawl({URL: HTML}, undated)[0]["state"] == "complete"
    assert index.search("mailbox") and not api.get("/ingestion/status").json()["failures"]


@pytest.mark.parametrize("broken", ["<urlset/>", "<urlset><url/></urlset>"])
def test_incomplete_child_map_does_not_retire_previous_inventory(api, broken):
    crawl({URL: HTML})
    maps = {SITE + "/one.xml": sitemap([(URL + "-other", "v2")]), SITE + "/two.xml": broken}
    inventory = "<sitemapindex>" + "".join(f"<sitemap><loc>{url}</loc></sitemap>" for url in maps) + "</sitemapindex>"
    assert crawl({}, inventory, extra=maps)[0]["state"] == "failed"
    assert index.search("mailbox")[0]["url"] == URL


def test_external_crawl_blocks_duplicate_start(api):
    with sync_lock():
        assert api.get("/ingestion/status").json()["running"]
        assert api.post("/ingestion/run",json={"limit":1}).status_code == 409


def test_rate_limit_respects_backoff_and_recovers_with_invalid_header(monkeypatch):
    assert retry_delay("18") == 18
    assert retry_delay("Infinity") == 0
    assert retry_delay("Wed, 21 Oct 2015 07:28:00 GMT") == 0
    requests = []
    delays = []

    async def sleep(delay):
        delays.append(delay)

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "try later"})
        return httpx.Response(200, text="done")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            network = Network(client, URL)
            assert (await network.request(URL, 100, 2))[0] == 200

    monkeypatch.setattr(asyncio, "sleep", sleep)
    asyncio.run(run())
    assert len(requests) == 2
    assert delays[0] == 0 and delays[1] == 1 and 0 < delays[2] <= 2


def test_public_attachment_requires_successful_individual_get(monkeypatch):
    monkeypatch.setenv("CRAWL_DELAY_SECONDS","0.05")
    attachment = "https://s3.amazonaws.com/cdn.freshdesk.com/data/helpdesk/attachments/one.png"
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(403))) as client:
            network = Network(client, URL)
            with pytest.raises(SourceError,match="source returned HTTP 403"):
                await network.fetch(attachment,images=True)
            with pytest.raises(SourceError,match="outside configured"):
                await network.fetch("https://s3.amazonaws.com/another-bucket/private.png",images=True)
    asyncio.run(run())

