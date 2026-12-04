"""Add per-PDF Gemini approval and persisted request budgets."""

from alembic import op
import sqlalchemy as sa


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None
SCHEMA = "infraintel"


def upgrade():
    op.add_column(
        "documents",
        sa.Column("allow_gemini", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=SCHEMA,
    )
    op.create_table(
        "rate_counters",
        sa.Column("bucket", sa.String(80), primary_key=True),
        sa.Column("starts_at", sa.BigInteger(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
        schema=SCHEMA,
    )
    op.execute(f"ALTER TABLE {SCHEMA}.rate_counters ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("rate_counters", schema=SCHEMA)
    op.drop_column("documents", "allow_gemini", schema=SCHEMA)
