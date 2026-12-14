# Design

## One knowledge service for three jobs

A consultant answering a customer email and a consultant estimating a new feature need the same product facts. If each keeps a different copy of a help article, a deleted setting can survive in both a support reply and a proposal. This application gives one service responsibility for deciding which facts are current. Two other services ask it questions over HTTP. A human can inspect their evidence and intervene before the business makes a commitment.

The primary operator works at a trusted workstation. A small team can evaluate the workflow locally without configuring an external mailbox, a hosted database or a deployment. The browser exposes four jobs: find a documented answer, approve an email, review a project and inspect evaluations. The overview counts records from the APIs. Saving a meeting transcript is independent of processing it, so an outage cannot erase the input.

```mermaid
flowchart LR
    U[Local operator] --> W[React desk / Python gateway]
    W --> K[Knowledge Brain · Python]
    W --> I[Inbox Agent · TypeScript]
    W --> M[Meeting to Scope · Python]
    S[Help center + images] --> K
    I -->|POST /query| K
    M -->|POST /query| K
    K --> D1[(Knowledge DB)]
    I --> D2[(Inbox DB)]
    M --> D3[(Meeting DB)]
    K & I & M --> P[Gemini development or Claude assignment mode]
```

## Why these boundaries

A browser session can end mid-meeting. Intake and review therefore save to disk independently of model generation. A failed provider request must leave a transcript that can be retried, a draft that can be inspected or a question that can be answered by an expert. Each service owns its own SQLite transactions. The gateway forwards requests without copying business logic. Its overview checks actual API health. It reports credential configuration separately because a healthy server cannot prove provider access.

The assignment profile selects Claude for classification, evidence synthesis, visual interpretation and the meeting agents. Haiku is the initial candidate for routine extraction. Sonnet is the comparison candidate for ambiguous requirements and multi-step reasoning. These are hypotheses pending measurements. A single provider switch covers the whole application. Gemini enabled development while Claude credits were unavailable. Provider selection is not silently switched. The Inbox has a separately labeled deterministic offline fallback on provider unavailability; schema violations remain blocked.

## Keeping evidence current

The crawler reads the Brilliant Directories sitemap and deduplicates URLs. It checks robots rules, hosts and redirects, limits response sizes and spaces requests. HTTP 429 and transient server errors use bounded backoff. A stale slug gets one same-ID numeric fallback. Two missing checks defer the same version for seven days. A missing page leaves historical rows intact but unavailable to search. Failed discovery preserves the inventory. A file lock serializes syncs and each page commits separately.

The parser keeps headings, text, image references and context. Cloud vision requires explicit configuration. The separate Windows worker processes selected pixels with SmolVLM and OCR on CPU. A reviewed label must match recognized text and a specific image digest. Search joins active images to their reviewed description, model, context and original article. Pending or changed screenshots cannot supply reviewed answers.

SQLite persists source and expert versions. A changed corpus invalidates cached TF–IDF and truncated-SVD vectors. Hybrid ranking selects up to six passages. Specific procedural queries favor matching headings and sections in workflow order. Reviewed screenshot labels can supplement text from the same article. Other queries favor diverse sources. The existing similarity cutoff stays in place for ordinary matches. The source checkout and configured data folder contain SQLite-backed chunks but no ChromaDB collection; this implementation reuses the existing local index and does not create or rebuild another vector store.

The dashboard defaults to offline extraction. It copies supported steps and warnings, withholds incomplete workflows and asks for the role when procedures differ. The API defaults to the configured model with an extractive fallback on provider errors. Claude remains the assignment provider. Generated claims require verbatim quotes, valid identifiers and active sources. The service checks numbers and UI labels, but these checks cannot establish full entailment.

An exact, consistent approval returns the human wording and immutable citation. Insufficient evidence opens or reuses a case. Diagnostic codes distinguish low confidence, pending pixels and invalid citations. Legacy clients see partial answers and clarifications as escalated, without an invented case ID. Both require human review.

## A human-controlled inbox

The inbox accepts a subject, body and optional idempotency ID. Its default offline path uses deterministic intent and risk rules, splits common multi-question messages, and asks the loopback Knowledge Brain chat endpoint for each issue. The typed client validates each response and its sources. A local documentation composer uses only extractive or human-approved evidence; missing facts and retrieval failures become clarification or human-review items. It never infers payment, account or activation state from the email. A live Gemini or Claude workflow requires explicit mode selection and credential configuration; any deterministic fallback is labeled separately. Invalid structured output remains blocked. The operator sees the original email alongside per-issue evidence, the selected mode and the draft.

Each review records its action, original wording and final reply. Only a grounded, unambiguous, low-risk how-to reply qualifies for autonomous handling. Twenty consecutive unchanged human sends in that category unlock the next eligible simulated send. The twentieth approval itself is a human action. A correction, escalation, rejection or relevant quality failure resets the streak. Historical prompt and model identities prevent approvals earned under an earlier configuration from silently transferring. Delivery is local to the simulated mailbox.

Approved edits and replacements can suggest a versioned style change. The candidate can shorten a reply, use numbered steps or ask for clarification. Candidate and baseline run against the same held-out cases and evidence before activation. A rollback restores the parent version and clears eligibility. Operators teach product facts through expert approval. Draft checks reject unsupported links, requests for credentials and potential unauthorized commitments. These text checks cannot guarantee that a reply is correct. Real sending was omitted because it needs mailbox authentication, delivery receipts and reconciliation after a timeout.

## Turning a conversation into a reviewable scope

The intake API assigns meetings to a named project and saves a version. The analyst reads overlapping passages and carries evidence quotes into the scope. The next agent identifies deliverables, constraints, questions and acceptance criteria. Every new or modified requirement must reference the transcript. A follow-up that omits a prior requirement needs explicit removal evidence. These checks force a failed handoff into the open instead of silently dropping work.

For each requirement the service asks the Knowledge Brain whether an existing feature covers it. A configuration recommendation needs evidence. The estimator returns tasks, dependencies and low/high effort ranges. Deterministic validation rejects broken dependency order and inverted ranges. A separate validation pass compares the work with the last approved scope and marks items needing a new quote. The proposal agent converts that context into a business summary, deliverables, commercial assumptions and next steps. The hour range remains an estimate. The operator owns the commercial decision.

The review API carries a revision number. A stale approval returns a conflict. Approval unlocks the proposal download. Editing the approved version creates a new draft and closes that gate. Scope, estimates, proposal and history remain separately inspectable. The initial version, change history and export rules let a reviewer answer two different questions: what the client asked for and what the business agreed to deliver.

Processing records six stages. A failed retry keeps the last known stage and a sanitized diagnostic. Older meetings can have no stage, so the timeline shows the uncertainty. A lease prevents an abandoned worker from overwriting a newer retry. An approved revision stays available as the commercial baseline even after later edits return that meeting to draft.

## Providers, operation and boundaries

The Python services share a typed adapter. The inbox implements the same contract in TypeScript. Claude uses a required response tool and validates its arguments. Gemini receives a JSON response schema. Its estimate request omits numeric and array bounds to reduce schema complexity. Local validation retains them. The previous Gemini HTTP 400 lost its provider detail, so the exact cause remains unknown. Both paths support bounded retries and usage accounting. Only servers read credentials. Configured per-million-token rates enable cost estimates when token counts exist.

The one-command launcher installs the Python environment and locked Node dependency trees, builds the TypeScript applications and starts loopback services. Knowledge and meeting API documentation is generated at ports 8001 and 8003 under `/docs`. The inbox contract lives in its task README. The browser gateway proxies all three services under its own origin. All three databases are independent, so a failed email draft can be retried without rewinding a knowledge sync or a proposal approval.

A different business can configure its sitemap and article path, then adapt selectors and screenshot host rules to its own help center. Multi-user identity, real mail delivery, payments, OCR of unsupported media and production hosting are outside this local implementation. A practical next improvement is a persisted retrieval index that can update individual chunks and compare ranking changes on a broader set of labeled sources. Another is collecting expert corrections from real support traffic to supplement the synthetic held-out cases.
