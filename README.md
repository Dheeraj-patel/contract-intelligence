# Contract Intelligence API

Multi-tenant RAG service for contracts. Upload PDF contracts, ask questions in plain English or Hinglish, and get answers with file and page citations. Built with FastAPI, PostgreSQL + pgvector, LlamaIndex and Google Gemini.

```
POST /documents   →  PDF upload → background indexing (chunk → embed → pgvector)
POST /ask         →  question → tenant-filtered retrieval → LLM answer with citations
GET  /usage       →  per-client tokens and latency
```

## Features

- **Multi-tenant isolation**: every chunk carries a `client_id` in its metadata, and retrieval filters on it inside Postgres. One client's documents never reach another client's prompt.
- **Idempotent ingestion**: SHA-256 hash per file, unique on `(client_id, file_hash)`. Re-uploading the same file does no re-embedding.
- **Background indexing**: upload returns `202 Accepted` immediately; status moves `processing → ready / failed`.
- **Grounded answers**: custom prompt answers only from retrieved context, cites `[file, page]`, and refuses when the answer is not in the contracts.
- **Cost-aware retrieval**: a similarity threshold skips the LLM call entirely for clearly irrelevant questions.
- **Resilient generation**: ordered model fallback chain, 30-second timeout per call, single retry per model.
- **Usage tracking**: input, output and thinking tokens plus latency logged per question, per client.
- **Evals**: 16-case eval set measuring retrieval hit rate, answer accuracy and refusal accuracy, with threshold analysis.

## Architecture

```mermaid
flowchart LR
    U[Client app] -->|X-Client-Id| API[FastAPI]
    API -->|upload| REG[register_document<br/>hash + dedup]
    REG --> DOCS[(documents)]
    REG -.background task.-> PROC[process_document]
    PROC -->|PDFReader| CH[SentenceSplitter<br/>512 tokens / 50 overlap]
    CH -->|Gemini embeddings 768-dim| VEC[(pgvector<br/>data_contract_chunks)]
    API -->|ask| RET[Retriever<br/>top-k + client_id filter]
    RET --> VEC
    RET --> TH{score ≥ min_score?}
    TH -- no --> NA[Not found<br/>no LLM call]
    TH -- yes --> LLM[Gemini<br/>fallback chain]
    LLM --> LOG[(usage_logs)]
    LLM --> API
```

| Layer | Files |
|---|---|
| API | `app/main.py`, `app/schemas.py` |
| Config | `app/config.py` (pydantic-settings, `.env` overrides) |
| Database | `app/db.py` (SQLAlchemy: `documents`, `usage_logs`) |
| RAG | `app/rag/components.py` (embed model, vector store, LLM factory), `ingest.py`, `query.py`, `prompts.py` |
| Evals | `evals/dataset.py`, `evals/run_evals.py` |

## Tech stack

Python 3.12 · FastAPI · Uvicorn · PostgreSQL 17 + pgvector (HNSW, cosine) · SQLAlchemy · LlamaIndex · Google Gemini (LLM + `gemini-embedding-001` at 768 dims) · Docker Compose · uv

## Quick start (Docker)

```bash
cp .env.example .env          # add your GEMINI_API_KEY
docker compose up -d --build
```

Open http://localhost:8000/docs

## Local development

```bash
uv sync
docker compose up -d db
uv run python -m scripts.ingest_samples          # optional: load sample contracts
uv run uvicorn app.main:app --reload --reload-dir app
```

## API examples

```bash
# Upload a contract
curl -X POST http://localhost:8000/documents \
  -H "X-Client-Id: acme" \
  -F "file=@data/samples/vendor_agreement_sharma.pdf"

# List documents and their status
curl http://localhost:8000/documents -H "X-Client-Id: acme"

# Ask a question
curl -X POST http://localhost:8000/ask \
  -H "X-Client-Id: acme" -H "Content-Type: application/json" \
  -d '{"question": "Which contract has auto-renewal and what is the notice period?"}'

# Usage for this client
curl http://localhost:8000/usage -H "X-Client-Id: acme"
```

Example answer:

```json
{
  "answer": "The Annual Maintenance Agreement renews automatically for another 12 months unless either party gives 90 days written notice before expiry. [vendor_agreement_sharma.pdf, page 1]",
  "sources": [{ "file": "vendor_agreement_sharma.pdf", "page": "1", "score": 0.648, "text": "..." }],
  "model": "gemini-3.5-flash-lite"
}
```

## Evaluation

```bash
uv run python -m evals.run_evals --min-score 0
```

| Metric | Result |
|---|---|
| Overall | 16 / 16 |
| Retrieval hit | 12 / 12 |
| Answer accuracy (keyword) | 12 / 12 |
| Refusal accuracy | 4 / 4 (incl. cross-tenant) |
| Avg latency | ~2.5 s (gemini-3.5-flash-lite) |

**Threshold analysis.** Answerable and unanswerable top scores overlapped (lowest answerable 0.546, highest unanswerable 0.579: "CEO salary of Mehta Logistics" scores high because the company name is in the contract). Similarity measures topical relevance, not answerability, so `min_score` is kept conservative (0.45) to filter only obvious junk, and the final refusal is left to the prompt.

**Known limitations of this eval** (honest read of the 16/16):

- The corpus is small: with 4 chunks per tenant and `top_k=4`, retrieval returns everything, so retrieval was not really tested.
- Keyword matching can pass an answer that contains the right number in the wrong context.
- Questions reuse contract vocabulary; real users paraphrase, mix languages and make typos.
- Single run; LLM output varies between runs.

Next version: larger multi-page corpus, paraphrased questions, LLM-as-judge grading, citation and language checks, multiple runs.

## Design decisions

- **768-dim embeddings** instead of the default 3072: pgvector's HNSW index supports up to 2,000 dimensions for `vector`, storage drops ~4x, quality impact is small.
- **Retriever + LLM separated** instead of a one-shot query engine: allows tenant filtering, a score gate before spending tokens, a custom prompt and per-call usage logging.
- **Thinking tokens counted as output**: Gemini reports `thoughts_token_count` separately and bills it at the output rate; logging only candidate tokens under-reported output cost by ~8x in testing.
- **Timeouts and single retry**: without them one query once took ~5 minutes waiting on a late 503. With a 30 s timeout and fallback, worst case is bounded.
- **Model names in config, not code**: switching models is an `.env` change, validated against the eval set first. Changing the embedding model requires re-ingestion.

## Production roadmap

- Auth: replace `X-Client-Id` header with JWT / API keys (single change in a FastAPI dependency)
- Job queue (Celery / RQ) instead of in-process background tasks
- Circuit breaker for failing models; LLM gateway for multi-provider fallback
- Guardrails: PII redaction at ingestion, prompt-injection tests
- Tracing (Langfuse), Alembic migrations, OCR for scanned PDFs, hybrid search + reranking
