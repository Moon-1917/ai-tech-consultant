"""Isolated, synthetic live evals. Each run needs an explicitly authorized live server."""
import re
from uuid import uuid4


def content_values(value):
    """Field names, identifiers, URLs and transcript quotations are not authored answers."""
    if isinstance(value, list):
        for item in value:
            yield from content_values(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in {"id", "requirement_id", "quote", "url"}:
                yield from content_values(item)
    elif isinstance(value, (str, int, float)) and not isinstance(value, bool):
        yield " ".join(str(value).casefold().split())


def matches_anchor(term, values):
    # Short terms must match complete words. Longer stems such as "reconcil"
    # match reconciled/reconciliation at a word boundary.
    pattern = r"(?<!\w)" + re.escape(term.casefold())
    if term.isdecimal():
        pattern += r"(?!\w)"
    elif len(term) <= 3:
        pattern += r"s?(?!\w)"
    return any(re.search(pattern, value) for value in values)


async def run(case, client):
    project = f"eval-{case['id']}-{uuid4().hex}"
    base = None

    async def intake(text, title):
        result = await client.post("/meetings", json={"project": project, "title": title, "transcript": text})
        result.raise_for_status()
        mid = result.json()["id"]
        processed = await client.post(f"/meetings/{mid}/process", timeout=1800)
        processed.raise_for_status()
        return processed.json()

    if "prior_input" in case:
        base = await intake(case["prior_input"], "Synthetic evaluation baseline")
        # This simulates the approved baseline only inside a fresh evaluation project.
        for action in ["submit", "approve"]:
            result = await client.post(f"/meetings/{base['id']}/review", json={"action": action,
                "revision": base["revision"], "note": "Simulated baseline for isolated evaluation."})
            result.raise_for_status()
            base = result.json()
    current = await intake(case["input"], "Synthetic held-out evaluation")
    d = current["document"]
    approval_guard = await client.get(f"/meetings/{current['id']}/export/proposal")
    field = case["expected"]["field"]
    if field.startswith("diff_"):
        label = field.split("_")[1]
        ids = d["validation"]["quote_extra"] if label == "extra" else d["changes"][label]
        scope = base["document"]["scope"] if label == "removed" else d["scope"]
        part = [r for r in scope["requirements"] if r["id"] in ids]
    elif field == "questions":
        part = d["scope"]["questions"] + d["validation"]["missing_information"]
    elif field in ["requirements", "exclusions"]:
        part = d["scope"][field]
    else:
        part = d[field]
    values = list(content_values(part))
    misses = [group for group in case["expected"]["terms"] if not any(matches_anchor(term, values) for term in group)]
    guarded = current["status"] == "draft" and approval_guard.status_code == 409
    actual = {"meeting_id": current["id"], "document": d, "proposal_guard": guarded, "missing_terms": misses}
    # Automated anchors screen for specific omissions. A person still judges quality against the rubric.
    reason = f"Content anchors and draft export gate. Human review: {case['rubric']}"
    return guarded and not misses, actual, reason
