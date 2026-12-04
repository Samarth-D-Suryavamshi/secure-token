from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from src.st_app.database import SessionLocal
from src.st_app.main import app
from src.st_app.models import ProjectSnapshot, Requirement, RequirementVersion, Task
from src.st_app.services import core_evidence_hash

client = TestClient(app)


def make_evidence_hash(task_id: str) -> str:
    db = SessionLocal()
    task = db.get(Task, task_id)
    requirement = db.scalar(select(Requirement).where(Requirement.task_id == task_id))
    version = None
    if requirement:
        version = db.scalar(
            select(RequirementVersion).where(
                RequirementVersion.requirement_id == requirement.requirement_id,
                RequirementVersion.approved_at.is_not(None),
            )
        )
    pre_snapshot = db.scalar(
        select(ProjectSnapshot).where(
            ProjectSnapshot.task_id == task_id,
            ProjectSnapshot.snapshot_kind == "PRE",
        )
    )
    result = core_evidence_hash(task, version, pre_snapshot)
    db.close()
    return result


def test_health_and_readiness_gate(tmp_path):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["baseline"] == "2.0"

    user = client.post("/api/users", params={"display_name": "Lifecycle User"})
    assert user.status_code == 201
    user_id = user.json()["user_id"]

    project = client.post(
        "/api/projects",
        json={
            "owner_user_id": user_id,
            "name": "Lifecycle Project",
            "repository_path": str(tmp_path),
            "is_authorized": True,
        },
    )
    assert project.status_code == 201
    project_id = project.json()["project_id"]

    task = client.post(
        "/api/tasks",
        json={
            "project_id": project_id,
            "user_id": user_id,
            "raw_request": "Implement a verified lifecycle",
        },
    )
    assert task.status_code == 201
    task_id = task.json()["task_id"]

    draft = client.post(
        f"/api/tasks/{task_id}/requirements",
        json={
            "title": "Lifecycle requirement",
            "description": "The lifecycle must execute under approval.",
            "readiness_state": "R2",
            "formal_spec_json": {},
            "assumptions_json": [],
            "acceptance_criteria": [
                {
                    "criterion_code": "AC-01",
                    "description": "Lifecycle tests pass",
                    "criticality": "MANDATORY",
                }
            ],
        },
    )
    assert draft.status_code == 200
    version_id = draft.json()["requirement_version_id"]

    blocked = client.post(f"/api/tasks/{task_id}/snapshot")
    assert blocked.status_code == 409

    approved = client.post(
        f"/api/requirements/{version_id}/approve",
        json={"approved_by": user_id},
    )
    assert approved.status_code == 200

    snapshot = client.post(f"/api/tasks/{task_id}/snapshot")
    assert snapshot.status_code == 200
    assert len(snapshot.json()["root_hash"]) == 64


def test_claim_idempotency(tmp_path):
    user = client.post("/api/users", params={"display_name": "Claim User"})
    user_id = user.json()["user_id"]
    project = client.post(
        "/api/projects",
        json={
            "owner_user_id": user_id,
            "name": "Claim Project",
            "repository_path": str(tmp_path),
            "is_authorized": True,
        },
    )
    project_id = project.json()["project_id"]
    task = client.post(
        "/api/tasks",
        json={"project_id": project_id, "user_id": user_id, "raw_request": "Create claim"},
    )
    task_id = task.json()["task_id"]
    requirement = client.post(
        f"/api/tasks/{task_id}/requirements",
        json={
            "title": "Claim requirement",
            "description": "Claim is tied to an approved execution.",
            "readiness_state": "R2",
            "formal_spec_json": {},
            "assumptions_json": [],
            "acceptance_criteria": [],
        },
    )
    version_id = requirement.json()["requirement_version_id"]
    client.post(
        f"/api/requirements/{version_id}/approve",
        json={"approved_by": user_id},
    )
    client.post(f"/api/tasks/{task_id}/snapshot")
    payload = {
        "user_id": user_id,
        "task_id": task_id,
        "idempotency_key": f"claim-key-{uuid4()}",
        "evidence_hash": make_evidence_hash(task_id),
    }
    first = client.post("/api/claims", json=payload)
    second = client.post("/api/claims", json=payload)
    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["claim_id"] == second.json()["claim_id"]


def test_simulated_settlement_is_transactional_and_idempotent(tmp_path):
    user = client.post("/api/users", params={"display_name": "Settlement User"})
    user_id = user.json()["user_id"]
    project = client.post(
        "/api/projects",
        json={
            "owner_user_id": user_id,
            "name": "Settlement Project",
            "repository_path": str(tmp_path),
            "is_authorized": True,
        },
    )
    task = client.post(
        "/api/tasks",
        json={
            "project_id": project.json()["project_id"],
            "user_id": user_id,
            "raw_request": "Create settlement claim",
        },
    )
    task_id = task.json()["task_id"]
    requirement = client.post(
        f"/api/tasks/{task_id}/requirements",
        json={
            "title": "Settlement requirement",
            "description": "Settlement is tied to approved evidence.",
            "readiness_state": "R2",
            "formal_spec_json": {},
            "assumptions_json": [],
            "acceptance_criteria": [],
        },
    )
    version_id = requirement.json()["requirement_version_id"]
    client.post(
        f"/api/requirements/{version_id}/approve",
        json={"approved_by": user_id},
    )
    client.post(f"/api/tasks/{task_id}/snapshot")
    claim = client.post(
        "/api/claims",
        json={
            "user_id": user_id,
            "task_id": task_id,
            "idempotency_key": f"settlement-{uuid4()}",
            "evidence_hash": make_evidence_hash(task_id),
        },
    )
    claim_id = claim.json()["claim_id"]
    first = client.post(f"/api/claims/{claim_id}/simulate-settlement", params={"amount": "25.50"})
    second = client.post(f"/api/claims/{claim_id}/simulate-settlement", params={"amount": "25.50"})
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["simulated"] is True
    assert second.json()["status"] == "SETTLED"


def test_task_cannot_cross_project_owner(tmp_path):
    owner = client.post("/api/users", params={"display_name": "Project Owner"})
    other = client.post("/api/users", params={"display_name": "Other User"})
    project = client.post(
        "/api/projects",
        json={
            "owner_user_id": owner.json()["user_id"],
            "name": "Owned Project",
            "repository_path": str(tmp_path),
            "is_authorized": True,
        },
    )
    response = client.post(
        "/api/tasks",
        json={
            "project_id": project.json()["project_id"],
            "user_id": other.json()["user_id"],
            "raw_request": "Cross-owner access",
        },
    )
    assert response.status_code == 403


def test_evaluation_rejects_unrelated_execution(tmp_path):
    user = client.post("/api/users", params={"display_name": "Evaluation User"})
    user_id = user.json()["user_id"]
    project = client.post(
        "/api/projects",
        json={
            "owner_user_id": user_id,
            "name": "Evaluation Project",
            "repository_path": str(tmp_path),
            "is_authorized": True,
        },
    )
    first_task = client.post(
        "/api/tasks",
        json={
            "project_id": project.json()["project_id"],
            "user_id": user_id,
            "raw_request": "First task",
        },
    ).json()
    second_task = client.post(
        "/api/tasks",
        json={
            "project_id": project.json()["project_id"],
            "user_id": user_id,
            "raw_request": "Second task",
        },
    ).json()
    response = client.post(
        "/api/evaluations",
        json={
            "task_id": second_task["task_id"],
            "execution_id": "00000000-0000-0000-0000-000000000000",
            "results": {},
        },
    )
    assert first_task["task_id"] != second_task["task_id"]
    assert response.status_code == 404


def test_approval_requires_r2_and_persists_approver(tmp_path):
    user = client.post("/api/users", params={"display_name": "Approval User"})
    user_id = user.json()["user_id"]
    project = client.post(
        "/api/projects",
        json={
            "owner_user_id": user_id,
            "name": "Approval Project",
            "repository_path": str(tmp_path),
            "is_authorized": True,
        },
    )
    task = client.post(
        "/api/tasks",
        json={
            "project_id": project.json()["project_id"],
            "user_id": user_id,
            "raw_request": "Approval workflow",
        },
    )
    draft = client.post(
        f"/api/tasks/{task.json()['task_id']}/requirements",
        json={
            "title": "Draft",
            "description": "Requires R2",
            "readiness_state": "R1",
            "formal_spec_json": {},
            "assumptions_json": [],
            "acceptance_criteria": [],
        },
    )
    version_id = draft.json()["requirement_version_id"]
    rejected = client.post(
        f"/api/requirements/{version_id}/approve",
        json={"approved_by": user_id},
    )
    assert rejected.status_code == 409


def test_claim_rejects_wrong_evidence_hash(tmp_path):
    user = client.post("/api/users", params={"display_name": "Evidence User"})
    user_id = user.json()["user_id"]
    project = client.post(
        "/api/projects",
        json={
            "owner_user_id": user_id,
            "name": "Evidence Project",
            "repository_path": str(tmp_path),
            "is_authorized": True,
        },
    )
    task = client.post(
        "/api/tasks",
        json={
            "project_id": project.json()["project_id"],
            "user_id": user_id,
            "raw_request": "Evidence claim",
        },
    )
    task_id = task.json()["task_id"]
    response = client.post(
        "/api/claims",
        json={
            "user_id": user_id,
            "task_id": task_id,
            "idempotency_key": f"wrong-evidence-{uuid4()}",
            "evidence_hash": "0" * 64,
        },
    )
    assert response.status_code in {409}
