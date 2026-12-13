"""Public-source behavior exercised with HTTP fixtures and disposable SQLite."""
from types import SimpleNamespace

import httpx
import pytest

import crawler
from retrieval import index
from store import connect, many, one
from test_knowledge import HTML, MAP, SITE, URL, api, crawl, sitemap

SHORT = URL.rsplit("-", 1)[0]


def test_slug_404_recovers_numeric_link_and_cites_working_url(api):
    article = f'<link rel="canonical" href="{SHORT}-new-name">' + HTML
    run, requests = crawl({URL: 404}, extra={SHORT: article})
    assert run["processed"] == 1 and not run["failed"]
    assert requests.count(URL) == requests.count(SHORT) == 1
    assert one("SELECT url,citation_url,misses FROM article_fetch") == {
        "url": URL, "citation_url": SHORT, "misses": 0
    }
    assert index.search("create mailbox")[0]["url"] == SHORT
    assert one("SELECT article FROM images")["article"] == URL
    _, repeated = crawl({URL: 404}, extra={SHORT: article})
    assert URL not in repeated and SHORT not in repeated


def test_repeated_missing_article_defers_fetch_but_preserves_history(api):
    crawl({URL: HTML})
    chunks = many("SELECT * FROM chunks")
    images = many("SELECT * FROM images")
    assert chunks and images
    changed = sitemap([(URL, "2026-02-02")])
    for misses in (1, 2):
        run, requests = crawl({URL: 404}, changed)
        assert run["failed"] == 1 and run["state"] == "partial"
        assert requests.count(URL) == requests.count(SHORT) == 1
        assert one("SELECT misses FROM article_fetch")["misses"] == misses
    deferred, requests = crawl({URL: 404}, changed)
    assert URL not in requests and SHORT not in requests
    assert deferred["state"] == "partial" and deferred["failed"] == 0
    assert "404" in api.get("/ingestion/status").json()["failures"][0]["error"]
    assert many("SELECT * FROM chunks") == chunks and many("SELECT * FROM images") == images
    assert not index.search("mailbox")
    recovered, _ = crawl({URL: HTML}, sitemap([(URL, "2026-02-03")]))
    assert recovered["state"] == "complete" and one("SELECT misses FROM article_fetch")["misses"] == 0
    assert index.search("mailbox")[0]["url"] == URL


def test_expired_cooldown_rechecks_numeric_url_without_retrying_it_twice(api):
    for _ in range(2):
        _, requests = crawl({SHORT: 404})
        assert requests.count(SHORT) == 1
    with connect() as db:
        db.execute("UPDATE article_fetch SET checked='2000-01-01T00:00:00+00:00'")
    run, requests = crawl({SHORT: HTML})
    assert run["processed"] == 1 and requests.count(SHORT) == 1


@pytest.mark.asyncio
async def test_safe_relative_redirect_preserves_identity(monkeypatch):
    monkeypatch.setenv("CRAWL_DELAY_SECONDS", "0.05")
    requests = []

    def respond(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200)
        requests.append(str(request.url))
        if str(request.url) == URL:
            return httpx.Response(301, headers={"Location": "101-renamed"})
        return httpx.Response(200, text=HTML)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        article, _ = await crawler.fetch_article(crawler.Network(client, MAP), URL)
    assert article.title == "Mailbox accounts" and requests == [URL, SHORT + "-renamed"]


@pytest.mark.asyncio
@pytest.mark.parametrize("target", [URL, "102-different", "https://other.invalid/articles/101"])
async def test_reject_redirect_loop_or_change_of_identity(target, monkeypatch):
    monkeypatch.setenv("CRAWL_DELAY_SECONDS", "0.05")
    requests = []

    def respond(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200)
        requests.append(str(request.url))
        return httpx.Response(302, headers={"Location": target})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(crawler.SourceError, match="loop|identity|outside configured"):
            await crawler.fetch_article(crawler.Network(client, MAP), URL)
    assert requests == [URL]


def test_canonical_mismatch_does_not_publish_another_articles_text(api):
    wrong = f'<link rel="canonical" href="{SITE}/support/solutions/articles/1010-other">' + HTML
    run, _ = crawl({URL: 404}, extra={SHORT: wrong})
    assert run["failed"] == 1 and "identity" in one("SELECT error FROM articles")["error"]
    assert not many("SELECT * FROM chunks")


@pytest.mark.asyncio
async def test_transient_retry_uses_server_delay_and_exponential_backoff(monkeypatch):
    clock = SimpleNamespace(seconds=0.0)
    times = []

    async def sleep(seconds):
        clock.seconds += seconds

    def respond(request):
        times.append(clock.seconds)
        if len(times) == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        if len(times) == 2:
            return httpx.Response(503)
        return httpx.Response(200, text=HTML)

    monkeypatch.setattr(crawler, "time", SimpleNamespace(monotonic=lambda: clock.seconds))
    monkeypatch.setattr(crawler.asyncio, "sleep", sleep)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        status, _, _ = await crawler.Network(client, MAP).request(URL, 4096, 0.1)
    assert status == 200 and times == [0, 5, 7]


@pytest.mark.asyncio
async def test_persistent_server_error_stops_at_three_attempts(monkeypatch):
    requests = []

    async def sleep(seconds):
        pass

    def respond(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200)
        requests.append(str(request.url))
        return httpx.Response(500)

    monkeypatch.setattr(crawler.asyncio, "sleep", sleep)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(crawler.SourceError, match="500"):
            await crawler.fetch_article(crawler.Network(client, MAP), URL)
    assert requests == [URL] * 3


def test_restricted_image_paths_and_credentials_are_rejected_before_fetch():
    net = crawler.Network(None, MAP)
    allowed = "https://s3.amazonaws.com/cdn.freshdesk.com/data/helpdesk/attachments/"
    assert net.permitted_url(allowed + "valid%20file.png", images=True)
    for blocked in [allowed + "%2e%2e/other.png", allowed + "%252e%252e/other.png",
                    allowed + "a%5cother.png", "https://user@cdn.freshdesk.com/image.png",
                    "https://cdn.freshdesk.com:bad/image.png", "http://cdn.freshdesk.com/image.png"]:
        assert not net.permitted_url(blocked, images=True)
