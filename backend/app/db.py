from functools import lru_cache

from psycopg import sql
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .settings import setting


SCHEMA = "infraintel"


@lru_cache
def get_engine():
    value = setting("DATABASE_URL")
    if not value:
        raise RuntimeError("DATABASE_URL is missing from the project .env.")
    try:
        url = make_url(value)
    except Exception:
        raise RuntimeError("DATABASE_URL is not a valid PostgreSQL URI.") from None
    if url.get_backend_name() not in {"postgres", "postgresql"}:
        raise RuntimeError("DATABASE_URL must use PostgreSQL.")
    url = url.set(drivername="postgresql+psycopg")
    if url.query.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
        url = url.update_query_dict({"sslmode": "require"})

    engine = create_engine(
        url, pool_pre_ping=True, pool_size=3, max_overflow=2, hide_parameters=True,
        connect_args={"connect_timeout": 10, "prepare_threshold": None},
    )

    @event.listens_for(engine, "connect")
    def set_vector_search_path(connection, _record):
        autocommit = connection.autocommit
        connection.autocommit = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT n.nspname FROM pg_catalog.pg_extension e
                    JOIN pg_catalog.pg_namespace n ON n.oid = e.extnamespace
                    WHERE e.extname = 'vector'
                """)
                row = cursor.fetchone()
                if row is None:
                    raise RuntimeError("The PostgreSQL vector extension must be enabled.")
                cursor.execute(sql.SQL("SET search_path TO pg_catalog, {}").format(sql.Identifier(row[0])))
        finally:
            connection.autocommit = autocommit

    return engine


def get_session():
    with Session(get_engine()) as session:
        yield session

