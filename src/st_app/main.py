from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db, verify_migrations
from .models import (
    AcceptanceCriterion,
    ChangeManifest,
    ChangeManifestEntry,
    Claim,
    ClarificationAnswer,
    ClarificationQuestion,
    ContextSnapshot,
    ContextSnapshotItem,
    CriterionEvaluation,
    EvaluationRun,
    InsurancePool,
    MemoryEntry,
    PoolLedgerEntry,
    Project,
    ProjectContextItem,
    ProjectSnapshot,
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
    ClarificationAnswerCreate,
    ClarificationQuestionCreate,
    ContextClassificationUpdate,
    ContextSnapshotOut,
    EvaluationRequest,
    ProjectCreate,
    ProjectOut,
    RejectionCreate,
    RequirementDraft,
    RequirementFindingCreate,
    RequirementVersionOut,
    RoutingOut,
    RoutingRequest,
    SuccessorVersionCreate,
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
    latest_requirement_version_for_task,
    manifest_hash,
    snapshot_directory,
)
from .tools import TOOL_REGISTRY, execute_tool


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
    task = db.get(Task, requirement.task_id)
    project = db.get(Project, task.project_id)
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
    approved_version = latest_requirement_version_for_task(db, payload.task_id)
    if approved_version is None or not is_explicitly_approved_r2_requirement_version(
        db, payload.task_id, approved_version
    ):
        raise HTTPException(409, "tool execution requires the current approved R2 requirement version")
    if (
        execution is not None
        and execution.requirement_version_id != approved_version.requirement_version_id
    ):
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
    version = latest_requirement_version_for_task(db, task_id)
    if version is None:
        raise HTTPException(409, "execution blocked: requirement version is missing")
    if not is_explicitly_approved_r2_requirement_version(db, task_id, version):
        raise HTTPException(409, "execution blocked: requirement is not approved R2")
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
        manifest_json={"items": items},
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


@app.post("/api/claims")
def create_claim(payload: ClaimCreate, response: Response, db: Session = Depends(get_db)):
    if not db.get(UserAccount, payload.user_id):
        raise HTTPException(404, "user not found")
    task = db.get(Task, payload.task_id)
    if not task:
        raise HTTPException(404, "task not found")
    if task.user_id != payload.user_id:
        raise HTTPException(403, "claimant does not own the task")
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
        if existing.user_id != payload.user_id or existing.task_id != payload.task_id:
            raise HTTPException(409, "idempotency key is already in use")
        response.status_code = 200
        return existing
    claim = Claim(**payload.model_dump())
    db.add(claim)
    db.flush()
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == payload.user_id))
    if not wallet:
        wallet = Wallet(user_id=payload.user_id, balance=Decimal(0), is_simulated=True)
        db.add(wallet)
    pool = db.scalar(select(InsurancePool))
    if not pool:
        pool = InsurancePool(name="Mock ST Pool", balance=Decimal(100000), is_simulated=True)
        db.add(pool)
    db.commit()
    db.refresh(claim)
    response.status_code = 201
    return claim


@app.post("/api/claims/{claim_id}/simulate-settlement")
def simulate_settlement(claim_id: str, amount: str, db: Session = Depends(get_db)):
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
    try:
        payout = Decimal(amount)
    except Exception as exc:
        raise HTTPException(422, "amount must be decimal") from exc
    if not payout.is_finite() or payout <= 0:
        raise HTTPException(422, "amount must be positive")
    idempotency_key = f"settle-{claim_id}"
    existing_pool = db.scalar(
        select(PoolLedgerEntry).where(PoolLedgerEntry.idempotency_key == idempotency_key)
    )
    if existing_pool:
        if existing_pool.amount != payout:
            raise HTTPException(409, "claim is already settled with a different amount")
        return {"claim_id": claim_id, "status": "SETTLED", "amount": str(payout), "simulated": True}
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
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"claim_id": claim_id, "status": "SETTLED", "amount": str(payout), "simulated": True}
