import hashlib
from pathlib import Path

from llama_index.core import StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.readers.file import PDFReader
from sqlalchemy import select

from app.config import settings
from app.db import Document, get_session
from app.rag.components import embed_model, vector_store

splitter = SentenceSplitter(chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap)


def file_sha256(path: Path) -> str:
    """File ka fingerprint. Content same → hash same, naam kuch bhi ho."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def register_document(path: Path, client_id: str, file_name: str) -> tuple[Document, bool]:
    """Duplicate check + record banao. Return: (document, naya_hai?)"""
    file_hash = file_sha256(path)
    with get_session() as session:
        existing = session.scalar(
            select(Document).where(Document.client_id == client_id, Document.file_hash == file_hash)
        )
        if existing:
            return existing, False

        doc = Document(client_id=client_id, file_name=file_name, file_hash=file_hash)
        session.add(doc)
        session.commit()
        return doc, True


def process_document(document_id: str, path: Path) -> None:
    """PDF → chunks → embeddings → pgvector. Status: ready ya failed."""
    with get_session() as session:
        doc = session.get(Document, document_id)
        try:
            pages = PDFReader().load_data(file=path)
            for p in pages:
                p.metadata.update({
                    "client_id": doc.client_id,
                    "document_id": doc.id,
                    "file_name": doc.file_name,
                })

            storage = StorageContext.from_defaults(vector_store=vector_store)
            VectorStoreIndex.from_documents(
                pages,
                storage_context=storage,
                embed_model=embed_model,
                transformations=[splitter],
            )
            doc.status = "ready"
            doc.pages = len(pages)
            print(f"✅ Indexed: {doc.file_name} ({len(pages)} pages)")
        except Exception as e:
            doc.status = "failed"
            doc.error = str(e)[:500]
            print(f"❌ Failed: {doc.file_name}: {e}")
        session.commit()


def ingest_file(path: Path, client_id: str, file_name: str) -> Document:
    """Scripts ke liye: register + process, ek saath."""
    doc, is_new = register_document(path, client_id, file_name)
    if not is_new:
        print(f"⏭  Skip: {file_name} pehle se hai (status: {doc.status})")
        return doc
    process_document(doc.id, path)
    with get_session() as session:
        return session.get(Document, doc.id)