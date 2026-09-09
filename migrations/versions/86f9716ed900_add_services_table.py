"""add services table

Revision ID: 86f9716ed900
Revises:
Create Date: 2026-08-30 05:09:05.041599

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '86f9716ed900'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Required for gen_random_uuid() below — not enabled by default on a
    # fresh postgres:15-alpine instance, but ships in every stock
    # postgres image (unlike pgvector — see TECH DEBT: DB-001 below).
    op.execute('CREATE EXTENSION IF NOT EXISTS pgcrypto')

    # TECH DEBT: DB-001 — pgvector is NOT enabled here. Verified during
    # this migration's authoring: the official postgres:15-alpine image
    # (docker-compose.yml's actual base image) does not ship pgvector —
    # it requires either a purpose-built image (e.g. pgvector/pgvector)
    # or a custom Dockerfile layer that doesn't exist yet. Nothing in
    # the current schema needs it: incidents.embedding was explicitly
    # cut in v2 (Blueprint 2.3, "Removed embedding vector(384) column"),
    # and DEBT-002 already defers real vector search to v2/beyond. Add
    # `CREATE EXTENSION IF NOT EXISTS vector` in the specific future
    # migration that adds a vector column — bundled with switching
    # docker-compose.yml's postgres image — not preemptively here.

    op.create_table(
        'services',
        sa.Column(
            'id', sa.UUID(), nullable=False,
            server_default=sa.text('gen_random_uuid()'),
        ),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column(
            'environment', sa.String(length=20),
            server_default='production', nullable=False,
        ),
        sa.Column('baseline_cpu', sa.Float(), server_default='0', nullable=False),
        sa.Column('baseline_memory', sa.Float(), server_default='0', nullable=False),
        sa.Column(
            'baseline_error_rate', sa.Float(), server_default='0',
            nullable=False,
        ),
        sa.Column(
            'created_at', sa.DateTime(timezone=True),
            server_default=sa.text('now()'), nullable=False,
        ),
        sa.Column(
            'updated_at', sa.DateTime(timezone=True),
            server_default=sa.text('now()'), nullable=False,
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )


def downgrade() -> None:
    op.drop_table('services')
    # Extensions are left in place on downgrade deliberately — dropping
    # pgcrypto/vector could break other tables/migrations that also
    # depend on them, and CREATE EXTENSION IF NOT EXISTS makes re-running
    # upgrade() safe regardless.
