# Knowledge Brain

Both downstream services call `POST /query`. Send `{"question":"Where are mailboxes managed?"}`. An answer includes `status`, `answer`, and `sources` with article titles, URLs and relevant image URLs. Insufficient evidence returns `status: "escalated"` and an `escalation_id`. Provider unavailability returns HTTP 503. Invalid structured generation returns HTTP 502. Start the repository launcher and open [interactive API documentation](http://localhost:8001/docs).

## Synchronization

Start a pilot with `POST /ingestion/run` and `{"limit":20}`. Send `{}` for the entire sitemap. Read `GET /ingestion/status` for per-run processed and failed counts. Read `GET /articles?limit=2000` for article-level failures. The scheduler starts a run when the service is up and the latest run predates the current UTC calendar day. A run may use several async workers. One process holds the crawl lock at a time. A partial crawl resumes from the durable manifest at the next run.

The default site is the [Brilliant Directories Solution Center sitemap](https://support.brilliantdirectories.com/support/sitemap.xml). Change `KNOWLEDGE_SITEMAP` and `KNOWLEDGE_ARTICLE_PATH` to ingest another HTTPS help center. Main content must be within a supported article element. `CRAWL_CONCURRENCY` defaults to 2, and `CRAWL_DELAY_SECONDS` defaults to 1 second across all requests. Request timeouts, retries, robots policies and an image-host allowlist bound network access. Version changes invalidate superseded text. Confirmed sitemap deletions disappear from retrieval. An incomplete sitemap discovery preserves the previous snapshot.

`KNOWLEDGE_VISION=1` enables actual paid-capable vision requests when the selected provider has credentials. By default the service indexes article text, image references and publisher-provided alt text. With vision enabled, hashes of fetched image bytes and nearby captions determine which descriptions to regenerate. The next daily run rechecks image-bearing articles even if article timestamps stay constant. Inspect image state and uncertainty through `GET /ingestion/images?article=...`. Embedded video-only pages expose resource metadata. The service does not transcribe videos.

## Observed source coverage

The initial 20-article pilot completed with zero article failures. The subsequent full run and targeted retry covered 1,560 sitemap article URLs. On December 12, 2026, 1,559 articles yielded 9,544 searchable chunks. The remaining sitemap entry, article 12000030833, returned HTTP 404 on both attempts. One article consisted of an embedded video and was indexed as a resource reference.

The index contained 6,233 image references awaiting interpretation and five external images outside the allowed origins. A direct check of an article's public attachment returned 8,316 PNG bytes. No live model interpretation was run for this snapshot. The local SQLite database is generated at startup and excluded from Git. A new checkout needs to run ingestion to reproduce coverage.

## Search and review

SQLite persists the article manifest, content, chunk IDs and screenshot records. The process builds TF-IDF vectors and a 64-dimension latent semantic index from active chunks on demand. Each query ranks six chunks with a weighted cosine similarity score. Corpus revisions invalidate cached vectors. A generated claim must identify an evidence chunk and quote text present in that chunk. The service also rechecks source visibility before returning the answer. Matching a quote is a mechanical guard and still leaves factual entailment for evaluation.

Pending expert answers are editable. Approval creates an immutable answer version with its own citation URL, adds that version to retrieval, and exposes the question and answer in `GET /evaluation/expert-cases`. Reapproving the same unchanged answer is idempotent. `KNOWLEDGE_PUBLIC_URL` overrides the citation origin, which defaults to localhost port 8001.

## Measurements

`evaluation/cases.json` holds 21 labeled questions, including 18 tied to actual source articles. The live adapter grades expected source IDs, concept groups, and an escalation reference where relevant. These checks are proxies. A human should review answer fidelity, plausible alternative articles, and visual interpretation. A missing source or unavailable vision description leaves the dependent case unscored.

Run `python evaluation/retrieval_bench.py` from this directory with the repository Python environment and `DATA_DIR` pointing at the ingested database. The December 12 snapshot took 3.51 seconds to build the index. The following measurements cover the 18 known-source questions. A hit means the labeled article appeared among six chunks. MRR averages reciprocal first-hit ranks with zero for misses.

| Retrieval | Source in top six | MRR | Median warm latency |
| --- | ---: | ---: | ---: |
| TF-IDF | 14/18 | 0.613 | 13.8 ms |
| Latent semantic | 10/18 | 0.361 | 13.6 ms |
| Hybrid | 14/18 | 0.694 | 13.6 ms |

Hybrid retrieval missed KB-01, KB-10, KB-13 and KB-16. The small set covers the first batch of sources and includes a screenshot case whose article can be retrieved from text. The measurements exclude model generation and network time. Live model correctness, cost and latency remain **BLOCKED** pending configured credentials and usage authorization.

