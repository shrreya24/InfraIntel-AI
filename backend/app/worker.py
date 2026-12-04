import logging
from threading import Event
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session

from .db import get_engine
from .embeddings import embed
from .indexing import InvalidDocument, extract_chunks
from .models import Chunk, Document


LOG = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=5)
POLL_SECONDS = 2


@dataclass(frozen=True)
class Job:
    document_id: UUID
    token: UUID
    data: bytes
    attempts: int


class LeaseLost(Exception):
    pass


def claim_job():
    with Session(get_engine()) as session, session.begin():
        now = session.scalar(select(func.now()))
        session.execute(
            update(Document).where(
                Document.status == "indexing", Document.lease_until <= now,
                Document.attempts >= MAX_ATTEMPTS,
            ).values(
                status="failed", lease_token=None, lease_until=None,
                error="The indexing worker stopped before completing this PDF.",
            )
        )
        document = session.scalar(
            select(Document).where(
                Document.attempts < MAX_ATTEMPTS,
                or_(
                    and_(Document.status == "queued", Document.available_at <= now),
                    and_(Document.status == "indexing", Document.lease_until <= now),
                ),
            ).order_by(Document.available_at, Document.created_at).limit(1).with_for_update(skip_locked=True)
        )
        if document is None:
            return None
        document.status = "indexing"
        document.attempts += 1
        document.lease_token = uuid4()
        document.lease_until = now + LEASE
        document.error = None
        return Job(document.id, document.lease_token, document.data, document.attempts)


def owned_document(session, job):
    return session.scalar(select(Document).where(
        Document.id == job.document_id, Document.status == "indexing",
        Document.lease_token == job.token, Document.lease_until > func.now(),
    ).with_for_update())


def renew_lease(job):
    with Session(get_engine()) as session, session.begin():
        document = owned_document(session, job)
        if document is None:
            raise LeaseLost()
        document.lease_until = session.scalar(select(func.now())) + LEASE


def finish_job(job, chunks, embeddings):
    with Session(get_engine()) as session, session.begin():
        document = owned_document(session, job)
        if document is None:
            raise LeaseLost()
        session.execute(delete(Chunk).where(Chunk.document_id == job.document_id))
        session.add_all(Chunk(
            document_id=job.document_id, page=page, position=position, text=text, embedding=vector,
        ) for (page, position, text), vector in zip(chunks, embeddings, strict=True))
        document.status = "ready"
        document.lease_token = None
        document.lease_until = None


def fail_job(job, message, retryable):
    with Session(get_engine()) as session, session.begin():
        document = owned_document(session, job)
        if document is None:
            return
        retry = retryable and job.attempts < MAX_ATTEMPTS
        document.status = "queued" if retry else "failed"
        document.error = None if retry else message
        document.lease_token = None
        document.lease_until = None
        if retry:
            now = session.scalar(select(func.now()))
            document.available_at = now + timedelta(seconds=5 * job.attempts)


def index_job(job):
    try:
        chunks = extract_chunks(job.data, lambda: renew_lease(job))
        vectors = []
        for start in range(0, len(chunks), 32):
            renew_lease(job)
            vectors.extend(embed([text for _, _, text in chunks[start:start + 32]]))
        finish_job(job, chunks, vectors)
        LOG.info("Indexed document %s (%d chunks).", job.document_id, len(chunks))
    except LeaseLost:
        LOG.info("Indexing lease ended for document %s.", job.document_id)
    except InvalidDocument as exc:
        fail_job(job, str(exc), retryable=False)
    except Exception as exc:
        LOG.warning("Indexing attempt failed for document %s (%s).", job.document_id, type(exc).__name__)
        fail_job(job, "Indexing failed. Check the worker and retry this document.", retryable=True)


def work_forever(stop):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [worker] %(message)s")
    for logger in ("httpx", "httpx2", "huggingface_hub", "sentence_transformers"):
        logging.getLogger(logger).setLevel(logging.WARNING)
    LOG.info("Ready to index queued PDFs.")
    while not stop.is_set():
        try:
            job = claim_job()
            if job is not None:
                index_job(job)
                continue
        except Exception as exc:
            LOG.warning("Queue operation failed (%s). Retrying.", type(exc).__name__)
        stop.wait(POLL_SECONDS)


if __name__ == "__main__":
    try:
        work_forever(Event())
    except KeyboardInterrupt:
        pass

