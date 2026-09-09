"""add deployments incident_id fk

Revision ID: 6ce7fb2f0e38
Revises: 549d017d7ab3
Create Date: 2026-08-30 10:51:05.888182

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '6ce7fb2f0e38'
down_revision: Union[str, None] = '549d017d7ab3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Closes TECH DEBT: DB-003 (see deployments migration + model): this
    # FK was deferred because incidents didn't exist yet at that point
    # in build order. It exists now — enforce the constraint.
    op.create_foreign_key(
        "deployments_incident_id_fkey",
        "deployments",
        "incidents",
        ["incident_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "deployments_incident_id_fkey", "deployments", type_="foreignkey"
    )
