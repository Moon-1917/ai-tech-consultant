"""Local review API for project intake, processing, sign-off and exports."""
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from consultant_ai import ModelError
from models import (Document, Intake, MeetingAction, MeetingDetail, MeetingSummary,
                    ProcessingMode, ProcessingOptions, Review)
import store
from workflow import WorkflowError, produce, produce_offline


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.initialize()
    yield


app = FastAPI(title="Meeting to Scope", version="1.0", lifespan=lifespan)


@app.get("/health")
def health():
    with store.connection() as db:
        db.execute("SELECT 1 FROM meetings LIMIT 1")
    return {"status": "ok"}


@app.get("/processing-modes")
def processing_modes():
    return {"processing_modes": ["offline", "live"], "trash": True, "expected_version": True,
            "regenerate": True}


@app.post("/meetings", status_code=201, response_model=MeetingDetail)
def create_meeting(body: Intake):
    """Saving a transcript uses no model tokens. Reuse the project for follow-ups."""
    return store.create(body)


@app.get("/meetings", response_model=list[MeetingSummary])
def meetings(include_deleted: bool = False):
    return store.list_meetings(include_deleted)


@app.post("/meetings/{meeting_id}/delete", response_model=MeetingSummary)
def delete_meeting(meeting_id: str, body: MeetingAction):
    return store.set_deleted(meeting_id, body.revision, deleted=True)


@app.post("/meetings/{meeting_id}/restore", response_model=MeetingSummary)
def restore_meeting(meeting_id: str, body: MeetingAction):
    return store.set_deleted(meeting_id, body.revision, deleted=False)


@app.get("/meetings/{meeting_id}", response_model=MeetingDetail)
def get_meeting(meeting_id: str):
    return store.detail(meeting_id)


@app.post("/meetings/{meeting_id}/process", response_model=MeetingDetail)
async def process(meeting_id: str, options: ProcessingOptions = ProcessingOptions(),
                  mode: ProcessingMode | None = None):
    if mode and "mode" in options.model_fields_set and options.mode != mode:
        raise HTTPException(422, "Conflicting meeting processing modes.")
    selected = mode or options.mode
    transcript, base, agreed, version, lease = store.begin(meeting_id, selected)

    async def progress(label: str):
        store.progress(meeting_id, lease, label)

    try:
        if selected == "offline":
            document = await produce_offline(transcript, base, agreed, progress, version=version)
        else:
            document = await produce(transcript, base, agreed, progress,
                                     checkpoints=store.Checkpoints(meeting_id, lease))
    except (ModelError, WorkflowError) as exc:
        code = exc.status_code
        # Only persist the shared adapter's sanitized operator message.
        store.finish(meeting_id, lease, "blocked" if code in (401, 403, 429, 503) else "failed",
                     error=str(exc))
        raise HTTPException(code, str(exc)) from exc
    except BaseException:
        store.finish(meeting_id, lease, "failed", error="Processing interrupted. Retry this meeting.")
        raise
    if not store.finish(meeting_id, lease, "draft", document=document):
        raise HTTPException(409, "A newer processing attempt completed")
    return store.detail(meeting_id)


@app.post("/meetings/{meeting_id}/regenerate", response_model=MeetingDetail)
async def regenerate(meeting_id: str, body: MeetingAction):
    """Build an offline candidate without changing the saved meeting during processing."""
    with store.connection() as db:
        inputs = store.regeneration_inputs(db, meeting_id, body.revision)
    transcript, version, base, agreed = inputs
    previous = Document.model_validate_json(base) if base else None
    stage = "Starting"

    async def progress(label: str):
        nonlocal stage
        stage = label

    try:
        candidate = await produce_offline(transcript, previous, agreed, progress, version=version)
    except WorkflowError as exc:
        raise HTTPException(exc.status_code, f"{stage} failed. {exc} Saved revision unchanged.") from None
    return store.save_regeneration(meeting_id, body.revision, inputs, candidate)


@app.post("/meetings/{meeting_id}/review", response_model=MeetingDetail)
def review(meeting_id: str, body: Review):
    return store.review(meeting_id, body)


@app.get("/meetings/{meeting_id}/history/{revision}", response_model=Document)
def old_document(meeting_id: str, revision: int):
    return store.snapshot(meeting_id, revision)


def section(title: str, values: list[str]):
    return [f"## {title}", "", *([f"- {v}" for v in values] or ["None recorded."]), ""]


@app.get("/meetings/{meeting_id}/export/{kind}", response_class=PlainTextResponse)
def export(meeting_id: str, kind: Literal["scope", "estimate", "proposal"]):
    meeting = store.detail(meeting_id)
    if not meeting["document"]:
        raise HTTPException(409, "Generate the scope first")
    if kind == "proposal" and meeting["status"] != "approved":
        raise HTTPException(409, "Proposal export requires human approval")
    doc = Document.model_validate(meeting["document"])
    lines = [f"# {meeting['project']} | {kind.title()}", "",
             f"Meeting {meeting['version']} · Revision {meeting['revision']} · {meeting['status']}", ""]
    if meeting["mode"] == "offline":
        lines.extend(["Offline demonstration · Deterministic extraction and planning ranges. "
                      "No AI provider generated this document.", ""])
    if kind == "scope":
        lines += section("Objectives", doc.scope.objectives)
        lines += section("Requirements and acceptance criteria", [
            f"{r.id}. {r.description} ({r.kind}). Acceptance: {r.acceptance}" for r in doc.scope.requirements])
        for key in ["deliverables", "constraints", "assumptions", "exclusions", "questions"]:
            lines += section(key.title(), getattr(doc.scope, key))
        for key in ("future", "decisions"):
            if getattr(doc.scope, key, None):
                lines += section(key.title(), getattr(doc.scope, key))
        if hasattr(doc.changes, "details"):
            lines += section("Change evidence", doc.changes.details)
        lines += section("Product evidence", [
            f"{c.requirement_id}: {c.answer} " + " ".join(s.url for s in c.sources)
            for c in doc.capabilities])
    elif kind == "estimate":
        for t in doc.estimate.tasks:
            lines += [f"## {t.id} · {t.description}", "",
                      f"{t.low_hours:g}–{t.high_hours:g} hours · {t.approach} · {t.complexity} complexity",
                      "", f"Requirements: {', '.join(t.requirements)}",
                      f"Dependencies: {', '.join(t.dependencies) or 'None'}", ""]
            lines += section("Task assumptions", t.assumptions)
        low = sum(t.low_hours for t in doc.estimate.tasks)
        high = sum(t.high_hours for t in doc.estimate.tasks)
        lines += [f"Total estimated effort: {low:g}–{high:g} person-hours."]
    else:
        p = doc.proposal
        lines += [p.business_summary, "", p.solution, ""]
        for title, values in getattr(p, "sections", {}).items():
            lines += section(title, values)
        lines += section("Deliverables", p.deliverables)
        lines += ["## Estimated timeline", "", p.timeline_assumptions, ""]
        lines += section("Commercial assumptions", p.commercial_assumptions)
        lines += section("Next steps", p.next_steps)
        extras = set(doc.validation.quote_extra)
        lines += section("Items requiring a separate quote", [
            f"{r.id}. {r.description}" for r in doc.scope.requirements if r.id in extras])
    return PlainTextResponse("\n".join(lines), media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="{kind}-v{meeting["version"]}.md"'})
