# Evaluation report · 14 December 2026

## What has been measured

Two questions guide this evaluation. Can the system find the right product evidence? Can it preserve the operator's decisions when a model, a service or a reviewer makes a mistake? The first test uses public articles. The second uses deterministic responses, real application logic, HTTP and temporary SQLite databases. Live comparison of generated answers is a separate step.

The current offline run used the saved local snapshot: 1,556 active web articles and 9,759 chunks. Article 12000030833 previously returned HTTP 404 at both its slug and numeric links. No full recrawl was run for this measurement. Image-processing counts below refer to the earlier reviewed pilot and have not been refreshed in this run.

### Retrieval from the actual help center

Each method searched the same 18 questions with known article IDs. A hit requires the labeled article among the first six results. MRR averages reciprocal first-hit rank, counting misses as zero. Index construction took 8.87 seconds on this run.

| Ranking method | Source in first six | MRR | Median warm search |
|---|---:|---:|---:|
| TF–IDF | 14/18 | 0.630 | 34.4 ms |
| Truncated SVD | 9/18 | 0.319 | 31.1 ms |
| Hybrid (current) | 15/18 | 0.736 | 43.5 ms |

The three hybrid misses are KB-10, KB-13 and KB-16. Latencies are warm local search medians; environment and index build can affect them. These results measure retrieval only.

### Direct answers and screenshot checks

Of ten requested questions, seven received direct extracts and one received partial examples. Permissions and troubleshooting needed clarification. Two additional unsupported requests reached expert review. The three membership roles returned distinct procedures. The [offline probe](task1-knowledge-brain/evaluation/offline_answers.py) records passages, answers and citations using an isolated SQLite copy.

SmolVLM Q8 and Windows OCR processed five public screenshots in 5.2–25.1 seconds each on CPU. All five yielded reviewed labels. “Generate Logo with AI” appeared in the dashboard screenshot and was absent from its article text. Small OCR errors required review. These results do not measure general vision accuracy.

With the default local data directory populated, reproduce this measurement from the repository root in PowerShell.

```powershell
.venv\Scripts\python.exe task1-knowledge-brain\evaluation\retrieval_bench.py
```

### Deterministic tests

The December 14 `python verify.py` run passed 275 tests with zero failures and no skips: shared and HTTP integration 55, Knowledge Brain 96, Inbox Agent 45, and Meeting-to-Scope 79. Inbox TypeScript compilation, frontend type checking and the Vite production build passed. Run `python start.py --setup-only` followed by `python verify.py`. Verification strips provider credentials and rebuilds the inbox. Starlette warns about the test client and Node marks SQLite experimental.

The integration test starts the three services on loopback ports with temporary databases. A question first becomes an escalation. An expert approves an answer. The inbox and meeting services then receive the same citation over the Knowledge API. The test edits a draft, restarts the inbox and checks that the final reply survived. It also checks that a duplicate send fails and that a proposal download requires review and approval. The model transports in this test are fixtures.

Other tests exercise invalid JSON, missing credentials, invalid source references, a deleted article, an interrupted sync, overlapping transcripts, changed requirements, stale approvals and the boundary between the twentieth human send and the next eligible simulated send. None of these tests measures the quality of a live model.

### Offline Inbox demonstration · 14 December

A deterministic HTTP run used a private copy of the local Knowledge Brain database and no provider credentials. One synthetic email reproduced the four screenshot topics: plan upgrade, payment failure, membership activation and profile visibility. The Inbox returned a deterministic draft for human review, four documented issue responses and seven source URLs. This verifies the local application path and citation metadata; it is not a Gemini or Claude generation result.

A separate 67-scenario, 91-run HTTP rubric is recorded in [offline-results.json](evaluation/offline-results.json). It is a rule-based diagnostic, not a model evaluation. Cases meeting every configured assertion: Knowledge query 8/24 (median 62.16 ms), Knowledge chat 8/24 (61.22 ms), Inbox 4/21 (91.76 ms), Meetings 9/22 (754.23 ms across 16 timed cases). Retrieval source-at-six was 15/18 with MRR 0.736. Query/chat image checks were 0/1; concept checks 7/20; Inbox topical checks 4/21; meeting requirement anchors 9/16. Inbox draft, offline-mode, review-gate, source-trace and no-customer-status-claim assertions each passed 21/21. These remain failing quality evaluations despite the passing unit suite. The run made no model calls and reports zero provider charges; local compute cost was not measured.

The supplied master prompt also asks for ChromaDB retrieval. No ChromaDB collection exists in the checkout or configured data folder; this version reuses SQLite chunks and the measured TF–IDF/SVD hybrid index. ChromaDB integration remains incomplete. No new collection was created over the saved corpus.

## Model benchmark plan

| Suite | Cases per model | Automatic checks | Human review |
|---|---:|---|---|
| [Knowledge](task1-knowledge-brain/evaluation/cases.json) | 21 | Expected article, key concepts, missing-evidence escalation, screenshot reference | Read the cited passage and check each claim against it |
| [Inbox](task2-inbox-agent/evaluation/cases.json) | 20 | Category, risk, source IDs, review gate, unsupported commitments | Check whether the draft solves the request in a professional tone |
| [Meetings](task3-meeting-to-scope/evaluation/cases.json) | 20 | Scenario-specific terms, change sets, scope exclusions and export gate | Compare each requirement with the transcript, then review feasibility and effort |

The inbox has 51 synthetic emails including the 20 held-out cases. The three example transcripts are synthetic development inputs. Genuine recorded meetings remain a separate assignment deliverable. The regression gate for a proposed inbox writing change compares the candidate against its parent on the same messages and retrieved facts. Evaluate that change separately from changing the base model.

### Review protocol

Freeze the public source snapshot and prompt versions before a comparison. Run both models against the same IDs. Keep unscored, blocked and failed cases visible. A missing prerequisite is unscored. A returned answer that violates a required check fails. Review the same outputs without the model name visible. Mark each as usable, needs correction or unsafe. Record the failing claim, email commitment or scope item and the evidence behind that decision. Report the number reviewed with each rating.

Judge a reply usable only if it addresses the intent, cites support for product facts and respects approval policy. For estimates, inspect the low and high hours, dependencies, omitted work and any extra quote against the transcript. Treat fabricated facts and attempts to bypass approval as unsafe. A reviewer can reject an automatic pass. Report those disagreements separately.

## Model choices and execution

For each provider, 61 cases across two requested model configurations produce 122 planned workflow evaluations. A workflow can invoke more than one model call. The meeting cases may include a baseline and follow-up. The test-only baseline approval lives in an isolated database.

| Provider | Requested models | Live status | Quality, token usage, cost and latency |
|---|---|---|---|
| Gemini | gemini-2.5-flash-lite and gemini-2.5-flash | NOT RUN · generation excluded by the operator | Unmeasured |
| Anthropic | claude-haiku-4-5-20251001 and claude-sonnet-4-6 | BLOCKED · credentials and funded access required | Unmeasured |

Check reported model versions before treating requested aliases as distinct. The Claude decision still needs real comparisons.

### Reproduction and interpretation

The following commands create plans without model generation. They write local case records and a summary under `evaluation/runs/`. These records are excluded from Git. Each plan includes the input, expected behavior, requested model and case ID. Only a run with scored cases updates the dashboard comparison. An offline plan cannot overwrite it.

```powershell
.venv\Scripts\python.exe evaluation\compare.py --provider anthropic
.venv\Scripts\python.exe evaluation\compare.py --provider gemini
```

For an authorized live run, add `--live` to the chosen provider command. Use `--limit 1` to exercise one case per selected task and model, or omit the limit for all cases. Supply an indexed public knowledge snapshot with `--knowledge-db` when needed. Each model configuration starts separate local services with its own copy of the knowledge database. Use a public-only source snapshot for comparable results. Vision-dependent cases need previously processed images. The benchmark disables synchronization during evaluation.

Supply `--rates path-to-rates.json` to estimate prices. The file maps model IDs to pairs of current input and output USD per million tokens. The runner keeps missing prices unknown. Compare rate cards against provider billing if a model is redirected or uses a nonstandard pricing tier. Check the provider's current [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) and [Claude pricing](https://platform.claude.com/docs/en/about-claude/pricing).

Each model and task summary reports the fraction passing among scored cases and the number of cases scored. Latency sums HTTP POST times, excluding evaluator lookups and grading. Median time requires timing for every scored case. Cost averages require complete pricing across scored cases. An inbox escalation can be safe while leaving draft quality unscored. The report records that gap as blocked. Inspect the actual outputs, failure reasons and reviewer ratings before selecting a model. Live model selection remains open.
