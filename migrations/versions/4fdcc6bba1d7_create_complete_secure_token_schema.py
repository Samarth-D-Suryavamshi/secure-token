"""create complete secure token schema

Revision ID: 4fdcc6bba1d7
Revises: 
Create Date: 2026-12-04 18:17:23.266509
"""
from collections.abc import Sequence

from alembic import op

revision: str = '4fdcc6bba1d7'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    from src.st_app.models import Base

    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    from src.st_app.models import Base

    Base.metadata.drop_all(bind=op.get_bind())
