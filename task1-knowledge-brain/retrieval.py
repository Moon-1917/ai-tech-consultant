"""Corpus-local hybrid retrieval. No embedding download or model credentials needed."""
import json
import threading

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

from store import connect, database


# A question opening such as "what does the" can match every section of an
# unrelated article. These words still affect ranking, but cannot be the only
# reason to send a passage to the answer model.
QUESTION_WORDS = frozenset(
    "the what is from to how do does my your our where of on for who about with a an by in why it "
    "can i we you be are this these should when which will could have if at or".split()
)


class Index:
    def __init__(self):
        self.lock = threading.Lock()
        self.snapshot = None

    def search(self, question, limit=6, *, mode="hybrid"):
        with self.lock, connect() as db:
            db.execute("BEGIN")
            key = (database().resolve(), db.execute("SELECT version FROM corpus").fetchone()[0])
            if self.snapshot != key:
                self.rows = [dict(r) for r in db.execute(
                    """SELECT id,text,images,c.url,title FROM chunks c JOIN articles a ON a.url=c.url
                       WHERE a.active=1 AND (a.hash IS NOT NULL OR a.source LIKE 'expert:%')
                       ORDER BY c.id""")]
                self.svd = None
                self.vectorizer = None
                if self.rows:
                    self.vectorizer = TfidfVectorizer(ngram_range=(1,2), sublinear_tf=True, max_features=40000,
                                                      strip_accents="unicode", token_pattern=r"(?u)\b\w+\b")
                    documents = [r["title"] + " " + r["text"] for r in self.rows]
                    self.matrix = self.vectorizer.fit_transform(documents)
                    self.topic_terms = np.array([
                        " " not in term and term not in QUESTION_WORDS
                        for term in self.vectorizer.get_feature_names_out()
                    ])
                    dims = min(64, min(self.matrix.shape) - 1)
                    if dims >= 2:
                        self.svd = TruncatedSVD(n_components=dims, random_state=17)
                        with threadpool_limits(limits=1):
                            self.vectors = normalize(self.svd.fit_transform(self.matrix))
                self.snapshot = key
            if not self.vectorizer:
                return []
            question_vec = self.vectorizer.transform([question])
            lexical = (self.matrix @ question_vec.T).toarray().ravel()
            scores = lexical
            if self.svd:
                semantic = (self.vectors @ normalize(self.svd.transform(question_vec))[0]).clip(0, 1)
                if mode == "semantic":
                    scores = semantic
                elif mode == "hybrid":
                    scores = 0.7 * lexical + 0.3 * semantic
            if mode == "hybrid":
                topic = question_vec.copy()
                topic.data *= self.topic_terms[topic.indices]
                scores[(self.matrix @ topic.T).toarray().ravel() == 0] = 0

            # Prefer distinct sources, then fill unused slots with further
            # sections of those sources when only a few articles are relevant.
            chosen, extra, seen = [], [], set()
            for idx in np.argsort(-scores):
                if scores[idx] < 0.085 or len(chosen) == limit:
                    break
                url = self.rows[idx]["url"]
                if mode == "hybrid" and url in seen:
                    extra.append(idx)
                else:
                    chosen.append(idx)
                    seen.add(url)
            output = []
            for idx in (chosen + extra)[:limit]:
                row = self.rows[idx]
                output.append({**row, "text": " ".join(row["text"].split()), "images": json.loads(row["images"]),
                               "score": round(float(scores[idx]), 4)})
            return output


index = Index()

