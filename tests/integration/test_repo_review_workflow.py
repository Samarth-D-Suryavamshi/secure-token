from fastapi.testclient import TestClient  # noqa: F401

from src.st_app.main import app
from src.st_app.providers import OllamaAdapter
from tests.support import ActorClient

client = ActorClient(app)

SAMPLE_REVIEW = """## Original User Request
Add input validation.

## Explicit Requirements
- Validate user payloads.

## Repository-Derived Findings
- Finding: `app.py` lacks validation.

## Model Recommendations
- Recommendation: Add Pydantic schema in `app.py`.

## Expected Outcomes
- Invalid payloads return 422.

## Scope and Exclusions
- Scope: `app.py` only.

## Constraints and Assumptions
- Python 3.11+.

## Proposed User Journey and Implementation Flow
1. Submit payload -> validate -> persist.

## Measurable Acceptance Criteria
- Unit tests pass.

## Open Questions
- None.
"""


def _setup_project_and_task(repo_path: str, raw_request: str = "Add input validation"):
    user = client.post("/api/users", params={"display_name": "Review User"}).json()
    project = client.post(
        "/api/projects",
        json={
            "owner_user_id": user["user_id"],
            "name": "Review Project",
            "repository_path": repo_path,
            "is_authorized": True,
        },
    ).json()
    task = client.post(
        "/api/tasks",
        json={"project_id": project["project_id"], "user_id": user["user_id"], "raw_request": raw_request},
    ).json()
    return user, project, task


def test_repo_analysis_qwen_review_versioning_and_gates(monkeypatch, tmp_path):
    (tmp_path / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (tmp_path / "secret.py").write_text("api_key = 'super-secret-value'\n", encoding="utf-8")
    (tmp_path / "binary.bin").write_bytes(b"\x00\x01\x02")

    captured_prompts: list[str] = []

    def fake_infer(self, prompt: str, model: str, timeout_seconds: float = 30.0, **_k):
        captured_prompts.append(prompt)
        return {"response": SAMPLE_REVIEW}

    monkeypatch.setattr(OllamaAdapter, "infer", fake_infer)

    user, _, task = _setup_project_and_task(str(tmp_path))
    task_id = task["task_id"]

    res = client.post(f"/api/tasks/{task_id}/analyze-review")
    assert res.status_code == 200
    body = res.json()
    assert body["review_version"] == "1.0"
    assert body["approval_state"] == "PENDING"
    assert body["is_empty"] is False
    assert any(item["path"] == "binary.bin" for item in body["skipped_files"])
    assert "super-secret-value" not in captured_prompts[0]
    assert "[REDACTED SECRET]" in captured_prompts[0]

    # Document generation & handoff blocked before approval
    assert client.post(f"/api/tasks/{task_id}/generate-documents").status_code == 409
    assert client.post(f"/api/tasks/{task_id}/handoff").status_code == 409

    # Approve v1.0
    v1_id = body["requirement_version_id"]
    approved = client.post(f"/api/requirements/{v1_id}/approve", json={"approved_by": user["user_id"]})
    assert approved.status_code == 200

    # Edit & reevaluate -> v1.1 (PENDING, invalidates prior acceptance)
    reeval = client.post(
        f"/api/tasks/{task_id}/review/reevaluate",
        json={"markdown": SAMPLE_REVIEW + "\n- Extra requirement\n", "actor_user_id": user["user_id"]},
    )
    assert reeval.status_code == 200
    v2 = reeval.json()
    assert v2["version_no"] == 2
    assert v2["approval_state"] == "PENDING"

    # Blocked again until v1.1 is approved
    assert client.post(f"/api/tasks/{task_id}/generate-documents").status_code == 409

    # Approve v1.1 -> generate documents -> handoff -> post-snapshot & evaluation
    assert client.post(f"/api/requirements/{v2['requirement_version_id']}/approve", json={"approved_by": user["user_id"]}).status_code == 200
    docs = client.post(f"/api/tasks/{task_id}/generate-documents")
    assert docs.status_code == 200
    assert "prd" in docs.json()["documents"]

    handoff = client.post(f"/api/tasks/{task_id}/handoff")
    assert handoff.status_code == 200, handoff.text
    assert handoff.json()["evaluation_status"] == "INCONCLUSIVE"  # no executable check declared


def test_repo_analysis_handles_empty_repo_missing_repo_and_model_failure(monkeypatch, tmp_path):
    # Empty repo succeeds with is_empty=True when Qwen responds
    monkeypatch.setattr(OllamaAdapter, "infer", lambda self, prompt, model, timeout_seconds=30.0, **_k: {"response": SAMPLE_REVIEW})
    _, _, empty_task = _setup_project_and_task(str(tmp_path), "Empty repo check")
    empty_res = client.post(f"/api/tasks/{empty_task['task_id']}/analyze-review")
    assert empty_res.status_code == 200
    assert empty_res.json()["is_empty"] is True

    # Model failure returns 502
    def failing_infer(self, prompt: str, model: str, timeout_seconds: float = 30.0, **_k):
        raise RuntimeError("Ollama connection refused")

    monkeypatch.setattr(OllamaAdapter, "infer", failing_infer)
    _, _, fail_task = _setup_project_and_task(str(tmp_path), "Model failure check")
    fail_res = client.post(f"/api/tasks/{fail_task['task_id']}/analyze-review")
    assert fail_res.status_code == 502

    # Missing/deleted repository path returns 422
    repo_dir = tmp_path / "to_delete"
    repo_dir.mkdir()
    _, _, missing_task = _setup_project_and_task(str(repo_dir), "Missing repo check")
    repo_dir.rmdir()
    missing_res = client.post(f"/api/tasks/{missing_task['task_id']}/analyze-review")
    assert missing_res.status_code == 422


def test_missing_repo_secondary_db_error_preserves_primary_422_and_logs(monkeypatch, tmp_path, caplog):
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    repo_dir = tmp_path / "gone"
    repo_dir.mkdir()
    _, _, task = _setup_project_and_task(str(repo_dir), "Missing repo with DB lock")
    repo_dir.rmdir()

    def failed_commit(self):
        raise OperationalError("COMMIT", {}, Exception("database is unavailable"))

    monkeypatch.setattr(Session, "commit", failed_commit)
    res = client.post(f"/api/tasks/{task['task_id']}/analyze-review")
    assert res.status_code == 422
    assert "missing or inaccessible" in res.json()["detail"].lower()
    assert "Failed to persist ANALYSIS_FAILED" in caplog.text
