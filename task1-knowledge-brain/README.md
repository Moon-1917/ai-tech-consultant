# Knowledge Brain

The desk, Inbox and Meeting-to-Scope use [the same HTTP API](http://localhost:8001/docs). A new checkout needs a sync. The SQLite corpus, model weights, cache and customer data stay outside Git.

## Ask a question

`POST /query` accepts `{"question":"How do I change membership pricing?","mode":"offline"}`. The desk starts in offline mode. The HTTP default remains `auto`, which uses the configured provider and falls back to extraction on provider errors when supported. Use `provider` for strict generation, including live evaluation. An exact approved human answer and a necessary clarification take precedence in every mode. Claude is required for the assignment. Gemini is an explicit development option.

| answer_type | Meaning |
| --- | --- |
| GROUNDED_GENERATED_ANSWER | Generated claims passed mechanical citation checks. |
| APPROVED_EXPERT_ANSWER | An exact question matched consistent, active approvals. |
| OFFLINE_EXTRACTIVE_ANSWER | The service copied current source passages or reviewed visual labels. No text model ran in offline mode. |
| PARTIAL_SUPPORTED_ANSWER | Only limited examples or part of a procedure could be established. |
| CLARIFICATION_REQUIRED | The answer depends on a role, permission or issue that the question leaves unclear. |
| EXPERT_REVIEW_REQUIRED | Insufficient evidence or invalid citations created or reused an expert case. |

The first three retain legacy `status=answered`. Other decisions use `escalated` for conservative downstream handling. Only a real review case carries an `escalation_id`. Replies also expose `evidence_ids`, source `evidence_type` and optional `reason_code`. The case list at `GET /escalations` includes new diagnostic codes. Missing documents, weak retrieval, pending images, insufficient evidence and citation failures are distinct. A provider problem without a supported fallback keeps its HTTP error and a safe `X-Knowledge-Reason` header. No raw provider body is displayed.

## Retrieval and grounding

The old top six could contain an unrelated expert answer or public pricing-page instructions instead of the plan editor. Saved rejection reasons also show the model declined evidence about support tickets for a product overview. A provider failure could leave no answer at all. The new path keeps exact expert reuse, checks for ambiguity, then searches the active index. For example, “How do I change my membership plan?” distinguishes editing the plan, reassigning a member and changing one's own subscription.

The existing hybrid score combines TF–IDF with 64-dimensional truncated SVD at 70/30. Ordinary matches still need topical overlap and a score of 0.085. For recognized workflows, heading and section matches can nominate passages directly. The extractor requires actual source spans in procedure order. Changed wording can cause a safe refusal. General extraction is deliberately narrow. It can return a partial numbered excerpt from a matching title. This is a limited set of supported workflows, not general text generation.

The index ranks reviewed screenshot descriptions and article titles for visual questions. Pricing, design and plan editing can also use a screenshot from the same article. Generated claims need specific evidence IDs and quotes. Numbers, quoted labels, instruction terms and active citations are checked again. A valid quote alone cannot prove that the rest of a claim is true.

Create a case with `POST /escalations` and a question. Repeated questions reuse an open case or draft after case folding and whitespace normalization. The original evidence and existing records remain intact. List cases with `GET /escalations` and post `{"answer":"...","approved":false}` to `/escalations/{id}/resolve` to save a draft. Change `approved` to true to publish an immutable answer version with its own citation URL, add that version to retrieval and expose it in `GET /evaluation/expert-cases`. Reapproving the same unchanged answer is idempotent. An exact question match with consistent current approvals returns the human answer and version citation without a model call. `KNOWLEDGE_PUBLIC_URL` sets the expert citation origin.

## Synchronization

Start a pilot with `POST /ingestion/run` and `{"limit":20}`. Send `{}` for the entire sitemap. Read `GET /ingestion/status` for per-run processed and failed counts and up to ten current failures with URL and reason. Read `GET /articles?limit=2000` for article-level failures. A bounded run with work left reports `partial` even when its failure count is zero. The scheduler starts a run when the service is up and the latest run predates the current UTC calendar day. A run may use several async workers. One process holds the crawl lock at a time. A partial crawl resumes from the durable manifest at the next run.

The default site is the [Brilliant Directories Solution Center sitemap](https://support.brilliantdirectories.com/support/sitemap.xml). Change `KNOWLEDGE_SITEMAP` and `KNOWLEDGE_ARTICLE_PATH` to ingest another HTTPS help center. Main content must be within a supported article element. `CRAWL_CONCURRENCY` defaults to 2, and `CRAWL_DELAY_SECONDS` defaults to 1 second across all requests. Request timeouts, retries, robots policies and an image-host allowlist bound network access. Version changes invalidate superseded text. Confirmed sitemap deletions disappear from retrieval. An incomplete sitemap discovery preserves the previous snapshot.

A slug returning HTTP 404 gets one same-host numeric-ID fallback. Redirects and canonical hints must preserve the article identity. The working URL becomes the citation. A 404 or 410 hides the unavailable version but keeps its records. Two consecutive misses for the same sitemap version defer another check for seven days. Changed versions are eligible immediately. Transient 429 and 500/502/503/504 responses use up to three attempts with exponential delays and Retry-After handling. The original [slug](https://support.brilliantdirectories.com/support/solutions/articles/12000030833-800-essential-business-categories) and [numeric path](https://support.brilliantdirectories.com/support/solutions/articles/12000030833) both returned 404 with no redirect or canonical replacement. The public responses do not establish why.

## Local screenshot processing on Windows

Cloud vision is opt-in via `KNOWLEDGE_VISION=1` and can incur charges. With it off the crawler normally records references, alt text and context without fetching image bytes. Pending means no completed interpretation. The local worker is separate from the API and never starts with the scheduler.

1. On Windows x64, use Windows PowerShell with English [Windows OCR](https://learn.microsoft.com/en-us/uwp/api/windows.media.ocr.ocrengine?view=winrt-26100). Install the [llama.cpp CPU runtime](https://github.com/ggml-org/llama.cpp/releases/tag/b13171) with `llama-mtmd-cli.exe` and its libraries under `bin` inside the vision directory.
2. Place the [Apache 2.0 SmolVLM-500M-Instruct Q8_0 weights](https://huggingface.co/ggml-org/SmolVLM-500M-Instruct-GGUF/tree/main) and matching Q8_0 mmproj file directly in that directory. The worker verifies both SHA-256 digests. Files are about 437 MB and 109 MB. CPU inference uses five threads, no GPU offload and one image at a time. Allow an estimated 1–3 GB RAM. Peak memory was not measured.
3. Use an explicitly selected manifest with previously discovered article and attachment URLs. From the repository root, with a populated `data` folder, run the following commands. Set `DATA_DIR` if the existing database is elsewhere.

```powershell
$env:KB_VISION_HOME = "$HOME\.businesslabs\vision"
.venv\Scripts\python.exe task1-knowledge-brain\local_images.py task1-knowledge-brain\evaluation\screenshots.json --limit 5
```

The worker checks HTTPS origins, robots policy, redirect targets, MIME, signatures, dimensions and a 4.8 MB download cap. It caches public bytes by digest. WinRT decodes pixels and reads text. The local model gets only the screenshot and a fixed instruction. The [manifest](evaluation/screenshots.json) binds checked labels and captions to image digests. An unfamiliar image stays in review until a reviewer checks the pixels, records its SHA-256 and enters matching labels. Run again to publish that review. An exact caption match is required to include the VLM caption. Raw OCR and unchecked model text stay out of retrieval. `--provider windows-ocr` runs OCR alone and is labeled separately.

The default limit is five, the maximum ten. Ctrl+C stops the batch. Rerun to resume, skipping completed results. `--refresh` rechecks pixels even at an unchanged URL. Changed pixels require review. Status, processing time and safe errors are available through `GET /ingestion/images?article=...` and Knowledge → Sources. Timeouts, decode failures and memory errors stay in the worker. The local evidence table joins the current article, URL, context and any known image digest. Restricted, inactive or mismatched records cannot be cited.

## Observed pilot and reproduction

Five genuine public images were processed on CPU with SmolVLM plus OCR, with zero failed jobs. Durations include both local recognition stages. The model captions were short. OCR supplied most control names. Visual review rejected a 30-day interval read as 50 and other uncertain values.

| Source article ID | Reviewed example | Seconds |
| --- | --- | ---: |
| 12000048891 | Sign Ups & Upgrades, Monthly Price, Search Visibility | 15.146 |
| 12000049125 | Begin Setup Wizard, Generate Logo with AI | 25.131 |
| 12000048836 | Sign Up Page, Edit, Actions | 5.215 |
| 12000044545 | Main Design, Website Body Width, Save Changes | 9.210 |
| 12000049066 | Show Profile Completeness Checklist, Show QR Code Module | 8.267 |

Ask “Which buttons are visible in the admin dashboard screenshot?” The reviewed screenshot includes **Generate Logo with AI**. The indexed [dashboard article](https://support.brilliantdirectories.com/support/solutions/articles/12000049125-admin-dashboard-modules) text lacks this phrase. The separate profile-statistics screenshot in the original evaluation remains unprocessed. Coverage is five ready, 6,227 pending, five restricted and zero failed.

The following offline checks run from the repository root. Keep the JSON report private. Its passages come from the local database. The answer probe backs up the source read-only, disables sync and providers, fails on any generation attempt, and records the retrieved passages, selected article IDs, answers, decisions and citation checks. Test escalations affect only the disposable copy.

```powershell
.venv\Scripts\python.exe task1-knowledge-brain\evaluation\offline_answers.py --database data\knowledge.sqlite3 --output data\answers.json
.venv\Scripts\python.exe task1-knowledge-brain\evaluation\retrieval_bench.py
```

The 22 probes yielded 16 direct extracts, one partial answer, three clarifications and two justified expert reviews. The latter require evidence of a fictional lunar currency or a private refund contract. No such evidence was present. For the 11 supported text probes shared with the pre-change diagnostic, at least one article ultimately cited was in the old top six for four questions and the new top six for all eleven. This is a retrospective check on tuned workflows. The original 18 labeled source questions remained at 15 hits, with KB-10, KB-13 and KB-16 missed. See [EVALS](../EVALS.md) for limits and the separate unrun provider comparison.
