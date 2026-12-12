"""Guard benchmark integrity without generating provider outputs."""
import httpx
import pytest

from evaluation.compare import adapter, inbox, plans, summarize


def test_every_planned_suite_has_enough_cases_and_missing_measurements_stay_unknown():
    rows = plans("gemini", ["first", "second"], ["task1", "task2", "task3"], None)
    groups = summarize(rows)
    assert len(groups) == 6
    assert all(g["counts"]["NOT RUN"] >= 20 for g in groups)
    assert all(g["pass_fraction"] is None and g["median_latency_s"] is None and
               g["mean_estimated_usd"] is None for g in groups)
    assert len({(r["task"], r["model"], r["id"]) for r in rows}) == len(rows)


def test_blocked_cases_and_partial_costs_do_not_inflate_comparisons():
    rows = plans("gemini", ["fixture"], ["task1"], 3)
    rows[0].update(status="PASS", latency_s=1, estimated_usd=0.001)
    rows[1].update(status="FAIL", latency_s=3)
    rows[2].update(status="BLOCKED", latency_s=20)
    result = summarize(rows)[0]
    assert result["scored"] == 2 and result["pass_fraction"] == 0.5
    assert result["median_latency_s"] == 2
    assert result["priced_cases"] == 1 and result["mean_estimated_usd"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("cause,expected", [(429, None), (503, None), (502, False)])
async def test_inbox_differentiates_invalid_output_and_unavailable_providers(cause, expected):
    def respond(request):
        return httpx.Response(503, json={"status": "blocked", "failureStatus": cause})

    async with httpx.AsyncClient(base_url="http://local", transport=httpx.MockTransport(respond)) as client:
        outcome, _, _ = await inbox({"subject": "Inbox test", "body": "Example"}, client)
        assert outcome is expected


@pytest.mark.asyncio
async def test_source_inventory_paginates_and_quota_is_unscored():
    def respond(request):
        if request.url.path == "/articles":
            if request.url.params["offset"] == "0":
                return httpx.Response(200, json=[{"url": "/articles/1234", "state": "ready"}] * 2000)
            return httpx.Response(200, json=[{"url": "/articles/123-test", "state": "ready"}])
        return httpx.Response(429, json={"detail": "quota"})

    async with httpx.AsyncClient(base_url="http://local", transport=httpx.MockTransport(respond)) as client:
        case = {"expected": {"article_id": "123"}, "input": {"question": "Example"}}
        passed, actual, _ = await adapter("task1")(case, client)
        assert passed is None and actual["http"] == 429
