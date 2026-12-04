from datetime import datetime
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .db import get_session
from .gemini import GeminiError
from .indexing import InvalidDocument, pdf_page_count
from .models import Document
from .rag import (
    Answer, answer_from_sources, is_summary_request, retrieve, retrieve_summary, summary_document_ids,
)
from .settings import MAX_PDF_BYTES


app = FastAPI(title="InfraIntel AI", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])
DbSession = Annotated[Session, Depends(get_session)]
LOCAL_ORIGINS = {
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 8000)
}


class DocumentInfo(BaseModel):
    id: UUID
    filename: str
    size_bytes: int
    status: str
    page_count: int | None
    created_at: datetime
    error: str | None

    model_config = {"from_attributes": True}


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]
    document_id: UUID | None = Field(default=None)


@app.middleware("http")
async def local_mutations(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if origin and origin not in LOCAL_ORIGINS:
            return JSONResponse({"detail": "Open InfraIntel AI on localhost to make changes."}, status_code=403)
    if request.method == "POST" and request.url.path == "/api/documents":
        try:
            size = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Invalid request size."}, status_code=400)
        if size > MAX_PDF_BYTES + 65536:
            return JSONResponse({"detail": "Upload a PDF of 12 MB or less."}, status_code=413)
    return await call_next(request)


@app.exception_handler(SQLAlchemyError)
async def database_error(_request, _error):
    return JSONResponse({"detail": "The database is unavailable. Check Supabase connectivity."}, status_code=503)


@app.exception_handler(GeminiError)
async def gemini_error(_request, error):
    return JSONResponse({"detail": str(error)}, status_code=error.status)


@app.get("/api/health")
def health(session: DbSession):
    session.scalar(select(Document.id).limit(1))
    return {"status": "ok"}


@app.get("/api/documents", response_model=list[DocumentInfo])
def documents(session: DbSession):
    return list(session.scalars(select(Document).order_by(Document.created_at.desc(), Document.id)))


@app.post("/api/documents", response_model=DocumentInfo, status_code=201)
def upload(session: DbSession, file: Annotated[UploadFile, File()]):
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if char.isprintable()).strip()
    if not name.lower().endswith(".pdf"):
        raise HTTPException(415, "Choose a PDF file.")
    try:
        data = file.file.read(MAX_PDF_BYTES + 1)
    finally:
        file.file.close()
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(413, "Upload a PDF of 12 MB or less.")
    if b"%PDF-" not in data[:1024]:
        raise HTTPException(415, "This file does not contain a PDF.")
    try:
        pages = pdf_page_count(data)
    except InvalidDocument as exc:
        raise HTTPException(422, str(exc)) from None
    document = Document(filename=name[:-4][:236] + name[-4:], data=data, size_bytes=len(data), page_count=pages)
    session.add(document)
    session.commit()
    session.refresh(document)
    return document


@app.get("/api/documents/{document_id}/file", response_class=Response)
def pdf_file(document_id: UUID, session: DbSession):
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(404, "PDF not found.")
    return Response(
        content=document.data, media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.filename, safe='')}",
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        },
    )


@app.post("/api/documents/{document_id}/retry", response_model=DocumentInfo)
def retry(document_id: UUID, session: DbSession):
    document = session.get(Document, document_id, with_for_update=True)
    if document is None:
        raise HTTPException(404, "PDF not found.")
    if document.status != "failed":
        raise HTTPException(409, "Only failed PDFs can be retried.")
    document.status = "queued"
    document.attempts = 0
    document.error = None
    document.available_at = session.scalar(select(func.now()))
    session.commit()
    session.refresh(document)
    return document


@app.delete("/api/documents/{document_id}", status_code=204)
def remove(document_id: UUID, session: DbSession):
    document = session.get(Document, document_id, with_for_update=True)
    if document is None:
        raise HTTPException(404, "PDF not found.")
    session.delete(document)
    session.commit()
    return Response(status_code=204)


@app.post("/api/ask", response_model=Answer)
def ask(question: Question, session: DbSession):
    ready = select(Document.id, Document.filename).where(Document.status == "ready")
    if question.document_id is not None:
        ready = ready.where(Document.id == question.document_id)
    if is_summary_request(question.question):
        documents = session.execute(ready.order_by(Document.created_at.desc(), Document.id)).all()
        if not documents:
            raise HTTPException(409, "Wait for a PDF to finish indexing before requesting a summary.")
        document_ids = summary_document_ids(documents, question.question)
        if document_ids is None:
            return Answer(
                answer="Choose a PDF in Search in, or ask to summarize all indexed PDFs.",
                citations=[],
            )
        sources = retrieve_summary(session, document_ids)
        session.rollback()
        return answer_from_sources(question.question, sources, summary=True)

    if session.scalar(ready.limit(1)) is None:
        raise HTTPException(409, "Wait for a PDF to finish indexing before asking a question.")
    session.rollback()
    try:
        retrieval = retrieve(session, question.question, question.document_id)
    except SQLAlchemyError:
        raise
    except Exception:
        raise HTTPException(503, "The local embedding model is unavailable. Check the model download.") from None
    session.rollback()
    return answer_from_sources(question.question, retrieval.evidence, closest_passages=retrieval.ranked)

