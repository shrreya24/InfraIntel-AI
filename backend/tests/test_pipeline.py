from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pymupdf
import pytest

from app import gemini, indexing, rag
from app.gemini import GeminiError, gemini_failure
from google.genai import errors
from httpx2 import ConnectError, ReadTimeout


def pdf_with_page(text=None, *, password=False):
    with pymupdf.open() as document:
        page = document.new_page()
        if text:
            page.insert_text((50, 70), text)
        options = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": "test"} if password else {}
        return document.tobytes(**options)


def test_pdf_validation_and_text_extraction():
    content = "The bridge inspection is due on October 12. The lead contractor must submit the inspection report."
    data = pdf_with_page(content)
    assert indexing.pdf_page_count(data) == 1
    assert indexing.extract_chunks(data, lambda: None) == [(1, 0, content)]


def test_reject_password_protected_and_empty_pdfs():
    with pytest.raises(indexing.InvalidDocument, match="Password-protected"):
        indexing.pdf_page_count(pdf_with_page("Secured", password=True))
    with pytest.raises(indexing.InvalidDocument, match="No readable text"):
        indexing.extract_chunks(pdf_with_page(), lambda: None)


def test_indexing_preserves_overlap_and_normalizes_whitespace():
    text = " ".join(f"word-{i:03}" for i in range(250))
    chunks = list(indexing.chunks_for_page(text.replace(" ", "\t ")))
    assert len(chunks) > 1
    assert all(len(chunk) <= indexing.CHUNK_SIZE for chunk in chunks)
    assert chunks[0].split()[-1] in chunks[1].split()
    assert {word for chunk in chunks for word in chunk.split()} == set(text.split())


def test_sparse_image_page_runs_ocr(monkeypatch):
    with pymupdf.open() as document:
        page = document.new_page()
        pixels = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 20, 20), False)
        pixels.clear_with(255)
        page.insert_image(pymupdf.Rect(30, 30, 200, 200), pixmap=pixels)
        data = document.tobytes()
    monkeypatch.setattr(indexing, "ocr_page", lambda page: "Inspection reference Delta.")
    assert indexing.extract_chunks(data, lambda: None) == [(1, 0, "Inspection reference Delta.")]


def test_rag_only_returns_valid_source_ids(monkeypatch):
    sources = [rag.Citation(number=1, document_id=uuid4(), filename="schedule.pdf", page=4, excerpt="Due on October 12")]
    reply = rag.GeneratedAnswer(answerable=True, answer="The deadline is October 12 [1].", source_ids=[1, 1, 99])
    monkeypatch.setattr(rag, "generate", lambda *args: SimpleNamespace(parsed=reply))
    answer = rag.answer_from_sources("What is the deadline?", sources)
    assert answer.answer == reply.answer
    assert answer.citations == sources

    reply.source_ids = [99]
    assert rag.answer_from_sources("What is the deadline?", sources) == rag.no_answer()


def test_empty_retrieval_skips_gemini(monkeypatch):
    def should_not_call(*args):
        raise AssertionError("Gemini was called without sources.")
    monkeypatch.setattr(rag, "generate", should_not_call)
    assert rag.answer_from_sources("Anything?", []) == rag.no_answer()


def test_gemini_daily_quota_stops_retrying():
    quota = {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}],
    }
    error = errors.APIError(429, {
        "error": {"code": 429, "message": "Resource exhausted", "details": [quota]},
    })
    message, delay = gemini_failure(error)
    assert "Daily quota exhausted" in message
    assert delay is None


def test_invalid_model_is_rejected_without_an_api_call():
    with pytest.raises(GeminiError, match="supported free-tier"):
        rag.generate("test-key", "unsupported-model", "test", None)



@pytest.mark.parametrize("question", [
    "summarize the document",
    "summarize it",
    "Could you summarize this PDF?",
    "Give me a brief overview of the uploaded file.",
    "What is this document about?",
])
def test_summary_prompt_detection(question):
    assert rag.is_summary_request(question)


def test_fact_question_with_summary_word_keeps_vector_retrieval():
    assert not rag.is_summary_request("What deadline is listed in the executive summary?")


def test_summary_uses_single_document_or_explicit_scope():
    first, second = uuid4(), uuid4()
    documents = [(first, "plan.pdf"), (second, "inspection.pdf")]
    assert rag.summary_document_ids(documents[:1], "summarize it") == [first]
    assert rag.summary_document_ids(documents, "summarize it") is None
    assert rag.summary_document_ids(documents, "summarize inspection.pdf") == [second]
    assert rag.summary_document_ids(documents, "summarize all indexed PDFs") == [first, second]


def test_summary_samples_early_and_late_pages_within_budget():
    document_id = uuid4()
    rows = [SimpleNamespace(id=page, document_id=document_id, page=page) for page in range(1, 151)]
    result = rag.summary_chunk_ids(rows)
    assert len(result) == rag.MAX_SUMMARY_EXCERPTS
    assert result[0] == 1 and result[-1] == 150


def test_summary_keeps_one_chunk_from_each_page_of_a_ten_page_pdf():
    document_id = uuid4()
    rows = [SimpleNamespace(id=(page, index), document_id=document_id, page=page)
            for page in range(1, 11) for index in range(5)]
    result = rag.summary_chunk_ids(rows)
    assert all((page, 0) in result for page in range(1, 11))
    assert len(result) == rag.MAX_SUMMARY_EXCERPTS


def test_ask_routes_document_summary_without_vector_search(monkeypatch):
    from app import main

    document_id = uuid4()
    session = SimpleNamespace(
        execute=lambda query: SimpleNamespace(all=lambda: [(document_id, "plan.pdf")]),
        rollback=lambda: None,
    )
    source = rag.Citation(number=1, document_id=document_id, filename="plan.pdf", page=1, excerpt="Plan")
    monkeypatch.setattr(main, "retrieve_summary", lambda db, ids: [source] if ids == [document_id] else [])

    def generate_summary(question, sources, *, summary):
        assert question == "summarize it"
        assert sources == [source] and summary
        return rag.Answer(answer="Plan overview [1].", citations=sources)

    monkeypatch.setattr(main, "answer_from_sources", generate_summary)
    assert main.ask(main.Question(question="summarize it"), session).citations == [source]


def test_gemini_retries_one_connection_error(monkeypatch):
    client = MagicMock()
    call = client.__enter__.return_value.models.generate_content
    call.side_effect = [ConnectError("test connection failure"), "ok"]
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)
    sleep = MagicMock()
    monkeypatch.setattr(gemini.time, "sleep", sleep)

    assert gemini.generate("test-key", gemini.FREE_FLASH_MODELS[0], "test", None) == "ok"
    assert call.call_count == 2
    sleep.assert_called_once_with(1)


def test_gemini_read_timeout_returns_unavailability_without_repeating(monkeypatch):
    client = MagicMock()
    call = client.__enter__.return_value.models.generate_content
    call.side_effect = ReadTimeout("test timeout")
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)

    with pytest.raises(gemini.GeminiUnavailable, match="took too long"):
        gemini.generate("test-key", gemini.FREE_FLASH_MODELS[0], "test", None)
    assert call.call_count == 1


@pytest.mark.parametrize(("status", "reason"), [(503, "temporarily unavailable"), (429, "usage limit reached")])
def test_summary_falls_back_to_cited_excerpts_when_gemini_unavailable(monkeypatch, status, reason):
    document_id = uuid4()
    sources = [
        rag.Citation(number=1, document_id=document_id, filename="plan.pdf", page=1,
                     excerpt="The substation expansion adds a new switchgear bay."),
        rag.Citation(number=2, document_id=document_id, filename="plan.pdf", page=10,
                     excerpt="Commissioning and verification finish on September 22."),
    ]

    def unavailable(*args):
        raise gemini.GeminiUnavailable("test provider failure", status)

    monkeypatch.setattr(rag, "generate", unavailable)
    result = rag.answer_from_sources("summarize it", sources, summary=True)
    assert reason in result.answer
    assert "switchgear bay. [1]" in result.answer and "September 22. [2]" in result.answer
    assert result.citations == sources
    with pytest.raises(gemini.GeminiUnavailable):
        rag.answer_from_sources("What finishes on September 22?", sources)


def test_uncited_summary_uses_local_excerpts(monkeypatch):
    source = rag.Citation(number=1, document_id=uuid4(), filename="plan.pdf", page=2,
                          excerpt="The operating team must verify all transformer alarms.")
    reply = rag.GeneratedAnswer(answerable=False, answer="", source_ids=[])
    monkeypatch.setattr(rag, "generate", lambda *args: SimpleNamespace(parsed=reply))
    result = rag.answer_from_sources("summarize it", [source], summary=True)
    assert result.citations == [source]
    assert "Gemini did not return a cited summary" in result.answer


def test_gemini_gateway_timeout_returns_promptly(monkeypatch):
    client = MagicMock()
    call = client.__enter__.return_value.models.generate_content
    call.side_effect = errors.APIError(504, {"error": {"code": 504, "message": "Gateway timeout"}})
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)

    with pytest.raises(gemini.GeminiUnavailable, match="gateway timed out"):
        gemini.generate("test-key", gemini.FREE_FLASH_MODELS[0], "test", None)
    assert call.call_count == 1


def test_paged_clause_chunking_avoids_mixing_numbered_clauses():
    chunks = list(indexing.clause_chunks("4.12.3 Retention is seven percent.\n4.12.4 Defects are due in fourteen days."))
    assert len(chunks) == 2
    assert "4.12.3" in chunks[0] and "4.12.4" not in chunks[0]
    assert "4.12.4" in chunks[1] and "4.12.3" not in chunks[1]


def test_table_cells_remain_together_when_chunked():
    table, = indexing.table_chunks([[["Layer", "Test", "Interval"], ["WMM", "Density", "180 metres"],
                                      ["DBM", "Density", "120 metres"]]])
    assert "Layer | Test | Interval" in table
    assert "WMM | Density | 180 metres" in table
    assert "DBM | Density | 120 metres" in table


def test_refusal_returns_closest_passages_separately():
    source = rag.Citation(number=1, document_id=uuid4(), filename="plan.pdf", page=4, excerpt="Fictional source")
    answer = rag.answer_from_sources("What is the answer?", [], closest_passages=[source])
    assert not answer.citations
    assert answer.closest_passages == [source]


def test_panel_environment_key_takes_precedence(monkeypatch):
    from app.settings import setting
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-configuration-test")
    assert setting("GEMINI_API_KEY") == "synthetic-configuration-test"
