"""Offline cross-service regression. Only Gemini transport responses are test fixtures."""
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


@contextmanager
def serve(kind, directory, knowledge_url=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = {k: v for k, v in os.environ.items()
           if k not in {"ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "INBOX_MODEL",
                        "MEETING_MODEL", "KNOWLEDGE_MODEL", "GOOGLE_GENAI_USE_VERTEXAI"}}
    env.update(DATA_DIR=str(directory), PORT=str(port), KNOWLEDGE_URL=knowledge_url or url,
               KNOWLEDGE_PUBLIC_URL=knowledge_url or url, KNOWLEDGE_DAILY_SYNC="0", LLM_PROVIDER="gemini",
               GEMINI_API_KEY="local-test-placeholder", GEMINI_MODEL="fixture")
    command = [sys.executable, str(HERE / "serve_python.py"), kind]
    if kind == "inbox":
        command = [shutil.which("node") or "node", str(HERE / "serve_inbox.mjs")]
    with (directory / f"{kind}-{port}.log").open("w+") as log:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=log)
        try:
            with httpx.Client(base_url=url, timeout=15, trust_env=False) as client:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        log.seek(0)
                        raise RuntimeError(log.read())
                    try:
                        if client.get("/health").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    raise TimeoutError("Local test service startup timed out")
                yield client
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def test_both_agents_receive_approved_knowledge_and_persist_review(tmp_path):
    assert (ROOT / "task2-inbox-agent/dist/api.js").is_file(), "Build the inbox first (npm run build)"
    with ExitStack() as stack:
        brain = stack.enter_context(serve("task1-knowledge-brain", tmp_path))
        brain_url = str(brain.base_url).rstrip("/")
        meetings = stack.enter_context(serve("task3-meeting-to-scope", tmp_path, brain_url))

        # Create and resolve an unknown question through Task 1's real expert workflow.
        case = brain.post("/query", json={"question": "Configure city filter"}).raise_for_status().json()
        assert case["status"] == "escalated"
        expert = f"/escalations/{case['escalation_id']}"
        fact = "Select the city filter in search settings."
        assert brain.post(expert+"/resolve", json={"approved":True,"answer":fact}).raise_for_status().json()["version"] == 1
        citation = brain_url + expert + "/versions/1"

        with serve("inbox", tmp_path, brain_url) as inbox:
            item = inbox.post("/emails",json={"subject":"City search","body":"How can I enable a city filter?"}).raise_for_status().json()
            assert item["status"] == "review" and item["draft"] == fact
            assert item["sources"][0]["url"] == citation
            path = "/emails/"+item["id"]
            edited = inbox.post(path+"/review",json={"action":"edit","reply":"Use the city filter in search settings."}).raise_for_status().json()
            assert edited["status"] == "simulated_sent"

        intake = meetings.post("/meetings",json={"project":"Integration fixture","title":"Discovery","transcript":"Please add a city filter."}).raise_for_status().json()
        base = "/meetings/"+intake["id"]
        draft = meetings.post(base+"/process",json={}).raise_for_status().json()
        capability = draft["document"]["capabilities"][0]
        assert capability["answer"] == fact and capability["sources"][0]["url"] == citation
        assert draft["document"]["estimate"]["tasks"][0]["approach"] == "configuration"
        assert meetings.get(base+"/export/proposal").status_code == 409
        review = meetings.post(base+"/review",json={"action":"submit","revision":draft["revision"]}).raise_for_status().json()
        approved = meetings.post(base+"/review",json={"action":"approve","revision":review["revision"]}).raise_for_status().json()
        assert approved["status"] == "approved"
        assert "Improve city search" in meetings.get(base+"/export/proposal").raise_for_status().text

        # A fresh Express process opens the same SQLite database and preserves the human decision.
        with serve("inbox", tmp_path, brain_url) as restarted:
            saved = restarted.get(path).raise_for_status().json()
            assert saved["finalReply"] == edited["finalReply"] and saved["draft"] == fact
            assert saved["history"][-1]["action"] == "edit"
            assert restarted.post(path+"/review", json={"action":"approve"}).status_code == 409
