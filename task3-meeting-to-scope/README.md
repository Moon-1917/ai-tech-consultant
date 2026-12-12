# Meeting to Scope

A consultant saves each transcript under a project name. Using the same name creates the next project version. Text files imported through the desk use the same intake endpoint. Open the service's `/docs` for the request and response schemas.

| Operation | API |
|---|---|
| Save a transcript | `POST /meetings` with `project`, `title` and `transcript` |
| Read the project queue | `GET /meetings` |
| Generate a draft or retry an unsuccessful attempt | `POST /meetings/{id}/process` |
| Read progress, evidence, document and review history | `GET /meetings/{id}` |
| Edit or change review status | `POST /meetings/{id}/review` with current `revision`, `action`, and optional `note`. An `edit` also takes the complete `document`. |
| Inspect an earlier document | `GET /meetings/{id}/history/{revision}` |
| Export Markdown | `GET /meetings/{id}/export/scope`, `/export/estimate` or `/export/proposal` |

Run the root launcher for normal use. The service also runs with `python -m uvicorn main:app --port 8003` from this folder with the repository root on `PYTHONPATH` and the root dependencies installed. `DATA_DIR` holds private SQLite records, including full transcripts and revision snapshots. `KNOWLEDGE_URL` selects the Knowledge Brain server. `MEETING_MODEL` overrides the active provider model (Gemini by default, or Claude with LLM_PROVIDER=anthropic). Keep this trusted-operator service on loopback.

## Following one meeting

1. Save the meeting. SQLite assigns the next version inside a write transaction. This step works offline.
2. Process it. The analyst reads passages of up to 10,000 characters with overlap. The scope agent merges quoted observations with the preceding scope. It must preserve unchanged IDs and back each new requirement and removal with a transcript quote. The service accepts up to 240,000 characters and 40 requirements per scope.
3. The service queries the Brain over HTTP for each requirement. The estimator receives those answers and proposes tasks in dependency order. Each task has an hour range and an implementation approach. The validator checks against the most recent human-approved baseline. The proposal writer receives the validated handoffs.
4. Review the evidence and assumptions. An unsupported configuration recommendation or an estimate with missing requirements fails the run. Missing credentials for the selected provider cause a visible blocked state. A Brain outage fails the run. The saved meeting can be retried after recovery.
5. Submit a draft for review and approve or reject it. Only an approved proposal can be exported. Edits require the current revision and return the document to draft. Edits to requirements invalidate their product evidence. Draft previews and scope/estimate exports are internal. Nothing is transmitted to clients.

The `stage` field records the current step during processing. New failed or blocked attempts retain that step and a sanitized history note. An older failure without a recorded step has an unknown stage. Successful drafts clear the field.

The processing lease prevents duplicate active attempts. A process that dies without recording an error may be retried after 30 minutes without progress. Retrying repeats the model work and may incur additional charges. The API preserves the transcript, including whitespace, through each attempt.

Follow-ups compare against the preceding working version. The validator separately receives the latest approved revision from project history. Editing an approved version closes its proposal export gate while preserving that sign-off for future scope comparisons. A new quote confirming the same work counts as unchanged. Separate quotations in the approved proposal include both requirement IDs and descriptions.

## Evidence for the assignment

The three files under `fixtures/` are synthetic samples. Import the first two into the same project and process the first before starting the follow-up. The applicant still needs three real role-play recordings with a friend and their transcripts, including a follow-up to the first meeting.

`tests/test_meetings.py` exercises the service through HTTP using isolated SQLite storage and test-only model and Brain responses. From this folder, use the root Python environment with the repository root on `PYTHONPATH`, then run `python -m pytest -q`.

`evaluation/cases.json` contains 20 synthetic held-out scenarios. The shared live runner invokes `evaluation/live.py` against isolated services. It scores case-specific content anchors and the draft export gate and retains the document and a human review rubric. A keyword screen cannot verify nuanced commercial language or product fit. Those require human assessment against the transcript and cited sources. Generating any live artifact or measuring real model quality, latency, usage or cost requires a credential and authorized usage for the selected provider. Recording and transcribing the genuine role-plays is independent of that key.

