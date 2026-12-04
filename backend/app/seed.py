"""Queue fictional starter documents when a workspace starts with an empty library."""

import pymupdf
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .db import get_engine
from .models import Document


SAMPLES = (
    ("Sample - Brookfield road specification.pdf", "Brookfield Road | Sample specification", (
        "Clause 4.12.3. The compacted wet mix macadam course is 150 mm thick.",
        "Clause 4.12.4. The engineer records one density test every 200 metres.",
        "This is a fictional demonstration document.",
    )),
    ("Sample - Brookfield coordination minutes.pdf", "Brookfield Road | Sample coordination minutes", (
        "The main survey handover is scheduled for 19 February 2027.",
        "The north service road remains open to site vehicles throughout the trial.",
        "This is a fictional demonstration document.",
    )),
)


def sample_pdf(heading, paragraphs):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((44, 69), heading, fontsize=17)
        for index, paragraph in enumerate(paragraphs):
            page.insert_textbox(pymupdf.Rect(44, 110 + 45 * index, 548, 152 + 45 * index), paragraph, fontsize=13)
        return pdf.tobytes(deflate=True)


def seed_samples():
    with Session(get_engine()) as session, session.begin():
        session.execute(text("SELECT pg_advisory_xact_lock(73489456)"))
        if session.scalar(select(Document.id).limit(1)) is not None:
            return 0
        for filename, heading, contents in SAMPLES:
            pdf = sample_pdf(heading, contents)
            session.add(Document(filename=filename, size_bytes=len(pdf), data=pdf, page_count=1))
    return len(SAMPLES)


if __name__ == "__main__":
    count = seed_samples()
    if count:
        print(f"Queued {count} fictional starter PDFs.")

