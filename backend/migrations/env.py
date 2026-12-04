from alembic import context
from sqlalchemy import text

from app.db import SCHEMA, get_engine
from app.models import Base


if context.is_offline_mode():
    raise RuntimeError("Run the InfraIntel migration with a live PostgreSQL connection.")

with get_engine().begin() as connection:
    connection.execute(text('SELECT pg_advisory_xact_lock(73489455)'))
    connection.execute(text("CREATE SCHEMA IF NOT EXISTS infraintel"))
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        version_table_schema=SCHEMA,
        include_schemas=True,
        include_name=lambda name, kind, parents: kind != "schema" or name == SCHEMA,
    )
    with context.begin_transaction():
        context.run_migrations()

