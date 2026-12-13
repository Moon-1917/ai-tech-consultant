"""Run from the service directory with DATA_DIR pointing to the ingested database."""
import json
import sys
import time
from pathlib import Path
from statistics import median

sys.path[:0] = [str(Path(__file__).resolve().parents[i]) for i in (1, 2)]
from retrieval import index
from store import database, initialize, one


def main():
    if not database().exists():
        raise SystemExit("Ingest the sitemap articles before running a retrieval benchmark.")
    initialize()
    cases = json.loads(Path(__file__).with_name("cases.json").read_text())
    cases = [c for c in cases if c["expected"]["article_id"]]
    started = time.perf_counter()
    index.search("build index")
    report = {"articles":one("SELECT count(*) n FROM articles WHERE active AND hash IS NOT NULL")["n"],
              "chunks":len(index.rows), "index_build_seconds":round(time.perf_counter()-started,2), "modes":{}}
    for mode in ("lexical","semantic","hybrid"):
        hits, missed, timings = [], [], []
        for c in cases:
            start = time.perf_counter()
            rows = index.search(c["input"]["question"], mode=mode)
            timings.append(1000*(time.perf_counter()-start))
            ranks = [i+1 for i,r in enumerate(rows) if "/articles/" + c["expected"]["article_id"] in r["url"]]
            if not ranks:
                missed.append(c["id"])
            hits.append(1/min(ranks) if ranks else 0)
        report["modes"][mode] = {"total":len(cases),"source_at_6":len(cases)-len(missed),
                                 "mean_reciprocal_rank":round(sum(hits)/len(hits),3),
                                 "median_ms":round(median(timings),1),"missed":missed}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

