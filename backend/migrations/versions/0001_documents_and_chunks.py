"""Create the document queue and vector chunks."""

from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa


revision = "0001"
down_revision = None
branch_labels = None
depends_on = None
SCHEMA = "infraintel"


def upgrade():
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("filename", sa.String(240), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("lease_token", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("page_count", sa.Integer()),
        sa.Column("error", sa.Text()),
        sa.CheckConstraint("status IN ('queued', 'indexing', 'ready', 'failed')", name="ck_document_status"),
        schema=SCHEMA,
    )
    op.create_index("ix_document_queue", "documents", ["status", "available_at"], schema=SCHEMA)
    op.create_table(
        "chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey(f"{SCHEMA}.documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.UniqueConstraint("document_id", "page", "position", name="uq_chunk_location"),
        schema=SCHEMA,
    )
    op.execute("ALTER TABLE infraintel.documents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE infraintel.chunks ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("chunks", schema=SCHEMA)
    op.drop_table("documents", schema=SCHEMA)

