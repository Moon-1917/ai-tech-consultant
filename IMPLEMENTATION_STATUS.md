# Submission audit · 13 December 2026

**Decision — ready for an offline walkthrough. Assignment evidence remains incomplete.** The applicant supplied a deadline of 14 December 2026 at 6 PM IST. This checklist is separate from the four required write-up files.

## Functional audit

| Area | Verified and fixed | Boundaries |
|---|---|---|
| Knowledge Brain | The crawler spaces requests, batches due articles and persists each successful article. Fixed malformed retry delays, unbounded text nodes, nested sitemap failures, stale 404/410 sources and outdated image context. Partial batches report partial coverage. | The installed sync indexed 1,559 of 1,560 web articles. Article 12000030833 returned HTTP 404. Recheck at the next authorized sync. No new crawl was run. |
| Evidence and expert review | In the ten-question check, seven direct extracts and one partial answer had current citations. Two needed clarification. Three additional role-specific questions returned distinct procedures. Both unsupported cases went to expert review on a private copy. | The original four escalation records and one approval are preserved. The 18-question source test remains at 15/18. Claude answer quality is unmeasured. |
| Screenshots | Five public screenshots genuinely processed with SmolVLM and Windows OCR. Checked labels are searchable and cite their original article. See the [pilot](task1-knowledge-brain/README.md). | Five ready, 6,227 pending, five restricted, zero failed. Small text requires review. Cloud vision was disabled. |
| Inbox | Strict TypeScript ingestion, classification, intent, risk, urgency, knowledge lookup, review, feedback versions and simulated sends work offline. Fixed a discrepancy between draft scoring and delivery checks for credential requests and unsupported links. Human replacements without prior drafts can contribute style feedback. | No real delivery. The saved human replacement followed escalation. It cannot earn an unchanged-draft approval. Eight categories remain at zero. Prompt improvement still needs a real comparison. |
| Approval policy | The 19th approval keeps the gate closed. The 20th human approval unlocks only subsequent eligible low-risk how-to replies. Edits, replacements, rejection and quality failures revoke the applicable streak. Other categories require human review. | Evidence and intent checks reduce risk. A model can still misclassify a new email. |
| Meetings | Intake, six stages, evidence, hour ranges, changes, review, version history and export were checked. Fixed lost failure stages, baseline loss after editing approvals, quote-only changes counted as scope growth, malformed source acceptance, premature validator calls and transcript trimming. | The saved meeting remains blocked at revision 1. Its exact Gemini HTTP 400 explanation was discarded by the old adapter. An isolated copy reached draft with mocks. New attempts record the failing stage. No live retry. |
| Dashboard | All five pages use actual API data. The overview checks health separately from credentials. Knowledge shows sync failures. Inbox separates draft, approval and simulated delivery. Meeting stages use observed state. Evaluations keep unmeasured values blank. | Checked 320, 390, 820, 1,050 and 1,440 px with headless Edge. Reduced motion, keyboard menu, accordions, forms and review actions were exercised. No exhaustive accessibility certification. |
| Evaluations | The runner no longer lets a plan erase the last scored summary. It exposes returned model identities, validates input rates and suppresses incomplete aggregate latency and cost. | No real two-model scores, live latency or provider charges were measured. See [EVALS.md](EVALS.md). |

## Assignment evidence

| Requirement | Status | Evidence or action |
|---|---|---|
| One repo, typed languages, separate services, one-command Windows launch | Satisfied | Python for Knowledge and Meetings, strict TypeScript for Inbox, React desk, HTTP clients, launcher and health checks |
| Crawl, daily sync, removals, citations, escalation and expert feedback | Partially satisfied | Functional offline tests and an existing real crawl. Source coverage and genuine answer quality are incomplete. |
| Screenshot understanding | Partially satisfied | Five reviewed local examples verified through retrieval and the dashboard. Corpus-wide coverage and provider vision comparisons remain open. |
| Inbox, 50+ emails, review, simulated delivery and 20-approval rule | Satisfied | 51 distinct synthetic emails across eight categories. Includes 20 held-out cases. |
| Measurable prompt improvement and rollback | Partially satisfied | Versioning, candidate comparison and rollback implemented. Real before/after improvement unverified. |
| Scoping, estimates, proposals, changes and approval | Partially satisfied | Offline flows and real API wiring pass. Live output and genuine transcripts still needed. |
| Claude at the center and model choice justified with numbers | Partially satisfied | Claude profile for all three tasks exists. Current Gemini development configuration alone cannot fulfill this rule. |
| At least 20 labeled evaluation cases per task | Satisfied | 21 Knowledge, 20 Inbox and 20 Meetings |
| Compare two models on quality, cost and latency | Missing | 122 planned case runs per pair. Live runs excluded by the zero budget. |
| Three recorded role-plays with a friend including a follow-up | Missing | No recordings in the project. The text fixtures are synthetic. |
| README, DESIGN, EVALS, AI_LOG and architecture diagram | Partially satisfied | Four Markdown files provided. Live evidence is missing. Confirm the personal AI rejection example against the original conversation. |
| One AI tool and complete conversation history | Unverified | Codex log excerpts are available. Retain all full threads for the reviewer. |
| Meaningful commits over four days | Partially satisfied | Genuine dates include 12 and 13 December. No dates were backfilled. |
| Ten-minute demo with face for first 30 seconds and one failure | Missing | [Recording guide](DEMO.md) is available. No demo file found. |
| Individual 30-minute live review and 10–30 hidden cases | Unverified | Rehearse one change and re-run a focused test. Only the evaluator can verify this. |

## Verification and priorities

`python verify.py` passed 178 tests with zero failures. Shared and HTTP integration 27, Knowledge 87, Inbox 37 and Meetings 27. Inbox compilation, frontend type checking and Vite build passed. An isolated Windows launch covered 15 GET routes and four offline queries. Headless Edge checked role selection, assignment, screenshot citations and mixed evidence on desktop and mobile. The integration suite uses real service calls and mocked model transports. Row digests checked existing articles, images, approvals, mail, meetings and usage.

1. **Critical.** Resolve the Claude and comparison evidence gap with the evaluator within the zero budget. Record three genuine role-plays, use their transcripts and record the demo. Never describe mocked output as live.
2. **High.** Confirm the saved failing workflow with authorized model access if available. Review actual answers and image interpretation. Preserve the complete chat history and verify the rejected-answer example.
3. **Medium.** Recheck the missing source and test fresh retrieval cases. Explain the actual commit timeline. Practice a live change.
4. **Low.** Track the Starlette test-client deprecation and Node SQLite experimental warning.

Submit the existing repository link, four write-up files and video through the provided submission channel. Keep secrets, customer data and private recordings out of Git. The official threshold is 80/100 overall and at least 60% in each rubric section. Only the evaluator awards marks.
