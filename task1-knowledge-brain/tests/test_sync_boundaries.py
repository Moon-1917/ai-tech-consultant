import asyncio

import httpx
import pytest

from crawler import Network, SourceError, sync_lock
from test_knowledge import HTML, URL, api, crawl, sitemap
from retrieval import index


def test_new_version_failure_excludes_previous_evidence_until_recovered(api):
    crawl({URL:HTML})
    assert index.search("mailbox")
    updated = sitemap([(URL,"2026-02-01")])
    assert crawl({URL:404},updated)[0]["failed"] == 1
    assert not index.search("mailbox")
    assert api.get("/ingestion/status").json()["failed"] == 1
    assert crawl({URL:HTML},updated)[0]["processed"] == 1
    assert index.search("mailbox")


def test_external_crawl_blocks_duplicate_start(api):
    with sync_lock():
        assert api.get("/ingestion/status").json()["running"]
        assert api.post("/ingestion/run",json={"limit":1}).status_code == 409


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

