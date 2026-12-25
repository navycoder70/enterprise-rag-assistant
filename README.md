# Atlas · Enterprise RAG Assistant

A Turkish-language knowledge desk for teams that need to answer operational questions from internal documents. Upload a policy, ask a question, inspect the evidence, and grant another workspace read access to a specific document.

[64-second walkthrough](docs/demo.mp4) · [OpenAPI contract](docs/openapi.json) · [Synthetic example](samples/operasyon.txt)

![Atlas showing a sourced answer about a return code](docs/answer.png)

## Quick start

Run `docker compose up --build` with Docker Compose v2. Open [the local workspace](http://localhost:5080). The first build installs the UI, API and Python dependencies.

1. Click **Örnek operasyon belgesi ekle** or upload the UTF-8 sample file.
2. Ask **İade kodu kaç saat geçerli?** Expect **48 saat**. Expand citation 1 and rate the answer.
3. Open a private browser window. Copy its **Okuyucu kodum** value. In the first window, expand the document and grant access to that code.
4. Refresh the second workspace, ask a question, revoke access in the first window and refresh again. The document and history entries citing it disappear from the second workspace. Previously delivered copies cannot be recalled.

## Request flow

```mermaid
flowchart LR
  UI[Angular] --> GW[ASP.NET Core]
  GW --> AI[FastAPI + LangGraph]
  AI --> SQL[(PostgreSQL · permissions and chat)]
  AI --> Cache[(Redis · retrieval cache)]
  AI --> Vec[(Qdrant · passages)]
  AI -. optional .-> Local[Ollama]
```

The gateway generates a random HTTP-only browser cookie and derives a public reader ID. The Python service accepts that ID only over the internal interface. Only the gateway is published on loopback. Preserve that boundary when deploying.

The parser accepts text PDFs, DOCX, XLSX and UTF-8 TXT. The 5 MB upload cap and 500-chunk limit target small libraries. Page, sheet row or document markers identify evidence. A passage has at most 120 words with 20 words of overlap within a source segment. Duplicate content in a workspace is rejected.

LangGraph routes retrieval into answer generation. SQL resolves permissions before retrieval. Both the cosine search and lexical scan are filtered to accessible document IDs. Reciprocal rank fusion combines the top 30 candidates from each list. Query coverage and cosine similarity rerank candidates for the final three passages. Cache keys include the query and accessible document set. The service rechecks access before recording an answer.

## Retrieval and generation modes

The default runs without a model download. A 512-dimensional hashed term vector, a small synonym map and lexical scoring retrieve passages. The answer is the best matching sentence from the first passage. The UI labels this mode **Doğrudan alıntı**. Unmatched questions receive an explicit abstention.

For learned semantic embeddings and generated answers, copy `.env.example` to `.env`. Set `EMBED_MODEL` and `CHAT_MODEL` to the names of installed Ollama models and point `OLLAMA_URL` to a reachable Ollama server. Either option works independently. Restart Compose after changing the configuration. A different embedding model uses a new collection, so upload documents again. The selected server receives the passages it processes. Review model-generated citations against the source.

## Measured baseline

Run from `ai/` with `python evaluate_desk.py`. The [evaluation](ai/evaluate_desk.py) loads eight synthetic, single-sentence policies and submits twelve Turkish questions to the FastAPI app with embedded Qdrant and SQLite. Results below are one local Windows run in extractive mode, including first-query startup.

| Metric | Result | Interpretation |
|---|---:|---|
| Recall@3 | 10/12 | Expected document appears among the first three |
| Answer relevance proxy | 10/12 | Answer contains the hand-written target phrase |
| Faithfulness proxy | 10/10 | Returned quotation is a literal substring of source 1, excluding abstentions |
| Abstentions | 2/12 | Two paraphrases lacked a matching term |
| Mean / p95 | 15.71 / 109.53 ms | Server-side elapsed time, nearest-rank p95 |
| Generation tokens / external API cost | 0 / USD 0 | Extractive mode, excluding infrastructure |

For example, the parcel arrival paraphrase misses the shipping policy. The small set measures regressions in this fixture. It cannot establish production accuracy or the factual quality of a generative model. Ollama usage counts come from its response and exclude embedding computation. Hardware, electricity and hosting costs are outside the API fee.

## Development

Use Python 3.12, Node 22 and the .NET 9 SDK. Native mode uses SQLite and a local Qdrant directory. Run the following in separate terminals from the repository root.

```sh
cd ai
python -m pip install -r requirements.lock
python -m pytest -q
python evaluate_desk.py
python -m uvicorn main:app --port 8100
```

```sh
cd web
npm ci
npm run build
cd ../api
dotnet run --urls http://localhost:5080
```

## HTTP interface

The public gateway assigns the viewer from the cookie. Retain the cookie and send `X-Desk: 1` on writes. The [internal schema](docs/openapi.json) includes the workspace header injected by that gateway. Swagger UI is available at [the native Python service](http://127.0.0.1:8100/docs) during development.

| Request | Use |
|---|---|
| GET /api/desk | Reader code, accessible documents and up to 50 recent answers |
| POST /api/documents | Multipart file under field `file` |
| PUT /api/documents/{id}/permission | Owner submits reader ID and boolean allow |
| POST /api/ask | JSON question, up to 600 characters |
| PUT /api/answers/{id}/rating | Owner submits rating 1 or -1 |

## Limits and roadmap

This is a local portfolio application. Use synthetic documents. Clearing the cookie loses access to that workspace. Chat history does not alter subsequent queries. Scans need OCR before upload. The lexical pass scans permitted passages, and upload processing is synchronous. There is no managed identity provider or automated retention policy. Use one native Python worker with embedded Qdrant.

Next milestones include OIDC and audit logs, background indexing with retry and cleanup, a learned reranker, OCR, and a larger Turkish benchmark comparing extractive and local model configurations. See [CI](.github/workflows/check.yml) for the Compose smoke test.

## Retrieval experiment · 100 questions

[Read the case study](https://navycoder70.github.io/en/projects/atlas/). The original 12-query application check remains separate. This experiment compares retrievers offline, without changing the default application. Each of 20 synthetic Turkish passages has five manually constructed queries. One passage is relevant per query. No generative model, answer scoring or external inference API is involved.

| Method | Recall@3 | MRR | Local p95 ms |
| --- | ---: | ---: | ---: |
| BM25 | 58% | .5617 | .564 |
| MiniLM | 87% | .8248 | 11.949 |
| Hybrid | 90% | .8634 | 12.498 |
| Hybrid + trigram rerank | 92% | .8689 | 12.242 |

Times are nearest-rank CPU timings per question including query embedding when applicable, excluding startup and indexing. The hybrid adds normalized BM25 with weight .2 to cosine similarity. Character trigram Jaccard reranks five candidates. Zero API charge excludes hardware, power and maintenance. The small, curated corpus has no held-out business questions. Do not infer production accuracy from these differences.

Use an isolated Python 3.12 environment from the repository root.

```sh
pip install tokenizers==0.21.4 onnxruntime numpy
mkdir -p .models
base=https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/2c4055b12046f11709e9df2c122e59ffbdc2f900
curl -fL "$base/tokenizer.json" -o .models/tokenizer.json
curl -fL "$base/onnx/model_quantized.onnx" -o .models/encoder.onnx
python ai/benchmark.py
```

See ai/retrieval-results.json for each expected source, first hit and rank. Rank zero indicates no lexical match.
