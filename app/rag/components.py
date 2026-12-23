from google.genai import types
from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
from llama_index.llms.google_genai import GoogleGenAI
from llama_index.vector_stores.postgres import PGVectorStore
from sqlalchemy.engine import make_url

from app.config import settings

# Embedding model: 768 dimensions
embed_model = GoogleGenAIEmbedding(
    model_name=settings.embed_model,
    api_key=settings.gemini_api_key,
    embedding_config=types.EmbedContentConfig(output_dimensionality=settings.embed_dim),
)

# pgvector store (table: data_contract_chunks)
_url = make_url(settings.database_url)
vector_store = PGVectorStore.from_params(
    host=_url.host,
    port=_url.port,
    database=_url.database,
    user=_url.username,
    password=_url.password,
    table_name="contract_chunks",
    embed_dim=settings.embed_dim,
    hnsw_kwargs={
        "hnsw_m": 16,
        "hnsw_ef_construction": 64,
        "hnsw_ef_search": 40,
        "hnsw_dist_method": "vector_cosine_ops",
    },
)


def get_llm(model: str) -> GoogleGenAI:
    return GoogleGenAI(
    model=model,
    api_key=settings.gemini_api_key,
    max_retries=1,                                     # LlamaIndex ka andar ka retry kam
    http_options=types.HttpOptions(timeout=30_000),
    )