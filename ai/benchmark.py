"""Offline retrieval-only comparison. One relevant document per Turkish query."""
import json
from pathlib import Path
import re
from time import perf_counter
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

root = Path(__file__).resolve().parent
rows = [s.split("|") for s in (root/"questions.txt").read_text(encoding="utf8").splitlines()]
docs = [row[0] for row in rows]
questions = [(q,i) for i,row in enumerate(rows) for q in row[1:]]
assert len(set(q for q,_ in questions)) == len(questions) == 100
tokenizer = Tokenizer.from_file(str(root.parent/".models/tokenizer.json"))
options = ort.SessionOptions()
options.intra_op_num_threads = 2
session = ort.InferenceSession(str(root.parent/".models/encoder.onnx"),options)


def encode(text):
    ids = np.array([tokenizer.encode(text).ids],dtype=np.int64)
    vector = session.run(None,dict(input_ids=ids, attention_mask=np.ones_like(ids),
                                   token_type_ids=np.zeros_like(ids)))[0].mean(axis=1)[0]
    return vector / np.linalg.norm(vector)


def terms(text):
    return re.findall(r"\w+", text.replace("İ","i").replace("I","ı").lower())


words = list(map(terms,docs))
avg = np.mean(list(map(len,words)))
vectors = np.stack([encode(doc) for doc in docs])


def bm25(query):
    score = np.zeros(len(docs))
    for token in set(terms(query)):
        counts = np.array([d.count(token) for d in words])
        df = np.count_nonzero(counts)
        score += np.log(1+(len(docs)-df+.5)/(df+.5))*counts*2.2/(
            counts+1.2*(.25+.75*np.array(list(map(len,words)))/avg))
    return score


def rank(query, mode):
    if mode == "BM25":
        scores = bm25(query)
        return [i for i in np.argsort(-scores) if scores[i]>0]
    dense = vectors @ encode(query)
    if mode == "MiniLM":
        return np.argsort(-dense)
    lexical = bm25(query)
    fused = dense + .2*lexical/max(float(lexical.max()),1.)
    order = np.argsort(-fused)
    if mode == "Hybrid":
        return order
    # Character trigram overlap over top five. No learned reranker.
    def grams(text):
        s = " ".join(terms(text))
        return set(s[i:i+3] for i in range(len(s)-2))
    g = grams(query)
    def score(i):
        other = grams(docs[i])
        return fused[i]+.2*len(g&other)/max(1,len(g|other))
    return sorted(order[:5],key=score,reverse=True)+list(order[5:])


if __name__ == "__main__":
    report = {}
    traces = []
    for mode in ["BM25","MiniLM","Hybrid","Hybrid + trigrams"]:
        elapsed, ranks = [], []
        for query,label in questions:
            start = perf_counter()
            result = list(rank(query,mode))
            elapsed.append((perf_counter()-start)*1000)
            n = result.index(label)+1 if label in result else 0
            ranks.append(n)
            traces.append(dict(mode=mode,query=query,expected=docs[label],rank=n,
                               first=docs[result[0]] if result else None))
        report[mode] = dict(hits=sum(0<r<=3 for r in ranks),
                            mrr=round(sum(1/r for r in ranks if r)/len(ranks),4),
                            p95=round(sorted(elapsed)[94],3),api_usd=0)
    print(report)
    (root/"retrieval-results.json").write_text(json.dumps(dict(report=report,traces=traces),
        ensure_ascii=False,indent=2),encoding="utf8")
    assert report["MiniLM"]["hits"]>=60
