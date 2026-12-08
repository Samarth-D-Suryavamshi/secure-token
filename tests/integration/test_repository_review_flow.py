from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.st_app import main
from src.st_app.database import Base
from src.st_app.models import RequirementSourceSnapshot
from src.st_app.schemas import (
    ProjectCreate,
    ProjectDocumentsAcceptanceRequest,
    RequirementsAcceptanceRequest,
    RequirementsReviewRevisionCreate,
    TaskCreate,
)


def run_immediate(coroutine):
    """Run async route tests whose Qwen and Tavily calls are deterministic mocks."""
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError("mocked workflow unexpectedly performed asynchronous I/O")


@pytest.fixture
def workflow(monkeypatch, postgres_engine):
    Base.metadata.create_all(postgres_engine)
    db = Session(postgres_engine, autoflush=False, autocommit=False)
    captured = {}

    async def fake_web_search(_raw):
        return [], "NOT_CONFIGURED"

    async def fake_qwen(raw, repository_context, web_sources, edited_document=None, repository_analysis=None, **_kwargs):
        captured.update({"raw": raw, "context": repository_context, "sources": web_sources,
                         "edited": edited_document, "analysis": repository_analysis})
        return {
            "title": "Repository requirements review",
            "user_requirements": [raw],
            "repository_findings": [f"Relevant implementation detail found in {repository_context[0]['path']}."] if repository_context else [],
            "recommendations": [], "outcomes": [], "scope_in": [], "scope_out": [],
            "constraints": [], "assumptions": [], "proposed_flow": [],
            "acceptance_criteria": ["The requested behavior is covered by an automated test."],
            "open_questions": [], "model": "qwen3:4b",
        }

    monkeypatch.setattr(main, "_web_recommendation_sources", fake_web_search)
    monkeypatch.setattr(main, "generate_requirements_review_with_ollama", fake_qwen)
    monkeypatch.setattr("src.st_app.services.git_repository_state", lambda _path: {
        "git_head": "c" * 40, "branch": "main", "git_dirty": False,
        "remote_url": "https://github.com/acme/project.git", "changed_files": [], "health": "OK",
    })
    try:
        yield db, captured
    finally:
        db.close()


def create_task(db: Session, root: Path, *, authorized: bool = True):
    root.mkdir(parents=True, exist_ok=True)
    user = main.create_user("Repository test", db)
    project = main.create_project(ProjectCreate(
        owner_user_id=user.user_id, name="Repository test", repository_path=str(root), is_authorized=authorized,
    ), db)
    task = main.create_task(TaskCreate(
        project_id=project.project_id, user_id=user.user_id,
        raw_request="Add a validated repository feature.",
    ), db)
    return user, project, task


def test_repository_review_uses_snapshot_files_and_keeps_presnapshot_private(workflow, tmp_path):
    db, captured = workflow
    (tmp_path / "feature.py").write_text("def feature():\n    return 'ready'\n", encoding="utf-8")
    user, _, task = create_task(db, tmp_path)
    review = run_immediate(main.create_requirements_review(task.task_id, user.user_id, db))
    assert captured["context"][0]["path"] == "feature.py"
    assert captured["analysis"]["status"] == "ANALYZED"
    assert "feature.py" in review.document_markdown
    assert "source_snapshot_id" not in review.document_markdown
    snapshot = db.scalar(select(RequirementSourceSnapshot).where(RequirementSourceSnapshot.task_id == task.task_id))
    assert snapshot is not None and len(snapshot.raw_input_sha256) == 64


def test_empty_repository_is_not_claimed_as_analyzed(workflow, tmp_path):
    db, captured = workflow
    user, _, task = create_task(db, tmp_path)
    review = run_immediate(main.create_requirements_review(task.task_id, user.user_id, db))
    assert captured["analysis"]["status"] == "EMPTY_REPOSITORY"
    assert captured["context"] == []
    assert "Only the original request was analyzed" in review.document_markdown
    assert not review.review_json["repository_findings"]


def test_secret_file_is_redacted_from_qwen_context(workflow, tmp_path):
    db, captured = workflow
    (tmp_path / "README.md").write_text("Project overview", encoding="utf-8")
    (tmp_path / "config.txt").write_text("API_KEY=private-value-123", encoding="utf-8")
    user, _, task = create_task(db, tmp_path)
    review = run_immediate(main.create_requirements_review(task.task_id, user.user_id, db))
    assert all("private-value-123" not in row["content"] for row in captured["context"])
    assert any(item["path"] == "config.txt" for item in review.review_json["repository_analysis"]["skipped_files"])


def test_unreadable_file_is_reported_without_stopping_review(workflow, tmp_path, monkeypatch):
    db, _ = workflow
    blocked = tmp_path / "blocked.py"
    blocked.write_text("print('hidden')", encoding="utf-8")
    original_read_bytes = Path.read_bytes

    def read_bytes(path):
        if path == blocked:
            raise PermissionError("simulated permission failure")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    user, _, task = create_task(db, tmp_path)
    review = run_immediate(main.create_requirements_review(task.task_id, user.user_id, db))
    assert review.review_json["repository_analysis"]["skipped_file_count"] == 1
    assert review.review_json["repository_analysis"]["skipped_files"][0]["reason"]


def test_missing_repository_path_returns_reconnect_error(workflow, tmp_path):
    db, _ = workflow
    user, _, task = create_task(db, tmp_path)
    tmp_path.rmdir()
    with pytest.raises(HTTPException) as error:
        run_immediate(main.create_requirements_review(task.task_id, user.user_id, db))
    assert error.value.status_code == 409
    assert "reconnect" in error.value.detail.lower()


def test_unauthorized_repository_cannot_receive_task(workflow, tmp_path):
    db, _ = workflow
    root = tmp_path / "private"
    root.mkdir()
    user = main.create_user("No access", db)
    project = main.create_project(ProjectCreate(
        owner_user_id=user.user_id, name="Private", repository_path=str(root), is_authorized=False,
    ), db)
    with pytest.raises(HTTPException) as error:
        main.create_task(TaskCreate(project_id=project.project_id, user_id=user.user_id, raw_request="Read repo"), db)
    assert error.value.status_code == 403


def test_qwen_failure_is_returned_as_a_visible_analysis_error(workflow, tmp_path, monkeypatch):
    db, _ = workflow
    user, _, task = create_task(db, tmp_path)

    async def fail_qwen(*_args, **_kwargs):
        raise RuntimeError("local model is unavailable")

    monkeypatch.setattr(main, "generate_requirements_review_with_ollama", fail_qwen)
    with pytest.raises(HTTPException) as error:
        run_immediate(main.create_requirements_review(task.task_id, user.user_id, db))
    assert error.value.status_code == 502
    assert "local model is unavailable" in error.value.detail


def test_review_hash_and_document_handoff_approval_gates(workflow, tmp_path, monkeypatch):
    db, _ = workflow
    user, _, task = create_task(db, tmp_path)
    review = run_immediate(main.create_requirements_review(task.task_id, user.user_id, db))

    with pytest.raises(HTTPException) as blocked_docs:
        run_immediate(main.generate_accepted_project_documents(review.review_id, user.user_id, db))
    assert blocked_docs.value.status_code == 409
    with pytest.raises(HTTPException) as blocked_handoff:
        main.create_harness_handoff(task.task_id, user.user_id, db)
    assert blocked_handoff.value.status_code == 409

    latest = run_immediate(main.create_requirements_review_revision(
        review.review_id,
        RequirementsReviewRevisionCreate(
            actor_user_id=user.user_id,
            review_json=review.review_json,
            document_markdown=review.document_markdown + "\n## User edit\n\nClarify the expected outcome.\n",
        ),
        db,
    ))
    assert latest.version_no == review.version_no + 1
    assert latest.parent_review_id == review.review_id
    with pytest.raises(HTTPException) as stale_version:
        main.accept_requirements_review(review.review_id, RequirementsAcceptanceRequest(
            accepted_by=user.user_id, document_sha256=review.document_sha256,
        ), db)
    assert stale_version.value.status_code == 409

    wrong_hash = RequirementsAcceptanceRequest(accepted_by=user.user_id, document_sha256="0" * 64)
    with pytest.raises(HTTPException) as hash_mismatch:
        main.accept_requirements_review(latest.review_id, wrong_hash, db)
    assert hash_mismatch.value.status_code == 409

    accepted = main.accept_requirements_review(latest.review_id, RequirementsAcceptanceRequest(
        accepted_by=user.user_id, document_sha256=latest.document_sha256,
    ), db)
    assert accepted["state"] == "ACCEPTED"

    async def fake_documents(_review, **_kwargs):
        return [{"document_type": "PRD", "content_markdown": "# Approved scope"}]

    monkeypatch.setattr(main, "generate_project_documents_with_ollama", fake_documents)
    docs = run_immediate(main.generate_accepted_project_documents(latest.review_id, user.user_id, db))
    assert docs and docs[0].state == "DRAFT"
    with pytest.raises(HTTPException) as documents_not_accepted:
        main.create_harness_handoff(task.task_id, user.user_id, db)
    assert documents_not_accepted.value.status_code == 409

    main.accept_project_documents(task.task_id, ProjectDocumentsAcceptanceRequest(
        accepted_by=user.user_id, document_ids=[doc.document_id for doc in docs],
    ), db)
    assert all(doc.state == "ACCEPTED" for doc in docs)


def test_authorized_public_git_url_clones_to_managed_checkout(workflow, tmp_path, monkeypatch):
    db, _ = workflow
    user = main.create_user("Remote repository", db)
    managed_root = tmp_path / "managed"
    monkeypatch.setenv("ST_REPOSITORY_ROOT", str(managed_root))
    calls = []

    def fake_clone(args, **_kwargs):
        calls.append(args)
        destination = Path(args[-1])
        (destination / ".git").mkdir(parents=True)
        (destination / ".git" / "config").write_text(
            '[remote "origin"]\n\turl = https://github.com/acme/project.git\n', encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(main.subprocess, "run", fake_clone)
    project = main.create_project(ProjectCreate(
        owner_user_id=user.user_id, name="Remote project",
        repository_url="https://github.com/acme/project.git", is_authorized=True,
    ), db)
    assert Path(project.repository_path).is_relative_to(managed_root)
    assert calls and calls[0][0:4] == ["git", "clone", "--depth", "1"]


@pytest.mark.parametrize("repository_url", [
    "https://user:token@github.com/acme/project.git",
    "file:///C:/private/repo",
    "https://localhost/private/repo",
])
def test_repository_url_rejects_credentials_and_private_hosts(workflow, tmp_path, repository_url):
    db, _ = workflow
    user = main.create_user("Unsafe repository", db)
    with pytest.raises(HTTPException) as error:
        main.create_project(ProjectCreate(
            owner_user_id=user.user_id, name="Invalid repository",
            repository_url=repository_url, is_authorized=True,
        ), db)
    assert error.value.status_code == 422
