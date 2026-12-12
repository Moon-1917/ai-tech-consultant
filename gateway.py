"""Same-origin browser gateway. Designed for one trusted local operator."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from consultant_ai import configured, provider, selected_model

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Consultant desk")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost","127.0.0.1","testserver"])
SERVICE = {"knowledge":"http://127.0.0.1:8001","inbox":"http://127.0.0.1:8002","meetings":"http://127.0.0.1:8003"}


@app.middleware("http")
async def local_writes(request: Request, call_next):
    if request.method not in ("GET","HEAD","OPTIONS"):
        origin = request.headers.get("origin")
        if (origin and urlsplit(origin).netloc != request.headers.get("host")) or request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail":"Cross-site writes are disabled."},status_code=403)
        if not request.headers.get("content-type","").startswith("application/json"):
            return JSONResponse({"detail":"Use a JSON request."},status_code=415)
    return await call_next(request)


@app.get("/health")
def health():
    return {"status":"ok"}


@app.get("/api/settings")
def settings():
    return {"configured":configured(), "provider":provider(),
            "model":selected_model("knowledge"),
            "vision":os.getenv("KNOWLEDGE_VISION")=="1"}


@app.get("/api/evaluations")
def evaluations():
    rows = []
    for folder in sorted(ROOT.glob("task*/evaluation/cases.json")):
        cases = json.loads(folder.read_text(encoding="utf-8-sig"))
        rows.append({"task":folder.parents[1].name,"count":len(cases)})
    report = ROOT / "evaluation/runs/latest.json"
    return {"datasets":rows,"report":json.loads(report.read_text(encoding="utf-8")) if report.exists() else None}


@app.api_route("/api/{service}/{path:path}", methods=["GET","POST"])
async def proxy(service: str, path: str, request: Request):
    if service not in SERVICE or ".." in path.split("/") or path.startswith("/"):
        raise HTTPException(404)
    async with httpx.AsyncClient(timeout=httpx.Timeout(1800, connect=5)) as client:
        try:
            result = await client.request(request.method,SERVICE[service]+"/"+path,
                params=request.query_params,content=await request.body(),
                headers={"content-type":"application/json"})
        except httpx.HTTPError:
            raise HTTPException(503,"Service unavailable. Check the launcher output.")
    headers = {"content-type": result.headers.get("content-type","application/json")}
    if "content-disposition" in result.headers:
        headers["content-disposition"] = result.headers["content-disposition"]
    return Response(result.content, status_code=result.status_code, headers=headers)


app.mount("/",StaticFiles(directory=ROOT/"frontend/dist",html=True),name="desk")

