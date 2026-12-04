"""Add policy terms to submitted claims.

Revision ID: c1f8a4d2e607
Revises: b6d4a8c2e901
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1f8a4d2e607"
down_revision: str | Sequence[str] | None = "b6d4a8c2e901"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("claim", sa.Column("policy_id", sa.String(120), nullable=False, server_default="LEGACY"))
    op.add_column("claim", sa.Column("coverage_limit", sa.Numeric(18, 6), nullable=False, server_default="0"))
    op.add_column("claim", sa.Column("deductible", sa.Numeric(18, 6), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("claim", "deductible")
    op.drop_column("claim", "coverage_limit")
    op.drop_column("claim", "policy_id")
