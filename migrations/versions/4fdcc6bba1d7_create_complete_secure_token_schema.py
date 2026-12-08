"""create complete secure token schema

Revision ID: 4fdcc6bba1d7
Revises:
Create Date: 2026-12-04 18:17:23.266509

This base revision historically called ``Base.metadata.create_all`` for the *whole* live ORM.
That makes every later revision race against the base (spec 13: migrations are the only schema
authority). It is now frozen to the 51 tables that existed at this revision; tables added later
are created only by their own revisions. Later revisions stay idempotent for columns that the
live ORM adds to these frozen tables.
"""
from collections.abc import Sequence

from alembic import op

revision: str = '4fdcc6bba1d7'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FROZEN_TABLES = (
    "user_account", "project", "project_revision", "task", "requirement_source_snapshot",
    "requirements_review", "project_document", "harness_handoff", "requirement_post_snapshot",
    "requirement", "requirement_version", "acceptance_criterion", "requirement_finding",
    "clarification_question", "clarification_answer", "requirement_transition", "project_context_item",
    "context_snapshot", "context_snapshot_item", "memory_entry", "project_snapshot", "change_manifest",
    "change_manifest_entry", "tool_mutation", "tool_operation_audit", "workflow_execution",
    "execution_event", "model_call", "token_usage_snapshot", "evaluation_run", "criterion_evaluation",
    "evaluation_dimension_result", "evidence_artifact", "failure_investigation", "failure_cause",
    "correction_attempt", "policy_version", "claim", "claim_interaction", "claim_evaluation",
    "claim_appeal", "investigation", "finding", "pricing_schedule", "pricing_rate", "calculation",
    "calculation_line", "insurance_pool", "pool_ledger_entry", "wallet", "wallet_ledger_entry",
)
# Legacy tables later renamed by the Pool reconciliation revision (ORM name -> base name).
RENAMED = {"legacy_claim": "claim", "legacy_claim_appeal": "claim_appeal"}


def _frozen_metadata_tables():
    from src.st_app.models import Base

    by_base_name = {RENAMED.get(name, name): table for name, table in Base.metadata.tables.items()}
    return [by_base_name[name] for name in FROZEN_TABLES if name in by_base_name]


def upgrade() -> None:
    from src.st_app.models import Base

    Base.metadata.create_all(bind=op.get_bind(), tables=_frozen_metadata_tables())


def downgrade() -> None:
    from src.st_app.models import Base

    Base.metadata.drop_all(bind=op.get_bind(), tables=_frozen_metadata_tables())
