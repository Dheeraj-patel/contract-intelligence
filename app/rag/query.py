import time
from llama_index.core.vector_stores import MetadataFilter, MetadataFilters
from google.genai import errors
from llama_index.core import VectorStoreIndex
from llama_index.core.vector_stores import MetadataFilter, MetadataFilters

from app.config import settings
from app.db import UsageLog, get_session
from app.rag.components import embed_model, get_llm, vector_store
from app.rag.prompts import NO_ANSWER, QA_TEMPLATE

# pgvector se index ek baar load (har sawaal pe nahi)
index = VectorStoreIndex.from_vector_store(vector_store, embed_model=embed_model)


def _build_context(nodes) -> str:
    parts = []
    for n in nodes:
        file = n.metadata.get("file_name")
        page = n.metadata.get("page_label")
        parts.append(f"[{file}, page {page}]\n{n.text}")
    return "\n\n".join(parts)


def _token_usage(response) -> tuple[int, int]:
    """Gemini ke response se input/output tokens nikalo (na mile toh 0)."""
    raw = getattr(response, "raw", None)
    usage = raw.get("usage_metadata") if isinstance(raw, dict) else None
    if not isinstance(usage, dict):
        return 0, 0
    return usage.get("prompt_token_count") or 0, usage.get("candidates_token_count") or 0


def ask(question: str, tenant_id: str, client_id: str | None = None) -> dict:
    start = time.perf_counter()                     # ← ye line wapas daalo

    filters = [MetadataFilter(key="tenant_id", value=tenant_id)]
    if client_id:
        filters.append(MetadataFilter(key="client_id", value=client_id))
    retriever = index.as_retriever(
        similarity_top_k=settings.top_k,
        filters=MetadataFilters(filters=filters),
    )
    # ... baaki same ...
    nodes = retriever.retrieve(question)

    # 2. Score threshold
    nodes = [n for n in nodes if (n.score or 0) >= settings.min_score]
    if not nodes:
        return {"answer": NO_ANSWER, "sources": [], "model": None}

    # 3. Apna prompt
    prompt = QA_TEMPLATE.format(
        context=_build_context(nodes), question=question, no_answer=NO_ANSWER
    )

    # 4. LLM call, fallback ke saath
    for model in [settings.gemini_model, *settings.fallback_models]:
        try:
            response = get_llm(model).complete(prompt)
            break
        except (errors.ServerError, errors.ClientError) as e:
            print(f"{model} fail ({e.code}), agla model...")
    else:
        raise RuntimeError("Saare models busy hain")

    # 5. Usage log
    in_tok, out_tok = _token_usage(response)
    latency_ms = int((time.perf_counter() - start) * 1000)
    with get_session() as session:
        session.add(UsageLog(
            tenant_id=tenant_id, client_id=client_id, question=question, model=model,
            input_tokens=in_tok, output_tokens=out_tok, latency_ms=latency_ms,
        ))
        session.commit()

    # 6. Jawab + sources
    sources = [
        {
            "file": n.metadata.get("file_name"),
            "page": n.metadata.get("page_label"),
            "score": round(n.score or 0, 3),
            "text": n.text[:200],
        }
        for n in nodes
    ]
    return {"answer": str(response).strip(), "sources": sources, "model": model}