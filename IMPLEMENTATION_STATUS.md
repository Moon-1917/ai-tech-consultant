# Assignment traceability · 12 December 2026

The official assignment specifies Claude. Gemini is the requested development provider. Live generation was excluded from this run. The table distinguishes software checks from evidence the applicant still needs to supply.

| ID | Requirement and implementation | Related files | Verification method | Implementation | Test result |
|---|---|---|---|---|---|
| K1 | Resumable first crawl, hierarchy and structured content | task1-knowledge-brain/crawler.py, store.py | Pilot, full crawl, retry | Implemented | 1,559 of 1,560 indexed, one upstream 404 |
| K2 | Contextual screenshot descriptions and article links | task1-knowledge-brain/crawler.py, consultant_ai.py | Image fixtures and public attachment check | Implemented, opt-in | Offline passed, live interpretation pending |
| K3 | Daily additions, updates, removals, lock and checkpoints | task1-knowledge-brain/main.py, crawler.py | Sync boundary tests | Implemented | Passed with fixtures |
| K4 | Cited chat, escalation, approved knowledge and API | task1-knowledge-brain/main.py, retrieval.py, README.md | Citation tests, HTTP integration, retrieval benchmark | Implemented | Offline passed, hybrid hit 14/18, live pending |
| I1 | Typed classification and grounded drafts via Task 1 | task2-inbox-agent/src/clients.ts, gemini.ts, service.ts | Both provider contracts and HTTP | Implemented | Offline passed |
| I2 | Review actions, stored edits, prompt regression and rollback | task2-inbox-agent/src/store.ts, evaluate.ts | Unit tests and restart test | Implemented | Offline passed, real prompt comparison pending |
| I3 | 20 consecutive matching approvals and revocation | task2-inbox-agent/src/service.ts | Boundary, reset and risk tests | Implemented for simulated delivery | Passed |
| I4 | At least 50 realistic customer emails | task2-inbox-agent/evaluation/emails.json | Dataset checks | 51 synthetic records | Passed |
| M1 | Long transcript analysis and product checks by HTTP | task3-meeting-to-scope/workflow.py, models.py | Agent and integration tests | Implemented | Offline passed |
| M2 | Scope, developer hours, proposal and follow-up changes | task3-meeting-to-scope/workflow.py, main.py | Follow-up and export tests | Implemented | Offline passed |
| M3 | Human editing, approval, versioned history | task3-meeting-to-scope/store.py, frontend/src/Meetings.tsx | Revision, export and UI checks | Implemented | Offline passed |
| M4 | Three role-plays with a friend, including a follow-up | task3-meeting-to-scope/fixtures, DEMO.md | Applicant records and imports transcripts | BLOCKED on participation | Synthetic practice only |
| X1 | Named languages and task folders, Windows startup, UI | start.py, gateway.py, frontend/src | Build and HTTP checks | Implemented | Local startup passed |
| X2 | Two-model comparison per task, quality, cost and speed | evaluation/compare.py, EVALS.md | 21 + 20 + 20 cases per model | Runner implemented | Gemini NOT RUN by request, live Claude BLOCKED |
| X3 | Founder-facing write-up, diagram, AI usage and limits | README.md, DESIGN.md, EVALS.md, AI_LOG.md | Review contents and final pagination | Markdown provided | Final layout and personal AI rejection evidence pending |
| X4 | Genuine history over four days and complete Codex record | Git log, AI_LOG.md | Check dates and retain conversation | Partial | Single-day history so far, chat export pending |
| X5 | Demo up to 10 minutes with face first 30 seconds and a failure | DEMO.md | Applicant records video | Script ready | Recording pending |
| X6 | Individual 30-minute review with a live change and hidden cases | DEMO.md | Reviewer questions and 10–30 unseen cases | Practice guide ready | External review pending |

## Verification boundary

The initial integrated checkpoint passed 74 deterministic tests. The full comparison requires funded access to Claude and explicit permission for provider usage. Gemini credentials were recognized during development. The model catalog was checked without generating content. The operator chose a benchmark plan without billable generation. See [evaluation evidence](EVALS.md) for measurements and failure cases.

The official rubric allocates 15 points for problem thinking, 20 for design, 15 for code, 15 for prompting and feedback, 20 for evaluation, and 15 for writing and demo. The required threshold is 80/100 overall and at least 60% per part. Final scoring belongs to the evaluator.

