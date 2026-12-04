import re
import subprocess
import sys
from contextlib import ExitStack
from io import BytesIO

import pdfplumber
import pymupdf

from .settings import MAX_PAGES, setting


MAX_CHUNKS = 2500
CHUNK_SIZE = 950
CHUNK_OVERLAP = 140
CLAUSE_HEADING = re.compile(
    r"^[ \t]*(?:clause[ \t]+)?(\d{1,3}(?:\.\d{1,3}){2,5})(?:\.)?[ \t]+\S",
    re.MULTILINE | re.IGNORECASE,
)


class InvalidDocument(Exception):
    pass


def pdf_page_count(data):
    try:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise InvalidDocument("Password-protected PDFs must be unlocked before uploading.")
            if not 1 <= pdf.page_count <= MAX_PAGES:
                raise InvalidDocument(f"A PDF must contain between 1 and {MAX_PAGES} pages.")
            return pdf.page_count
    except (pymupdf.FileDataError, RuntimeError, ValueError):
        raise InvalidDocument("This file could not be opened as a PDF.") from None


def chunks_for_page(text):
    text = re.sub(r"\s+", " ", text.replace("\x00", "")).strip()
    start = 0
    while start < len(text):
        end = min(len(text), start + CHUNK_SIZE)
        if end < len(text):
            boundary = text.rfind(" ", start + CHUNK_SIZE // 2, end)
            if boundary != -1:
                end = boundary
        yield text[start:end].strip()
        if end == len(text):
            return
        next_start = end - CHUNK_OVERLAP
        boundary = text.find(" ", next_start, end)
        start = boundary + 1 if boundary != -1 else next_start


def clause_chunks(text):
    headings = list(CLAUSE_HEADING.finditer(text))
    if not headings:
        yield from chunks_for_page(text)
        return

    yield from chunks_for_page(text[:headings[0].start()])
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        for position, chunk in enumerate(chunks_for_page(text[heading.start():end])):
            yield chunk if position == 0 else f"Clause {heading[1]} (continued): {chunk}"


def table_chunks(tables):
    for table in tables:
        rows = [[" ".join((cell or "").split()) for cell in row] for row in table]
        rows = [row for row in rows if any(row)]
        if len(rows) >= 2 and len(rows[0]) >= 2:
            yield "Table\n" + "\n".join(" | ".join(row) for row in rows)


def ocr_page(page):
    area = max(1, page.rect.width * page.rect.height)
    scale = min(2.5, (9_000_000 / area) ** 0.5)
    pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY)
    if setting("OCR_BACKEND") == "wheel":
        command = [sys.executable, "-m", "app.ocr"]
    else:
        command = [setting("TESSERACT_CMD", "tesseract"), "stdin", "stdout", "-l", setting("OCR_LANGUAGE", "eng")]
    result = subprocess.run(
        command, input=pixels.tobytes("png"), capture_output=True,
        timeout=int(setting("OCR_TIMEOUT_SECONDS", "40")), check=True,
    )
    return result.stdout.decode("utf-8", errors="replace")


def extract_chunks(data, heartbeat):
    chunks = []
    with ExitStack() as stack:
        pdf = stack.enter_context(pymupdf.open(stream=data, filetype="pdf"))
        fallback = None
        fallback_failed = False
        for index, page in enumerate(pdf):
            heartbeat()
            text = page.get_text(sort=True)
            tables = []
            if not fallback_failed:
                try:
                    if fallback is None:
                        fallback = stack.enter_context(pdfplumber.open(BytesIO(data)))
                    table_page = fallback.pages[index]
                    tables = table_page.extract_tables()
                    if len(text.strip()) < 45:
                        alternate = table_page.extract_text() or ""
                        text = max((text, alternate), key=lambda value: len(value.strip()))
                    table_page.close()
                except Exception:
                    fallback_failed = True
            if len(text.strip()) < 45 and page.get_image_info():
                text = max((text, ocr_page(page)), key=lambda value: len(value.strip()))
            page_chunks = [*table_chunks(tables), *clause_chunks(text)]
            for position, chunk in enumerate(page_chunks):
                chunks.append((index + 1, position, chunk))
                if len(chunks) > MAX_CHUNKS:
                    raise InvalidDocument("This PDF contains too much text to index.")
    if not chunks:
        raise InvalidDocument("No readable text was found in this PDF.")
    return chunks

