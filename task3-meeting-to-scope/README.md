# Meeting to Scope

Choose **New project** for the first meeting or **Existing project** for the next version. The list uses exact, case-sensitive project names. Version 1 has no prior scope. Later versions require a completed draft from the preceding version in the same project. The latest human approval is a separate baseline for quotations. A working draft is never treated as approval. Open the service's `/docs` for the request and response schemas.

| Operation | API |
|---|---|
| Save a transcript | `POST /meetings` with `project`, `title` and `transcript`. Pass `expected_version` to reject a stale project selection with HTTP 409 before saving. |
| Read the project queue | `GET /meetings` or `GET /meetings?include_deleted=true` to include deleted summaries |
| Move a meeting to Deleted or restore it | `POST /meetings/{id}/delete` or `POST /meetings/{id}/restore` with the current `revision`. Processing meetings are locked. The transcript, scope and all signed history stay intact. |
| Generate a draft or retry an unsuccessful attempt | `POST /meetings/{id}/process` |
| Reprocess a completed meeting locally | `POST /meetings/{id}/regenerate` with the current `revision`. Saves a separate offline draft only after processing and checking the input revisions. |
| Read progress, evidence, document and review history | `GET /meetings/{id}` |
| Edit or change review status | `POST /meetings/{id}/review` with current `revision`, `action`, and optional `note`. An `edit` also takes the complete `document`. |
| Inspect an earlier document | `GET /meetings/{id}/history/{revision}` |
| Export Markdown | `GET /meetings/{id}/export/scope`, `/export/estimate` or `/export/proposal` |

Run the root launcher for normal use. The service also runs with `python -m uvicorn main:app --port 8003` from this folder with the repository root on `PYTHONPATH` and the root dependencies installed. `DATA_DIR` holds private SQLite records, including full transcripts and revision snapshots. `KNOWLEDGE_URL` selects the Knowledge Brain server. `MEETING_MODEL` overrides the active provider model (Gemini by default, or Claude with LLM_PROVIDER=anthropic). Keep this trusted-operator service on loopback.

## Try the offline demonstration

In Meetings, save a transcript and leave **Processing mode** on **Offline demonstration**. Select **Generate scope and estimate**. For a follow-up use the same project name after submitting and approving the first draft. A proposal initially stays locked. Submit for review, then approve to enable export. Editing a reviewed artifact reopens it as a draft.

For a small synthetic example use the two market transcripts in `fixtures/`. A separate directory example is “Owner: Create membership plans. Configure membership pricing. We need to manage members.” Then add “Owner: Add automated CRM synchronization for approved vendors.” Review the request, evidence and assumptions before accepting any range.

- Discover supported modes with `GET /processing-modes`. The updated desk checks this before submitting. It refuses to process against an older server that might ignore a mode selection.
- Send `{"mode":"offline"}` to the processing endpoint. An explicit `?mode=offline` is also supported. Conflicting or invalid modes are rejected.
- **Live AI provider** requires confirmation in the desk. Send `{"mode":"live"}` only with authorized provider usage. For compatibility, API clients sending no options or an empty object still request the live workflow. Never use that form for a zero-cost run.
- The mode is recorded with new revisions and displayed on the draft and exports. Older records without mode data remain unclassified. Offline mode uses no model, regardless of configured keys.

### Revisiting saved drafts

Choose **Regenerate offline** on the first meeting and confirm. Check **Version history** to compare the new draft and the saved document. Repeat on follow-ups in order so each uses the latest working scope from the same project. Regeneration never runs automatically. It requires a fresh human review, retains the signed snapshots and leaves the original revision unchanged on failure. Reprocessing a prior meeting does not automatically revise later ones.

The offline reader uses speaker labels, question frequency, client confirmations and explicit timing cues. It keeps decisions, open questions and future items separate from priced work. Consolidated requirements retain source quotations. Acceptance checks are proposed test scenarios. Review inferred roles, ambiguous pronouns, translation timing and possible duplicates before sign-off. The rules cannot reliably interpret all indirect agreements or conflicts.

### Six stages

1. Read speaker turns, sentences, lists and explicit request phrases. Keep original quotations. The live analyst instead uses overlapping transcript chunks. Transcripts can contain up to 240,000 characters.
2. Build the scope from current requests and the preceding working version. Keep unchanged IDs and require transcript evidence for new, modified and removed work. Unclear targets become questions. Offline processing accepts up to 40 new requirements per meeting and 120 active requirements across meetings. A larger working scope than the 40-item live response limit must stay offline. Recheck speaker attribution, negation, compound requests and inferred acceptance checks before approval.
3. For directory projects, check individual requirements against `POST /evidence/offline` on the loopback Knowledge Brain. Related passages are leads for reviewers. Only a supported procedure can justify configuration. Learning projects skip directory retrieval and require LMS evaluation. Missing evidence requires discovery.
4. Group related flows by capability and verified support. A simple verified package starts at 2–5 hours plus 1–2 per related flow. Other work allows 2–4 hours for discovery plus 6–12 hours for conditional implementation and testing. Complex items allow 4–8 plus 12–28 hours. Additional flows add 3–6 hours or 4–9 for complex work. Discovery is shared. The ranges assume sample data, access and one review cycle. They include conditional work and require human validation. Use the proposal's schedule impact for the net change. Package totals repeated next to related requirements should only be counted once.
5. Compare with the preceding version and separately flag new or changed requirements against the latest approved version. Preserve compatible estimates for unchanged tasks. Omission alone cannot withdraw a requirement. Flagged items require separate quotation and human review. The displayed subtotal covers entire flagged tasks, including modified work. It is included in the total.
6. Draft the proposal. It includes deliverables, assumptions, estimated effort and approval steps. The human-controlled review transitions, immutable history, revision checks and export gate apply to both modes. The service does not send proposals to customers.

### Failures and retries

Retry the **same** meeting. A failed attempt retains its stage and a sanitized error. Failures from older versions may lack stage or field details. A live retry can reuse validated analyst, scope, estimate and validation handoffs stored privately in SQLite when their inputs, prompt, schema, model and provider match. The documentation step rechecks current sources. Checkpoints clear after a successful draft. Offline retries recompute locally and never use live checkpoints. The lease prevents competing attempts and expires after 30 minutes without progress. Failed attempts stay in history.

The Gemini adapter distinguishes malformed response envelopes, invalid JSON and schema violations. Validation errors report trusted field paths and error categories only. The scope contract requires arrays, nonblank text, exact enum types and IDs such as `R-1`. Equivalent spellings such as `R1` and `non-functional` are normalized before strict validation. Missing values, invalid numbers, unknown fields and duplicate or conflicting IDs remain errors. No requirement or quote is filled in to satisfy a schema. These checks use mocked provider responses. An older generic error does not establish which field failed.

### Scope reconciliation contract

Gemini receives `application/json` with a `responseJsonSchema` generated from `models.Scope`. All eight arrays are mandatory even when empty. Unexpected properties, duplicate keys, nulls and mistyped values fail validation.

| Array | Contents |
|---|---|
| `objectives`, `deliverables`, `exclusions`, `constraints`, `assumptions`, `questions` | Strings, each 1–3,000 characters after trimming |
| `requirements` | At most 40 objects with string fields `id`, `description`, `kind`, `acceptance`, `quote`. The kind is `functional` or `nonfunctional`. |
| `removals` | Objects with string fields `requirement_id` and `quote` |

The provider schema describes ID format in words. The adapter enforces the canonical `R-` prefix and a positive decimal number without leading zeros, plus nonblank text and length checks. The workflow checks quotations against the transcript and removals against the preceding scope. For example, an absent acceptance field now yields a path such as `requirements[0].acceptance (missing)` without recording the returned content. An interrupted or truncated response is reported separately. No automatic retry or provider switch follows a validation failure.

## Evidence for the assignment

The three files under `fixtures/` are synthetic samples. Import the first two into the same project and process the first before starting the follow-up. The applicant still needs three real role-play recordings with a friend and their transcripts, including a follow-up to the first meeting.

`tests/test_meetings.py` exercises the service through HTTP using isolated SQLite storage and test-only model and Brain responses. From this folder, use the root Python environment with the repository root on `PYTHONPATH`, then run `python -m pytest -q`.

`evaluation/cases.json` contains 20 synthetic held-out scenarios. The shared live runner invokes `evaluation/live.py` against isolated services. It scores case-specific content anchors and the draft export gate and retains the document and a human review rubric. A keyword screen cannot verify nuanced commercial language or product fit. Those require human assessment against the transcript and cited sources. Generating any live artifact or measuring real model quality, latency, usage or cost requires a credential and authorized usage for the selected provider. Recording and transcribing the genuine role-plays is independent of that key.

