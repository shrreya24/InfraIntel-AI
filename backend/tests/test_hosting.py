import asyncio
import importlib
from types import SimpleNamespace
from uuid import uuid4

import httpx2
import pytest

from app import hosting, main, rag


ORIGIN = "https://infraintel-test.vercel.app"
KEY = "synthetic-hosted-access-key-for-tests-only"


@pytest.fixture
def hosted_app(monkeypatch):
    with monkeypatch.context() as env:
        env.setenv("APP_ENV", "production")
        env.setenv("APP_ALLOWED_ORIGINS", ORIGIN)
        env.setenv("APP_ACCESS_KEY", KEY)
        module = importlib.reload(main)
        yield module
    importlib.reload(main)


def test_hosted_authentication_and_origin(hosted_app, monkeypatch):
    monkeypatch.setattr(hosted_app, "consume_limits", lambda *args: None)

    class TestSession:
        def scalars(self, statement):
            return []

    def test_session():
        yield TestSession()

    hosted_app.app.dependency_overrides[hosted_app.get_session] = test_session

    async def exercise():
        transport = httpx2.ASGITransport(app=hosted_app.app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://localhost") as client:
            assert (await client.get("/api/health")).status_code == 200
            for path in ("/api/documents", f"/api/documents/{uuid4()}/file"):
                assert (await client.get(path)).status_code == 401
            assert (await client.post("/api/ask", json={"question": "Test?"})).status_code == 401

            denied = await client.post("/api/auth/login", json={"key": KEY}, headers={"Origin": "https://different.example"})
            assert denied.status_code == 403

            preflight = await client.options("/api/ask", headers={
                "Origin": ORIGIN, "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            })
            assert preflight.status_code == 200
            assert preflight.headers["access-control-allow-origin"] == ORIGIN

            invalid = await client.post("/api/auth/login", json={"key": "fake-secret-" * 80}, headers={"Origin": ORIGIN})
            assert invalid.status_code == 400 and "fake-secret-" not in invalid.text
            too_large = await client.post("/api/auth/login", json={"key": "x" * 3000})
            assert too_large.status_code == 413
            login = await client.post("/api/auth/login", json={"key": KEY}, headers={"Origin": ORIGIN})
            assert login.status_code == 200 and KEY not in login.text
            assert login.headers["cache-control"] == "no-store"
            headers = {"Authorization": "Bearer " + login.json()["token"], "Origin": ORIGIN}
            listing = await client.get("/api/documents", headers=headers)
            assert listing.status_code == 200
            assert listing.headers["cache-control"] == "no-store"
            assert listing.headers["access-control-allow-origin"] == ORIGIN
            assert (await client.post("/api/auth/logout", headers=headers)).status_code == 204
            assert (await client.get("/api/documents", headers=headers)).status_code == 401

    asyncio.run(exercise())


def test_hosted_rate_limit_returns_retry_after(hosted_app, monkeypatch):
    def cap(*args):
        raise hosting.LimitExceeded(12)

    monkeypatch.setattr(hosted_app, "consume_limits", cap)

    async def exercise():
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=hosted_app.app), base_url="http://localhost"
        ) as client:
            response = await client.post("/api/auth/login", json={"key": KEY})
            assert response.status_code == 429
            assert response.headers["retry-after"] == "12"

    asyncio.run(exercise())


def test_hosted_private_summary_and_fact_do_not_call_gemini(hosted_app, monkeypatch):
    document_id = uuid4()
    source = rag.Citation(number=1, document_id=document_id, filename="private.pdf",
                          page=1, excerpt="This test excerpt must remain in the authorized workspace.")
    session = SimpleNamespace(
        execute=lambda query: SimpleNamespace(all=lambda: [(document_id, "private.pdf")]),
        scalars=lambda query: [],
        rollback=lambda: None,
    )
    def unexpected(*args, **kwargs):
        raise AssertionError("A private PDF was passed to generation.")

    monkeypatch.setattr(hosted_app, "answer_from_sources", unexpected)
    monkeypatch.setattr(hosted_app, "retrieve_summary", lambda _session, _ids: [source])
    answer = hosted_app.ask(hosted_app.Question(question="Summarize it", document_id=document_id), session)
    assert "Gemini sharing is off" in answer.answer
    assert answer.citations == [source]

    values = iter([document_id, None])
    session.scalar = lambda query: next(values)
    monkeypatch.setattr(hosted_app, "retrieve", lambda *args: rag.Retrieval([source], [source]))
    answer = hosted_app.ask(hosted_app.Question(question="What is recorded?", document_id=document_id), session)
    assert not answer.citations and answer.closest_passages == [source]


def test_hosted_configuration_requires_origin_and_access_key(monkeypatch):
    monkeypatch.setenv("APP_ACCESS_KEY", "short")
    with pytest.raises(ValueError, match="APP_ACCESS_KEY"):
        hosting.validate_hosted_config()
    monkeypatch.setenv("APP_ACCESS_KEY", KEY)
    monkeypatch.setenv("DATABASE_URL", "synthetic-database-url")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-model-key")
    monkeypatch.setenv("APP_ALLOWED_ORIGINS", "https://*.vercel.app")
    with pytest.raises(ValueError, match="without paths or wildcards"):
        hosting.validate_hosted_config()
    monkeypatch.setenv("APP_ALLOWED_ORIGINS", ORIGIN)
    hosting.validate_hosted_config()

