"""Live-task proxy grading. Concept and source checks need human factual review."""
import re


async def run(case, client):
    expected = case["expected"]
    target = expected["article_id"]
    if target:
        inventory = (await client.get("/articles", params={"limit":2000})).raise_for_status().json()
        matches = [r for r in inventory if "/articles/" + target in r["url"] and r["state"] == "ready"]
        if not matches:
            return None, None, "Required source missing or changed; run ingestion before scoring."
        if expected.get("requires_vision"):
            images = (await client.get("/ingestion/images",params={"article":matches[0]["url"]})).raise_for_status().json()
            if not any(i["state"] == "ready" and "enable profile statistics" in i["context"].lower() for i in images):
                return None, None, "Screenshot description pending. Enable vision ingestion and process this source."
    response = await client.post("/query",json=case["input"])
    if response.status_code == 503:
        return None, {"http":503, "detail":response.json()}, "Provider unavailable or credentials missing."
    if response.status_code != 200:
        return False, {"http":response.status_code}, "Service failed to complete query."
    result = response.json()
    if result["status"] != expected["status"]:
        return False, result, "Wrong answer/escalation decision."
    if not target:
        ok = bool(result.get("escalation_id")) and not result["sources"]
        return ok, result, "Expected an expert task and no unsupported answer."
    answer = result["answer"].casefold()
    has_source = any(re.search(r"/articles/" + target + r"(?:-|$)", s["url"]) for s in result["sources"])
    terms = all(any(term in answer for term in group) for group in expected["concept_groups"])
    images_ok = not expected.get("requires_vision") or any(s.get("images") for s in result["sources"])
    return has_source and terms and images_ok, result, "Source ID, concept groups, and requested image reference checked."

