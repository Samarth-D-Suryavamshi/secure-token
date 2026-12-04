from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from decimal import ROUND_HALF_UP
import os
import secrets
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .database import get_db, verify_migrations
from .models import (
    AcceptanceCriterion,
    ChangeManifest,
    ChangeManifestEntry,
    Claim,
    ClaimAppeal,
    ClaimEvaluation,
    ClaimInteraction,
    ClarificationAnswer,
    ClarificationQuestion,
    ContextSnapshot,
    ContextSnapshotItem,
    CriterionEvaluation,
    EvaluationRun,
    EvidenceArtifact,
    Finding,
    InsurancePool,
    Investigation,
    MemoryEntry,
    PoolLedgerEntry,
    Project,
    ProjectContextItem,
    ProjectSnapshot,
    ModelCall,
    TokenUsageSnapshot,
    PricingRate,
    PricingSchedule,
    PolicyVersion,
    Calculation,
    CalculationLine,
    Requirement,
    RequirementFinding,
    RequirementTransition,
    RequirementVersion,
    Task,
    ToolMutation,
    ToolOperationAudit,
    UserAccount,
    Wallet,
    WalletLedgerEntry,
    WorkflowExecution,
)
from .schemas import (
    ApprovalRequest,
    ClaimCreate,
    ClaimOut,
    ClaimEvaluationOut,
    ClaimAppealCreate,
    AppealDecision,
    ClarificationAnswerCreate,
    ClarificationQuestionCreate,
    ContextClassificationUpdate,
    ContextSnapshotOut,
    EvaluationRequest,
    InsurancePoolSummaryOut,
    InsuranceDashboardOut,
    InvestigationDecision,
    InsurancePricingCreate,
    ProjectCreate,
    ProjectOut,
    RejectionCreate,
    RequirementDraft,
    RequirementFindingCreate,
    RequirementVersionOut,
    RoutingOut,
    RoutingRequest,
    SuccessorVersionCreate,
    SimulatedSettlementOut,
    TaskCreate,
    TaskOut,
    ToolExecutionRequest,
)
from .services import (
    analyze_requirement_text,
    assess_readiness,
    canonical_requirement_hash,
    core_evidence_hash,
    fixed_route,
    git_repository_state,
    hard_gate,
    is_explicitly_approved_r2_requirement_version,
    latest_requirement_versions_for_task,
    manifest_hash,
    snapshot_directory,
)
from .tools import TOOL_REGISTRY, execute_tool
from .insurance import (MODEL as INSURANCE_LLM_MODEL, evaluate_with_ollama, apply_advisory_gates,
                        understand_requirement_with_ollama, evaluate_task_with_ollama,
                        respond_to_task_with_ollama)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    verify_migrations()
    yield


app = FastAPI(title="Secure Token (ST)", version="2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)



def require_version_owner(db: Session, version: RequirementVersion, user_id: str, role: str) -> None:
    requirement = db.get(Requirement, version.requirement_id)
    if requirement is None:
        raise HTTPException(404, "requirement not found")
    task = db.get(Task, requirement.task_id)
    if task is None:
        raise HTTPException(404, "task not found")
    project = db.get(Project, task.project_id)
    if project is None:
        raise HTTPException(404, "project not found")
    if project.owner_user_id != user_id:
        raise HTTPException(403, f"{role} does not own the task project")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "baseline": "2.0"}


@app.get("/api/tools/registry")
def tool_registry():
    return {"tools": list(TOOL_REGISTRY.values())}


@app.post("/api/tools/execute")
def execute_coding_agent_tool(payload: ToolExecutionRequest, db: Session = Depends(get_db)):
    task = db.get(Task, payload.task_id)
    if not task:
        raise HTTPException(404, "task not found")
    project = db.get(Project, task.project_id)
    if not project:
        raise HTTPException(404, "project not found")
    if task.user_id != payload.user_id or project.owner_user_id != payload.user_id:
        raise HTTPException(403, "user does not own the task project")
    execution: WorkflowExecution | None = None
    if payload.execution_id:
        execution = db.get(WorkflowExecution, payload.execution_id)
        if not execution:
            raise HTTPException(404, "workflow execution not found")
        if execution.task_id != payload.task_id:
            raise HTTPException(409, "execution does not belong to the task")
    requirement_versions = latest_requirement_versions_for_task(db, payload.task_id)
    if not requirement_versions or not all(
        is_explicitly_approved_r2_requirement_version(db, payload.task_id, version)
        for version in requirement_versions
    ):
        raise HTTPException(409, "tool execution requires the current approved R2 requirement version")
    current_version_ids = {
        version.requirement_version_id for version in requirement_versions
    }
    if execution is not None and execution.requirement_version_id not in current_version_ids:
        raise HTTPException(409, "execution is not bound to the current approved R2 requirement version")
    try:
        return execute_tool(
            db,
            payload.task_id,
            payload.user_id,
            payload.tool_name,
            payload.arguments,
            payload.execution_id,
        )
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/tasks/{task_id}/tool-operations")
def list_tool_operations(task_id: str, user_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    project = db.get(Project, task.project_id)
    if not project or task.user_id != user_id or project.owner_user_id != user_id:
        raise HTTPException(403, "user does not own the task project")
    operations = db.scalars(
        select(ToolOperationAudit).where(
            ToolOperationAudit.task_id == task_id
        ).order_by(ToolOperationAudit.created_at.asc())
    ).all()
    return operations


@app.post("/api/users", status_code=201)
def create_user(display_name: str, db: Session = Depends(get_db)):
    if not display_name.strip():
        raise HTTPException(422, "display_name must not be empty")
    user = UserAccount(display_name=display_name.strip())
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.post("/api/projects", response_model=ProjectOut, status_code=201)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    if not db.get(UserAccount, payload.owner_user_id):
        raise HTTPException(404, "user not found")
    if not Path(payload.repository_path).resolve().exists():
        raise HTTPException(422, "repository_path does not exist")
    project = Project(**payload.model_dump())
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@app.get("/api/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    return db.scalars(select(Project)).all()


@app.post("/api/tasks", response_model=TaskOut, status_code=201)
def create_task(payload: TaskCreate, db: Session = Depends(get_db)):
    project = db.get(Project, payload.project_id)
    if not project:
        raise HTTPException(404, "project not found")
    user = db.get(UserAccount, payload.user_id)
    if not user:
        raise HTTPException(404, "user not found")
    if project.owner_user_id != payload.user_id:
        raise HTTPException(403, "user does not own the project")
    task = Task(**payload.model_dump())
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


@app.get("/api/tasks", response_model=list[TaskOut])
def list_tasks(db: Session = Depends(get_db)):
    return db.scalars(select(Task).order_by(Task.created_at.desc())).all()


@app.post("/api/tasks/{task_id}/requirements/document")
async def generate_requirement_document(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    try:
        document = await understand_requirement_with_ollama(task.raw_request)
    except Exception as exc:
        raise HTTPException(502, f"Qwen requirement understanding failed: {exc}") from exc
    return document


@app.post("/api/tasks/{task_id}/chat-response")
async def generate_task_chat_response(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    try:
        return await respond_to_task_with_ollama(task.raw_request)
    except Exception as exc:
        raise HTTPException(502, f"Qwen chat response failed: {exc}") from exc


@app.post("/api/tasks/{task_id}/requirements", response_model=RequirementVersionOut)
def create_requirement(task_id: str, payload: RequirementDraft, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    requirement = db.scalars(
        select(Requirement).where(Requirement.task_id == task_id)
    ).first()
    if requirement is None:
        requirement = Requirement(
            task_id=task_id,
            stable_identifier=f"REQ-{task_id[:8].upper()}",
            title=payload.title,
        )
        db.add(requirement)
        db.flush()
    else:
        latest = db.scalars(
            select(RequirementVersion).where(
                RequirementVersion.requirement_id == requirement.requirement_id
            ).order_by(RequirementVersion.version_no.desc())
        ).first()
        if latest and latest.approval_state == "APPROVED":
            raise HTTPException(409, "use the successor-version endpoint to modify an approved requirement")
    existing = db.scalars(
        select(RequirementVersion).where(RequirementVersion.requirement_id == requirement.requirement_id)
    ).all()
    version_no = len(existing) + 1
    priority = "M"
    criteria_json = payload.acceptance_criteria
    requirement_hash = canonical_requirement_hash(
        payload.title,
        payload.description,
        priority,
        payload.formal_spec_json,
        payload.assumptions_json,
        criteria_json,
    )
    version = RequirementVersion(
        requirement_id=requirement.requirement_id,
        version_no=version_no,
        readiness_state=payload.readiness_state,
        approval_state="PENDING",
        description=payload.description,
        formal_spec_json=payload.formal_spec_json,
        assumptions_json=payload.assumptions_json,
        requirement_hash=requirement_hash,
    )
    db.add(version)
    db.flush()
    for finding_data in analyze_requirement_text(
        payload.description,
        payload.formal_spec_json,
        criteria_json,
    ):
        finding = RequirementFinding(
            requirement_version_id=version.requirement_version_id,
            **finding_data,
        )
        db.add(finding)
        db.flush()
        if not finding.resolved:
            db.add(ClarificationQuestion(
                requirement_version_id=version.requirement_version_id,
                finding_id=finding.finding_id,
                question=f"Please clarify: {finding.description}",
                status="OPEN",
            ))
    db.flush()
    readiness = assess_readiness(db, version.requirement_version_id)
    version.readiness_state = readiness
    for index, criterion in enumerate(criteria_json, start=1):
        db.add(
            AcceptanceCriterion(
                requirement_version_id=version.requirement_version_id,
                criterion_code=criterion.get("criterion_code", f"AC-{index}"),
                description=criterion.get("description", ""),
                criticality=criterion.get("criticality", "MANDATORY"),
            )
        )
    task.state = "ANALYZING"
    db.commit()
    db.refresh(version)
    return version


@app.post("/api/requirements/{version_id}/findings")
def add_requirement_finding(
    version_id: str,
    payload: RequirementFindingCreate,
    db: Session = Depends(get_db),
):
    version = db.get(RequirementVersion, version_id)
    if not version:
        raise HTTPException(404, "requirement version not found")
    if version.approval_state == "APPROVED":
        raise HTTPException(409, "approved requirement versions are immutable")
    finding = RequirementFinding(
        requirement_version_id=version_id,
        finding_type=payload.finding_type,
        category=payload.category,
        description=payload.description,
        source_span=payload.source_span,
        resolved=payload.resolved,
        evidence_json=payload.evidence_json,
    )
    db.add(finding)
    db.flush()
    version.readiness_state = assess_readiness(db, version_id)
    db.commit()
    db.refresh(finding)
    return finding


@app.post("/api/requirements/{version_id}/questions")
def add_clarification_question(
    version_id: str,
    payload: ClarificationQuestionCreate,
    db: Session = Depends(get_db),
):
    version = db.get(RequirementVersion, version_id)
    if not version:
        raise HTTPException(404, "requirement version not found")
    actor = db.get(UserAccount, payload.actor_user_id)
    if not actor:
        raise HTTPException(404, "clarifying user not found")
    requirement = db.get(Requirement, version.requirement_id)
    task = db.get(Task, requirement.task_id)
    project = db.get(Project, task.project_id)
    if project.owner_user_id != payload.actor_user_id:
        raise HTTPException(403, "clarifying user does not own the task project")
    if version.approval_state == "APPROVED":
        raise HTTPException(409, "approved requirement versions are immutable")
    if payload.finding_id:
        finding = db.get(RequirementFinding, payload.finding_id)
        if not finding or finding.requirement_version_id != version_id:
            raise HTTPException(409, "finding does not belong to this requirement version")
    question = ClarificationQuestion(
        requirement_version_id=version_id,
        finding_id=payload.finding_id,
        question=payload.question,
        status="OPEN",
    )
    db.add(question)
    db.flush()
    prior_state = version.readiness_state
    version.readiness_state = "R0"
    db.add(RequirementTransition(
        requirement_version_id=version_id,
        transition_type="CLARIFICATION",
        actor_user_id=payload.actor_user_id,
        prior_state=prior_state,
        resulting_state="R0",
    ))
    db.commit()
    db.refresh(question)
    return question


@app.post("/api/requirements/questions/{question_id}/answers")
def answer_clarification_question(
    question_id: str,
    payload: ClarificationAnswerCreate,
    db: Session = Depends(get_db),
):
    question = db.get(ClarificationQuestion, question_id)
    if not question:
        raise HTTPException(404, "clarification question not found")
    user = db.get(UserAccount, payload.answered_by)
    if not user:
        raise HTTPException(404, "answering user not found")
    version = db.get(RequirementVersion, question.requirement_version_id)
    require_version_owner(db, version, payload.answered_by, "answering user")
    if version.approval_state == "APPROVED":
        raise HTTPException(409, "approved requirement versions are immutable")
    prior_readiness = version.readiness_state
    answer = ClarificationAnswer(
        question_id=question_id,
        answer_text=payload.answer_text,
        answered_by_user_id=payload.answered_by,
    )
    db.add(answer)
    question.status = "ANSWERED"
    if question.finding_id:
        finding = db.get(RequirementFinding, question.finding_id)
        if finding:
            finding.resolved = True
    db.flush()
    version.readiness_state = assess_readiness(db, version.requirement_version_id)
    db.add(RequirementTransition(
        requirement_version_id=version.requirement_version_id,
        transition_type="CLARIFICATION",
        actor_user_id=payload.answered_by,
        prior_state=prior_readiness,
        resulting_state=version.readiness_state,
        reason=payload.answer_text,
    ))
    db.commit()
    db.refresh(answer)
    return answer


@app.get("/api/requirements/{version_id}/findings")
def list_requirement_findings(version_id: str, db: Session = Depends(get_db)):
    return db.scalars(
        select(RequirementFinding).where(
            RequirementFinding.requirement_version_id == version_id
        ).order_by(RequirementFinding.created_at.asc())
    ).all()


@app.get("/api/requirements/{version_id}/questions")
def list_clarification_questions(version_id: str, db: Session = Depends(get_db)):
    return db.scalars(
        select(ClarificationQuestion).where(
            ClarificationQuestion.requirement_version_id == version_id
        ).order_by(ClarificationQuestion.created_at.asc())
    ).all()


@app.get("/api/requirements/questions/{question_id}/answers")
def list_clarification_answers(question_id: str, db: Session = Depends(get_db)):
    return db.scalars(
        select(ClarificationAnswer).where(
            ClarificationAnswer.question_id == question_id
        ).order_by(ClarificationAnswer.answered_at.asc())
    ).all()


@app.get("/api/tasks/{task_id}/requirement-versions")
def list_requirement_versions(task_id: str, db: Session = Depends(get_db)):
    requirement = db.scalars(
        select(Requirement).where(Requirement.task_id == task_id)
    ).first()
    if not requirement:
        raise HTTPException(404, "requirement not found")
    return db.scalars(
        select(RequirementVersion).where(
            RequirementVersion.requirement_id == requirement.requirement_id
        ).order_by(RequirementVersion.version_no.asc())
    ).all()


@app.post("/api/requirements/{version_id}/reject", response_model=RequirementVersionOut)
def reject_requirement(
    version_id: str,
    payload: RejectionCreate,
    db: Session = Depends(get_db),
):
    version = db.get(RequirementVersion, version_id)
    if not version:
        raise HTTPException(404, "requirement version not found")
    if version.approval_state == "APPROVED":
        raise HTTPException(409, "approved requirement versions are immutable")
    user = db.get(UserAccount, payload.rejected_by)
    if not user:
        raise HTTPException(404, "rejecting user not found")
    require_version_owner(db, version, payload.rejected_by, "rejecting user")
    prior = version.approval_state
    version.approval_state = "REJECTED"
    version.rejected_at = datetime.now(UTC)
    version.rejected_by_user_id = payload.rejected_by
    version.rejection_reason = payload.reason
    db.add(RequirementTransition(
        requirement_version_id=version_id,
        transition_type="REJECTION",
        actor_user_id=payload.rejected_by,
        reason=payload.reason,
        prior_state=prior,
        resulting_state="REJECTED",
    ))
    db.commit()
    db.refresh(version)
    return version


@app.post("/api/requirements/{version_id}/successor", response_model=RequirementVersionOut)
def create_successor_version(
    version_id: str,
    payload: SuccessorVersionCreate,
    db: Session = Depends(get_db),
):
    source = db.get(RequirementVersion, version_id)
    if not source:
        raise HTTPException(404, "requirement version not found")
    actor = db.get(UserAccount, payload.actor_user_id)
    if not actor:
        raise HTTPException(404, "actor user not found")
    if source.approval_state not in {"APPROVED", "REJECTED", "PENDING"}:
        raise HTTPException(409, "invalid source approval state")
    requirement = db.get(Requirement, source.requirement_id)
    task = db.get(Task, requirement.task_id)
    project = db.get(Project, task.project_id)
    if project.owner_user_id != payload.actor_user_id:
        raise HTTPException(403, "actor does not own the task project")
    previous_versions = db.scalars(
        select(RequirementVersion).where(
            RequirementVersion.requirement_id == source.requirement_id
        ).order_by(RequirementVersion.version_no.desc())
    ).all()
    successor = RequirementVersion(
        requirement_id=source.requirement_id,
        version_no=(previous_versions[0].version_no + 1),
        readiness_state=payload.readiness_state,
        approval_state="PENDING",
        description=payload.description,
        formal_spec_json=payload.formal_spec_json,
        assumptions_json=payload.assumptions_json,
        requirement_hash=canonical_requirement_hash(
            payload.title,
            payload.description,
            "M",
            payload.formal_spec_json,
            payload.assumptions_json,
            payload.acceptance_criteria,
        ),
        supersedes_version_id=source.requirement_version_id,
    )
    db.add(successor)
    db.flush()
    for index, criterion in enumerate(payload.acceptance_criteria, start=1):
        db.add(AcceptanceCriterion(
            requirement_version_id=successor.requirement_version_id,
            criterion_code=criterion.get("criterion_code", f"AC-{index}"),
            description=criterion.get("description", ""),
            criticality=criterion.get("criticality", "MANDATORY"),
        ))
    db.add(RequirementTransition(
        requirement_version_id=source.requirement_version_id,
        transition_type="SUCCESSOR",
        actor_user_id=payload.actor_user_id,
        reason=payload.reason,
        prior_state=source.approval_state,
        resulting_state="PENDING",
    ))
    db.flush()
    successor.readiness_state = assess_readiness(db, successor.requirement_version_id)
    db.commit()
    db.refresh(successor)
    return successor


@app.post("/api/requirements/{version_id}/approve", response_model=RequirementVersionOut)
def approve_requirement(version_id: str, payload: ApprovalRequest, db: Session = Depends(get_db)):
    version = db.get(RequirementVersion, version_id)
    if not version:
        raise HTTPException(404, "requirement version not found")
    approver = db.get(UserAccount, payload.approved_by)
    if not approver:
        raise HTTPException(404, "approving user not found")
    requirement = db.get(Requirement, version.requirement_id)
    task = db.get(Task, requirement.task_id)
    project = db.get(Project, task.project_id)
    if project.owner_user_id != payload.approved_by:
        raise HTTPException(403, "approver does not own the task project")
    if version.readiness_state != "R2":
        raise HTTPException(409, "requirement approval requires readiness R2")
    if version.approval_state == "APPROVED":
        raise HTTPException(409, "requirement version is already approved")
    if version.approval_state == "REJECTED":
        raise HTTPException(409, "rejected requirement versions cannot be approved")
    version.approval_state = "APPROVED"
    version.approved_by_user_id = payload.approved_by
    from datetime import datetime
    version.approved_at = datetime.now(UTC)
    requirement = db.get(Requirement, version.requirement_id)
    task = db.get(Task, requirement.task_id)
    task.state = "READY_FOR_EXECUTION"
    db.commit()
    db.refresh(version)
    return version


@app.post("/api/tasks/{task_id}/snapshot", response_model=ContextSnapshotOut)
def create_snapshot(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    project = db.get(Project, task.project_id)
    if not project or not project.is_authorized:
        raise HTTPException(403, "project is not authorized")
    requirement_versions = latest_requirement_versions_for_task(db, task_id)
    if not requirement_versions:
        raise HTTPException(409, "execution blocked: requirement version is missing")
    if not all(
        is_explicitly_approved_r2_requirement_version(db, task_id, version)
        for version in requirement_versions
    ):
        raise HTTPException(409, "execution blocked: requirement is not approved R2")
    version = requirement_versions[0]
    root_hash, items = snapshot_directory(Path(project.repository_path), project.project_id)
    git_state = git_repository_state(Path(project.repository_path))
    snapshot = ContextSnapshot(
        project_id=project.project_id,
        root_hash=root_hash,
        git_head=git_state["git_head"],
    )
    db.add(snapshot)
    db.flush()
    for item in items:
        db.add(ContextSnapshotItem(
            context_snapshot_id=snapshot.context_snapshot_id,
            file_path=item["path"],
            sha256=item["sha256"],
            state=item["classification"],
            classification=item["classification"],
            source_uri=str((Path(project.repository_path) / item["path"]).resolve()),
            observed_revision=git_state["git_head"],
            redacted=item["redacted"],
            reason=item["reason"],
        ))
        db.add(ProjectContextItem(
            project_id=project.project_id,
            file_path=item["path"],
            sha256=item["sha256"],
            freshness_state=item["classification"],
            metadata_json={"git_head": git_state["git_head"]},
            classification=item["classification"],
            source_uri=str((Path(project.repository_path) / item["path"]).resolve()),
            source_timestamp=datetime.now(UTC),
            observed_revision=git_state["git_head"],
            redacted=item["redacted"],
            reason=item["reason"],
        ))
    pre = ProjectSnapshot(
        task_id=task_id,
        snapshot_kind="PRE",
        snapshot_hash=root_hash,
        manifest_json={"items": items, "requirement_document": {
            "requirement_version_id": version.requirement_version_id,
            "description": version.description,
            "formal_spec_json": version.formal_spec_json,
            "assumptions_json": version.assumptions_json,
            "acceptance_criteria": [{"criterion_code": criterion.criterion_code,
                                     "description": criterion.description,
                                     "criticality": criterion.criticality}
                                    for criterion in db.scalars(select(AcceptanceCriterion).where(
                                        AcceptanceCriterion.requirement_version_id == version.requirement_version_id
                                    )).all()],
        }},
        git_head=git_state["git_head"],
        git_dirty=git_state["git_dirty"],
    )
    db.add(pre)
    db.flush()
    execution = WorkflowExecution(
        task_id=task_id,
        requirement_version_id=version.requirement_version_id,
        pre_snapshot_id=pre.project_snapshot_id,
        state="CONTEXT_VALIDATION",
    )
    db.add(execution)
    task.state = "CONTEXT_RETRIEVAL"
    db.commit()
    db.refresh(snapshot)
    return snapshot


def _automatic_task_evaluation(db: Session, task_id: str, manifest_entries: list[dict]) -> dict:
    execution = db.scalars(select(WorkflowExecution).where(
        WorkflowExecution.task_id == task_id
    ).order_by(WorkflowExecution.started_at.desc())).first()
    if not execution or not execution.requirement_version_id:
        return {"status": "NOT_EVALUATED", "reason": "No linked execution and approved requirement."}
    version = db.get(RequirementVersion, execution.requirement_version_id)
    criteria = db.scalars(select(AcceptanceCriterion).where(
        AcceptanceCriterion.requirement_version_id == version.requirement_version_id
    )).all() if version else []
    tool_evidence = [{"tool_name": item.tool_name, "status": item.status,
                      "exit_code": item.exit_code, "stdout": (item.stdout or "")[-8000:],
                      "stderr": (item.stderr or "")[-3000:], "created_at": item.created_at.isoformat()}
                     for item in db.scalars(select(ToolOperationAudit).where(
                         ToolOperationAudit.task_id == task_id
                     ).order_by(ToolOperationAudit.created_at.asc())).all()]
    try:
        result = __import__("asyncio").run(evaluate_task_with_ollama({
            "description": version.description,
            "criteria": [{"criterion_code": c.criterion_code, "description": c.description,
                          "criticality": c.criticality} for c in criteria],
        }, {"entries": manifest_entries}, tool_evidence))
        by_code = {item.get("criterion_code"): item for item in result.get("results", [])}
    except Exception as exc:
        result = {"model": INSURANCE_LLM_MODEL, "error": str(exc)}
        by_code = {}
    evaluation = EvaluationRun(execution_id=execution.execution_id, status="RUNNING")
    db.add(evaluation)
    db.flush()
    for criterion in criteria:
        item = by_code.get(criterion.criterion_code, {})
        status = item.get("status", "INCONCLUSIVE")
        if status not in {"PASS", "FAIL", "CONFLICTING", "INCONCLUSIVE", "NOT_ASSESSED"}:
            status = "INCONCLUSIVE"
        # Model supplied evidence paths must be present in the captured manifest.
        known_paths = {entry["file_path"] for entry in manifest_entries}
        cited_paths = [path for path in item.get("evidence_paths", []) if path in known_paths]
        db.add(CriterionEvaluation(
            evaluation_run_id=evaluation.evaluation_run_id,
            criterion_id=criterion.criterion_id,
            result_status=status,
            evidence_json={"source": "qwen_post_snapshot", "model": result.get("model"),
                           "reason": item.get("reason", "No Qwen result"), "evidence_paths": cited_paths},
        ))
    db.flush()
    decision = hard_gate(db, evaluation.evaluation_run_id)
    evaluation.status = decision
    execution.state = "EVALUATED"
    execution.completed_at = datetime.now(UTC)
    db.flush()
    return {"evaluation_run_id": evaluation.evaluation_run_id, "status": decision,
            "model": result.get("model", INSURANCE_LLM_MODEL), "error": result.get("error")}


@app.post("/api/tasks/{task_id}/snapshots/post")
def create_post_snapshot(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    project = db.get(Project, task.project_id)
    if not project or not project.is_authorized:
        raise HTTPException(403, "project is not authorized")
    pre = db.scalars(
        select(ProjectSnapshot).where(
            ProjectSnapshot.task_id == task_id,
            ProjectSnapshot.snapshot_kind == "PRE",
        ).order_by(ProjectSnapshot.captured_at.desc())
    ).first()
    if not pre:
        raise HTTPException(409, "pre-change snapshot is missing")
    root_hash, current_items = snapshot_directory(Path(project.repository_path), project.project_id)
    git_state = git_repository_state(Path(project.repository_path))
    after = ProjectSnapshot(
        task_id=task_id,
        parent_snapshot_id=pre.project_snapshot_id,
        snapshot_kind="POST",
        snapshot_hash=root_hash,
        manifest_json={"items": current_items},
        git_head=git_state["git_head"],
        git_dirty=git_state["git_dirty"],
    )
    db.add(after)
    db.flush()
    before_items = {
        item["path"]: item["sha256"]
        for item in pre.manifest_json.get("items", [])
    }
    after_items = {
        item["path"]: item["sha256"]
        for item in current_items
    }
    entries: list[dict] = []
    for path in sorted(set(before_items) | set(after_items)):
        before_hash = before_items.get(path)
        after_hash = after_items.get(path)
        if before_hash is None:
            change_type = "ADDED"
        elif after_hash is None:
            change_type = "DELETED"
        elif before_hash == after_hash:
            change_type = "UNCHANGED"
        else:
            change_type = "MODIFIED"
        entries.append({
            "file_path": path,
            "change_type": change_type,
            "before_sha256": before_hash,
            "after_sha256": after_hash,
            "symlink_escape": any(
                item.get("path") == path and item.get("symlink_escape", False)
                for item in current_items
            ),
        })
    manifest = ChangeManifest(
        task_id=task_id,
        before_snapshot_id=pre.project_snapshot_id,
        after_snapshot_id=after.project_snapshot_id,
        manifest_hash=manifest_hash(entries),
        metadata_json={"git_head": git_state["git_head"], "git_dirty": git_state["git_dirty"]},
    )
    db.add(manifest)
    db.flush()
    for entry in entries:
        db.add(ChangeManifestEntry(
            manifest_id=manifest.manifest_id,
            file_path=entry["file_path"],
            change_type=entry["change_type"],
            before_sha256=entry["before_sha256"],
            after_sha256=entry["after_sha256"],
            symlink_escape=entry["symlink_escape"],
        ))
    auto_evaluation = _automatic_task_evaluation(db, task_id, entries)
    db.commit()
    db.refresh(manifest)
    mutations = db.scalars(
        select(ToolMutation).where(ToolMutation.task_id == task_id).order_by(ToolMutation.recorded_at.asc())
    ).all()
    return {
        "tool_mutations": [
            {
                "execution_id": mutation.execution_id,
                "tool_name": mutation.tool_name,
                "file_path": mutation.file_path,
                "change_type": mutation.change_type,
                "before_sha256": mutation.before_sha256,
                "after_sha256": mutation.after_sha256,
            }
            for mutation in mutations
        ],
        "manifest_id": manifest.manifest_id,
        "manifest_hash": manifest.manifest_hash,
        "before_snapshot_id": pre.project_snapshot_id,
        "after_snapshot_id": after.project_snapshot_id,
        "entries": entries,
        "automatic_evaluation": auto_evaluation,
    }


@app.get("/api/tasks/{task_id}/snapshots")
def list_task_snapshots(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    snapshots = db.scalars(
        select(ProjectSnapshot).where(
            ProjectSnapshot.task_id == task_id
        ).order_by(ProjectSnapshot.captured_at.asc())
    ).all()
    return snapshots


@app.post("/api/projects/{project_id}/memory")
def add_project_memory(project_id: str, content: str, actor_user_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "project not found")
    if project.owner_user_id != actor_user_id:
        raise HTTPException(403, "actor does not own the project")
    memory = MemoryEntry(
        project_id=project_id,
        content=content,
        selection_status="ACTIVE",
    )
    db.add(memory)
    db.commit()
    db.refresh(memory)
    return memory


@app.post("/api/projects/{project_id}/memory/{memory_id}/conflict")
def conflict_project_memory(
    project_id: str,
    memory_id: str,
    reason: str,
    db: Session = Depends(get_db),
):
    memory = db.get(MemoryEntry, memory_id)
    if not memory or memory.project_id != project_id:
        raise HTTPException(404, "memory entry not found")
    memory.conflict_status = "CONFLICTING"
    memory.conflict_reason = reason
    memory.selection_status = "REJECTED_CONFLICT"
    db.commit()
    db.refresh(memory)
    return memory


@app.post("/api/context-items/{item_id}/classification")
def classify_context_item(
    item_id: str,
    payload: ContextClassificationUpdate,
    db: Session = Depends(get_db),
):
    item = db.get(ProjectContextItem, item_id)
    if not item:
        raise HTTPException(404, "context item not found")
    item.classification = payload.classification
    item.reason = payload.reason
    item.source_uri = payload.source_uri
    item.observed_revision = payload.observed_revision
    item.redacted = payload.redacted
    item.source_timestamp = datetime.now(UTC)
    item.metadata_json = {
        "classification": payload.classification,
        "reason": payload.reason,
        "redacted": payload.redacted,
    }
    db.commit()
    db.refresh(item)
    return item


@app.get("/api/tasks/{task_id}/context-reconstruction")
def reconstruct_task_context(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    project = db.get(Project, task.project_id)
    snapshots = db.scalars(
        select(ProjectSnapshot).where(ProjectSnapshot.task_id == task_id).order_by(ProjectSnapshot.captured_at.asc())
    ).all()
    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task_id)).first()
    approved = None
    if requirement:
        approved = db.scalars(
            select(RequirementVersion).where(
                RequirementVersion.requirement_id == requirement.requirement_id,
                RequirementVersion.approval_state == "APPROVED",
                RequirementVersion.readiness_state == "R2",
            ).order_by(RequirementVersion.version_no.desc())
        ).first()
    conflicts = db.scalars(
        select(MemoryEntry).where(
            MemoryEntry.project_id == project.project_id,
            MemoryEntry.conflict_status.in_(["CONFLICTING", "REJECTED_CONFLICT"]),
        )
    ).all()
    return {
        "approved_requirement": approved,
        "snapshots": snapshots,
        "historical_memory": [
            {
                "memory_id": memory.memory_id,
                "content": memory.content,
                "conflict_status": memory.conflict_status,
                "conflict_reason": memory.conflict_reason,
                "precedence": "REJECTED" if memory.selection_status == "REJECTED_CONFLICT" else "SUBORDINATE",
            }
            for memory in conflicts
        ],
        "precedence_rule": "APPROVED_REQUIREMENT_V1_R2_FIRST",
    }


@app.post("/api/routing/decide", response_model=RoutingOut)
def decide_route(payload: RoutingRequest):
    return fixed_route(payload.policy, payload.task_features)


@app.post("/api/evaluations")
def evaluate(payload: EvaluationRequest, db: Session = Depends(get_db)):
    task = db.get(Task, payload.task_id)
    if not task:
        raise HTTPException(404, "task not found")
    evaluation = EvaluationRun(execution_id=payload.execution_id, status="RUNNING")
    execution = db.get(WorkflowExecution, payload.execution_id)
    if not execution:
        raise HTTPException(404, "workflow execution not found")
    if execution.task_id != payload.task_id:
        raise HTTPException(409, "execution does not belong to the requested task")
    if execution.requirement_version_id is None:
        raise HTTPException(409, "execution has no approved requirement version")
    requirement_version = db.get(RequirementVersion, execution.requirement_version_id)
    if (
        requirement_version is None
        or requirement_version.approval_state != "APPROVED"
        or requirement_version.readiness_state != "R2"
    ):
        raise HTTPException(409, "execution requirement is not approved R2")
    db.add(evaluation)
    db.flush()
    if payload.results:
        for criterion_id, status in payload.results.items():
            criterion = db.get(AcceptanceCriterion, criterion_id)
            if criterion is None:
                raise HTTPException(404, "criterion not found")
            if criterion.requirement_version_id != requirement_version.requirement_version_id:
                raise HTTPException(409, "criterion does not belong to the approved requirement version")
            db.add(CriterionEvaluation(
                evaluation_run_id=evaluation.evaluation_run_id,
                criterion_id=criterion_id,
                result_status=status,
                evidence_json={"source": "client_submitted"},
            ))
    db.flush()
    decision = hard_gate(db, evaluation.evaluation_run_id)
    evaluation.status = decision
    db.commit()
    db.refresh(evaluation)
    return {"evaluation_run_id": evaluation.evaluation_run_id, "status": decision}


@app.post("/api/claims", response_model=ClaimOut)
def create_claim(payload: ClaimCreate, response: Response, db: Session = Depends(get_db)):
    if not db.get(UserAccount, payload.user_id):
        raise HTTPException(404, "user not found")
    task = db.get(Task, payload.task_id)
    if not task:
        raise HTTPException(404, "task not found")
    if task.user_id != payload.user_id:
        raise HTTPException(403, "claimant does not own the task")
    claim_window_hours = int(os.getenv("INSURANCE_CLAIM_WINDOW_HOURS", "72"))
    task_time = task.updated_at or task.created_at
    if task_time.tzinfo is None:
        task_time = task_time.replace(tzinfo=UTC)
    if datetime.now(UTC) > task_time + timedelta(hours=claim_window_hours):
        raise HTTPException(409, "the policy claim window has expired")
    project = db.get(Project, task.project_id)
    if project.owner_user_id != payload.user_id:
        raise HTTPException(403, "claimant does not own the task project")
    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task.task_id)).first()
    requirement_version = None
    if requirement:
        requirement_version = db.scalars(
            select(RequirementVersion).where(
                RequirementVersion.requirement_id == requirement.requirement_id,
                RequirementVersion.approval_state == "APPROVED",
                RequirementVersion.readiness_state == "R2",
            ).order_by(RequirementVersion.version_no.desc())
        ).first()
    pre_snapshot = db.scalars(
        select(ProjectSnapshot).where(
            ProjectSnapshot.task_id == task.task_id,
            ProjectSnapshot.snapshot_kind == "PRE",
        )
    ).first()
    expected_evidence_hash = core_evidence_hash(task, requirement_version, pre_snapshot)
    if payload.evidence_hash != expected_evidence_hash:
        raise HTTPException(409, "evidence hash does not match the Core task record")
    existing = db.scalar(select(Claim).where(Claim.idempotency_key == payload.idempotency_key))
    if existing:
        if any((existing.user_id != payload.user_id, existing.task_id != payload.task_id,
                existing.evidence_hash != payload.evidence_hash, existing.policy_id != payload.policy_id,
                existing.coverage_limit != payload.coverage_limit, existing.deductible != payload.deductible,
                existing.reason != payload.reason, existing.claimant_statement != payload.claimant_statement,
                existing.response_text != payload.response_text)):
            raise HTTPException(409, "idempotency key is already in use")
        response.status_code = 200
        return existing
    claim = Claim(
        user_id=payload.user_id,
        task_id=payload.task_id,
        idempotency_key=payload.idempotency_key,
        evidence_hash=expected_evidence_hash,
        policy_id=payload.policy_id,
        coverage_limit=payload.coverage_limit,
        deductible=payload.deductible,
        reason=payload.reason,
        claimant_statement=payload.claimant_statement,
        response_text=payload.response_text,
    )
    db.add(claim)
    db.flush()
    db.add(ClaimInteraction(
        claim_id=claim.claim_id, actor="CLAIMANT", action="CLAIM_SUBMITTED",
        payload_json={"reason": claim.reason, "statement": claim.claimant_statement,
                      "response_text": claim.response_text, "evidence_hash": claim.evidence_hash,
                      "legacy_claim_fields": {
                          "requirement": payload.requirement,
                          "input_tokens": payload.input_tokens,
                          "output_tokens": payload.output_tokens,
                          "input_rate_per_million": str(payload.input_rate_per_million) if payload.input_rate_per_million is not None else None,
                          "output_rate_per_million": str(payload.output_rate_per_million) if payload.output_rate_per_million is not None else None,
                          "evidence": payload.evidence,
                          "trust": "UNVERIFIED; never used for usage attribution, pricing, or settlement",
                      }},
    ))
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == payload.user_id))
    if not wallet:
        wallet = Wallet(user_id=payload.user_id, balance=Decimal(0), is_simulated=True)
        db.add(wallet)
    pool = db.scalar(select(InsurancePool))
    if not pool:
        pool = InsurancePool(name="Mock ST Pool", balance=Decimal(100000), is_simulated=True)
        db.add(pool)
        db.flush()
        db.add(PoolLedgerEntry(pool_id=pool.pool_id, claim_id=None, entry_type="FUNDING",
                               amount=Decimal(100000), idempotency_key="seed-mock-st-pool-v1",
                               is_simulated=True))
    db.commit()
    db.refresh(claim)
    response.status_code = 201
    return claim


@app.get("/api/claims/{claim_id}", response_model=ClaimOut)
def get_claim(claim_id: str, db: Session = Depends(get_db)):
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(404, "claim not found")
    return claim


@app.get("/api/claims", response_model=list[ClaimOut])
def list_claims(user_id: str | None = None, db: Session = Depends(get_db)):
    query = select(Claim).order_by(Claim.created_at.desc())
    if user_id:
        query = query.where(Claim.user_id == user_id)
    return db.scalars(query).all()


@app.get("/api/claims/{claim_id}/evaluations", response_model=list[ClaimEvaluationOut])
def list_claim_evaluations(claim_id: str, db: Session = Depends(get_db)):
    if not db.get(Claim, claim_id):
        raise HTTPException(404, "claim not found")
    return db.scalars(select(ClaimEvaluation).where(ClaimEvaluation.claim_id == claim_id)
                      .order_by(ClaimEvaluation.created_at.desc())).all()


@app.get("/api/claims/{claim_id}/interactions")
def list_claim_interactions(claim_id: str, db: Session = Depends(get_db)):
    if not db.get(Claim, claim_id):
        raise HTTPException(404, "claim not found")
    return db.scalars(select(ClaimInteraction).where(ClaimInteraction.claim_id == claim_id)
                      .order_by(ClaimInteraction.occurred_at.asc())).all()


@app.get("/api/claims/{claim_id}/appeals")
def list_claim_appeals(claim_id: str, db: Session = Depends(get_db)):
    if not db.get(Claim, claim_id):
        raise HTTPException(404, "claim not found")
    return db.scalars(select(ClaimAppeal).where(ClaimAppeal.claim_id == claim_id)
                      .order_by(ClaimAppeal.created_at.desc())).all()


@app.post("/api/claims/{claim_id}/appeals", status_code=201)
def submit_claim_appeal(claim_id: str, payload: ClaimAppealCreate, db: Session = Depends(get_db)):
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(404, "claim not found")
    if claim.user_id != payload.user_id:
        raise HTTPException(403, "claimant does not own this claim")
    if claim.status != "REJECTED" or claim.decision_at is None:
        raise HTTPException(409, "only a decided rejected claim can be appealed")
    if any(len(ref) > 128 for ref in payload.evidence_refs):
        raise HTTPException(422, "appeal evidence references must be 128 characters or fewer")
    existing = db.scalar(select(ClaimAppeal).where(ClaimAppeal.idempotency_key == payload.idempotency_key))
    if existing:
        if (existing.claim_id != claim_id or existing.user_id != payload.user_id
                or existing.statement != payload.statement or existing.evidence_refs_json != payload.evidence_refs):
            raise HTTPException(409, "appeal idempotency key is already in use")
        return existing
    policy = db.scalars(select(PolicyVersion).where(PolicyVersion.policy_name == claim.policy_id)
                        .order_by(PolicyVersion.version_no.desc())).first()
    window_hours = int((policy.config_json if policy else {}).get(
        "appeal_window_hours", os.getenv("INSURANCE_APPEAL_WINDOW_HOURS", "72")
    ))
    decided_at = claim.decision_at
    if decided_at.tzinfo is None:
        decided_at = decided_at.replace(tzinfo=UTC)
    if datetime.now(UTC) > decided_at + timedelta(hours=window_hours):
        raise HTTPException(409, "the policy appeal window has expired")
    appeal = ClaimAppeal(claim_id=claim_id, user_id=payload.user_id,
                         idempotency_key=payload.idempotency_key, statement=payload.statement,
                         evidence_refs_json=payload.evidence_refs)
    previous_status = claim.status
    claim.status = "APPEAL_PENDING"
    db.add(appeal)
    db.flush()
    db.add(ClaimInteraction(claim_id=claim_id, actor="CLAIMANT", action="APPEAL_SUBMITTED",
                            payload_json={"appeal_id": appeal.appeal_id, "prior_status": previous_status,
                                          "statement": payload.statement,
                                          "evidence_refs": payload.evidence_refs}))
    db.commit()
    db.refresh(appeal)
    return appeal


@app.post("/api/claims/{claim_id}/evaluate", response_model=ClaimEvaluationOut)
async def evaluate_claim(claim_id: str, db: Session = Depends(get_db)):
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(404, "claim not found")
    task = db.get(Task, claim.task_id)
    evidence_req = db.scalars(select(Requirement).where(Requirement.task_id == task.task_id)).first()
    evidence_version = None
    if evidence_req:
        evidence_version = db.scalars(select(RequirementVersion).where(
            RequirementVersion.requirement_id == evidence_req.requirement_id,
            RequirementVersion.approval_state == "APPROVED",
            RequirementVersion.readiness_state == "R2",
        ).order_by(RequirementVersion.version_no.desc())).first()
    evidence_pre = db.scalars(select(ProjectSnapshot).where(
        ProjectSnapshot.task_id == task.task_id,
        ProjectSnapshot.snapshot_kind == "PRE",
    )).first()
    if claim.evidence_hash != core_evidence_hash(task, evidence_version, evidence_pre):
        raise HTTPException(409, "claim evidence no longer matches the Core task record")
    req = db.scalars(select(Requirement).where(Requirement.task_id == task.task_id)).first()
    approved_req = None
    criteria = []
    if req:
        approved_req = db.scalars(select(RequirementVersion).where(
            RequirementVersion.requirement_id == req.requirement_id,
            RequirementVersion.approval_state == "APPROVED",
            RequirementVersion.readiness_state == "R2",
        ).order_by(RequirementVersion.version_no.desc())).first()
        if approved_req:
            criteria = db.scalars(select(AcceptanceCriterion).where(
                AcceptanceCriterion.requirement_version_id == approved_req.requirement_version_id
            )).all()
    executions = db.scalars(select(WorkflowExecution).where(WorkflowExecution.task_id == task.task_id)).all()
    execution_ids = [item.execution_id for item in executions]
    calls = db.scalars(select(ModelCall).where(ModelCall.execution_id.in_(execution_ids))).all() if execution_ids else []
    call_ids = [item.model_call_id for item in calls]
    usages = db.scalars(select(TokenUsageSnapshot).where(TokenUsageSnapshot.model_call_id.in_(call_ids))).all() if call_ids else []
    artifacts = db.scalars(select(EvidenceArtifact).where(EvidenceArtifact.execution_id.in_(execution_ids))).all() if execution_ids else []
    submission = db.scalars(select(ClaimInteraction).where(
        ClaimInteraction.claim_id == claim.claim_id,
        ClaimInteraction.action == "CLAIM_SUBMITTED",
    ).order_by(ClaimInteraction.occurred_at.asc())).first()
    usage_counts = {}
    for usage in usages:
        usage_counts[usage.model_call_id] = usage_counts.get(usage.model_call_id, 0) + 1
    verified = [u for u in usages if usage_counts[u.model_call_id] == 1
                and u.usage_status == "VERIFIED" and u.input_tokens is not None and u.output_tokens is not None]
    response_ref = f"claim-response:{claim.claim_id}"
    allowed_ids = {claim.claim_id, task.task_id, response_ref, *execution_ids, *call_ids,
                   *(u.usage_id for u in usages), *(a.artifact_id for a in artifacts),
                   *(c.criterion_id for c in criteria)}
    if submission:
        allowed_ids.add(submission.interaction_id)
    context = {
        "claim_id": claim.claim_id,
        "interaction_id": submission.interaction_id if submission else None,
        "evidence_ids": sorted(allowed_ids),
        "requirement": approved_req.description if approved_req else task.raw_request,
        "acceptance_criteria": [{"criterion_id": c.criterion_id, "text": c.description} for c in criteria],
        "artifacts": [{"artifact_id": a.artifact_id, "type": a.artifact_type, "sha256": a.sha256}
                      for a in artifacts],
        "claim_reason": claim.reason,
        "claimant_statement": claim.claimant_statement,
        "submitted_response_text": claim.response_text,
        "response_evidence_ref": response_ref,
        "claimant_evidence": submission.payload_json.get("legacy_claim_fields", {}).get("evidence") if submission else None,
        "claimant_requirement_assertion": submission.payload_json.get("legacy_claim_fields", {}).get("requirement") if submission else None,
        "task_outcome": task.final_outcome or task.state,
        "core_evidence_hash": claim.evidence_hash,
        "verified_model_calls": [{
            "model_call_id": c.model_call_id,
            "provider_id": c.provider_id,
            "model_id": c.model_id,
            "execution_id": c.execution_id,
            "usage": [{"usage_id": u.usage_id, "input_tokens": u.input_tokens,
                       "output_tokens": u.output_tokens, "provenance": u.usage_provenance,
                       "status": u.usage_status} for u in usages if u.model_call_id == c.model_call_id],
        } for c in calls],
        "limitations": ["Claimant statement, response, evidence and requirement assertions are user-submitted, not independently verified.",
                        "Qwen assessment is advisory and cannot authorize credits."],
    }
    usage_verified = False
    attributed_usage = []
    result = None
    llm_usage = {}
    error_message = None
    try:
        result, llm_usage = await evaluate_with_ollama(context)
        if result.get("claim_id") != claim.claim_id:
            raise ValueError("Qwen evaluation claim ID does not match the submitted claim")
        result["evaluation_id"] = str(uuid.uuid4())
        selected_call_ids = set(result.get("usage_attribution", {}).get("affected_call_ids", []))
        verified_call_ids = {u.model_call_id for u in verified}
        attributed_usage = [u for u in verified if u.model_call_id in selected_call_ids]
        usage_verified = bool(attributed_usage) and selected_call_ids.issubset(verified_call_ids)
        objective_codes = {
            "REQ_MISUNDERSTOOD", "REQ_OMITTED", "FACT_INCORRECT", "OUTPUT_INCOMPLETE",
            "FUNCTIONAL_FAILURE", "REGRESSION", "CONSTRAINT_VIOLATION", "FORMAT_VIOLATION",
        }
        objective_evidence = any(
            item.get("code") in objective_codes and item.get("evidence_refs")
            for item in result.get("findings", [])
        ) or any(
            item.get("status") in {"FAIL", "PARTIAL"} and item.get("evidence_refs")
            for item in result.get("requirement_assessment", {}).get("criteria", [])
        )
        eligible_reasons = {
            "OBJECTIVE_FAILURE", "PARTIAL_FAILURE", "REQUIREMENT_MISSED", "INCORRECT_OUTPUT",
            "INCOMPLETE_OUTPUT", "REGRESSION",
        }
        eligible = objective_evidence and claim.reason in eligible_reasons
        status, reason = apply_advisory_gates(result, verified_usage=usage_verified, eligible=eligible)
        # Persist usage attribution from ST records, never values proposed by the evaluator.
        result["usage_attribution"] = {
            "status": "VERIFIED" if verified else "NOT_AVAILABLE",
            "affected_call_ids": sorted({u.model_call_id for u in attributed_usage}),
            "input_tokens": sum((u.input_tokens or 0) for u in attributed_usage) if attributed_usage else None,
            "output_tokens": sum((u.output_tokens or 0) for u in attributed_usage) if attributed_usage else None,
            "source_refs": sorted(u.usage_id for u in attributed_usage),
            "notes": "Usage copied from ST snapshots for evaluator-attributed calls; only VERIFIED records are eligible.",
        }
        # Strict server-side policy gate: model cannot promote subjective or unclear claims.
        if result.get("recommendation") in {"RECOMMEND_MANUAL_REVIEW", "RECOMMEND_WITHHOLD"} or result.get("manual_review_required") or any(f.get("code") in {"UNKNOWN_FAILURE", "EXTERNAL_FAILURE", "REQ_AMBIGUOUS", "REQ_CONFLICT"} for f in result.get("findings", [])):
            status, reason = "MANUAL_REVIEW", "Advisory found ambiguity, external causality, or unresolved failure."
        elif status != "MANUAL_REVIEW" and result.get("recommendation") == "RECOMMEND_REJECTION":
            status, reason = "REJECTED", "Advisory found no compensable failure in the supplied evidence."
        if status in {"APPROVED_PENDING_SETTLEMENT", "REJECTED"}:
            status, reason = "MANUAL_REVIEW", "Core output artifact content is not available for independent review."
        # A reserve calculation needs active, simulated, server-maintained model prices.
        calculated_lines = []
        total = Decimal(0)
        schedules_used = set()
        can_calculate = (
            eligible and usage_verified and result.get("evaluation_status") == "COMPLETED"
        )
        if can_calculate:
            for usage in attributed_usage:
                model_call = next(c for c in calls if c.model_call_id == usage.model_call_id)
                rates = db.scalars(select(PricingRate).where(
                    PricingRate.provider_id == model_call.provider_id,
                    PricingRate.model_id == model_call.model_id,
                    PricingRate.is_simulated.is_(True),
                )).all()
                rate = None
                matching = []
                call_time = model_call.started_at
                if call_time.tzinfo is None:
                    call_time = call_time.replace(tzinfo=UTC)
                for candidate in rates:
                    schedule = db.get(PricingSchedule, candidate.schedule_id)
                    if schedule is None or not schedule.is_simulated:
                        continue
                    start = schedule.effective_from
                    if start.tzinfo is None:
                        start = start.replace(tzinfo=UTC)
                    end = schedule.effective_to
                    if end is not None and end.tzinfo is None:
                        end = end.replace(tzinfo=UTC)
                    if start <= call_time and (end is None or call_time <= end):
                        matching.append((start, candidate))
                if matching:
                    rate = max(matching, key=lambda item: item[0])[1]
                if rate is None:
                    status, reason = "MANUAL_REVIEW", f"No active simulated price is configured for {model_call.provider_id}/{model_call.model_id}."
                    calculated_lines = []
                    break
                factor = Decimal("0.5") if claim.reason == "PARTIAL_FAILURE" else Decimal("1")
                eligible_input = int(Decimal(usage.input_tokens or 0) * factor)
                eligible_output = int(Decimal(usage.output_tokens or 0) * factor)
                amount = ((Decimal(eligible_input + eligible_output) * rate.rate_per_million / Decimal(1_000_000))
                          .quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
                schedules_used.add(rate.schedule_id)
                calculated_lines.append((usage, model_call, rate, amount, eligible_input, eligible_output))
                total += amount
        if can_calculate and calculated_lines and total > 0:
            policy = db.scalars(select(PolicyVersion).where(PolicyVersion.policy_name == claim.policy_id)
                                .order_by(PolicyVersion.version_no.desc())).first()
            expected_factor = str(Decimal("0.5") if claim.reason == "PARTIAL_FAILURE" else Decimal("1"))
            expected_appeal_hours = int(os.getenv("INSURANCE_APPEAL_WINDOW_HOURS", "72"))
            if policy and (policy.config_json.get("coverage_limit") != str(claim.coverage_limit)
                           or policy.config_json.get("deductible") != str(claim.deductible)
                           or policy.config_json.get("compensation_factor") != expected_factor
                           or policy.config_json.get("appeal_window_hours") != expected_appeal_hours):
                policy = None
            if policy is None:
                versions = db.scalars(select(PolicyVersion).where(PolicyVersion.policy_name == claim.policy_id)).all()
                policy = PolicyVersion(policy_name=claim.policy_id, version_no=1,
                                       config_json={"coverage_limit": str(claim.coverage_limit),
                                                    "deductible": str(claim.deductible),
                                                    "compensation_factor": str(Decimal("0.5") if claim.reason == "PARTIAL_FAILURE" else Decimal("1")),
                                                    "appeal_window_hours": int(os.getenv("INSURANCE_APPEAL_WINDOW_HOURS", "72")),
                                                    "source": "simulated_prototype_policy"}, is_simulated=True)
                if versions:
                    policy.version_no = max(v.version_no for v in versions) + 1
                db.add(policy)
                db.flush()
            calculation = Calculation(claim_id=claim.claim_id, policy_version_id=policy.policy_version_id,
                                      pricing_schedule_id=next(iter(schedules_used)) if len(schedules_used) == 1 else None,
                                      total_amount=total, is_simulated=True)
            db.add(calculation)
            db.flush()
            for usage, model_call, rate, amount, eligible_input, eligible_output in calculated_lines:
                db.add(CalculationLine(calculation_id=calculation.calculation_id,
                                       model_call_id=model_call.model_call_id,
                                       usage_id=usage.usage_id,
                                       rate_id=rate.rate_id,
                                       input_tokens=usage.input_tokens,
                                       output_tokens=usage.output_tokens,
                                       eligible_input_tokens=eligible_input,
                                       eligible_output_tokens=eligible_output,
                                       rate_per_million=rate.rate_per_million,
                                       rounding_method="HALF_UP_6DP",
                                       amount=amount, is_simulated=True))
        elif can_calculate:
            status, reason = "MANUAL_REVIEW", "No positive verified usage and historical pricing calculation could be produced."
        claim.status = status
        claim.decision_reason = reason
        claim.decision_at = datetime.now(UTC)
        record = ClaimEvaluation(
            evaluation_id=result["evaluation_id"],
            claim_id=claim.claim_id,
            evaluation_status=result["evaluation_status"],
            model=INSURANCE_LLM_MODEL,
            model_version=llm_usage.get("model_version"),
            input_tokens=llm_usage.get("input_tokens"),
            output_tokens=llm_usage.get("output_tokens"),
            latency_ms=llm_usage.get("latency_ms"),
            recommendation=result["recommendation"],
            confidence=result.get("confidence"),
            output_json=result,
        )
    except Exception as exc:
        llm_usage = getattr(exc, "usage", llm_usage)
        error_message = f"Insurance evaluator unavailable or invalid: {type(exc).__name__}: {exc}"
        claim.status = "MANUAL_REVIEW"
        claim.decision_reason = "Qwen evaluation failed schema or service validation; human review required."
        claim.decision_at = datetime.now(UTC)
        record = ClaimEvaluation(
            claim_id=claim.claim_id,
            evaluation_status="EVALUATOR_ERROR",
            model=INSURANCE_LLM_MODEL,
            model_version=llm_usage.get("model_version"),
            input_tokens=llm_usage.get("input_tokens"),
            output_tokens=llm_usage.get("output_tokens"),
            latency_ms=llm_usage.get("latency_ms"),
            recommendation="RECOMMEND_MANUAL_REVIEW",
            output_json={"evidence_ids": sorted(allowed_ids), "manual_review_required": True},
            error_message=error_message[:2000],
        )
    db.add(record)
    db.flush()
    db.add(ClaimInteraction(claim_id=claim.claim_id, actor="SYSTEM", action="EVALUATION_RECORDED",
                            payload_json={"evaluation_id": record.evaluation_id, "status": claim.status,
                                          "schema_version": "1.0.0"}))
    if claim.status == "MANUAL_REVIEW" and db.scalar(select(Investigation).where(
        Investigation.claim_id == claim.claim_id, Investigation.status == "OPEN"
    )) is None:
        investigation = Investigation(claim_id=claim.claim_id, status="OPEN", is_simulated=True)
        db.add(investigation)
        db.flush()
        if result:
            for finding in result.get("findings", []):
                db.add(Finding(
                    investigation_id=investigation.investigation_id,
                    finding_code=finding.get("code", "UNKNOWN_FAILURE"),
                    attribution_status="UNRESOLVED",
                    evidence_hashes_json=finding.get("evidence_refs", []),
                    confidence=Decimal(str(finding.get("confidence") or 0)),
                    is_simulated=True,
                ))
    elif claim.status == "APPROVED_PENDING_SETTLEMENT":
        for investigation in db.scalars(select(Investigation).where(
            Investigation.claim_id == claim.claim_id, Investigation.status == "OPEN"
        )).all():
            investigation.status = "CLOSED_APPROVED"
    db.commit()
    db.refresh(record)
    return record


@app.get("/api/insurance/pool", response_model=InsurancePoolSummaryOut)
def insurance_pool_summary(db: Session = Depends(get_db)):
    pool = db.scalar(select(InsurancePool))
    if not pool:
        return {"funded": "0", "paid": "0", "available": "0", "payout_count": 0, "simulated": True}
    entries = db.scalars(select(PoolLedgerEntry).where(PoolLedgerEntry.pool_id == pool.pool_id)).all()
    payouts = [entry for entry in entries if entry.entry_type == "CLAIM_PAYOUT"]
    paid = sum((entry.amount for entry in payouts), Decimal(0))
    return {"funded": str(pool.balance + paid), "paid": str(paid), "available": str(pool.balance), "payout_count": len(payouts), "simulated": pool.is_simulated}


@app.get("/api/insurance/dashboard", response_model=InsuranceDashboardOut)
def insurance_dashboard(db: Session = Depends(get_db)):
    pool = db.scalar(select(InsurancePool))
    claims = db.scalars(select(Claim)).all()
    ledger = db.scalars(select(PoolLedgerEntry)).all()
    payouts = [entry for entry in ledger if entry.entry_type == "CLAIM_PAYOUT"]
    paid = sum((entry.amount for entry in payouts), Decimal(0))
    available = pool.balance if pool else Decimal(0)
    return {
        "funded": available + paid,
        "paid": paid,
        "available": available,
        "payout_count": len(payouts),
        "claims_count": len(claims),
        "pending_review_count": sum(1 for claim in claims if claim.status in {"SUBMITTED", "MANUAL_REVIEW", "INVESTIGATING", "APPROVED_PENDING_SETTLEMENT"}),
        "open_investigations": len(db.scalars(select(Investigation).where(Investigation.status == "OPEN")).all()),
        "pending_appeals": db.scalar(select(func.count(ClaimAppeal.appeal_id)).where(
            ClaimAppeal.status == "PENDING_REVIEW"
        )) or 0,
        "evaluation_count": db.scalar(select(func.count(ClaimEvaluation.evaluation_id))) or 0,
        "evaluator_tokens": sum((item.input_tokens or 0) + (item.output_tokens or 0)
                                 for item in db.scalars(select(ClaimEvaluation)).all()),
        "simulated": True,
    }


@app.get("/api/insurance/investigations")
def list_insurance_investigations(status: str | None = None, db: Session = Depends(get_db)):
    query = select(Investigation).order_by(Investigation.created_at.desc())
    if status:
        query = query.where(Investigation.status == status.upper())
    investigations = db.scalars(query).all()
    return [{"investigation_id": item.investigation_id, "claim_id": item.claim_id,
             "status": item.status, "is_simulated": item.is_simulated,
             "findings": [{"finding_id": f.finding_id, "code": f.finding_code,
                           "attribution_status": f.attribution_status,
                           "evidence_refs": f.evidence_hashes_json, "confidence": str(f.confidence)}
                          for f in db.scalars(select(Finding).where(
                              Finding.investigation_id == item.investigation_id
                          )).all()],
             "created_at": item.created_at} for item in investigations]


@app.get("/api/insurance/dashboard/records")
def insurance_dashboard_records(db: Session = Depends(get_db)):
    """Dashboard detail feed: claim metadata, latest Qwen evaluations, and investigation evidence."""
    claims = db.scalars(select(Claim).order_by(Claim.created_at.desc())).all()
    claim_rows = []
    for claim in claims:
        latest_evaluation = db.scalars(select(ClaimEvaluation).where(
            ClaimEvaluation.claim_id == claim.claim_id
        ).order_by(ClaimEvaluation.created_at.desc())).first()
        claim_rows.append({
            "claim_id": claim.claim_id, "user_id": claim.user_id, "task_id": claim.task_id,
            "policy_id": claim.policy_id, "reason": claim.reason, "status": claim.status,
            "coverage_limit": str(claim.coverage_limit), "deductible": str(claim.deductible),
            "evidence_hash": claim.evidence_hash, "decision_reason": claim.decision_reason,
            "created_at": claim.created_at,
            "latest_evaluation": ({"evaluation_status": latest_evaluation.evaluation_status,
                                   "recommendation": latest_evaluation.recommendation,
                                   "confidence": str(latest_evaluation.confidence) if latest_evaluation.confidence is not None else None,
                                   "model": latest_evaluation.model, "model_version": latest_evaluation.model_version,
                                   "created_at": latest_evaluation.created_at,
                                   "output_json": latest_evaluation.output_json}
                                  if latest_evaluation else None),
        })
    investigation_rows = list_insurance_investigations(db=db)
    return {"claims": claim_rows, "investigations": investigation_rows}


def require_verified_claim_calculation(db: Session, claim: Claim) -> Calculation:
    calculation = db.scalars(select(Calculation).where(Calculation.claim_id == claim.claim_id)
                              .order_by(Calculation.calculation_id.desc())).first()
    lines = db.scalars(select(CalculationLine).where(
        CalculationLine.calculation_id == calculation.calculation_id
    )).all() if calculation else []
    if not calculation or not calculation.is_simulated or not lines:
        raise HTTPException(409, "verified claim calculation is unavailable")
    total = Decimal(0)
    for line in lines:
        usage = db.get(TokenUsageSnapshot, line.usage_id) if line.usage_id else None
        rate = db.get(PricingRate, line.rate_id) if line.rate_id else None
        call = db.get(ModelCall, line.model_call_id)
        schedule = db.get(PricingSchedule, rate.schedule_id) if rate else None
        if (usage is None or usage.usage_status != "VERIFIED" or usage.model_call_id != line.model_call_id
                or call is None or rate is None or schedule is None or not rate.is_simulated
                or not schedule.is_simulated or line.input_tokens != usage.input_tokens
                or line.output_tokens != usage.output_tokens or line.rate_per_million != rate.rate_per_million
                or rate.provider_id != call.provider_id or rate.model_id != call.model_id
                or line.eligible_input_tokens is None or line.eligible_output_tokens is None
                or line.eligible_input_tokens < 0 or line.eligible_output_tokens < 0
                or line.eligible_input_tokens > (usage.input_tokens or 0)
                or line.eligible_output_tokens > (usage.output_tokens or 0)):
            raise HTTPException(409, "claim calculation does not match verified usage and pricing records")
        start = schedule.effective_from
        call_time = call.started_at
        if start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        if call_time.tzinfo is None:
            call_time = call_time.replace(tzinfo=UTC)
        end = schedule.effective_to
        if end is not None and end.tzinfo is None:
            end = end.replace(tzinfo=UTC)
        if start > call_time or (end is not None and call_time >= end):
            raise HTTPException(409, "calculation uses a pricing schedule outside its effective period")
        expected = (Decimal(line.eligible_input_tokens + line.eligible_output_tokens)
                    * rate.rate_per_million / Decimal(1_000_000)).quantize(
                        Decimal("0.000001"), rounding=ROUND_HALF_UP)
        if expected != line.amount:
            raise HTTPException(409, "calculation line amount does not reconcile to its usage and rate")
        total += expected
    if total != calculation.total_amount:
        raise HTTPException(409, "calculation total does not reconcile to its lines")
    return calculation


@app.get("/api/insurance/pricing")
def list_insurance_pricing(db: Session = Depends(get_db)):
    rates = db.scalars(select(PricingRate).order_by(PricingRate.rate_id)).all()
    return [{"rate_id": rate.rate_id, "schedule_id": rate.schedule_id,
             "schedule_name": (db.get(PricingSchedule, rate.schedule_id).schedule_name
                               if db.get(PricingSchedule, rate.schedule_id) else None),
             "provider_id": rate.provider_id, "model_id": rate.model_id,
             "rate_per_million": str(rate.rate_per_million), "simulated": rate.is_simulated}
            for rate in rates]


@app.post("/api/insurance/pricing", status_code=201)
def create_insurance_pricing(payload: InsurancePricingCreate,
                             x_insurance_admin_token: str | None = Header(default=None),
                             db: Session = Depends(get_db)):
    expected_token = os.getenv("INSURANCE_ADMIN_TOKEN", "")
    if not expected_token:
        raise HTTPException(503, "pricing administration is disabled; configure INSURANCE_ADMIN_TOKEN")
    if not x_insurance_admin_token or not secrets.compare_digest(x_insurance_admin_token, expected_token):
        raise HTTPException(403, "valid insurance administrator token required")
    now = datetime.now(UTC)
    # Close prior active simulated schedules for this provider/model so later prices
    # cannot be applied retroactively to earlier model calls.
    prior_rates = db.scalars(select(PricingRate).where(
        PricingRate.provider_id == payload.provider_id,
        PricingRate.model_id == payload.model_id,
        PricingRate.is_simulated.is_(True),
    )).all()
    for prior in prior_rates:
        schedule = db.get(PricingSchedule, prior.schedule_id)
        if schedule and schedule.is_simulated and schedule.effective_to is None:
            schedule.effective_to = now
    schedule = PricingSchedule(schedule_name=payload.schedule_name, effective_from=now,
                               is_simulated=True)
    db.add(schedule)
    db.flush()
    rate = PricingRate(schedule_id=schedule.schedule_id, provider_id=payload.provider_id,
                       model_id=payload.model_id, rate_per_million=payload.rate_per_million,
                       is_simulated=True)
    db.add(rate)
    db.commit()
    db.refresh(rate)
    return {"rate_id": rate.rate_id, "schedule_id": schedule.schedule_id,
            "provider_id": rate.provider_id, "model_id": rate.model_id,
            "rate_per_million": str(rate.rate_per_million), "simulated": True}


@app.post("/api/claims/{claim_id}/investigations", status_code=201)
def open_claim_investigation(claim_id: str, db: Session = Depends(get_db)):
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(404, "claim not found")
    if claim.status not in {"MANUAL_REVIEW", "INVESTIGATING"}:
        raise HTTPException(409, "only claims requiring manual review can be investigated")
    existing = db.scalar(select(Investigation).where(
        Investigation.claim_id == claim_id, Investigation.status == "OPEN"
    ))
    if existing:
        return existing
    investigation = Investigation(claim_id=claim_id, status="OPEN", is_simulated=True)
    claim.status = "INVESTIGATING"
    db.add(investigation)
    db.commit()
    db.refresh(investigation)
    return investigation


@app.post("/api/insurance/investigations/{investigation_id}/decision")
def decide_investigation(investigation_id: str, payload: InvestigationDecision,
                         x_insurance_admin_token: str | None = Header(default=None),
                         db: Session = Depends(get_db)):
    expected_token = os.getenv("INSURANCE_ADMIN_TOKEN", "")
    if not expected_token:
        raise HTTPException(503, "review administration is disabled; configure INSURANCE_ADMIN_TOKEN")
    if not x_insurance_admin_token or not secrets.compare_digest(x_insurance_admin_token, expected_token):
        raise HTTPException(403, "valid insurance administrator token required")
    investigation = db.get(Investigation, investigation_id)
    if not investigation:
        raise HTTPException(404, "investigation not found")
    if investigation.status != "OPEN":
        raise HTTPException(409, "investigation is already closed")
    claim = db.get(Claim, investigation.claim_id)
    if payload.decision == "KEEP_OPEN":
        db.add(ClaimInteraction(claim_id=claim.claim_id, actor="REVIEWER", action="INVESTIGATION_CONTINUED",
                                payload_json={"investigation_id": investigation_id, "reason": payload.reason}))
        db.commit()
        return {"investigation_id": investigation_id, "status": "OPEN", "reason": payload.reason}
    if payload.decision == "APPROVE":
        require_verified_claim_calculation(db, claim)
        task = db.get(Task, claim.task_id)
        requirement = db.scalars(select(Requirement).where(Requirement.task_id == task.task_id)).first()
        version = db.scalars(select(RequirementVersion).where(
            RequirementVersion.requirement_id == requirement.requirement_id,
            RequirementVersion.approval_state == "APPROVED",
            RequirementVersion.readiness_state == "R2",
        ).order_by(RequirementVersion.version_no.desc())).first() if requirement else None
        pre = db.scalars(select(ProjectSnapshot).where(
            ProjectSnapshot.task_id == task.task_id, ProjectSnapshot.snapshot_kind == "PRE"
        )).first()
        if claim.evidence_hash != core_evidence_hash(task, version, pre):
            raise HTTPException(409, "claim evidence no longer matches the Core record")
        investigation.status = "CLOSED_APPROVED"
        claim.status = "APPROVED_PENDING_SETTLEMENT"
    else:
        investigation.status = "CLOSED_REJECTED"
        claim.status = "REJECTED"
    claim.decision_reason = payload.reason
    claim.decision_at = datetime.now(UTC)
    db.add(ClaimInteraction(claim_id=claim.claim_id, actor="REVIEWER", action=f"INVESTIGATION_{payload.decision}",
                            payload_json={"investigation_id": investigation_id, "reason": payload.reason}))
    db.commit()
    return {"investigation_id": investigation_id, "claim_id": claim.claim_id, "status": claim.status,
            "reason": claim.decision_reason}


@app.post("/api/insurance/appeals/{appeal_id}/decision")
def decide_claim_appeal(appeal_id: str, payload: AppealDecision,
                        x_insurance_admin_token: str | None = Header(default=None),
                        db: Session = Depends(get_db)):
    expected_token = os.getenv("INSURANCE_ADMIN_TOKEN", "")
    if not expected_token:
        raise HTTPException(503, "appeal administration is disabled; configure INSURANCE_ADMIN_TOKEN")
    if not x_insurance_admin_token or not secrets.compare_digest(x_insurance_admin_token, expected_token):
        raise HTTPException(403, "valid insurance administrator token required")
    appeal = db.get(ClaimAppeal, appeal_id)
    if appeal is None:
        raise HTTPException(404, "appeal not found")
    if appeal.status != "PENDING_REVIEW":
        raise HTTPException(409, "appeal has already been decided")
    claim = db.get(Claim, appeal.claim_id)
    if payload.decision == "KEEP_OPEN":
        appeal.decision_reason = payload.reason
        db.add(ClaimInteraction(claim_id=claim.claim_id, actor="REVIEWER", action="APPEAL_REVIEW_CONTINUED",
                                payload_json={"appeal_id": appeal_id, "reason": payload.reason}))
        db.commit()
        return {"appeal_id": appeal_id, "status": appeal.status, "reason": payload.reason}
    if payload.decision == "APPROVE":
        require_verified_claim_calculation(db, claim)
        appeal.status = "APPROVED"
        claim.status = "APPROVED_PENDING_SETTLEMENT"
    else:
        appeal.status = "REJECTED"
        claim.status = "REJECTED"
    now = datetime.now(UTC)
    appeal.decision_reason = payload.reason
    appeal.decided_at = now
    claim.decision_reason = payload.reason
    claim.decision_at = now
    db.add(ClaimInteraction(claim_id=claim.claim_id, actor="REVIEWER", action=f"APPEAL_{payload.decision}",
                            payload_json={"appeal_id": appeal_id, "reason": payload.reason}))
    db.commit()
    return {"appeal_id": appeal_id, "claim_id": claim.claim_id, "status": appeal.status,
            "claim_status": claim.status, "reason": appeal.decision_reason}


@app.get("/api/insurance/wallet/{user_id}")
def insurance_wallet(user_id: str, db: Session = Depends(get_db)):
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
    if wallet is None:
        return {"user_id": user_id, "balance": "0", "simulated": True, "entries": []}
    entries = db.scalars(select(WalletLedgerEntry).where(WalletLedgerEntry.wallet_id == wallet.wallet_id)
                          .order_by(WalletLedgerEntry.occurred_at.desc())).all()
    return {"user_id": user_id, "balance": str(wallet.balance), "simulated": wallet.is_simulated,
            "entries": entries}


@app.get("/api/insurance/settlements/ledger")
def insurance_settlement_ledger(db: Session = Depends(get_db)):
    return db.scalars(select(PoolLedgerEntry).order_by(PoolLedgerEntry.occurred_at.desc())).all()


@app.post("/api/claims/{claim_id}/simulate-settlement", response_model=SimulatedSettlementOut)
def simulate_settlement(claim_id: str, db: Session = Depends(get_db)):
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(404, "claim not found")
    task = db.get(Task, claim.task_id)
    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task.task_id)).first()
    requirement_version = None
    if requirement:
        requirement_version = db.scalars(
            select(RequirementVersion).where(
                RequirementVersion.requirement_id == requirement.requirement_id,
                RequirementVersion.approval_state == "APPROVED",
                RequirementVersion.readiness_state == "R2",
            ).order_by(RequirementVersion.version_no.desc())
        ).first()
    pre_snapshot = db.scalars(
        select(ProjectSnapshot).where(
            ProjectSnapshot.task_id == task.task_id,
            ProjectSnapshot.snapshot_kind == "PRE",
        )
    ).first()
    if claim.evidence_hash != core_evidence_hash(task, requirement_version, pre_snapshot):
        raise HTTPException(409, "claim evidence no longer matches the Core record")
    if not claim.is_simulated:
        raise HTTPException(409, "non-simulated settlement is forbidden")
    idempotency_key = f"settle-{claim_id}"
    existing_pool = db.scalar(
        select(PoolLedgerEntry).where(PoolLedgerEntry.idempotency_key == idempotency_key)
    )
    if existing_pool:
        return {"claim_id": claim_id, "status": "SETTLED", "amount": existing_pool.amount,
                "policy_id": claim.policy_id, "deductible_applied": claim.deductible,
                "coverage_limit": claim.coverage_limit, "simulated": True}
    if claim.status != "APPROVED_PENDING_SETTLEMENT":
        raise HTTPException(409, "claim has not passed the evaluation and usage gates")
    calculation = db.scalars(select(Calculation).where(Calculation.claim_id == claim_id)
                              .order_by(Calculation.calculation_id.desc())).first()
    if not calculation:
        raise HTTPException(409, "verified claim calculation is unavailable")
    payout = min(max(Decimal(0), calculation.total_amount - claim.deductible), claim.coverage_limit)
    if payout <= 0:
        raise HTTPException(422, "calculated liability is zero or fully absorbed by the policy deductible")
    settled_sibling = db.scalar(
        select(Claim).where(
            Claim.task_id == claim.task_id,
            Claim.claim_id != claim_id,
            Claim.status == "SETTLED",
        )
    )
    if settled_sibling:
        raise HTTPException(409, "another claim for this task is already settled")
    pool = db.scalar(select(InsurancePool))
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == claim.user_id))
    if not pool or not wallet:
        raise HTTPException(409, "simulation pool or wallet unavailable")
    if pool.balance < payout:
        raise HTTPException(409, "insufficient simulated pool reserve")
    try:
        pool.balance -= payout
        wallet.balance += payout
        db.add(PoolLedgerEntry(
            pool_id=pool.pool_id,
            claim_id=claim_id,
            entry_type="CLAIM_PAYOUT",
            amount=payout,
            idempotency_key=idempotency_key,
            is_simulated=True,
        ))
        db.add(WalletLedgerEntry(
            wallet_id=wallet.wallet_id,
            claim_id=claim_id,
            entry_type="CREDIT",
            amount=payout,
            idempotency_key=f"wallet-{idempotency_key}",
            is_simulated=True,
        ))
        claim.status = "SETTLED"
        claim.decision_at = datetime.now(UTC)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"claim_id": claim_id, "status": "SETTLED", "amount": payout,
            "policy_id": claim.policy_id, "deductible_applied": claim.deductible,
            "coverage_limit": claim.coverage_limit, "simulated": True}
