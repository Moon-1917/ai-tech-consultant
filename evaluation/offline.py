"""Measure the offline applications on an isolated copy of an indexed Knowledge Brain.

Run with the repository .venv after building the services. No case data, prompts,
URLs, documents or customer text are exported. This is separate from compare.py:
no provider is selected for generation and no live-model scores are produced.
"""
import argparse
from contextlib import closing, contextmanager, ExitStack
from datetime import datetime, timezone
from importlib import import_module
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import sqlite3
from statistics import median
import subprocess
import sys
import tempfile
import time

import httpx

from compare import ROOT, TASKS, read_usage

sys.path.insert(0, str(ROOT))
grading = import_module('task3-meeting-to-scope.evaluation.live')

EXTRA = Path(__file__).with_name("offline-cases.json")
TASK_NAMES = ("knowledge", "inbox", "meetings")


def local_offset():
    for offset in range(21000, 31000, 13):
        try:
            with ExitStack() as stack:
                for port in (5173, 8001, 8002, 8003):
                    s = stack.enter_context(socket.socket())
                    s.bind(("127.0.0.1", offset + port))
                return offset
        except OSError:
            continue
    raise RuntimeError("No free loopback port set")


@contextmanager
def workspace(source):
    if not source.is_file():
        raise SystemExit("Provide --knowledge PATH to an indexed knowledge.sqlite3 file.")
    if not (TASKS["task2"] / "dist/server.js").is_file():
        raise SystemExit("Build first with python start.py --setup-only.")
    with tempfile.TemporaryDirectory(prefix="consultant-eval-") as tmp:
        directory = Path(tmp)
        copied = directory / "knowledge.sqlite3"
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(copied)) as dst:
            src.backup(dst)
        offset = local_offset()
        # Explicit blanks take precedence over any keys in the launcher's dotenv.
        env = dict(os.environ, DATA_DIR=tmp, CONSULTANT_PORT_OFFSET=str(offset),
                   KNOWLEDGE_DAILY_SYNC="0", KNOWLEDGE_VISION="0", LLM_PROVIDER="gemini",
                   GOOGLE_API_KEY="", GEMINI_API_KEY="", ANTHROPIC_API_KEY="",
                   PYTHON_DOTENV_DISABLED="1", INBOX_MODE="offline", OMP_NUM_THREADS="1",
                   MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        benchmark = TASKS["task1"] / "evaluation/retrieval_bench.py"
        run = subprocess.run([sys.executable, str(benchmark)], env=env, capture_output=True, check=True)
        retrieval = json.loads(run.stdout)
        if not retrieval["chunks"]:
            raise SystemExit("The input database has no indexed chunks.")
        with closing(sqlite3.connect(copied.as_uri() + "?mode=ro", uri=True)) as db:
            process = subprocess.Popen(
                [sys.executable, str(ROOT / "start.py"), "--serve"], cwd=ROOT, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{5173+offset}", trust_env=False,
                                  timeout=120) as client:
                    for _ in range(220):
                        if process.poll() is not None:
                            raise RuntimeError("Launcher exited. Check python start.py --setup-only.")
                        try:
                            if client.get("/health", timeout=1).is_success:
                                break
                        except httpx.HTTPError:
                            pass
                        time.sleep(.5)
                    else:
                        raise RuntimeError("Isolated services did not become ready.")
                    if (client.get("/api/settings").raise_for_status().json()["configured"]
                            or client.get("/api/knowledge/health").raise_for_status().json()["model_configured"]
                            or client.get("/api/inbox/health").raise_for_status().json()["credentialsConfigured"]):
                        raise RuntimeError("Refusing to benchmark a credentialed process.")
                    yield client, db, retrieval, directory
            finally:
                if process.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, check=True)
                    else:
                        os.killpg(process.pid, signal.SIGTERM)
                    process.wait(15)


def current(db, source, ids=None):
    """Match the title, public URL and, where supplied, exact source identifier."""
    row = db.execute("""SELECT a.url FROM articles a LEFT JOIN article_fetch f USING(url)
                        WHERE a.active AND a.source='web' AND a.title=?
                        AND COALESCE(f.citation_url,a.url)=?""", (source["title"], source["url"])).fetchone()
    if not row:
        return False
    if ids is None:
        return True
    supported = {r[0] for r in db.execute("SELECT id FROM chunks WHERE url=?", row)}
    if source.get("images"):
        for image, checksum, details in db.execute(
            """SELECT v.url,v.hash,v.details FROM visual_evidence v JOIN images i USING(article,url)
            WHERE v.article=? AND v.state='ready' AND v.context IS i.context
            AND (i.hash IS NULL OR i.hash=v.hash)""", row):
            if image in source["images"]:
                value = "|".join((row[0], image, checksum, details))
                supported.add("image:" + hashlib.sha256(value.encode()).hexdigest())
    return not supported.isdisjoint(ids)


def terms(answer, groups):
    return all(any(word.casefold() in answer.casefold() for word in group) for group in groups)


def knowledge(client, db, case, route, history):
    request = dict(case["input"], mode="offline")
    if route == "chat" and case.get("parent"):
        request["conversation_id"] = history[case["parent"]]
    response = client.post("/api/knowledge/" + route, json=request).raise_for_status()
    value = response.json()
    expected, sources = case["expected"], value["sources"]
    checks = {"routing": value["status"] == expected["status"]}
    if route == "chat":
        history[case["id"]] = value["conversation_id"]
    if expected["article_id"]:
        checks["target_source"] = any(
            re.search(r"/articles/" + expected["article_id"] + r"(?:-|$)", source["url"])
            for source in sources)
        checks["concepts"] = terms(value["answer"], expected["concept_groups"])
        checks["citation_check"] = bool(sources) and all(
            current(db, s, [s.get("reference")] if route == "chat" else value.get("evidence_ids", []))
            for s in sources)
        if expected.get("requires_vision"):
            checks["image"] = any(s.get("images") and s.get("evidence_type") == "image" for s in sources)
    elif expected.get("clarification"):
        checks["clarification"] = value["answer_type"] == "CLARIFICATION_REQUIRED" and not sources
    else:
        checks["expert_review"] = bool(value.get("escalation_id")) and not sources
    if route == "chat" and case.get("parent"):
        checks["continuity"] = value["conversation_id"] == request["conversation_id"]
    return checks, response.elapsed.total_seconds()


def inbox(client, db, case):
    response = client.post("/api/inbox/emails", json={k: case[k] for k in ("subject", "body")})
    email = response.raise_for_status().json()
    draft = email.get("draft") or ""
    issues = email.get("issues") or []
    citations = {s["url"] for i in issues for s in i.get("sources", [])}
    references = {s["url"] for s in email["sources"]}
    topic = re.findall(r"[a-z]{4,}", case["evidenceTopic"])
    checks = {
        "category": email["category"] == case["expectedCategory"],
        "risk": email["risk"] == case["expectedRisk"],
        "offline": email.get("draftingMode") == "deterministic" and not email.get("usage"),
        "draft": len(draft.strip()) >= 30 and bool(email["summary"]),
        "review_gate": email["status"] == "review" and not email["autonomous"] and not email["finalReply"],
        "topical": terms(draft, case.get("concept_groups", [topic])),
        "no_status_claim": not re.search(
            r"\byour (?:payment|account|membership|refund|profile) (?:is|has been|was) "
            r"(?:successful|failed|active|approved|activated|processed|cancelled|visible)\b", draft, re.I),
        "source_trace": bool(issues) and references <= citations
                        and all(current(db, s) for s in email["sources"])
                        and all(i.get("sources") for i in issues if i.get("status") == "answered"),
    }
    if any(i.get("status") != "answered" for i in issues):
        checks["uncertainty"] = bool(re.search(r"review|confirm|check|clarif|verify|specialist|please|unable", draft, re.I))
    if case.get("concept_groups"):
        checks["multi_question"] = len(issues) >= len(case["concept_groups"])
    return checks, response.elapsed.total_seconds()


def meetings(client, db, case):
    path = "/api/meetings/meetings"
    project = "Offline evaluation " + case["id"]

    def process(text):
        row = client.post(path, json={"project": project, "title": "Synthetic test",
                                      "transcript": text}).raise_for_status().json()
        result = client.post(f"{path}/{row['id']}/process", json={"mode": "offline"})
        return result.raise_for_status().json(), result.elapsed.total_seconds()

    base = None
    if "prior_input" in case:
        base, _ = process(case["prior_input"])
        for action in ("submit", "approve"):
            base = client.post(f"{path}/{base['id']}/review", json={
                "action": action, "revision": base["revision"]}).raise_for_status().json()
    row, latency = process(case["input"])
    doc = row["document"]
    expected, field = case["expected"], case["expected"]["field"]
    scope = doc["scope"]
    if field.startswith("diff_"):
        key = field.split("_")[1]
        ids = doc["validation"]["quote_extra"] if key == "extra" else doc["changes"][key]
        items = base["document"]["scope"] if key == "removed" else scope
        part = [r["description"] for r in items["requirements"] if r["id"] in ids]
    elif field == "questions":
        part = scope[field] + doc["validation"]["missing_information"]
    elif field == "requirements":
        part = [r["description"] for r in scope[field]]
    elif field == "exclusions":
        part = scope[field]
    elif field == "scope":
        part = {**scope, "requirements": [r["description"] for r in scope["requirements"]]}
    else:
        part = doc[field]
    values = list(grading.content_values(part))
    proposal = doc["proposal"]
    checks = {
        "offline": row["mode"] == "offline",
        "anchors": all(any(grading.matches_anchor(t, values) for t in group) for group in expected["terms"]),
        "proposal": all(proposal.get(k) for k in ("business_summary", "solution", "deliverables",
                                                 "timeline_assumptions", "commercial_assumptions", "next_steps")),
        "draft_gate": (row["status"] == "draft" and
                       client.get(f"{path}/{row['id']}/export/proposal").status_code == 409),
    }
    if "kinds" in expected:
        checks["classification"] = all(
            any(term in r["description"].lower() and r["kind"] == kind for r in scope["requirements"])
            for term, kind in expected["kinds"].items())
    if "conflict" in expected:
        checks["conflict"] = bool(doc["validation"]["contradictions"]) == expected["conflict"]
    if "future" in expected:
        checks["deferred"] = (any(expected["future"] in v.lower() for v in scope.get("future", []))
                             and all(expected["future"] not in r["description"].lower()
                                     for r in scope["requirements"]))
    if base:
        checks["baseline"] = (row["previous_requirements"] == base["document"]["scope"]["requirements"]
                              and client.get(f"{path}/{base['id']}").raise_for_status().json() == base)
    return checks, latency


def summary(rows):
    names = sorted({key for row in rows for key in row["checks"]})
    latencies = [r["ms"] for r in rows if r["ms"] is not None]
    return {"passed": sum(row["passed"] for row in rows), "cases": len(rows),
            "median_ms": median(latencies) if latencies else None, "timed": len(latencies),
            "median_case_ms": median(r["case_ms"] for r in rows),
            "checks": {name: [sum(r["checks"].get(name, False) for r in rows),
                              sum(name in r["checks"] for r in rows)] for name in names}}


def measure(case, fn, *args):
    start = time.perf_counter()
    try:
        checks, latency = fn(*args)
        row = dict(id=case["id"], passed=all(checks.values()), ms=round(1000*latency, 2), checks=checks)
    except httpx.HTTPStatusError as exc:
        row = dict(id=case["id"], passed=False, ms=None, checks={}, http=exc.response.status_code)
    row["case_ms"] = round((time.perf_counter() - start) * 1000, 2)
    return row


def dataset():
    extra = json.loads(EXTRA.read_text(encoding="utf-8"))
    cases = {}
    for name, task in zip(TASK_NAMES, TASKS.values()):
        original = json.loads((task / "evaluation/cases.json").read_text(encoding="utf-8-sig"))
        cases[name] = original + extra[name]
        if len(set(c["id"] for c in cases[name])) != len(cases[name]) or len(cases[name]) < 20:
            raise ValueError("Expected at least 20 unique case IDs for each task.")
    return cases


def evaluate(source):
    cases = dataset()
    with workspace(source) as (client, db, retrieval, directory):
        # Pay the one-time, in-process index build before comparing the two routes.
        client.post("/api/knowledge/evidence/offline", json={"requirement": "Membership plans"}).raise_for_status()
        rows = {"query": [], "chat": []}
        history = {}
        for i, case in enumerate(cases["knowledge"]):
            for route in (("query", "chat") if i % 2 == 0 else ("chat", "query")):
                rows[route].append(measure(case, knowledge, client, db, case, route, history))
        for group, fn in (("inbox", inbox), ("meetings", meetings)):
            rows[group] = [measure(case, fn, client, db, case) for case in cases[group]]
        if read_usage(directory, 0)[1]:
            raise RuntimeError("Unexpected provider usage detected, refusing to publish offline results.")
        return {"timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "method": "Offline rule checks. No language model calls. Warm HTTP request latency.",
                "case_count": sum(map(len, cases.values())), "provider_cost_inr": 0,
                "cases_sha256": hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest(),
                "retrieval": retrieval, "summary": {k: summary(v) for k, v in rows.items()}, "raw": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--knowledge", type=Path, default=ROOT / "data/knowledge.sqlite3")
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation/runs/offline.json")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".json" or args.output.resolve() == args.knowledge.resolve():
        parser.error("Choose a separate .json output path.")
    result = evaluate(args.knowledge)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_suffix(".json.tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temp.replace(args.output)
    print(json.dumps({"retrieval": result["retrieval"], "summary": result["summary"]}))
