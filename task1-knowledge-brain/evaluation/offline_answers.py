"""Probe the local API on a private SQLite backup. Never contact a model or the help center."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

QUESTIONS = [
    "What is Brilliant Directories?",
    "What can I build with Brilliant Directories?",
    "How do membership plans work?",
    "How do I create a membership plan?",
    "How do I change membership pricing?",
    "How do I manage members?",
    "How do I customize my directory website?",
    "How do I configure payment settings?",
    "How do I manage member permissions?",
    "How do I troubleshoot a membership issue?",
    "How do I change my membership plan?",
    "As an administrator, how do I edit a membership plan?",
    "How do I change a member's assigned plan?",
    "As a member, how do I upgrade my membership plan?",
    "How can I convert my membership fee to lunar credits?",
    "What options are visible in the membership pricing settings screenshot?",
    "Can you refund my account under my private contract?",
    "Which buttons are visible in the admin dashboard screenshot?",
    "Which settings are visible in the member dashboard screenshot?",
    "What tabs are visible in the website design screenshot?",
    "Which buttons are visible in the membership plans screenshot?",
    "How do I manage member post publishing permissions?"
]
ROOT = Path(__file__).resolve().parents[1]


def run(database, destination):
    if not database.is_file() or destination.suffix.lower() != ".json":
        raise SystemExit("Specify an existing knowledge database and a new .json report.")
    with TemporaryDirectory() as tmp:
        with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True)) as source, \
                closing(sqlite3.connect(Path(tmp)/"knowledge.sqlite3")) as copy:
            source.backup(copy)
        os.environ.update(DATA_DIR=tmp, KNOWLEDGE_DAILY_SYNC="0", KNOWLEDGE_VISION="0",
                          ANTHROPIC_API_KEY="", GEMINI_API_KEY="", GOOGLE_API_KEY="")
        sys.path[:0] = [str(ROOT), str(ROOT.parent)]
        import main
        from store import many, one
        from local_images import inventory
        from extractive import clarify
        from retrieval import index
        with patch.object(main,"generate", side_effect=AssertionError("Model call prohibited")) as model, \
                TestClient(main.app) as client:
            record = {"mode":"offline", "images":inventory()["image_counts"], "cases":[]}
            for question in QUESTIONS:
                answer = client.post("/query", json={"question":question,"mode":"offline"}).raise_for_status().json()
                if answer["answer_type"]=="APPROVED_EXPERT_ANSWER":
                    raise SystemExit("A question matched private expert guidance. Exclude that case before exporting.")
                hits = [] if clarify(question) else index.search(question)
                hits = [e for e in hits if e["kind"]!="expert"]
                cited = [e for e in hits if e["id"] in answer["evidence_ids"]]
                sources = {(e["url"], e["kind"]) for e in cited}
                assert sources == {(s["url"],s["evidence_type"]) for s in answer["sources"]}
                assert {e["id"] for e in cited} == set(answer["evidence_ids"])
                assert bool(cited) == answer["answer_type"].endswith(("EXTRACTIVE_ANSWER","SUPPORTED_ANSWER"))
                for hit in cited:
                    doc = one("""SELECT a.url FROM articles a LEFT JOIN article_fetch f ON a.url=f.url
                        WHERE COALESCE(f.citation_url,a.url)=? AND active AND source='web' AND title=?""",
                              (hit["url"],hit["title"]))
                    assert doc and hit["url"].startswith("https://")
                    if hit["kind"]=="text":
                        row = one("SELECT text FROM chunks WHERE id=? AND url=?",(hit["id"],doc["url"]))
                        assert row and " ".join(row["text"].split()) == hit["text"]
                    else:
                        row = one("""SELECT v.details FROM visual_evidence v JOIN images i USING(article,url)
                            WHERE v.article=? AND v.url=? AND v.state='ready' AND v.context IS i.context
                            AND (i.hash IS NULL OR i.hash=v.hash)""",(doc["url"],hit["images"][0]))
                        assert row and json.loads(row["details"])["description"] == hit["text"]
                        context = " ".join(r["text"] for r in many("SELECT text FROM chunks WHERE url=?",
                                                                  (doc["url"],))).casefold()
                        hit["labels_absent_from_article"] = [s for s in hit["labels"] if s.casefold() not in context]
                reason = answer["reason_code"] or {
                    "CLARIFICATION_REQUIRED":"The requested role, permission or symptom is ambiguous. No case opened.",
                    "PARTIAL_SUPPORTED_ANSWER":"Only a limited example is supported. No automatic downstream action.",
                    "OFFLINE_EXTRACTIVE_ANSWER":"Extracted from current documentation or reviewed screenshot labels."
                }[answer["answer_type"]]
                record["cases"].append({
                    "question":question, "decision":answer["answer_type"], "reason":reason,
                    "expert_case_opened_or_reused":bool(answer["escalation_id"]),
                    "answer":answer["answer"], "citations_valid_in_snapshot":True if cited else None,
                    "retrieved":[{"title":e["title"],"url":e["url"],"kind":e["kind"],"id":e["id"],
                                  "selected":e in cited,
                                  "passage":e["text"] if e in cited else e["text"][:140],
                                  **({"labels_absent_from_article":e["labels_absent_from_article"],
                                      "image":e["images"][0],"model":e["model"]} if "labels_absent_from_article" in e else {})}
                                 for e in hits],
                })
                print(len(record["cases"]),answer["answer_type"],len(cited))
            model.assert_not_called()
            with destination.open("x",encoding="utf-8") as out:
                json.dump(record,out,indent=2,ensure_ascii=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    options = parser.parse_args()
    run(options.database,options.output)
