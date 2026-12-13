"""Corpus-local hybrid retrieval. No embedding download or model credentials needed."""
import json
import threading

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

from store import connect, database, question_key
from extractive import intent, normalize as normalize_query, preferred, visual_question
from local_images import visual_rows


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
                    """SELECT id,text,images,COALESCE(f.citation_url,c.url) url,title,
                       CASE WHEN a.source!='web' THEN 'expert'
                         WHEN EXISTS (SELECT 1 FROM images i WHERE i.article=c.url AND i.state='ready'
                           AND i.url=json_extract(c.images,'$[0]')
                           AND c.text=i.context || char(10) || 'Screenshot: ' || i.description)
                         THEN 'image' ELSE 'text' END kind
                       FROM chunks c JOIN articles a ON a.url=c.url
                       LEFT JOIN article_fetch f ON f.url=a.url
                       WHERE a.active=1 AND (a.hash IS NOT NULL OR a.source LIKE 'expert:%')
                       ORDER BY c.id""")]
                for row in self.rows:
                    row["images"] = json.loads(row["images"])
                    row["text"] = " ".join(row["text"].split())
                    row["heading"] = normalize_query(row["title"])
                    row["plain"] = normalize_query(row["text"])
                self.visual = list(visual_rows(db))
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
            is_visual = mode == "hybrid" and visual_question(question)
            pictures = match_images(question,self.visual) if is_visual else []
            if not self.vectorizer:
                return pictures[:limit]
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
            action = intent(question) if mode=="hybrid" else None
            chosen, extra, seen = [], [], set()
            for idx in np.argsort(-scores):
                if scores[idx] < 0.085 or len(chosen) == limit:
                    break
                if (action and self.rows[idx]["kind"] == "expert"
                        and question_key(self.rows[idx]["title"]) != question_key(question)):
                    continue
                url = self.rows[idx]["url"]
                if mode == "hybrid" and url in seen:
                    extra.append(idx)
                else:
                    chosen.append(idx)
                    seen.add(url)
            sections = dict(preferred(self.rows, action))
            # A verified screenshot may supplement a procedure only if it belongs
            # to the article supplying the procedure. Leave room for every step.
            companion = {"price":"membership pricing", "edit":"membership plans",
                         "design":"main design"}.get(action)
            if companion and sections and len(sections)<limit:
                primary = self.rows[next(iter(sections))]["url"]
                pictures = [p for p in match_images(companion,self.visual) if p["url"]==primary]
            output = pictures[:1] if is_visual else []
            for idx in dict.fromkeys([*sections,*chosen,*extra]):
                if len(output) >= limit:
                    break
                row = self.rows[idx]
                item = {k:row[k] for k in ("id","url","title","text","images","kind")}
                if row["kind"]=="image":
                    item["model"] = "Cloud vision"
                    item["text"] = row["text"].rsplit("Screenshot: ",1)[-1]
                if idx in sections:
                    item["section"] = sections[idx]
                output.append({**item,"score":round(float(scores[idx]), 4)})
                if not is_visual and pictures and len(output)==len(sections):
                    output.append(pictures[0])
            return output


def match_images(question, rows):
    ignored = QUESTION_WORDS | set("screenshot screenshots screen image options visible included shown see which available settings show appears button fields buttons tabs named list page".split())
    def terms(text):
        return {"price" if w == "pricing" else w.rstrip("s")
                for w in normalize_query(text).split() if w not in ignored and len(w)>1}
    query = terms(question)
    if not query:
        return []
    ranked = []
    requested = {"button":"buttons","tab":"menus","field":"fields","menu":"menus","error":"errors"}
    categories = {requested[w.rstrip("s")] for w in normalize_query(question).split()
                  if w.rstrip("s") in requested}
    for row in rows:
        body, title = terms(row["text"]), terms(row["title"])
        if not query <= body | title or not categories <= set(row.get("categories",())):
            continue
        full = normalize_query(row["text"]+" "+row["title"])
        score = len(query & body) + len(query & title) + sum(
            word in full for word in normalize_query(question).split() if word in ("pricing","plan","plans","design","dashboard"))
        ranked.append({**row,"score":score})
    return sorted(ranked,key=lambda r:-r["score"])


index = Index()

