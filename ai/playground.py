"""Run with the existing Atlas ONNX weights and tokenizer."""

from pathlib import Path
import json
from time import perf_counter
from benchmark import docs, questions, terms, bm25, vectors, encode, np


def grams(text):
    s = " ".join(terms(text))
    return {s[i : i + 3] for i in range(len(s) - 2)}


def search(q, mode):
    if mode == "BM25":
        scores = bm25(q)
    else:
        scores = vectors @ encode(q)
        if mode != "MiniLM":
            lex = bm25(q)
            scores += 0.2 * lex / max(1.0, float(lex.max()))
        if mode == "Hybrid + trigrams":
            g = grams(q)
            for i in np.argsort(-scores)[:5]:
                other = grams(docs[i])
                scores[i] += 0.2 * len(g & other) / max(1, len(g | other))
    return [
        [int(i), round(float(scores[i]), 5)]
        for i in np.argsort(-scores)[:5]
        if mode != "BM25" or scores[i] > 0
    ]


if __name__ == "__main__":
    traces = []
    for q, label in questions:
        results = {}
        for mode in ("BM25", "MiniLM", "Hybrid", "Hybrid + trigrams"):
            start = perf_counter()
            top = search(q, mode)
            results[mode] = dict(ms=round((perf_counter() - start) * 1000, 4), top=top)
        traces.append(dict(q=q, label=label, results=results))
    Path("playground.json").write_text(
        json.dumps(dict(docs=docs, traces=traces), ensure_ascii=False), encoding="utf8"
    )
