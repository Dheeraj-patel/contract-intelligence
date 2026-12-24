import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Form, Query
from app.clients import get_or_create_client, add_contacts, lookup_by_email
from app.db import Client
from app.schemas import ClientOut
from fastapi import BackgroundTasks, FastAPI, File, Header, HTTPException, UploadFile
from sqlalchemy import func, select
from uuid import uuid4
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
    client_name: str = Form(..., min_length=2),
    client_domain: str | None = Form(None),     # mehtalogistics.in
    contact_emails: str = Form(""),             # "rohit@x.in, priya@x.in"
    x_tenant_id: str = Header(...),
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are allowed")
    content = file.file.read()
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 20 MB)")

    emails = [e.strip().lower() for e in contact_emails.split(",") if e.strip()]
    if not client_domain and not emails:
        raise HTTPException(400, "Give client_domain or contact_emails, "
                                 "otherwise emails from this client can't be matched")

    with get_session() as session:
        client = get_or_create_client(session, x_tenant_id, client_name, client_domain)
        add_contacts(session, x_tenant_id, client.id, emails)
        session.commit()

    path = Path(settings.upload_dir) / f"{uuid4()}.pdf"
    path.write_bytes(content)
    doc, is_new = register_document(path, x_tenant_id, client.id, file.filename)
    if is_new:
        background_tasks.add_task(process_document, doc.id, path)
    else:
        path.unlink(missing_ok=True)
    return doc

@app.get("/documents", response_model=list[DocumentOut])
def list_documents(tenant_id: str = Header(alias="X-tenant-Id")):
    with get_session() as session:
        return session.scalars(
            select(Document)
            .where(Document.tenant_id == tenant_id)
            .order_by(Document.created_at.desc())
        ).all()
@app.get("/clients", response_model=list[ClientOut])
def list_clients(x_tenant_id: str = Header(...)):
    with get_session() as session:
        return session.scalars(select(Client).where(Client.tenant_id == x_tenant_id)
                               .order_by(Client.name)).all()

@app.get("/clients/lookup", response_model=ClientOut)
def lookup_client(email: str = Query(..., min_length=3), x_tenant_id: str = Header(...)):
    with get_session() as session:
        client = lookup_by_email(session, x_tenant_id, email)
    if not client:
        raise HTTPException(404, "No client found for this email")
    return client

@app.post("/ask", response_model=AskResponse)
def ask_question(req: AskRequest, tenant_id: str = Header(alias="X-tenant-Id")):
    try:
      return ask(req.question, tenant_id, req.client_id)
    except RuntimeError:
        raise HTTPException(status_code=503, detail="AI service abhi busy hai, thodi der baad try karein")


@app.get("/usage", response_model=UsageSummary)
def usage(tenant_id: str = Header(alias="x_tenant_id")):
    with get_session() as session:
        total, in_tok, out_tok, avg_ms = session.execute(
            select(
                func.count(UsageLog.id),
                func.coalesce(func.sum(UsageLog.input_tokens), 0),
                func.coalesce(func.sum(UsageLog.output_tokens), 0),
                func.coalesce(func.avg(UsageLog.latency_ms), 0),
            ).where(UsageLog.tenant_id == tenant_id)
        ).one()
    return UsageSummary(
        total_questions=total, input_tokens=in_tok, output_tokens=out_tok, avg_latency_ms=int(avg_ms)
    )