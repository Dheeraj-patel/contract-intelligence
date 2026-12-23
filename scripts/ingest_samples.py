from pathlib import Path

from app.db import init_db
from app.rag.ingest import ingest_file

init_db()
for pdf in Path("data/samples").glob("*.pdf"):
    ingest_file(pdf, client_id="digisoftic", file_name=pdf.name)