"""Record Qwen evaluation usage and version metadata."""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4f7a2c9136b"
down_revision: str | Sequence[str] | None = "d2e6b31a904f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("claim_evaluation", sa.Column("model_version", sa.String(128), nullable=True))
    op.add_column("claim_evaluation", sa.Column("input_tokens", sa.BigInteger(), nullable=True))
    op.add_column("claim_evaluation", sa.Column("output_tokens", sa.BigInteger(), nullable=True))
    op.add_column("claim_evaluation", sa.Column("latency_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("claim_evaluation", "latency_ms")
    op.drop_column("claim_evaluation", "output_tokens")
    op.drop_column("claim_evaluation", "input_tokens")
    op.drop_column("claim_evaluation", "model_version")
