"""Persist claim statements and schema-validated insurance evaluations."""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d2e6b31a904f"
down_revision: str | Sequence[str] | None = ("c1f8a4d2e607", "c3f1a9d70b42")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("calculation", recreate="always") as batch:
        batch.add_column(sa.Column("pricing_schedule_id", sa.String(36), nullable=True))
        batch.create_foreign_key("fk_calculation_pricing_schedule", "pricing_schedule",
                                 ["pricing_schedule_id"], ["schedule_id"])
    with op.batch_alter_table("calculation_line", recreate="always") as batch:
        batch.add_column(sa.Column("usage_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("rate_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("input_tokens", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("output_tokens", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("eligible_input_tokens", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("eligible_output_tokens", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("rate_per_million", sa.Numeric(18, 6), nullable=True))
        batch.add_column(sa.Column("rounding_method", sa.String(32), nullable=True))
        batch.create_foreign_key("fk_calculation_line_usage", "token_usage_snapshot", ["usage_id"], ["usage_id"])
        batch.create_foreign_key("fk_calculation_line_rate", "pricing_rate", ["rate_id"], ["rate_id"])
    op.add_column("claim", sa.Column("reason", sa.String(32), nullable=False, server_default="UNCLEAR"))
    op.add_column("claim", sa.Column("claimant_statement", sa.Text(), nullable=False, server_default=""))
    op.add_column("claim", sa.Column("response_text", sa.Text(), nullable=False, server_default=""))
    op.add_column("claim", sa.Column("decision_reason", sa.Text(), nullable=True))
    op.create_table(
        "claim_evaluation",
        sa.Column("evaluation_id", sa.String(36), primary_key=True),
        sa.Column("claim_id", sa.String(36), sa.ForeignKey("claim.claim_id"), nullable=False),
        sa.Column("evaluation_status", sa.String(24), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False, server_default="ollama"),
        sa.Column("model", sa.String(128), nullable=False, server_default="qwen3:4b"),
        sa.Column("schema_version", sa.String(32), nullable=False, server_default="1.0.0"),
        sa.Column("recommendation", sa.String(32), nullable=False, server_default="RECOMMEND_MANUAL_REVIEW"),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=True),
        sa.Column("output_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("claim_evaluation")
    with op.batch_alter_table("calculation_line", recreate="always") as batch:
        batch.drop_constraint("fk_calculation_line_rate", type_="foreignkey")
        batch.drop_constraint("fk_calculation_line_usage", type_="foreignkey")
        for column in ("rate_per_million", "rounding_method", "eligible_output_tokens",
                       "eligible_input_tokens", "output_tokens", "input_tokens", "rate_id", "usage_id"):
            batch.drop_column(column)
    with op.batch_alter_table("calculation", recreate="always") as batch:
        batch.drop_constraint("fk_calculation_pricing_schedule", type_="foreignkey")
        batch.drop_column("pricing_schedule_id")
    op.drop_column("claim", "decision_reason")
    op.drop_column("claim", "claimant_statement")
    op.drop_column("claim", "response_text")
    op.drop_column("claim", "reason")
