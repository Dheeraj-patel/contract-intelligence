import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Header, HTTPException, UploadFile
from sqlalchemy import func, select

from app.config import settings
from app.db import Document, UsageLog, get_session, init_db
from app.rag.ingest import process_document, register_document
from app.rag.query import ask
from app.schemas import AskRequest, AskResponse, DocumentOut, UsageSummary

MAX_FILE_MB = 20


@asynccontextmanager
async def lifespan(app: FastAPI):
    # App start hote hi: tables ready, upload folder ready
    init_db()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="Contract Intelligence API", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/documents", response_model=DocumentOut, status_code=202)
def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    client_id: str = Header(alias="X-Client-Id"),
):
    # 1. Check: PDF hai? size theek hai?
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Sirf PDF file upload karein")
    data = file.file.read()
    if len(data) > MAX_FILE_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File {MAX_FILE_MB} MB se badi hai")

    # 2. Disk pe random naam se save
    path = Path(settings.upload_dir) / f"{uuid.uuid4()}.pdf"
    path.write_bytes(data)

    # 3. Record banao (ya duplicate mila)
    doc, is_new = register_document(path, client_id, file.filename)

    # 4. Naya hai → background mein index; duplicate → file hata do
    if is_new:
        background_tasks.add_task(process_document, doc.id, path)
    else:
        path.unlink(missing_ok=True)
    return doc


@app.get("/documents", response_model=list[DocumentOut])
def list_documents(client_id: str = Header(alias="X-Client-Id")):
    with get_session() as session:
        return session.scalars(
            select(Document)
            .where(Document.client_id == client_id)
            .order_by(Document.created_at.desc())
        ).all()


@app.post("/ask", response_model=AskResponse)
def ask_question(req: AskRequest, client_id: str = Header(alias="X-Client-Id")):
    try:
        return ask(req.question, client_id=client_id)
    except RuntimeError:
        raise HTTPException(status_code=503, detail="AI service abhi busy hai, thodi der baad try karein")


@app.get("/usage", response_model=UsageSummary)
def usage(client_id: str = Header(alias="X-Client-Id")):
    with get_session() as session:
        total, in_tok, out_tok, avg_ms = session.execute(
            select(
                func.count(UsageLog.id),
                func.coalesce(func.sum(UsageLog.input_tokens), 0),
                func.coalesce(func.sum(UsageLog.output_tokens), 0),
                func.coalesce(func.avg(UsageLog.latency_ms), 0),
            ).where(UsageLog.client_id == client_id)
        ).one()
    return UsageSummary(
        total_questions=total, input_tokens=in_tok, output_tokens=out_tok, avg_latency_ms=int(avg_ms)
    )