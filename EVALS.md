# Evaluation report · 13 December 2026

## What has been measured

Two questions guide this evaluation. Can the system find the right product evidence? Can it preserve the operator's decisions when a model, a service or a reviewer makes a mistake? The first test uses public articles. The second uses deterministic responses, real application logic, HTTP and temporary SQLite databases. Live comparison of generated answers is a separate step.

The installed snapshot contains 1,559 indexed web articles from 1,560 sitemap URLs. There are 9,549 active chunks including expert material. The last run was partial because article 12000030833 returned HTTP 404. The 6,232 pending images have no completed model interpretation. Five others are restricted. No screenshot generation or live crawl was performed for this audit.

### Retrieval from the actual help center

The same 18 questions with a known article ID were used for each method on a local copy. A hit requires the labeled article among the first six chunks. Reciprocal rank awards one point for first place, half for second, and zero for a miss. MRR is their mean. Building the current index took 8.10 seconds. The table measures subsequent searches.

| Ranking method | Source in first six | MRR | Median warm search |
|---|---:|---:|---:|
| TF–IDF | 14/18 | 0.630 | 31.9 ms |
| Truncated SVD | 11/18 | 0.419 | 33.4 ms |
| Previous hybrid | 14/18 | 0.722 | 35.8 ms |
| Revised hybrid | 15/18 | 0.733 | 44.5 ms |

The revised ranker favors distinct sources and filters weak topical matches. It found one more target and took longer. It missed KB-10, KB-13 and KB-16. These cases informed tuning, so the table measures in-sample retrieval. A source hit says nothing about answer accuracy or visual understanding. Label alternate sources and a fresh set of questions before drawing broader conclusions.

With the default local data directory populated, reproduce this measurement from the repository root in PowerShell.

```powershell
.venv\Scripts\python.exe task1-knowledge-brain\evaluation\retrieval_bench.py
```

### Deterministic tests

The December 13 offline run passed 116 tests, with 27 shared provider, evaluator and HTTP integration tests, 27 Knowledge tests, 35 Inbox tests and 27 Meeting tests. Both TypeScript builds passed. Run `python start.py --setup-only` followed by `python verify.py`. Verification removes provider credentials from child processes and rebuilds the inbox before integration tests. Starlette reports a test-client deprecation. Node 24 marks SQLite experimental.

The integration test starts the three services on loopback ports with temporary databases. A question first becomes an escalation. An expert approves an answer. The inbox and meeting services then receive the same citation over the Knowledge API. The test edits a draft, restarts the inbox and checks that the final reply survived. It also checks that a duplicate send fails and that a proposal download requires review and approval. The model transports in this test are fixtures.

Other tests exercise invalid JSON, missing credentials, invalid source references, a deleted article, an interrupted sync, overlapping transcripts, changed requirements, stale approvals and the boundary between the twentieth human send and the next eligible simulated send. None of these tests measures the quality of a live model.

## Model benchmark plan

| Suite | Cases per configuration | Automatic checks | Human review |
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

