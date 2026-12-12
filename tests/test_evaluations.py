"""Guard benchmark integrity without generating provider outputs."""
import httpx
import pytest

from evaluation.compare import adapter, inbox, plans, publish, summarize, validate_rates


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


def test_dry_run_cannot_replace_last_scored_report(tmp_path):
    plan = tmp_path / "plan"
    plan.mkdir()
    rows = plans("anthropic", ["requested"], ["task1"], 2)
    latest = tmp_path / "latest.json"
    publish(tmp_path, plan, rows, {"groups": summarize(rows)})
    assert not latest.exists() and (plan / "summary.json").exists()
    rows[0].update(status="FAIL", usage=[{"model": "resolved"}], latency_s=1)
    rows[1].update(status="PASS")
    groups = summarize(rows)
    assert groups[0]["reported_models"] == ["resolved"]
    assert groups[0]["median_latency_s"] is None
    publish(tmp_path, plan, rows, {"groups": groups})
    before = latest.read_bytes()
    for row in rows:
        row.update(status="BLOCKED")
    publish(tmp_path, plan, rows, {"groups": summarize(rows)})
    assert latest.read_bytes() == before


@pytest.mark.parametrize("bad", [[-1, 0], [0], [True, 1], [float("nan"), 1]])
def test_price_input_rejects_invalid_rates(bad):
    with pytest.raises(ValueError):
        validate_rates({"model": bad})
    validate_rates({"model": [0, 1.25]})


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
