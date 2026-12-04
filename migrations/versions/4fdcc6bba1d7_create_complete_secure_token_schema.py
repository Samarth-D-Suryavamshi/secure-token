"""create complete secure token schema

Revision ID: 4fdcc6bba1d7
Revises: 
Create Date: 2026-12-04 18:17:23.266509
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '4fdcc6bba1d7'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    from src.st_app.models import Base

    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    from src.st_app.models import Base

    Base.metadata.drop_all(bind=op.get_bind())
