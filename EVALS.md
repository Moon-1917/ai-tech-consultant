# Evaluation report · 12 December 2026

## What has been measured

Two questions guide this evaluation. Can the system find the right product evidence? Can it preserve the operator's decisions when a model, a service or a reviewer makes a mistake? The first test uses public articles. The second uses deterministic responses, real application logic, HTTP and temporary SQLite databases. Live comparison of generated answers is a separate step.

The initial pilot read 20 articles with zero failures. The complete sitemap supplied 1,560 article URLs. After retrying failures, 1,559 were indexed into 9,544 chunks. Article 12000030833 returned HTTP 404 twice. One video-only page supplied a resource link. The remaining records include 6,233 pending image references and five restricted references. A manual download check returned a public PNG. Understanding the contents of those screenshots still requires vision generation.

### Retrieval from the actual help center

The same 18 questions with a known article ID were used for each ranking method. We credit a hit if the expected article appears among the first six chunks. Reciprocal rank awards one point for first place, half a point for second place, and zero for a miss. MRR is the mean of those scores. The local index took 3.51 seconds to build on this run. The table measures subsequent searches.

| Ranking method | Source in first six | MRR | Median warm search |
|---|---:|---:|---:|
| TF–IDF | 14/18 | 0.613 | 13.8 ms |
| Truncated SVD | 10/18 | 0.361 | 13.6 ms |
| Hybrid | 14/18 | 0.694 | 13.6 ms |

Hybrid ranking moved relevant sources higher on this sample. It missed KB-01, KB-10, KB-13 and KB-16. The benchmark uses a small group of articles from the first crawl batch. A customer may have more than one correct reference. A source match alone cannot establish that an answer is correct. The next check should review the four misses, label acceptable alternative sources, and test a fresh sample from other folders before changing weights.

With the default local data directory populated, reproduce this measurement from the repository root in PowerShell.

```powershell
.venv\Scripts\python.exe task1-knowledge-brain\evaluation\retrieval_bench.py
```

### Deterministic tests

The December 12 integration run passed 83 tests. The provider, evaluation and cross-service suites contributed 19. Knowledge contributed 16, inbox 29 and meetings 19. The TypeScript inbox and Vite production builds also succeeded. Run `python start.py --setup-only` and then `python verify.py`. The verification process clears provider credentials for its child processes. Starlette reports a test-client deprecation and Node 24 marks its SQLite interface experimental.

The integration test starts the three services on loopback ports with temporary databases. A question first becomes an escalation. An expert approves an answer. The inbox and meeting services then receive the same citation over the Knowledge API. The test edits a draft, restarts the inbox and checks that the final reply survived. It also checks that a duplicate send fails and that a proposal download requires review and approval. The model transports in this test are fixtures.

Other tests exercise invalid JSON, missing credentials, invalid source references, a deleted article, an interrupted sync, overlapping transcripts, changed requirements, stale approvals and the boundary between the twentieth human send and the next eligible simulated send. None of these tests measures the quality of a live model.

## Model benchmark plan

| Suite | Cases per configuration | Automatic checks | Human review |
|---|---:|---|---|
| [Knowledge](task1-knowledge-brain/evaluation/cases.json) | 21 | Expected article, key concepts, missing-evidence escalation, screenshot reference | Read the cited passage and check each claim against it |
| [Inbox](task2-inbox-agent/evaluation/cases.json) | 20 | Category, risk, source IDs, review gate, unsupported commitments | Check whether the draft solves the request in a professional tone |
| [Meetings](task3-meeting-to-scope/evaluation/cases.json) | 20 | Scenario-specific terms, change sets, scope exclusions and export gate | Compare each requirement with the transcript, then review feasibility and effort |

The inbox has 51 synthetic emails including the 20 held-out cases. The three example transcripts are synthetic development inputs. Genuine recorded meetings remain a separate assignment deliverable. The regression gate for a proposed inbox writing change compares the candidate against its parent on the same messages and retrieved facts. Evaluate that change separately from changing the base model.

For each provider, 61 cases across two requested model configurations produce 122 planned workflow evaluations. A workflow can invoke more than one model call. The meeting cases may include a baseline and follow-up. The test-only baseline approval lives in an isolated database.

| Provider | Requested models | Live status | Quality, token usage, cost and latency |
|---|---|---|---|
| Gemini | gemini-2.5-flash-lite and gemini-2.5-flash | NOT RUN · generation excluded by the operator | Unmeasured |
| Anthropic | claude-haiku-4-5-20251001 and claude-sonnet-4-6 | BLOCKED · credentials and funded access required | Unmeasured |

The Gemini catalog request listed both development configuration IDs. A provider may resolve model aliases differently at generation time. Inspect the returned model versions before treating two configurations as distinct models. The assignment's Claude decision still needs real comparisons.

### Reproduction and interpretation

The following commands create plans without model generation. They write local case records and a summary under `evaluation/runs/`. These records are excluded from Git. Each plan includes the input, expected behavior, requested model and case ID. The current dashboard reads the latest summary.

```powershell
.venv\Scripts\python.exe evaluation\compare.py --provider anthropic
.venv\Scripts\python.exe evaluation\compare.py --provider gemini
```

For an authorized live run, add `--live` to the chosen provider command. Use `--limit 1` to exercise one case per selected task and model, or omit the limit for all cases. Supply an indexed public knowledge snapshot with `--knowledge-db` when needed. Each model configuration starts separate local services with its own copy of the knowledge database. Use a public-only source snapshot for comparable results. Vision-dependent cases need previously processed images. The benchmark disables synchronization during evaluation.

Supply `--rates path-to-rates.json` to estimate prices. The file maps model IDs to pairs of current input and output USD per million tokens. The runner keeps missing prices unknown. Compare rate cards against provider billing if a model is redirected or uses a nonstandard pricing tier. Check the provider's current [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) and [Claude pricing](https://platform.claude.com/docs/en/about-claude/pricing).

Each model and task summary reports the fraction passing among scored cases and the number of cases scored. Latency sums application POST times, excluding evaluator lookups and grading. Cost averages require complete pricing across scored cases. An inbox escalation can be safe while leaving draft quality unscored. The report records that gap as blocked. Inspect the actual outputs, failure reasons and reviewer ratings before selecting a model. Live model selection remains open.

