"""Compare actual local workflows in an isolated workspace, or inspect the plan offline."""
import argparse
import asyncio
from collections import Counter
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timezone
import importlib.util
import json
import math
import os
from pathlib import Path
import socket
import sqlite3
from statistics import median
import subprocess
import sys
import tempfile
import time

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
TASKS = {p.name.split("-")[0]: p for p in sorted(ROOT.glob("task[123]-*"))}
MODELS = {"gemini": ["gemini-2.5-flash-lite", "gemini-2.5-flash"],
          "anthropic": ["claude-haiku-4-5-20251001","claude-sonnet-4-6"]}


def adapter(task):
    filename = TASKS[task] / "evaluation/live.py"
    spec = importlib.util.spec_from_file_location(task + "_grading",filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.run


def plans(provider, models, tasks, limit):
    rows = []
    for model in models:
        for task in tasks:
            cases = json.loads((TASKS[task]/"evaluation/cases.json").read_text(encoding="utf-8-sig"))
            for case in cases[:limit]:
                rows.append({"provider":provider,"model":model,"task":task,"id":case["id"],
                             "case":case,"status":"NOT RUN","actual":None,"latency_s":None,
                             "usage":None,"estimated_usd":None})
    return rows


def summarize(rows):
    """Keep coverage and unmeasured prices visible alongside automatic checks."""
    groups = []
    for model, task in sorted({(row["model"], row["task"]) for row in rows}):
        group = [row for row in rows if row["model"] == model and row["task"] == task]
        scored = [row for row in group if row["status"] in ("PASS", "FAIL")]
        latencies = [r["latency_s"] for r in scored if r["latency_s"] is not None]
        costs = [r["estimated_usd"] for r in scored if r["estimated_usd"] is not None]
        groups.append({
            "model": model,
            "reported_models": sorted({call["model"] for r in group for call in (r["usage"] or [])
                                       if call.get("model")}),
            "task": task,
            "counts": dict(Counter(r["status"] for r in group)),
            "scored": len(scored),
            "pass_fraction": sum(r["status"] == "PASS" for r in scored) / len(scored) if scored else None,
            "median_latency_s": median(latencies) if latencies and len(latencies) == len(scored) else None,
            "priced_cases": len(costs),
            "mean_estimated_usd": sum(costs) / len(costs) if costs and len(costs) == len(scored) else None,
        })
    return groups


def publish(root, folder, rows, summary):
    """Keep every plan, but never let a dry run hide a measured comparison."""
    outputs = [(folder / "cases.json", rows), (folder / "summary.json", summary)]
    if any(group["scored"] for group in summary["groups"]):
        outputs.append((root / "latest.json", summary))
    for path, content in outputs:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def validate_rates(rates):
    if not isinstance(rates, dict) or any(
        not isinstance(pair, list) or len(pair) != 2 or any(
            type(price) not in (int, float) or not math.isfinite(price) or price < 0 for price in pair
        ) for pair in rates.values()
    ):
        raise ValueError("Rates must map each model to two finite, nonnegative prices.")


def free_ports(n):
    with ExitStack() as stack:
        ports=[]
        for _ in range(n):
            sock=stack.enter_context(socket.socket())
            sock.bind(("127.0.0.1",0))
            ports.append(sock.getsockname()[1])
        return ports


@contextmanager
def servers(directory, provider, model, source, rates):
    ports=free_ports(3)
    urls={task:f"http://127.0.0.1:{port}" for task,port in zip(TASKS,ports)}
    if source.is_file():
        with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(directory/"knowledge.sqlite3")) as dst:
            src.backup(dst)
    env = {**os.environ,"LLM_PROVIDER":provider,"DATA_DIR":str(directory),"KNOWLEDGE_DAILY_SYNC":"0",
           "KNOWLEDGE_VISION":"0","PYTHONPATH":str(ROOT),"KNOWLEDGE_URL":urls["task1"],
           "PORT":str(ports[1]),"HOST":"127.0.0.1"}
    # Every service uses exactly the requested model. Prevent inherited pricing from another model.
    for key in ("ANTHROPIC_MODEL","GEMINI_MODEL","KNOWLEDGE_MODEL","INBOX_MODEL","MEETING_MODEL"):
        env[key]=model
    for service in ("ANTHROPIC","GEMINI","INBOX"):
        for idx,kind in enumerate(("INPUT","OUTPUT")):
            key=f"{service}_{kind}_USD_PER_MTOK"
            env.pop(key,None)
            if rates is not None:
                env[key]=str(rates[idx])
    with ExitStack() as cleanup:
        processes=[]
        for (task, folder),port in zip(TASKS.items(),ports):
            cmd=(["node","dist/server.js"] if task=="task2" else
                 [sys.executable,"-m","uvicorn","main:app","--port",str(port),"--host","127.0.0.1"])
            proc=subprocess.Popen(cmd,cwd=folder,env=env,stdout=subprocess.DEVNULL)
            def stop(p=proc):
                if p.poll() is None:
                    if os.name == "nt":
                        # A Windows venv shim can have a second Python process holding SQLite.
                        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        p.terminate()
                    try:
                        p.wait(10)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait()
            cleanup.callback(stop)
            processes.append(proc)
        with httpx.Client(timeout=2,trust_env=False) as client:
            pending=set(urls.values())
            for _ in range(120):
                if any(p.poll() is not None for p in processes):
                    raise RuntimeError("An evaluation service failed to start. Run python start.py --setup-only.")
                for url in list(pending):
                    try:
                        if client.get(url+"/health").is_success:
                            pending.remove(url)
                    except httpx.HTTPError:
                        pass
                if not pending:
                    break
                time.sleep(.25)
            if pending:
                raise RuntimeError("Evaluation service readiness timed out.")
        yield urls


def read_usage(directory, cursor):
    path=directory/"usage.sqlite3"
    if not path.is_file():
        return cursor,[]
    with closing(sqlite3.connect(path)) as db:
        db.row_factory=sqlite3.Row
        records=[dict(r) for r in db.execute("SELECT * FROM calls WHERE seq>? ORDER BY seq",(cursor,))]
    return (records[-1]["seq"] if records else cursor), records


async def inbox(case,client):
    result = await client.post("/emails?mode=live",json={"subject":case["subject"],"body":case["body"]})
    value=result.json()
    if value.get("draftingMode") == "deterministic":
        return None, value, "No external model draft. Offline fallback excluded from provider scoring."
    if result.status_code == 503:
        outcome = None if value.get("failureStatus", 503) in (429, 503) else False
        return outcome, value, value.get("reason", "Model or knowledge service unavailable.")
    if result.is_error:
        return False,value,f"Inbox HTTP {result.status_code}."
    scored=subprocess.run(["node",str(TASKS["task2"]/"dist/score.js")],
                          input=json.dumps({"test":case,"actual":value}),text=True,
                          capture_output=True,check=True)
    verdict=json.loads(scored.stdout)
    if verdict["passed"] is None and value.get("status") == "escalated":
        return None, value, "Routed to an expert. The grounded draft could not be evaluated."
    return verdict["passed"],value,json.dumps(verdict.get("checks",{}))


async def execute(rows, urls, directory, save):
    cursor=0
    adapters={"task1":adapter("task1"),"task2":inbox,"task3":adapter("task3")}
    for row in rows:
        task=row["task"]
        duration = 0.0
        async def capture(response):
            nonlocal duration
            if response.request.method == "POST":
                await response.aread()
                duration += response.elapsed.total_seconds()
        try:
            async with httpx.AsyncClient(base_url=urls[task],timeout=1800,trust_env=False,
                                         event_hooks={"response": [capture]}) as client:
                outcome,actual,reason=await adapters[task](row["case"],client)
            row.update(actual=actual,reason=reason,status="BLOCKED" if outcome is None else "PASS" if outcome else "FAIL")
        except httpx.HTTPStatusError as exc:
            row.update(status="BLOCKED" if exc.response.status_code in (429,503) else "ERROR",
                       reason=f"{task} returned HTTP {exc.response.status_code}",actual=exc.response.text[:1000])
        except (httpx.HTTPError,ValueError,KeyError,subprocess.SubprocessError) as exc:
            row.update(status="ERROR",reason=type(exc).__name__)
        cursor, calls=read_usage(directory,cursor)
        measured=[{"model":v["model"],"stage":v["task"],"inputTokens":v["input_tokens"],
                   "outputTokens":v["output_tokens"],"estimatedCostUsd":v["estimated_usd"]} for v in calls]
        if task=="task2" and isinstance(row["actual"],dict):
            measured.extend(row["actual"].get("usage",[]))
        row["usage"] = measured or None
        costs=[v.get("estimatedCostUsd") for v in measured]
        incomplete = (row["status"] in ("BLOCKED", "ERROR") or
                      (task == "task2" and (row.get("actual") or {}).get("status") == "blocked"))
        row["estimated_usd"] = sum(costs) if costs and None not in costs and not incomplete else None
        row["latency_s"] = round(duration, 3) if duration else None
        save()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider",choices=MODELS,default="gemini")
    parser.add_argument("--models",nargs="+")
    parser.add_argument("--tasks",nargs="+",choices=TASKS,default=list(TASKS))
    parser.add_argument("--limit",type=int,help="Maximum cases per task per model.")
    parser.add_argument("--live",action="store_true",help="Permit actual model requests and applicable provider charges.")
    parser.add_argument("--knowledge-db",type=Path,default=ROOT/"data/knowledge.sqlite3")
    parser.add_argument("--rates",type=Path,help='JSON mapping each model to [input USD/MTok, output USD/MTok].')
    args=parser.parse_args()
    if args.limit is not None and args.limit<1:
        parser.error("--limit must be positive")
    load_dotenv(ROOT/".env")
    if args.provider=="gemini":
        key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    else:
        key=os.getenv("ANTHROPIC_API_KEY")
    models=args.models or MODELS[args.provider]
    if len(set(models)) != len(models) or len(set(args.tasks)) != len(args.tasks):
        parser.error("Model and task identifiers must be unique.")
    rows=plans(args.provider,models,args.tasks,args.limit)
    root=ROOT/"evaluation/runs"
    root.mkdir(exist_ok=True,parents=True)
    run_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder=root/run_id
    folder.mkdir()
    rates=json.loads(args.rates.read_text()) if args.rates else {}
    validate_rates(rates)
    reason=("Actual workflow responses; automated checks require human review." if args.live else
            "Live generation was not requested. No model scores, latency or cost were measured.")
    if not key:
        reason=f"{args.provider.title()} evaluations BLOCKED. Credentials are unavailable."
        for row in rows:
            row.update(status="BLOCKED",reason=reason)
    def save():
        counts=dict(Counter(r["status"] for r in rows))
        status=("BLOCKED" if counts.get("BLOCKED")==len(rows) else "NOT RUN" if counts.get("NOT RUN")==len(rows)
                else "PARTIAL" if any(k in counts for k in ("BLOCKED","NOT RUN","ERROR")) else "FINISHED")
        summary={"id":run_id,"provider":args.provider,"models":models,"status":status,
                 "counts":counts,"groups":summarize(rows),"reason":reason}
        publish(root,folder,rows,summary)
        return summary
    save()
    if args.live and key:
        if not args.knowledge_db.is_file():
            parser.error("Run Knowledge ingestion first, or pass --knowledge-db with a seeded public corpus.")
        for model in models:
            with tempfile.TemporaryDirectory(prefix="consultant-eval-") as name:
                directory=Path(name)
                with servers(directory,args.provider,model,args.knowledge_db,rates.get(model)) as urls:
                    asyncio.run(execute([r for r in rows if r["model"]==model],urls,directory,save))
    print(json.dumps(save(),indent=2))
    print(f"Result file: {folder/'cases.json'}")


if __name__=="__main__":
    main()

