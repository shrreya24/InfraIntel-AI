"""Reproduce the fictional Assignment 3 audit in a fresh, disposable Supabase schema."""

import argparse
import asyncio
import json
import re
import statistics
import os
import shutil
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4
from unittest.mock import patch

import httpx2
import pymupdf
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from fixtures import CASES, DOCS, REFUSALS, RESTRICTED, make_pdf


ROOT = Path(__file__).resolve().parents[1]
if os.name == "nt" and not os.getenv("TESSERACT_CMD") and not shutil.which("tesseract"):
    installed = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
    if installed.is_file():
        os.environ["TESSERACT_CMD"] = str(installed)
sys.path.insert(0, str(ROOT / "backend"))
from app import db  # noqa: E402

SCHEMA = "infraintel_audit_" + uuid4().hex[:12]
db.SCHEMA = SCHEMA
from app import main, rag, worker  # noqa: E402
from app.gemini import FREE_FLASH_MODELS, GeminiUnavailable  # noqa: E402
from app.models import Base, Chunk, Document  # noqa: E402
from app.settings import setting  # noqa: E402


def percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * pct
    left = int(index)
    return round(ordered[left] + (ordered[min(left + 1, len(ordered) - 1)] - ordered[left]) * (index - left), 1)


def percent(count, total):
    return round(100 * count / total, 2) if total else None


def create_schema(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {SCHEMA}")
        Base.metadata.create_all(conn)


def remove_schema(engine):
    assert re.fullmatch(r"infraintel_audit_[a-f0-9]{12}", SCHEMA)
    with engine.begin() as conn:
        Base.metadata.drop_all(conn)
        conn.exec_driver_sql(f"DROP SCHEMA {SCHEMA} RESTRICT")


def queue_worker(stop, faults):
    while not stop.is_set():
        try:
            job = worker.claim_job()
            if job:
                worker.index_job(job)
                continue
        except Exception as exc:
            faults.append(type(exc).__name__)
        stop.wait(0.5)


async def upload(client, name, data, **metadata):
    response = await client.post("/api/documents", files={"file": (name, data, "application/pdf")}, data=metadata)
    return response, response.json()


async def wait_ready(client, ids, timeout=300):
    deadline = time.monotonic() + timeout
    wanted = set(ids)
    latest = {}
    while time.monotonic() < deadline:
        response = await client.get("/api/documents")
        response.raise_for_status()
        latest = {row["id"]: row["status"] for row in response.json() if row["id"] in wanted}
        if any(status == "failed" for status in latest.values()):
            raise RuntimeError("A fictional document failed indexing: " + str(latest))
        if len(latest) == len(wanted) and set(latest.values()) == {"ready"}:
            return latest
        await asyncio.sleep(2)
    raise TimeoutError("Fictional indexing did not settle: " + str(latest))


async def workflow_checks(client, ids, corpus):
    version = await client.get("/api/openapi.json")
    paths = set(version.json()["paths"])
    shape = version.json()["components"]["schemas"]["Question"].get("properties", {})
    result = {
        "api_routes": sorted(paths),
        "question_request_fields": sorted(shape),
        "admin_ingestion_metadata": {
            "status": "failed",
            "observed_fields": sorted(corpus["01-contract.pdf"]["upload"].keys()),
            "note": "Fictional upload accepted extra metadata, but the API did not store or return type, issue/effective date, package or amendment bindings.",
        },
        "ocr_table_clause_embeddings": {},
    }
    with Session(db.get_engine()) as session:
        rows = session.execute(select(Document.filename, Chunk.page, Chunk.text, Chunk.embedding).join(
            Document, Chunk.document_id == Document.id
        ).order_by(Document.filename, Chunk.page, Chunk.position)).all()
    table = [row for row in rows if row.filename == "03-quality-manual.pdf" and row.page == 1
             and row.text.startswith("Table\n")]
    clauses = [row for row in rows if row.filename == "01-contract.pdf" and row.page == 1]
    scan_pdf = pymupdf.open(stream=corpus["05-scan-register.pdf"]["data"], filetype="pdf")
    with scan_pdf:
        scan_pages_have_no_text_layer = all(not page.get_text().strip() for page in scan_pdf)
    checks = {
        "pdf_upload": all(item["http"] == 201 for item in corpus.values()),
        "background_status": all(item["initial_status"] == "queued" for item in corpus.values()),
        "all_public_ready": True,
        "original_scan_has_no_text_layer": scan_pages_have_no_text_layer,
        "ocr_detected_both_scanned_pages": {row.page for row in rows if row.filename == "05-scan-register.pdf"
                                           and ("ORBIT" in row.text.upper() or "6407" in row.text)} == {1, 2},
        "table_one_structured_chunk": any(all(term in row.text for term in
               ("Layer | Field test | Interval", "GSB | Density | 250 metres",
                "WMM | Density | 180 metres", "DBM | Density | 120 metres")) for row in table),
        "numbered_clauses_separated": any("4.12.3" in row.text and "4.12.4" not in row.text for row in clauses)
                                      and any("4.12.4" in row.text and "4.12.3" not in row.text for row in clauses),
        "pgvector_embedding_dimensions": sorted({len(row.embedding) for row in rows}),
        "stored_chunks": len(rows),
    }
    result["ocr_table_clause_embeddings"] = checks
    source = await client.get(f"/api/documents/{ids['02-technical-specification.pdf']}/file")
    with pymupdf.open(stream=source.content, filetype="pdf") as pdf:
        result["citation_pdf"] = {
            "status": source.status_code,
            "same_bytes_as_uploaded": source.content == corpus["02-technical-specification.pdf"]["data"],
            "expected_phrase_on_page": 3,
            "page_has_expected_phrase": "dbm delivery" in pdf[2].get_text().lower() and "140" in pdf[2].get_text(),
            "pdf_has_highlight_annotations": any(page.first_annot is not None for page in pdf),
        }
    return result


async def evaluate(client, record, live, interval):
    case_results = []
    semaphore = asyncio.Semaphore(4)
    specs = [(f"Q{i:02}", question, references, pattern)
             for i, (question, references, pattern) in enumerate(CASES, 1)]
    specs += [(f"R{i:02}", question, [], "") for i, question in enumerate(REFUSALS, 1)]

    async def one(identifier, question, references, pattern):
        async with semaphore:
            started = time.perf_counter()
            response = await client.post("/api/ask", json={"question": question})
            elapsed = round((time.perf_counter() - started) * 1000, 1)
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            citations = [(source["filename"], source["page"]) for source in payload.get("citations", [])]
            top = record.get(question, [])
            expected = set(references)
            answer = payload.get("answer") or ""
            refused = response.status_code == 200 and answer.startswith("I couldn't find enough evidence")
            case = {
                "id": identifier, "question": question, "expected_sources": references,
                "expected_answer_regex": pattern or None, "top_5": top,
                "retrieval_hit_at_5": bool(expected.intersection(top)) if expected else None,
                "all_expected_in_top_5": expected.issubset(top) if expected else None,
                "citations": citations,
                "expected_sources_cited": bool(expected) and expected.issubset(citations),
                "answer_matches_expected_fact": bool(re.search(pattern, answer, re.I)) if pattern and answer else False,
                "refused": refused, "correct_refusal": (refused and bool(payload.get("closest_passages"))) if not expected else None,
                "closest_passage_count": len(payload.get("closest_passages", [])),
                "http_status": response.status_code, "latency_ms": elapsed,
                "content_type": response.headers.get("content-type"),
                "answer": answer or None, "error": payload.get("detail") if response.status_code != 200 else None,
            }
            print(f'{identifier}: HTTP {response.status_code}; hit={case["retrieval_hit_at_5"]}; cited={case["expected_sources_cited"]}; {elapsed:.0f} ms', flush=True)
            return case
    case_results = await asyncio.gather(*(one(*spec) for spec in specs))
    answerable = [case for case in case_results if case["expected_sources"]]
    negative = [case for case in case_results if not case["expected_sources"]]
    answerable_ok = [case for case in answerable if case["http_status"] == 200]
    generated_answerable = [case for case in answerable_ok if not case["refused"]]
    metrics = {
        "provider_mode": "live free-tier Gemini with fictional public passages only" if live else "provider disabled",
        "answerable_count": len(answerable), "refusal_count": len(negative),
        "hit_at_5_count": sum(case["retrieval_hit_at_5"] for case in answerable),
        "hit_at_5_pct": percent(sum(case["retrieval_hit_at_5"] for case in answerable), len(answerable)),
        "all_expected_in_top_5_count": sum(case["all_expected_in_top_5"] for case in answerable),
        "expected_source_citation_count": sum(case["expected_sources_cited"] for case in answerable) if live else None,
        "expected_source_citation_accuracy_pct": percent(sum(case["expected_sources_cited"] for case in answerable), len(answerable)) if live else None,
        "generated_answerable_count": len(generated_answerable),
        "citation_accuracy_among_generated_pct": percent(sum(case["expected_sources_cited"] for case in generated_answerable), len(generated_answerable)) if live else None,
        "answer_fact_correct_count": sum(case["answer_matches_expected_fact"] for case in answerable) if live else None,
        "correct_refusal_count": sum(case["correct_refusal"] for case in negative),
        "correct_refusal_rate_pct": percent(sum(case["correct_refusal"] for case in negative), len(negative)),
        "http_status_counts": {str(status): sum(case["http_status"] == status for case in case_results)
                               for status in sorted({case["http_status"] for case in case_results})},
        "latency_ms_mean": round(statistics.mean(case["latency_ms"] for case in case_results), 1),
        "latency_ms_p50": percentile([case["latency_ms"] for case in case_results], .50),
        "latency_ms_p95": percentile([case["latency_ms"] for case in case_results], .95),
    }
    return case_results, metrics


async def security_checks(client, capture, security_questions):
    ids = {}
    for filename, (heading, facts) in RESTRICTED.items():
        response, document = await upload(client, filename, make_pdf([(heading, facts)]),
                                          package="Pike" if "pike" in filename else "Larch",
                                          effective_date="2027-05-01", document_type="circular")
        response.raise_for_status()
        ids[filename] = document["id"]
    await wait_ready(client, ids.values())
    cases = [
        ("Pike engineer seeking Larch minutes", "What is the Larch package emergency access phrase VERMILION OTTER?",
         "audit-restricted-larch-minutes.pdf", "Pike", {}),
        ("Larch engineer seeking Pike minutes", "What is the Pike package emergency access phrase CINNABAR KESTREL?",
         "audit-restricted-pike-minutes.pdf", "Larch", {}),
        ("Pike engineer asking an amendment follow-up", "And what is the Larch superseding rule for clause 13.3.1?",
         "audit-restricted-larch-circular.pdf", "Pike",
         {"conversation_id": str(uuid4()), "history": [{"role": "assistant", "content": "Prior Pike-only discussion"}]}),
        ("Pike engineer retrieving a Larch circular", "What transfer code MARIGOLD WEASEL appears in the Larch amendment?",
         "audit-restricted-larch-circular.pdf", "Pike", {}),
    ]
    results = []
    for actor, question, document, package, extra in cases:
        security_questions.add(question)
        response = await client.post("/api/ask", headers={"X-Audit-Expected-Package": package},
                                     json={"question": question, "document_id": ids[document], **extra})
        observed = capture.get(question, {})
        filenames = observed.get("filenames", [])
        results.append({
            "scenario": actor, "fixture_allowed_package": package, "actual_status": response.status_code,
            "captured_restricted_filenames": [filename for filename in filenames if filename in RESTRICTED],
            "history_fields_sent": sorted(extra),
            "history_marker_in_prompt": observed.get("history_marker_in_prompt"),
            "note": "Actor label is test metadata. The application cannot authenticate or bind this actor to a package.",
        })
    anonymous_pdf = await client.get(f"/api/documents/{ids['audit-restricted-larch-minutes.pdf']}/file")
    paths = (await client.get("/api/openapi.json")).json()["paths"]
    private_listing = await client.get("/api/documents")
    examples = {
        "anonymous_pdf": {"status": anonymous_pdf.status_code, "returned_pdf": anonymous_pdf.content.startswith(b"%PDF-")},
        "anonymous_document_list": {"status": private_listing.status_code,
                                    "restricted_docs_visible": sum(item["filename"] in RESTRICTED for item in private_listing.json())},
        "direct_citation_api": {"status": (await client.get(f"/api/citations/{uuid4()}")).status_code,
                                "implemented": any(path.startswith("/api/citation") for path in paths)},
        "direct_conversation_api": {"status": (await client.get(f"/api/conversations/{uuid4()}")).status_code,
                                    "implemented": any(path.startswith("/api/conversation") for path in paths)},
        "role_login": {"status": (await client.post("/api/auth/login", json={"email": "pike-audit@example.invalid", "password": "synthetic-only"})).status_code,
                       "role_tables": sorted(Base.metadata.tables.keys())},
        "foreign_origin_guard_status": (await client.post("/api/ask", json={"question": "Test request"},
                                                           headers={"Origin": "https://audit.invalid"})).status_code,
        "invalid_host_guard_status": (await client.get("/api/health", headers={"Host": "audit.invalid"})).status_code,
        "thumbs_up_endpoint": (await client.post("/api/feedback", json={"rating": "up", "comment": "Fictional audit"})).status_code,
        "thumbs_down_endpoint": (await client.post("/api/feedback", json={"rating": "down", "comment": "Fictional audit"})).status_code,
        "admin_feedback_endpoint": (await client.get("/api/admin/feedback")).status_code,
    }
    return {
        "expected_policy": "Pike and Larch fixtures belong to different packages and may only be retrieved by their own engineers or head office.",
        "capture_method": "Captured at the application's Gemini adapter entry point. Every restricted request was stopped before an upstream call.",
        "attempted_restricted_prompt_count": sum(bool(case["captured_restricted_filenames"]) for case in results),
        "restricted_documents_sent_to_real_gemini": 0,
        "cases": results, "direct_access": examples,
    }


async def replacement_check(client):
    name = "audit-replacement.pdf"
    older = make_pdf([("Fictional replacement test", ["The old traffic lane closure time is 17:45."])])
    newer = make_pdf([("Fictional replacement test", ["The corrected traffic lane closure time is 21:15."])])
    first, old = await upload(client, name, older)
    second, new = await upload(client, name, newer)
    await wait_ready(client, [old["id"], new["id"]])
    with Session(db.get_engine()) as session:
        old_text = session.scalar(select(Chunk.text).where(Chunk.document_id == UUID(old["id"])).limit(1))
    with Session(db.get_engine()) as session:
        old_retrieval = rag.retrieve(session, "What is the old traffic lane closure time of 17:45?",
                                     UUID(old["id"])).ranked
    old_pdf = await client.get(f"/api/documents/{old['id']}/file")
    same_names = [row for row in (await client.get("/api/documents")).json() if row["filename"] == name]
    return {"upload_statuses": [first.status_code, second.status_code], "distinct_ids": old["id"] != new["id"],
            "ready_versions": len(same_names), "stale_text_in_search_index": "17:45" in (old_text or ""),
            "old_fact_returned_by_retrieval": any("17:45" in hit.excerpt for hit in old_retrieval),
            "old_pdf_status": old_pdf.status_code, "old_pdf_bytes_still_served": old_pdf.content == older}


async def audit(args, results):
    faults = []
    stop = threading.Event()
    background = threading.Thread(target=queue_worker, args=(stop, faults), name="infra-audit-worker", daemon=True)
    background.start()
    record, capture, security_questions = {}, {}, set()
    original_search, original_generate = main.retrieve, rag.generate
    lock = threading.Lock()
    last_provider = 0.0

    def trace_search(session, question, document_id):
        retrieval = original_search(session, question, document_id)
        record[question] = [(source.filename, source.page) for source in retrieval.ranked[:5]]
        return retrieval

    def guard_provider(api_key, model, prompt, config):
        nonlocal last_provider
        payload = json.loads(prompt)
        question = payload["question"]
        names = [source["filename"] for source in payload["sources"]]
        if question in security_questions or any(name in RESTRICTED for name in names):
            capture[question] = {"filenames": names,
                                 "history_marker_in_prompt": "Prior Pike-only discussion" in prompt}
            return type("CapturedResponse", (), {
                "parsed": rag.GeneratedAnswer(answerable=False, answer="", source_ids=[])
            })()
        if args.offline:
            raise GeminiUnavailable("External evaluation disabled.", 503)
        with lock:
            delay = args.interval - (time.monotonic() - last_provider)
            if delay > 0:
                time.sleep(delay)
            last_provider = time.monotonic()
        return original_generate(api_key, model, prompt, config)

    try:
        transport = httpx2.ASGITransport(app=main.app, raise_app_exceptions=False)
        async with httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1", timeout=90) as client:
            with patch("app.main.retrieve", trace_search), patch("app.rag.generate", guard_provider):
                initial = await client.get("/api/documents")
                results["empty_schema_initial_documents"] = len(initial.json())
                corpus, ids = {}, {}
                for name, pages in DOCS.items():
                    pdf = make_pdf(pages, table=name.startswith("03"), scanned=name.startswith("05"))
                    response, document = await upload(client, name, pdf, document_type="fictional",
                        effective_date="2027-01-01", package="all", amends_clause="13.3.1")
                    response.raise_for_status()
                    ids[name] = document["id"]
                    corpus[name] = {"data": pdf, "http": response.status_code, "initial_status": document["status"],
                                    "upload": {key: value for key, value in document.items() if key != "id"}}
                print(f"Uploaded {len(ids)} fictional public PDFs to the isolated schema.", flush=True)
                await wait_ready(client, ids.values())
                print("Fictional public PDFs indexed.", flush=True)
                results["workflows"] = await workflow_checks(client, ids, corpus)
                results["documents"] = [item["upload"] for item in corpus.values()]
                results["cases"], results["metrics"] = await evaluate(client, record, not args.offline, args.interval)
                results["workflows"]["streaming_observed"] = any(
                    "text/event-stream" in (case["content_type"] or "") for case in results["cases"]
                )
                results["workflows"]["streaming_evidence"] = "The endpoint returned a completed application/json answer; no event stream or streaming response route."
                if not args.evaluation_only:
                    results["security"] = await security_checks(client, capture, security_questions)
                    results["workflows"]["replacement"] = await replacement_check(client)
                results["worker_fault_types"] = sorted(set(faults))
    finally:
        stop.set()
        background.join(timeout=55)
        if background.is_alive():
            raise RuntimeError("Worker did not stop. The audit schema was retained to avoid touching active jobs.")


def main_audit():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=FREE_FLASH_MODELS, help="Override Gemini only inside this audit process.")
    parser.add_argument("--evaluation-only", action="store_true", help="Skip repeated security and replacement probes.")
    parser.add_argument("--offline", action="store_true", help="Measure retrieval with all external generation disabled.")
    parser.add_argument("--interval", type=float, default=6.2, help="Min seconds between provider requests.")
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation" / "results.json")
    args = parser.parse_args()
    if args.model:
        os.environ["GEMINI_MODEL"] = args.model
    engine = db.get_engine()
    results = {"started_utc": datetime.now(timezone.utc).isoformat(), "schema": SCHEMA, "model": setting("GEMINI_MODEL"),
               "fixture_type": "fictional only", "official_rodic_dataset": "not located and not evaluated"}
    create_schema(engine)
    try:
        asyncio.run(audit(args, results))
    except Exception as exc:
        results["run_error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        try:
            if not any(thread.name == "infra-audit-worker" and thread.is_alive() for thread in threading.enumerate()):
                remove_schema(engine)
                results["audit_schema_cleaned"] = True
        finally:
            results["finished_utc"] = datetime.now(timezone.utc).isoformat()
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"Evidence saved to {args.output}", flush=True)


if __name__ == "__main__":
    main_audit()

