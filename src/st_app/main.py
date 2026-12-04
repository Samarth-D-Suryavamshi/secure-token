from contextlib import asynccontextmanager
from datetime import UTC
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db, verify_migrations
from .models import (
    AcceptanceCriterion,
    Claim,
    ContextSnapshot,
    ContextSnapshotItem,
    CriterionEvaluation,
    EvaluationRun,
    InsurancePool,
    PoolLedgerEntry,
    Project,
    ProjectSnapshot,
    Requirement,
    RequirementVersion,
    Task,
    UserAccount,
    Wallet,
    WalletLedgerEntry,
    WorkflowExecution,
)
from .schemas import (
    ApprovalRequest,
    ClaimCreate,
    ContextSnapshotOut,
    EvaluationRequest,
    ProjectCreate,
    ProjectOut,
    RequirementDraft,
    RequirementVersionOut,
    RoutingOut,
    RoutingRequest,
    TaskCreate,
    TaskOut,
)
from .services import (
    canonical_requirement_hash,
    core_evidence_hash,
    fixed_route,
    hard_gate,
    snapshot_directory,
)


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



@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "baseline": "2.0"}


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
    requirement = Requirement(
        task_id=task_id,
        stable_identifier=f"REQ-{task_id[:8].upper()}",
        title=payload.title,
    )
    db.add(requirement)
    db.flush()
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
    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task_id)).first()
    if requirement:
        version = db.scalars(
            select(RequirementVersion).where(
                RequirementVersion.requirement_id == requirement.requirement_id
            )
        ).first()
        if not version or version.approval_state != "APPROVED" or version.readiness_state != "R2":
            raise HTTPException(409, "execution blocked: requirement is not approved R2")
    else:
        raise HTTPException(409, "execution blocked: requirement version is missing")
    root_hash, items = snapshot_directory(Path(project.repository_path), project.project_id)
    snapshot = ContextSnapshot(project_id=project.project_id, root_hash=root_hash)
    db.add(snapshot)
    db.flush()
    for item in items:
        db.add(ContextSnapshotItem(
            context_snapshot_id=snapshot.context_snapshot_id,
            file_path=item["path"],
            sha256=item["sha256"],
            state="CURRENT",
        ))
    pre = ProjectSnapshot(
        task_id=task_id,
        snapshot_kind="PRE",
        snapshot_hash=root_hash,
        manifest_json={"items": items},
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
                evidence_json={"source": "deterministic"},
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
            )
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
            )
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
    if payout <= 0:
        raise HTTPException(422, "amount must be positive")
    idempotency_key = f"settle-{claim_id}"
    existing_pool = db.scalar(
        select(PoolLedgerEntry).where(PoolLedgerEntry.idempotency_key == idempotency_key)
    )
    if existing_pool:
        return {"claim_id": claim_id, "status": "SETTLED", "amount": str(payout), "simulated": True}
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
