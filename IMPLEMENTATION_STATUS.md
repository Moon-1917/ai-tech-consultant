# Submission audit · 14 December 2026

**Decision — ready for an offline walkthrough. Assignment evidence remains incomplete.** The applicant supplied a deadline of 14 December 2026 at 6 PM IST. This checklist is separate from the four required write-up files.

## Functional audit

| Area | Verified and fixed | Boundaries |
|---|---|---|
| Knowledge Brain | The crawler spaces requests, batches due articles and persists each successful article. Fixed malformed retry delays, unbounded text nodes, nested sitemap failures, stale 404/410 sources and outdated image context. The conversational UI and HTTP API use the existing SQLite corpus and local TF–IDF/SVD hybrid search; inbox offline drafts call the same local `/chat` endpoint. Partial batches report partial coverage. | The working corpus has 1,556 active web articles and 9,759 indexed chunks. Article 12000030833 returned HTTP 404. Neither this checkout nor its configured data directory contains a ChromaDB collection; the attachment's ChromaDB requirement is unmet, and no existing vector store was replaced or rebuilt. |
| Evidence and expert review | In the ten-question check, seven direct extracts and one partial answer had current citations. Two needed clarification. Three additional role-specific questions returned distinct procedures. Unsupported cases were checked on a private copy. The current hybrid retrieves the labeled article in the top six for 15/18 queries (MRR 0.736). | The original four escalation records and one approval are preserved. The 67-scenario rule-based quality run passed all configured assertions in 8/24 Knowledge queries and 8/24 chat cases. Claude answer quality is unmeasured. |
| Screenshots | Five public screenshots genuinely processed with SmolVLM and Windows OCR. Checked labels are searchable and cite their original article. See the [pilot](task1-knowledge-brain/README.md). | Five ready, 6,227 pending, five restricted, zero failed. Small text requires review. Cloud vision was disabled. |
| Inbox | Keyless deterministic mode classifies locally, retrieves documentation for each recognized issue, cites sources and saves drafts for review. Verified the four screenshot topics together against a copy of the real local corpus: four documented issue responses and seven source links. Gemini and Claude remain opt-in. Human replacement and the 20 consecutive same-engine approval rule remain active. | No real delivery. The saved human replacement followed escalation. It cannot earn an unchanged-draft approval. Eight categories remain at zero. Live AI evaluation and prompt improvement still need real comparisons. The latest offline rubric met 4/21 Inbox cases end to end; draft, offline mode, source trace, no-status-claim and review-gate assertions passed all 21, while topic coverage remains 4/21. |
| Approval policy | The 19th approval keeps the gate closed. The 20th human approval unlocks only subsequent eligible low-risk how-to replies. Edits, replacements, rejection and quality failures revoke the applicable streak. Other categories require human review. | Evidence and intent checks reduce risk. A model can still misclassify a new email. |
| Meetings | The offline path completed six stages with the local Knowledge index. A synthetic directory follow-up added two requirements and a provisional 18–41 hours. History, approval and export checks passed. | Gemini scope validation now reports safe field paths. The earlier generic error discarded the rejected field. Live Gemini and Claude generation remain unverified. |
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
| Meaningful commits over four days | Partially satisfied | Check actual Git timestamps. No dates were backfilled. |
| Ten-minute demo with face for first 30 seconds and one failure | Missing | [Recording guide](DEMO.md) is available. No demo file found. |
| Individual 30-minute live review and 10–30 hidden cases | Unverified | Rehearse one change and re-run a focused test. Only the evaluator can verify this. |

## Verification and priorities

On 14 December, `python verify.py` passed 275 tests with zero failures and no skips: shared and HTTP integration 55, Knowledge 96, Inbox 45 and Meetings 79. Inbox compilation, frontend type checking and Vite build passed. A no-key HTTP run against an isolated copy of the saved Knowledge Brain corpus drafted one four-issue inbox email with seven sources and kept it for human review. Restarting the working dashboard preserved the row hashes across all tables in the inbox, knowledge, meetings and usage databases. Windows verification on isolated data also covered three offline transcript replays, project baselines, six scope and estimate downloads, the proposal approval gate and version history in Edge. Provider regressions used fixtures. No live model quality is inferred from these checks. Image measurements above refer to the earlier corpus snapshot.

1. **Critical.** Resolve the Claude and comparison evidence gap with the evaluator within the zero budget. Record three genuine role-plays, use their transcripts and record the demo. Never describe mocked output as live.
2. **High.** Confirm the saved failing workflow with authorized model access if available. Review actual answers and image interpretation. Preserve the complete chat history and verify the rejected-answer example.
3. **Medium.** Recheck the missing source and test fresh retrieval cases. Explain the actual commit timeline. Practice a live change.
4. **Low.** Track the Starlette test-client deprecation and Node SQLite experimental warning.

Submit the existing repository link, four write-up files and video through the provided submission channel. Keep secrets, customer data and private recordings out of Git. The official threshold is 80/100 overall and at least 60% in each rubric section. Only the evaluator awards marks.
