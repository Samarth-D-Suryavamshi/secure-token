from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProjectCreate(ORMModel):
    owner_user_id: str
    name: str = Field(min_length=1)
    repository_path: str = Field(min_length=1)
    is_authorized: bool = False


class ProjectOut(ORMModel):
    project_id: str
    owner_user_id: str
    name: str
    repository_path: str
    is_authorized: bool
    created_at: datetime


class TaskCreate(ORMModel):
    project_id: str
    user_id: str
    raw_request: str = Field(min_length=1)
    correction_budget_total: int = Field(default=3, ge=0, le=100)
    max_task_tokens: int = Field(default=100000, ge=1)


class TaskOut(ORMModel):
    task_id: str
    project_id: str
    user_id: str
    raw_request: str
    state: str
    final_outcome: str | None
    correction_budget_total: int
    correction_budget_used: int
    max_task_tokens: int
    created_at: datetime


class RequirementDraft(ORMModel):
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    readiness_state: Literal["R0", "R1", "R2"] = "R1"
    formal_spec_json: dict[str, Any] = Field(default_factory=dict)
    assumptions_json: list[str] = Field(default_factory=list)
    acceptance_criteria: list[dict[str, str]] = Field(default_factory=list)


class RequirementVersionOut(ORMModel):
    requirement_version_id: str
    requirement_id: str
    version_no: int
    readiness_state: str
    approval_state: str
    description: str
    formal_spec_json: dict[str, Any]
    assumptions_json: list[str]
    requirement_hash: str
    supersedes_version_id: str | None
    approved_at: datetime | None
    approved_by_user_id: str | None


class ApprovalRequest(ORMModel):
    approved_by: str = Field(min_length=1)


class ContextSnapshotOut(ORMModel):
    context_snapshot_id: str
    project_id: str
    root_hash: str
    git_head: str | None
    captured_at: datetime


class RoutingRequest(ORMModel):
    execution_class: Literal["CENTRAL", "LOCAL"] = "CENTRAL"
    task_features: dict[str, Any] = Field(default_factory=dict)
    policy: Literal["fixed", "cost_transfer"] = "fixed"


class RoutingOut(ORMModel):
    policy: str
    model_id: str
    provider_id: str
    experimental: bool


class EvaluationRequest(ORMModel):
    task_id: str
    execution_id: str
    results: dict[str, Literal["PASS", "FAIL", "CONFLICTING", "INCONCLUSIVE", "NOT_ASSESSED"]] = Field(
        default_factory=dict
    )


class CriterionResultOut(ORMModel):
    criterion_id: str
    criticality: str
    result_status: str


class ClaimCreate(ORMModel):
    user_id: str
    task_id: str
    idempotency_key: str = Field(min_length=1)
    evidence_hash: str = Field(min_length=64, max_length=64)


class RequirementFindingCreate(ORMModel):
    finding_type: Literal[
        "AMBIGUITY",
        "MISSING_INFORMATION",
        "CONTRADICTION",
        "UNVERIFIED_ASSUMPTION",
        "INCOMPLETE_CRITERION",
        "MISSING_TECHNICAL_CONSTRAINT",
    ]
    category: Literal["FACT", "ASSUMPTION", "UNRESOLVED"]
    description: str = Field(min_length=1)
    source_span: str | None = None
    resolved: bool = False
    evidence_json: dict[str, Any] = Field(default_factory=dict)


class ClarificationQuestionCreate(ORMModel):
    question: str = Field(min_length=1)
    finding_id: str | None = None
    actor_user_id: str


class ClarificationAnswerCreate(ORMModel):
    answer_text: str = Field(min_length=1)
    answered_by: str


class SuccessorVersionCreate(ORMModel):
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    readiness_state: Literal["R0", "R1", "R2"] = "R1"
    formal_spec_json: dict[str, Any] = Field(default_factory=dict)
    assumptions_json: list[str] = Field(default_factory=list)
    acceptance_criteria: list[dict[str, str]] = Field(default_factory=list)
    actor_user_id: str
    reason: str = Field(min_length=1)


class RejectionCreate(ORMModel):
    rejected_by: str
    reason: str = Field(min_length=1)


class ContextClassificationUpdate(ORMModel):
    classification: Literal["CURRENT", "STALE", "MISSING", "CONFLICTING", "UNAVAILABLE", "EXCLUDED"]
    reason: str = Field(min_length=1)
    source_uri: str | None = None
    observed_revision: str | None = None
    redacted: bool = False


class PatchHunk(ORMModel):
    before: str = Field(min_length=1)
    after: str


class ToolExecutionRequest(ORMModel):
    task_id: str
    user_id: str
    execution_id: str | None = None
    tool_name: Literal[
        "read_file",
        "list_directory",
        "search_code",
        "create_file",
        "modify_file",
        "apply_patch",
        "inspect_diff",
        "run_command",
        "run_tests",
    ]
    arguments: dict[str, Any] = Field(default_factory=dict)
