"""Constrained answer selection by a frozen causal LM. No free-form generation."""

import json, time
from pathlib import Path
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

torch.set_num_threads(4)
name = "HuggingFaceTB/SmolLM2-135M"
revision = "93efa2f097d58c2a74874c7e644dbc9b0cee75a2"
tok = AutoTokenizer.from_pretrained(name, revision=revision)
model = AutoModelForCausalLM.from_pretrained(
    name, revision=revision, use_safetensors=True
).eval()
labels = [tok.encode(" " + c, add_special_tokens=False) for c in "ABCD"]
assert all(len(x) == 1 for x in labels)
data = json.loads(Path("playground.json").read_text(encoding="utf8"))
traces = data["traces"]
unanswerable = [
    "Kargo ücreti kaç TL?",
    "Kasiyer ne kadar maaş alır?",
    "Yemek kartı limiti nedir?",
    "İade parası ne zaman yatar?",
    "Yıllık izin kaç gün?",
    "İzmir şubesinin adresi nedir?",
    "Hangi kargo firması kullanılır?",
    "Depo nerede?",
    "Faturada KDV oranı nedir?",
    "Mağaza müdürü kimdir?",
]
outputs = []
with torch.inference_mode():
    for i in range(110):
        row = traces[i] if i < 100 else traces[(i - 100) * 5]
        ids = [v[0] for v in row["results"]["Hybrid + trigrams"]["top"][:3]]
        # Rotate the context to separate position bias from retrieval.
        k = i % 3
        ids = ids[k:] + ids[:k]
        q = row["q"] if i < 100 else unanswerable[i - 100]
        context = "\n".join(
            chr(65 + j) + ". " + data["docs"][d] for j, d in enumerate(ids)
        )
        prompt = (
            "Select the passage that answers the question. If none applies answer D.\n"
            + context
            + "\nD. No answer\nQuestion: "
            + q
            + "\nAnswer:"
        )
        start = time.perf_counter()
        x = tok(prompt, return_tensors="pt")
        z = model(**x, logits_to_keep=1).logits[0, -1]
        choice = int(z[[v[0] for v in labels]].argmax())
        ms = (time.perf_counter() - start) * 1000
        picked = ids[choice] if choice < 3 else None
        gold = row["label"] if i < 100 else None
        outputs.append(
            dict(
                question=q,
                candidates=ids,
                gold=gold,
                chosen=picked,
                tokens=x.input_ids.shape[1],
                ms=round(ms, 3),
            )
        )
summary = dict(
    correct=sum(r["chosen"] == r["gold"] for r in outputs[:100]),
    abstained=sum(r["chosen"] == None for r in outputs[:100]),
    unknown_rejected=sum(r["chosen"] == None for r in outputs[100:]),
    input_tokens=sum(r["tokens"] for r in outputs),
    p95_ms=sorted(r["ms"] for r in outputs)[104],
)
print(summary)
Path("llm-evaluation.json").write_text(
    json.dumps(
        dict(model=name, revision=revision, summary=summary, rows=outputs),
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf8",
)
