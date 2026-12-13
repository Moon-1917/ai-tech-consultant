"""Live-task proxy grading. Concept and source checks need human factual review."""
import re


async def run(case, client):
    expected = case["expected"]
    target = expected["article_id"]
    if target:
        offset = 0
        while True:
            page = await client.get("/articles", params={"limit": 2000, "offset": offset})
            inventory = page.raise_for_status().json()
            matches = [r for r in inventory if re.search(r"/articles/" + target + r"(?:-|$)", r["url"])
                       and r["state"] == "ready"]
            if matches or len(inventory) < 2000:
                break
            offset += len(inventory)
        if not matches:
            return None, None, "Required source missing or changed; run ingestion before scoring."
        if expected.get("requires_vision"):
            images = (await client.get("/ingestion/images",params={"article":matches[0]["url"]})).raise_for_status().json()
            if not any(i["state"] == "ready" and "enable profile statistics" in i["context"].lower() for i in images):
                return None, None, "Screenshot description pending. Enable vision ingestion and process this source."
    response = await client.post("/query",json={**case["input"], "mode":"provider"})
    if response.status_code in (429, 503):
        return None, {"http":response.status_code, "detail":response.json()}, "Provider unavailable or quota exhausted."
    if response.status_code != 200:
        return False, {"http":response.status_code}, "Service failed to complete query."
    result = response.json()
    if result.get("answer_type") in {"APPROVED_EXPERT_ANSWER","OFFLINE_EXTRACTIVE_ANSWER","PARTIAL_SUPPORTED_ANSWER"}:
        return None, result, "No live generation to score for this case."
    if result["status"] != expected["status"]:
        return False, result, "Wrong answer/escalation decision."
    if not target:
        ok = bool(result.get("escalation_id")) and not result["sources"]
        return ok, result, "Expected an expert task and no unsupported answer."
    answer = result["answer"].casefold()
    has_source = any(re.search(r"/articles/" + target + r"(?:-|$)", s["url"]) for s in result["sources"])
    terms = all(any(term in answer for term in group) for group in expected["concept_groups"])
    images_ok = not expected.get("requires_vision") or any(
        s.get("images") and s.get("evidence_type")=="image" for s in result["sources"])
    return has_source and terms and images_ok, result, "Source ID, concept groups, and requested image reference checked."

