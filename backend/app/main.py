import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from threading import Event, Thread
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .db import get_session
from .gemini import GeminiError
from .hosting import (
    LimitExceeded, allowed_hosts, allowed_origins, consume_limits, new_session, revoke_session,
    valid_access_key, valid_session, validate_hosted_config,
)
from .indexing import InvalidDocument, pdf_page_count
from .models import Document
from .rag import (
    Answer, answer_from_sources, is_summary_request, local_summary, retrieve, retrieve_summary,
    summary_document_ids,
)
from .settings import MAX_PDF_BYTES, hosted, setting
from .worker import work_forever


HOSTED = hosted()
LOCAL_ORIGINS = {
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 8000)
}
ORIGINS = set(allowed_origins()) if HOSTED else LOCAL_ORIGINS
PUBLIC_PATHS = {("GET", "/api/health"), ("POST", "/api/auth/login")}


@asynccontextmanager
async def lifespan(_app):
    if HOSTED:
        validate_hosted_config()
    stop = Event()
    worker = None
    if setting("RUN_EMBEDDED_WORKER").lower() == "true":
        worker = Thread(target=work_forever, args=(stop,), name="indexing-worker", daemon=True)
        worker.start()
    try:
        yield
    finally:
        if worker is not None:
            stop.set()
            await asyncio.to_thread(worker.join, 5)


app = FastAPI(
    title="InfraIntel AI", version="0.1.0", lifespan=lifespan,
    docs_url=None if HOSTED else "/api/docs",
    openapi_url=None if HOSTED else "/api/openapi.json",
    redoc_url=None if HOSTED else "/redoc",
)
DbSession = Annotated[Session, Depends(get_session)]

class DocumentInfo(BaseModel):
    id: UUID
    filename: str
    size_bytes: int
    allow_gemini: bool
    status: str
    page_count: int | None
    created_at: datetime
    error: str | None

    model_config = {"from_attributes": True}


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]
    document_id: UUID | None = Field(default=None)


class AccessKey(BaseModel):
    key: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class GeminiPermission(BaseModel):
    allow_gemini: bool


@app.middleware("http")
async def access_and_mutations(request: Request, call_next):
    path = request.url.path
    protected = HOSTED and path.startswith("/api/") and (request.method, path) not in PUBLIC_PATHS
    if protected and request.method != "OPTIONS" and not valid_session(request.headers.get("authorization", "")):
        return JSONResponse(
            {"detail": "Sign in to access this workspace."}, status_code=401,
            headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
        )
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if origin and origin not in ORIGINS:
            return JSONResponse({"detail": "This browser origin is not allowed."}, status_code=403)
    if request.method == "POST" and path == "/api/documents":
        try:
            size = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Invalid request size."}, status_code=400)
        if size > MAX_PDF_BYTES + 65536:
            return JSONResponse({"detail": "Upload a PDF of 12 MB or less."}, status_code=413)
    if HOSTED and request.method in {"POST", "PATCH", "DELETE"} and path != "/api/auth/logout":
        budget = {"login": (60, 16), "ask": (60, 10), "write": (60, 12)}
        bucket = {"/api/auth/login": "login", "/api/ask": "ask"}.get(path, "write")
        try:
            await asyncio.to_thread(consume_limits, bucket, (budget[bucket],))
        except LimitExceeded as exc:
            return JSONResponse(
                {"detail": "Request limit reached. Try again later."}, status_code=429,
                headers={"Retry-After": str(exc.retry_after), "Cache-Control": "no-store"},
            )
        except SQLAlchemyError:
            return JSONResponse({"detail": "The database is unavailable."}, status_code=503)
    response = await call_next(request)
    if protected or path == "/api/auth/login":
        response.headers["Cache-Control"] = "no-store"
    return response


if HOSTED:
    app.add_middleware(
        CORSMiddleware, allow_origins=sorted(ORIGINS),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"], expose_headers=["Retry-After"],
    )


app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts() if HOSTED else ["127.0.0.1", "localhost"])


@app.exception_handler(SQLAlchemyError)
async def database_error(_request, _error):
    return JSONResponse({"detail": "The database is unavailable. Check Supabase connectivity."}, status_code=503)


@app.exception_handler(GeminiError)
async def gemini_error(_request, error):
    return JSONResponse({"detail": str(error)}, status_code=error.status)


@app.post("/api/auth/login", include_in_schema=False)
async def login(request: Request):
    if not HOSTED:
        raise HTTPException(404, "Hosted sign-in is disabled.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 2048:
            raise HTTPException(413, "Sign-in request is too large.")
        body.extend(chunk)
    try:
        access = AccessKey.model_validate_json(body)
    except ValidationError:
        raise HTTPException(400, "Invalid sign-in request.") from None
    if not valid_access_key(access.key):
        raise HTTPException(401, "Invalid access key.")
    return {"token": new_session()}


@app.post("/api/auth/logout", status_code=204, include_in_schema=False)
def logout(request: Request):
    if not HOSTED:
        raise HTTPException(404, "Hosted sign-in is disabled.")
    revoke_session(request.headers.get("authorization", ""))
    return Response(status_code=204)


@app.get("/api/health")
def health(session: DbSession):
    if not HOSTED:
        session.scalar(select(Document.id).limit(1))
    return {"status": "ok"}


@app.get("/api/documents", response_model=list[DocumentInfo])
def documents(session: DbSession):
    return list(session.scalars(select(Document).order_by(Document.created_at.desc(), Document.id)))


@app.post("/api/documents", response_model=DocumentInfo, status_code=201)
def upload(
    session: DbSession, file: Annotated[UploadFile, File()], allow_gemini: Annotated[bool, Form()] = False,
):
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
    document = Document(filename=name[:-4][:236] + name[-4:], data=data, size_bytes=len(data), page_count=pages,
                        allow_gemini=allow_gemini)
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


@app.patch("/api/documents/{document_id}/gemini", response_model=DocumentInfo)
def set_gemini_permission(document_id: UUID, permission: GeminiPermission, session: DbSession):
    if not HOSTED:
        raise HTTPException(404, "Hosted consent is disabled.")
    document = session.get(Document, document_id, with_for_update=True)
    if document is None:
        raise HTTPException(404, "PDF not found.")
    document.allow_gemini = permission.allow_gemini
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
        approved_only = False
        if HOSTED:
            approved = set(session.scalars(select(Document.id).where(
                Document.id.in_(document_ids), Document.allow_gemini.is_(True)
            )))
            if not set(document_ids) <= approved:
                sources = retrieve_summary(session, document_ids)
                session.rollback()
                return local_summary(sources, "Gemini sharing is off for this selection")
            approved_only = True
        sources = (retrieve_summary(session, document_ids, approved_only=True)
                   if approved_only else retrieve_summary(session, document_ids))
        session.rollback()
        return answer_from_sources(question.question, sources, summary=True)

    if session.scalar(ready.limit(1)) is None:
        raise HTTPException(409, "Wait for a PDF to finish indexing before asking a question.")
    approved_only = HOSTED
    if HOSTED:
        approved = ready.where(Document.allow_gemini.is_(True))
        approved_only = session.scalar(approved.limit(1)) is not None
    session.rollback()
    try:
        retrieval = (retrieve(session, question.question, question.document_id, approved_only=True)
                     if approved_only else retrieve(session, question.question, question.document_id))
    except SQLAlchemyError:
        raise
    except Exception:
        raise HTTPException(503, "The local embedding model is unavailable. Check the model download.") from None
    session.rollback()
    if HOSTED and not approved_only:
        return Answer(
            answer="Gemini sharing is off for this selection. Here are the closest indexed passages.",
            citations=[], closest_passages=retrieval.ranked[:3],
        )
    return answer_from_sources(question.question, retrieval.evidence, closest_passages=retrieval.ranked)

