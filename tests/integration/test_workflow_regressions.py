import threading
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient  # noqa: F401
from tests.support import ActorClient

from src.st_app import main
from src.st_app.database import SessionLocal
from src.st_app.models import Claim, RequirementSourceSnapshot, Task
from src.st_app.providers import OllamaAdapter
from src.st_app.services import core_evidence_hash

client = ActorClient(main.app)


def new_task(workspace, request="Add input validation"):
    user = client.post("/api/users", params={"display_name": "Regression"}).json()["user_id"]
    project = client.post("/api/projects", json={
        "owner_user_id": user, "name": "p", "repository_path": str(workspace), "is_authorized": True,
    }).json()["project_id"]
    task = client.post("/api/tasks", json={"project_id": project, "user_id": user, "raw_request": request})
    return user, task.json()["task_id"]


def new_claim(user, task, **fields):
    with SessionLocal() as db:
        evidence = core_evidence_hash(db.get(Task, task), None, None)
    response = client.post("/api/claims", json={
        "user_id": user, "task_id": task, "idempotency_key": uuid4().hex, "evidence_hash": evidence, **fields,
    })
    return response.json()["claim_id"]


def set_claim(claim_id, **fields):
    with SessionLocal() as db:
        claim = db.get(Claim, claim_id)
        for name, value in fields.items():
            setattr(claim, name, value)
        db.commit()


def test_post_snapshot_runs_the_task_evaluator(tmp_path, monkeypatch):
    async def passing(requirement, _manifest, _evidence):
        return {"model": "stub", "results": [
            {"criterion_code": c["criterion_code"], "status": "PASS", "reason": "Looks complete to me.", "evidence_paths": []}
            for c in requirement["criteria"]
        ]}

    monkeypatch.setattr(main, "evaluate_task_with_ollama", passing)
    user, task = new_task(tmp_path)
    version = client.post(f"/api/tasks/{task}/requirements", json={
        "title": "t", "description": "Add a file.", "formal_spec_json": {"language": "python"},
        "acceptance_criteria": [{"criterion_code": "M", "description": "m"}],
    }).json()["requirement_version_id"]
    assert client.post(f"/api/requirements/{version}/approve", json={"approved_by": user}).status_code == 200
    assert client.post(f"/api/tasks/{task}/snapshot").status_code == 200
    evaluation = client.post(f"/api/tasks/{task}/snapshots/post").json()["automatic_evaluation"]
    # The evaluator runs, but model advice alone can never grant PASS.
    assert (evaluation["status"], evaluation["error"]) == ("INCONCLUSIVE", None)
    assert evaluation["criteria"][0]["advisory"] is None or evaluation["criteria"][0]["advisory"]["status"] == "PASS"


def test_first_review_version_can_be_handed_off_once_per_task(tmp_path, monkeypatch):
    monkeypatch.setattr(OllamaAdapter, "infer",
                        lambda self, prompt, model, timeout_seconds=300.0: {"response": "## Review"})
    (tmp_path / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (tmp_path / "binary.bin").write_bytes(b"\x00\x01")
    (tmp_path / "secret.py").write_text("api_key = 'value'\n", encoding="utf-8")
    # Two tasks with identical content must not collide on the handoff package hash.
    for _ in range(2):
        user, task = new_task(tmp_path, "Identical request")
        version = client.post(f"/api/tasks/{task}/analyze-review").json()["requirement_version_id"]
        client.post(f"/api/requirements/{version}/approve", json={"approved_by": user})
        assert client.post(f"/api/tasks/{task}/generate-documents").status_code == 200
        handoff = client.post(f"/api/tasks/{task}/handoff")
        assert handoff.status_code == 200, handoff.text
        assert client.post(f"/api/tasks/{task}/handoff").status_code == 409
        snapshots = client.get(f"/api/tasks/{task}/snapshots").json()
        before, after = (
            {item["path"]: item["sha256"] for item in snapshot["manifest_json"]["items"]}
            for snapshot in snapshots
        )
        assert before == after, "an unchanged repository must produce an unchanged manifest"


def test_missing_handoff_is_empty_not_an_error(tmp_path):
    user, task = new_task(tmp_path)
    response = client.get(f"/api/tasks/{task}/harness/handoff", params={"actor_user_id": user})
    assert (response.status_code, response.json()) == (200, None)


def test_new_accepted_review_supersedes_the_old_handoff(tmp_path, monkeypatch):
    async def no_web(_raw):
        return [], "NOT_CONFIGURED"

    async def review(*_args, **_kwargs):
        empty = {key: [] for key in (
            "user_requirements", "repository_findings", "recommendations", "outcomes", "scope_in",
            "scope_out", "constraints", "assumptions", "proposed_flow", "open_questions")}
        return {"title": "T", "acceptance_criteria": [uuid4().hex], **empty}

    async def documents(_review):
        return [{"document_type": "PRD", "content_markdown": "# Scope"}]

    monkeypatch.setattr(main, "_web_recommendation_sources", no_web)
    monkeypatch.setattr(main, "generate_requirements_review_with_ollama", review)
    monkeypatch.setattr(main, "generate_project_documents_with_ollama", documents)
    user, task = new_task(tmp_path)
    actor = {"actor_user_id": user}

    def accept_new_review():
        row = client.post(f"/api/tasks/{task}/requirements/reviews", params=actor).json()
        assert client.post(f"/api/requirements/reviews/{row['review_id']}/accept", json={
            "accepted_by": user, "document_sha256": row["document_sha256"],
        }).status_code == 200
        return row["review_id"]

    def hand_off(review_id):
        docs = client.post(f"/api/requirements/reviews/{review_id}/documents/generate", params=actor).json()
        client.post(f"/api/tasks/{task}/documents/accept", json={
            "accepted_by": user, "document_ids": [doc["document_id"] for doc in docs],
        })
        return client.post(f"/api/tasks/{task}/harness/handoff", params=actor).json()["handoff_id"]

    tool = {"task_id": task, "user_id": user, "tool_name": "list_directory", "arguments": {"path": "."}}
    first = hand_off(accept_new_review())
    second_review = accept_new_review()
    assert client.post("/api/tools/execute", json=tool).status_code == 409
    assert hand_off(second_review) != first
    assert client.post("/api/tools/execute", json=tool).status_code == 200


def test_repository_analysis_does_not_report_false_truncation(tmp_path):
    (tmp_path / "bom.md").write_bytes("\ufeffhello".encode())
    (tmp_path / "accent.md").write_bytes("caf\u00e9".encode())
    _, task = new_task(tmp_path)
    with SessionLocal() as db:
        row = db.get(Task, task)
        source = db.query(RequirementSourceSnapshot).filter_by(task_id=task).one()
        _, analysis = main._repository_analysis_context(db.get(main.Project, row.project_id), source)
    assert (analysis["status"], analysis["skipped_files"]) == ("ANALYZED", [])


def test_non_terminal_investigation_decisions_do_not_reject_the_claim(tmp_path, monkeypatch):
    monkeypatch.setenv("INSURANCE_ADMIN_TOKEN", "test-admin")
    user, task = new_task(tmp_path)
    claim = new_claim(user, task)
    set_claim(claim, status="MANUAL_REVIEW")
    investigation = client.post(f"/api/claims/{claim}/investigations").json()["investigation_id"]
    for decision in ("REQUEST_EVIDENCE", "ESCALATE"):
        response = client.post(
            f"/api/insurance/investigations/{investigation}/decision",
            headers={"X-Insurance-Admin-Token": "test-admin"},
            json={"decision": decision, "reason": "need more"},
        )
        assert response.json()["status"] == "OPEN"
    assert client.get(f"/api/claims/{claim}").json()["status"] == "INVESTIGATING"


def test_appeal_submission_is_idempotent(tmp_path):
    user, task = new_task(tmp_path)
    claim = new_claim(user, task)
    set_claim(claim, status="REJECTED", decision_at=datetime.now(UTC))
    body = {"user_id": user, "idempotency_key": uuid4().hex, "statement": "please review"}
    first = client.post(f"/api/claims/{claim}/appeals", json=body)
    replay = client.post(f"/api/claims/{claim}/appeals", json=body)
    assert (first.status_code, replay.status_code) == (201, 201)
    assert first.json()["appeal_id"] == replay.json()["appeal_id"]


def test_settled_claim_cannot_be_re_evaluated(tmp_path):
    user, task = new_task(tmp_path)
    first = new_claim(user, task, coverage_limit="10")
    second = new_claim(user, task, coverage_limit="10")
    assert client.post(f"/api/claims/{first}/simulate-settlement").status_code == 200
    assert client.post(f"/api/claims/{first}/evaluate").status_code == 409
    assert client.post(f"/api/claims/{second}/simulate-settlement").status_code == 409


def test_concurrent_settlements_do_not_lose_pool_updates(tmp_path):
    claims = []
    for _ in range(6):
        user, task = new_task(tmp_path)
        claims.append(new_claim(user, task, coverage_limit="10"))
    before = Decimal(client.get("/api/insurance/pool").json()["available"])
    codes = []
    threads = [
        threading.Thread(target=lambda c=c: codes.append(
            client.post(f"/api/claims/{c}/simulate-settlement").status_code))
        for c in claims
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert codes == [200] * 6
    assert before - Decimal(client.get("/api/insurance/pool").json()["available"]) == Decimal(60)


def test_unknown_criticality_is_a_validation_error(tmp_path):
    _, task = new_task(tmp_path)
    response = client.post(f"/api/tasks/{task}/requirements", json={
        "title": "t", "description": "d",
        "acceptance_criteria": [{"description": "d", "criticality": "BOGUS"}],
    })
    assert response.status_code == 422
