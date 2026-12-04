"""Verify the Supabase and Gemini credentials in the project root .env."""

import argparse
import logging
import math
from pathlib import Path
import re
import sys

from dotenv import dotenv_values
from google.genai import types
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.gemini import FREE_FLASH_MODELS, GeminiError, generate


class VerificationError(Exception):
    """An error message safe to show without exposing credentials."""


def postgres_check(database_url):
    url = re.sub(r"^postgresql\+psycopg(?:2)?://", "postgresql://", database_url)
    if not url.startswith(("postgresql://", "postgres://")):
        raise VerificationError("DATABASE_URL must be a PostgreSQL connection URI.")

    try:
        options = conninfo_to_dict(url)
        sslmode = options.get("sslmode")
        if sslmode not in {"require", "verify-ca", "verify-full"}:
            sslmode = "require"
        with psycopg.connect(url, sslmode=sslmode, connect_timeout=10) as conn:
            conn.read_only = True
            conn.execute("SET LOCAL statement_timeout = '10s'")
            version, = conn.execute("SHOW server_version").fetchone()
            if not conn.pgconn.ssl_in_use:
                raise VerificationError("The connection did not negotiate TLS.")
            print(f"PostgreSQL: PASS ({version}, TLS).", flush=True)
            extension = conn.execute(
                """
                SELECT e.extversion, n.nspname
                FROM pg_catalog.pg_extension e
                JOIN pg_catalog.pg_namespace n ON n.oid = e.extnamespace
                WHERE e.extname = 'vector'
                """
            ).fetchone()
            if extension is None:
                raise VerificationError("pgvector is not enabled in this database.")
            extversion, schema = extension
            distance, = conn.execute(sql.SQL(
                "SELECT '[1,0]'::{schema}.vector OPERATOR({schema}.<->) '[0,1]'::{schema}.vector"
            ).format(schema=sql.Identifier(schema))).fetchone()
            if not math.isclose(distance, math.sqrt(2)):
                raise VerificationError("pgvector returned an unexpected distance.")
            print(f"pgvector: PASS (version {extversion}, schema {schema}, distance {distance:.6f}).")
    except psycopg.Error as exc:
        detail = str(exc).lower()
        if "authentication failed" in detail or "password authentication" in detail:
            message = "Authentication failed. Check the database password and URI encoding."
        elif "tenant or user not found" in detail:
            message = "The session pooler rejected the project or database user."
        elif any(text in detail for text in ("resolve host", "translate host", "getaddrinfo")):
            message = "The database hostname did not resolve. Use the Session pooler URI from Supabase Connect."
        elif "network is unreachable" in detail:
            message = "The database host was unreachable. Check the Supabase Session pooler address."
        elif "timeout" in detail:
            message = "The connection or query timed out."
        else:
            message = "The connection or query failed."
        status = f" (SQLSTATE {exc.sqlstate})" if exc.sqlstate else ""
        raise VerificationError(message + status) from None


def gemini_check(api_key, model):
    config = types.GenerateContentConfig(
        max_output_tokens=32,
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
    )
    try:
        result = generate(api_key, model, "Reply with exactly OK.", config)
    except GeminiError as exc:
        raise VerificationError(f"{model}: {exc}") from None
    if (result.text or "").strip().rstrip(".").upper() != "OK":
        raise VerificationError("Gemini responded, but the expected OK text was absent.")
    print(f"Gemini: PASS ({model} returned OK).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=FREE_FLASH_MODELS, help="Temporarily override GEMINI_MODEL.")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    settings = dotenv_values(ROOT / ".env", encoding="utf-8-sig", interpolate=False)

    failed = False
    checks = (
        ("PostgreSQL/pgvector", postgres_check, "DATABASE_URL", ()),
        ("Gemini", gemini_check, "GEMINI_API_KEY", (args.model or settings.get("GEMINI_MODEL") or FREE_FLASH_MODELS[0],)),
    )
    for name, check, key, extra in checks:
        try:
            value = settings.get(key)
            if not value:
                raise VerificationError(f"{key} is missing or empty in the root .env.")
            check(value, *extra)
        except VerificationError as exc:
            print(f"{name}: FAIL. {exc}", flush=True)
            failed = True
        except Exception as exc:
            print(f"{name}: FAIL. Unexpected {type(exc).__name__}.", flush=True)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

