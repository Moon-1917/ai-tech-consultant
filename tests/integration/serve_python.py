"""Test-only process bootstrap. Replace the external Gemini transport, then serve the real app."""
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
SERVICE = sys.argv[1]
if SERVICE not in ("task1-knowledge-brain", "task3-meeting-to-scope"):
    raise ValueError("Unexpected test service")

sys.path[:0] = [str(ROOT / SERVICE), str(ROOT)]
import consultant_ai
from main import app


async def provider_reply(url, key, body):
    assert key == "local-test-placeholder"
    assert url.startswith("https://generativelanguage.googleapis.com/")
    payload = json.loads(body["contents"][0]["parts"][0]["text"])
    schema = body["generationConfig"]["responseJsonSchema"]["title"]
    if schema == "Grounded":
        evidence = payload["evidence"][0]
        answer = "Select the city filter in search settings."
        assert answer in evidence["text"]
        value = {"sufficient": True, "reason": "", "claims": [
            {"text": answer, "citations": [{"chunk": evidence["id"], "quote": answer}]}]}
    elif schema == "Findings":
        text = payload["passage"]
        value = {"facts": [{"observation": text, "quote": text}], "questions": []}
    elif schema == "Scope":
        value = {"objectives": ["Filter results by city"], "deliverables": ["City filter"],
                 "questions": [], "assumptions": [], "constraints": [], "removals": [], "exclusions": [],
                 "requirements": [{"id": "R-1", "description": "Configure a city filter", "kind": "functional",
                                   "acceptance": "Only matching cities appear", "quote": "Please add a city filter."}]}
    elif schema == "Estimate":
        assert payload["capabilities"][0]["sources"]
        value = {"tasks": [{"id": "T-1", "requirements": ["R-1"], "description": "Configure city filter",
                            "approach": "configuration", "low_hours": 1, "high_hours": 2, "dependencies": [],
                            "complexity": "low", "assumptions": ["Existing location data"]}]}
    elif schema == "Validation":
        value = {"contradictions": [], "missing_information": [], "unverified_claims": [], "quote_extra": []}
    elif schema == "Proposal":
        value = {"business_summary": "Improve city search", "solution": "Configure the city filter",
                 "deliverables": ["City filter"], "timeline_assumptions": "Subject to review",
                 "commercial_assumptions": [], "next_steps": ["Review the configuration"]}
    else:
        raise ValueError("Unrecognized test schema: " + schema)
    return {"modelVersion": "mock-gemini", "candidates": [{"finishReason": "STOP",
            "content": {"parts": [{"text": json.dumps(value)}]}}]}


if __name__ == "__main__":
    with patch.object(consultant_ai, "gemini_request", provider_reply):
        uvicorn.run(app, host="127.0.0.1", port=int(os.environ["PORT"]), log_level="warning")
