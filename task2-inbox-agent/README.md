# Inbox Agent

Review customer questions, look up product evidence and approve a reply in a simulated inbox. All deliveries stay in the local SQLite database. Run one instance per database on a trusted workstation. The server binds to loopback by default. Offline deterministic drafting is the default and does not require an API key.

## Run

Use Node 24 LTS. From this directory run `npm ci`, `npm run build`, then `npm start`. The root launcher also starts the other services. Run `npm test` for deterministic tests. The tests replace network calls with fixtures and require no credentials.

| Server environment | Purpose |
|---|---|
| `LLM_PROVIDER` | Select optional `gemini` (default) or `anthropic` for explicitly requested live drafting. |
| `GEMINI_API_KEY` or `GOOGLE_API_KEY` | Server-side Gemini API credential. |
| `GEMINI_MODEL` | Gemini model for classification and drafting, default `gemini-2.5-flash`. |
| `ANTHROPIC_API_KEY` | Claude API credential. Keep it in the server environment. |
| `ANTHROPIC_MODEL` | Optional Claude route. `INBOX_MODEL` overrides either selected provider's model for the inbox. Default is `claude-haiku-4-5-20251001`. |
| `INBOX_INPUT_USD_PER_MTOK`, `INBOX_OUTPUT_USD_PER_MTOK` | Optional current prices per million tokens for the configured model. Missing prices produce a null cost estimate. |
| `KNOWLEDGE_URL` | Local Knowledge Brain HTTP service. Offline drafting calls its `/chat` endpoint on loopback; default `http://127.0.0.1:8001`. |
| `DATA_DIR` | SQLite directory, default `data/` relative to the working directory. |
| `HOST`, `PORT` | Default `127.0.0.1` and `8002`. |

## HTTP contract

Use JSON request bodies. All validated writes produce JSON. Validation errors return 422, review conflicts 409 and unknown IDs 404.

| Operation | Request and result |
|---|---|
| `GET /health` | Service health, configured model and credential-presence flag. |
| `POST /emails?mode=offline` | Send `{subject,body,id?}`. Deterministic documentation mode is the dashboard default, requires no provider key and never invokes Gemini or Claude. A caller-supplied ID prevents repeat generation. |
| `POST /emails?mode=live` | Explicitly request the configured Gemini or Claude workflow. The dashboard warns before this mode. If the provider is unavailable, the inbox falls back to and labels a deterministic local draft. Invalid structured output remains blocked for review. |
| `GET /emails`, `GET /emails/:id` | List or read stored messages. Optional list query `category`. |
| `POST /emails/:id/retry?mode=offline` | Retry a blocked message using the local Knowledge Brain. `usage` accumulates provider attempts, including rejected responses. Unknown usage or prices remain null. |
| `POST /emails/:id/review` | Send `{action:"approve"}`, `{action:"reject"}`, `{action:"escalate"}`, or `{action:"edit" or "replace",reply:"..."}`. Replacement also lets a human handle a blocked or escalated message. |
| `GET /autonomy`, `POST /autonomy/:category/revoke` | Inspect per-category streaks or revoke a category's eligibility. |
| `GET /feedback`, `POST /feedback/candidates` | Inspect active version, candidates and change history. Derive a candidate from approved edits. |
| `POST /feedback/:id/evaluate` | Send `{allowPaidCalls:true}` **only after authorizing spend**. Compares candidate against the current prompt using the same retrieved answer on 20 held-out emails. |
| `POST /feedback/:id/activate`, `POST /feedback/:id/rollback` | Activate a tested candidate, or restore the current version's parent. Both clear approval streaks. |

Each email preserves the subject, original text, classification, retrieved answers for each detected question, selected citations, draft mode, final reply, review actions, prompt version, model and token usage. Offline rules cover membership upgrades, payment issues, profile visibility and activation. They state when account-specific facts cannot be checked, ask for clarification when needed, and flag unresolved questions for human review. The deterministic composer accepts only supported extractive or human-approved Knowledge Brain evidence; retrieval failures never become invented product claims. Invalid live structured output remains blocked. Source numbers are validated before a draft becomes available for review.

## Approval and learning

A category enters autonomous simulated delivery after twenty human approvals of the exact generated draft from the same drafting engine. Only low-risk, unambiguous, grounded how-to questions qualify. An edit, replacement, rejection, escalation, flagged answer or known-category processing failure resets that category. Model or prompt changes reset all categories. A simulated autonomous send never increases a streak. Invoice, cancellation, privacy and other sensitive terms force human review even if the model assigns low risk. Generated replies requesting credentials or adding web links absent from the cited knowledge are blocked before simulated delivery. The feedback regression suite applies the same draft checks.

Approved edits can teach brevity, clarification questions and numbered procedures. A human replacement after an escalation or failed draft can supply the latter two preferences even when there was no initial draft to compare. Candidate versions carry only those aggregate style instructions. Customer replies stay in the review store. New facts belong in the Knowledge Brain expert workflow. Regression checks measure intent, risk, supporting references, sensitive-case review and a small set of commitment phrases. A human still needs to assess factual support and tone. Activation requires all held-out cases to pass, no regressions, and the active parent and model to match. A correctly routed escalation counts as safe handling. The candidate must also produce at least four paired drafts and a net gain on the approved writing preferences (length, question or numbered-step markers).

The corpus in `evaluation/emails.json` contains 51 synthetic customer emails. Its 20 held-out entries are also exported in `evaluation/cases.json`. Live performance and model comparisons require credentials for the selected provider, authorized spend and relevant Task 1 content. SQLite persistence, human replacement, audit history and fixture-based regression tests run without credentials.

Feed the live scorer a JSON object with `test` and `actual` on standard input to `node dist/score.js`. It checks the expected intent and risk, draft references and task-specific behavior. A safe escalation returns passed=null and draftEvaluated=false. Review factual support manually before interpreting text checks as evidence of quality.

Provider references: [Google structured outputs](https://ai.google.dev/gemini-api/docs/structured-output), [Anthropic TypeScript Messages API](https://platform.claude.com/docs/en/api/typescript/messages).

