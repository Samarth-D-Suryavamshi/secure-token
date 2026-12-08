import functools
import hashlib
import io
import logging
import os
import re
import secrets
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
import zipfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from importlib import import_module
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from pydantic import ValidationError

from .database import get_db, verify_migrations
from .evaluation import evaluate_execution
from .insurance import MODEL as INSURANCE_LLM_MODEL
from .insurance import apply_advisory_gates, evaluate_with_ollama
from .context_routes import router as context_router
from .snapshots import manifest_hash as snapshot_manifest_hash
from .harness_routes import router as harness_router
from .quality_routes import router as quality_router
from .snapshot_routes import router as snapshot_router
from .review_routes import router as review_router
from .artifact_routes import router as artifact_router
from .telemetry_routes import router as telemetry_router
from .core_llm import (
    ModelContext,
    generate_project_documents_with_ollama,
    generate_requirements_review_with_ollama,
    respond_to_task_with_ollama,
    task_evaluator,
    understand_requirement_with_ollama,
)


async def evaluate_task_with_ollama(requirement, manifest, tool_evidence, *, ctx: ModelContext):
    """Advisory, metered task evaluator (replaceable in tests)."""
    return await task_evaluator(ctx)(requirement, manifest, tool_evidence)
from .models import (
    AcceptanceCriterion,
    Calculation,
    CalculationLine,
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
    HarnessHandoff,
    InsurancePool,
    Investigation,
    MemoryEntry,
    ModelCall,
    PolicyVersion,
    PoolLedgerEntry,
    PricingRate,
    PricingSchedule,
    Project,
    ProjectContextItem,
    ProjectDocument,
    ProjectSnapshot,
    Requirement,
    RequirementFinding,
    RequirementPostSnapshot,
    RequirementSourceSnapshot,
    RequirementsReview,
    RequirementTransition,
    RequirementVersion,
    Task,
    TokenUsageSnapshot,
    ToolMutation,
    ToolOperationAudit,
    UserAccount,
    Wallet,
    WalletLedgerEntry,
    WorkflowExecution,
)
from .repo_analysis import RepoAnalysisError, analyze_repository
from .review_service import ReviewGenerationError, generate_qwen_review
from .schemas import (
    AppealDecision,
    ApprovalRequest,
    ClaimAppealCreate,
    ClaimCreate,
    ClaimEvaluationOut,
    ClaimOut,
    ClarificationAnswerCreate,
    ClarificationQuestionCreate,
    ContextClassificationUpdate,
    ContextSnapshotOut,
    EvaluationRequest,
    InsuranceDashboardOut,
    InsurancePoolSummaryOut,
    InsurancePricingCreate,
    InsuranceSeedOut,
    InsuranceSeedRequest,
    InvestigationDecision,
    ProjectCreate,
    ProjectDocumentsAcceptanceRequest,
    ProjectOut,
    RejectionCreate,
    RequirementDraft,
    RequirementFindingCreate,
    RequirementsAcceptanceRequest,
    RequirementsReviewRevisionCreate,
    RequirementVersionOut,
    ReviewReevaluateRequest,
    RoutingOut,
    RoutingRequest,
    SimulatedSettlementOut,
    SuccessorVersionCreate,
    TaskCreate,
    TaskOut,
    ToolExecutionRequest,
)
from .services import (
    SECRET_PATTERN,
    analyze_requirement_text,
    assess_readiness,
    build_requirement_source_snapshot,
    canonical_json_hash,
    canonical_requirement_hash,
    core_evidence_hash,
    create_requirement_source_snapshot,
    fixed_route,
    git_repository_state,
    is_explicitly_approved_r2_requirement_version,
    latest_requirement_versions_for_task,
    manifest_hash,
    sha256_bytes,
    snapshot_directory,
)
from .tools import TOOL_REGISTRY, execute_tool
from .authz import Principal, current_principal, enforce_core_access, visible_project_ids
from .identity import IdentityError, add_owner_membership
from .identity_routes import router as identity_router
from .pool.auth import PoolError
from .pool.routes import router as pool_router
from .core_pool import router as core_pool_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    verify_migrations()
    yield

app = FastAPI(
    title="Secure Token (ST)", version="2.0", lifespan=lifespan,
    # Every route authenticates and resolves project scope server-side (child 02/14).
    dependencies=[Depends(enforce_core_access)],
)
@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    return JSONResponse({"detail": f"Error:{exc.detail}"}, status_code=exc.status_code)


@app.exception_handler(IdentityError)
async def identity_exception_handler(_request: Request, exc: IdentityError):
    return JSONResponse({"detail": f"Error:{exc.code}", "code": exc.code, "message": exc.message},
                        status_code=exc.status)


@app.exception_handler(PoolError)
async def pool_exception_handler(_request: Request, exc: PoolError):
    return JSONResponse({"detail": f"Error:{exc.code}", "code": exc.code, "message": exc.message},
                        status_code=exc.status, headers=exc.headers)


app.include_router(identity_router)
app.include_router(pool_router)
app.include_router(core_pool_router)
app.include_router(telemetry_router)
app.include_router(context_router)
app.include_router(harness_router)
app.include_router(quality_router)
app.include_router(snapshot_router)
app.include_router(review_router)
app.include_router(artifact_router)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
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
    if project.owner_user_id != payload.user_id and task.user_id != payload.user_id:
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
    review_exists = db.scalars(select(RequirementsReview.review_id).where(RequirementsReview.task_id == payload.task_id)).first()

    if review_exists:
        accepted_handoff = db.scalars(select(HarnessHandoff).where(
            HarnessHandoff.task_id == payload.task_id, HarnessHandoff.status == "READY"
        ).order_by(HarnessHandoff.created_at.desc())).first()
        if not accepted_handoff:
            raise HTTPException(409, "accept requirements and project documents and create the harness handoff first")
    current_version_ids = {
        version.requirement_version_id for version in requirement_versions
    }
    if execution is not None and execution.state in {"COMPLETED", "FAILED", "CANCELLED"}:
        raise HTTPException(409, f"cannot execute tool on {execution.state.lower()} workflow execution")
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
# ...
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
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
    repository_path = payload.repository_path
    if payload.repository_url:
        if not payload.is_authorized:
            raise HTTPException(403, "authorize repository access before connecting the URL")
        repository_path = _clone_public_repository(payload.repository_url)
    else:
        try:
            resolved = Path(repository_path or "").expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise HTTPException(422, "local repository path does not exist or cannot be resolved") from exc
        if not resolved.is_dir():
            raise HTTPException(422, "local repository path must be a directory")
        repository_path = str(resolved)
    project = Project(
        owner_user_id=payload.owner_user_id,
        name=payload.name.strip(),
        repository_path=repository_path,
        is_authorized=payload.is_authorized,
    )
    db.add(project)
    db.flush()
    add_owner_membership(db, project, payload.owner_user_id)  # creator is OWNER, same transaction
    db.commit()
    db.refresh(project)
    return project


def _clone_public_repository(repository_url: str) -> str:
    """Clone an explicitly authorized public HTTPS repository into an app-owned folder."""
    try:
        parsed = urlsplit(repository_url.strip())
        parsed_port = parsed.port
    except ValueError as exc:
        raise HTTPException(422, "repository URL is malformed") from exc
    allowed_hosts = {"github.com", "gitlab.com", "bitbucket.org"}
    if (
        parsed.scheme != "https"
        or parsed.hostname not in allowed_hosts
        or parsed.username is not None
        or parsed.password is not None
        or parsed_port is not None
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(422, "use a public HTTPS GitHub, GitLab, or Bitbucket repository URL without credentials")
    segments = [part for part in parsed.path.strip("/").split("/") if part]
    if len(segments) < 2 or any(part in {".", ".."} for part in segments):
        raise HTTPException(422, "repository URL must include its owner/group and repository name")
    if parsed.hostname in {"github.com", "bitbucket.org"} and len(segments) != 2:
        raise HTTPException(422, "use the repository root URL, not a branch, file, or subdirectory link")
    remote = urlunsplit(("https", parsed.hostname, "/" + "/".join(segments), "", ""))
    safe_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", "-".join(segments)).strip("-.")[:80] or "repository"
    project_root = Path(__file__).resolve().parents[2]
    repository_root = Path(os.getenv("ST_REPOSITORY_ROOT", str(project_root / ".st_repositories"))).expanduser().resolve()
    destination = (repository_root / f"{safe_slug}-{hashlib.sha256(remote.encode()).hexdigest()[:12]}").resolve()
    if not destination.is_relative_to(repository_root):
        raise HTTPException(422, "repository destination is outside the configured checkout directory")
    if destination.exists():
        state = git_repository_state(destination)
        if state.get("remote_url", "").rstrip("/").removesuffix(".git") != remote.rstrip("/").removesuffix(".git"):
            raise HTTPException(409, "a different repository already occupies the managed checkout path")
        return str(destination)
    repository_root.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            ["git", "clone", "--depth", "1", remote, str(destination)],
            capture_output=True, text=True, timeout=300, check=False,
        )
    except FileNotFoundError as exc:
        raise HTTPException(503, "Git is not installed or is unavailable to the application") from exc
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "repository checkout timed out; check the URL and network connection") from exc
    if result.returncode != 0:
        safe_error = (result.stderr or result.stdout or "Git clone failed").strip()[-1200:]
        raise HTTPException(422, f"repository checkout failed: {safe_error}")
    return str(destination)


@app.get("/api/projects", response_model=list[ProjectOut])
def list_projects(principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return db.scalars(select(Project).where(Project.project_id.in_(visible_project_ids(db, principal)))).all()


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
    if not project.is_authorized:
        raise HTTPException(403, "connect and authorize the repository before submitting a task")
    # Prepare the source snapshot before writing the task. A missing repository path
    # is tolerated: snapshot_directory records an empty "missing" snapshot so the task
    # and review can still be generated from the prompt alone.
    task = Task(task_id=str(uuid4()), **payload.model_dump())
    source_snapshot = build_requirement_source_snapshot(task, project)
    db.add(task)
    db.flush()
    db.add(source_snapshot)
    db.commit()
    db.refresh(task)
    return task


@app.get("/api/tasks", response_model=list[TaskOut])
def list_tasks(principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return db.scalars(select(Task).where(Task.project_id.in_(visible_project_ids(db, principal)))
                      .order_by(Task.created_at.desc())).all()


@app.post("/api/tasks/{task_id}/requirements/document")
async def generate_requirement_document(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    try:
        document = await understand_requirement_with_ollama(
            task.raw_request, ctx=ModelContext(project_id=task.project_id, task_id=task.task_id))
    except Exception as exc:
        raise HTTPException(502, f"Qwen requirement understanding failed: {exc}") from exc
    return document


@app.post("/api/tasks/{task_id}/chat-response")
async def generate_task_chat_response(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    try:
        return await respond_to_task_with_ollama(
            task.raw_request, ctx=ModelContext(project_id=task.project_id, task_id=task.task_id))
    except Exception as exc:
        raise HTTPException(502, f"Qwen chat response failed: {exc}") from exc


def _repository_analysis_context(project: Project, source: RequirementSourceSnapshot) -> tuple[list[dict[str, str]], dict]:
    try:
        root = Path(project.repository_path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(409, "connected repository cannot be accessed; reconnect the repository and retry") from exc
    if not root.is_dir():
        raise HTTPException(409, "connected repository path is not a directory; reconnect the repository and retry")
    captured = {item.get("path"): item for item in source.source_items_json}
    extensions = {".md", ".txt", ".rst", ".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".toml", ".yaml", ".yml", ".html", ".css", ".sql", ".xml", ".csv"}
    context: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    skipped_count = 0

    def skip(path: str, reason: str) -> None:
        nonlocal skipped_count
        skipped_count += 1
        if len(skipped) < 60:
            skipped.append({"path": path, "reason": reason})

    snapshot_complete = source.repository_json.get("snapshot_complete", True)
    if not snapshot_complete:
        skip("[repository]", "the snapshot reached its configured size or file-count limit; analysis may be incomplete")
    budget = 50000
    image_count = 0
    for relative, item in captured.items():
        suffix = Path(relative).suffix.lower()
        supported = suffix in extensions or suffix in {".docx", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".svg"}
        if item.get("excluded"):
            skip(relative, item.get("reason") or "excluded from source analysis")
            continue
        if item.get("redacted"):
            skip(relative, "secret-like content detected; file omitted from model context")
            continue
        if not supported:
            skip(relative, f"unsupported file type: {suffix or 'no extension'}")
            continue
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            skip(relative, "file is missing or no longer resolves inside the connected repository")
            continue
        try:
            if path.stat().st_size > 2 * 1024 * 1024:
                skip(relative, "file exceeds the 2 MiB per-file analysis limit")
                continue
            content_bytes = path.read_bytes()
        except OSError:
            skip(relative, "file could not be read")
            continue
        if sha256_bytes(content_bytes) != item.get("sha256"):
            skip(relative, "file changed after the hidden source snapshot; reconnect or submit a new task")
            continue
        content = content_bytes.decode("utf-8", errors="ignore")
        if SECRET_PATTERN.search(content):
            skip(relative, "secret-like content detected; file omitted from model context")
            continue
        if suffix == ".docx":
            try:
                with zipfile.ZipFile(io.BytesIO(content_bytes)) as archive:
                    document_info = archive.getinfo("word/document.xml")
                    if document_info.file_size > 5 * 1024 * 1024:
                        skip(relative, "expanded Word document exceeds the 5 MiB parse limit")
                        continue
                    document_xml = ET.fromstring(archive.read(document_info))
                content = " ".join(node.text or "" for node in document_xml.iter() if node.tag.endswith("}t"))
            except Exception:
                skip(relative, "document could not be parsed")
                continue
        elif suffix == ".pdf":
            try:
                # pypdf is an optional runtime dependency; import it dynamically so
                # type checking does not require the optional package to be installed.
                pdf_module = import_module("pypdf")
                reader = pdf_module.PdfReader(io.BytesIO(content_bytes))
                content = "\n".join(page.extract_text() or "" for page in reader.pages[:12])
            except Exception:
                skip(relative, "PDF parser unavailable or document could not be parsed")
                continue
        elif suffix in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
            if image_count >= 8:
                skip(relative, "image analysis is limited to the first 8 images per repository")
                continue
            image_count += 1
            if suffix == ".svg":
                try:
                    svg = ET.fromstring(content_bytes)
                    content = " ".join(node.text or "" for node in svg.iter() if node.tag.endswith("text"))
                except ET.ParseError:
                    content = ""
            else:
                try:
                    if not shutil.which("tesseract"):
                        skip(relative, "image OCR skipped because Tesseract is not installed")
                        continue
                    ocr = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "6"],
                                         input=content_bytes, capture_output=True, timeout=8, check=False)
                    content = ocr.stdout.decode("utf-8", errors="replace") if ocr.returncode == 0 else ""
                except (OSError, subprocess.SubprocessError):
                    content = ""
            if not content.strip():
                skip(relative, "no readable text could be extracted from the image")
                continue
        else:
            content = content_bytes.decode("utf-8", errors="replace")
        if SECRET_PATTERN.search(content):
            skip(relative, "secret-like content detected; file omitted from model context")
            continue
        if budget <= 0 or len(context) >= 40:
            skip(relative, "repository context limit reached")
            continue
        extracted_length = len(content)
        content = content[:min(6000, budget)]
        if content.strip():
            context.append({"path": relative, "sha256": item["sha256"], "content": content})
            budget -= len(content)
        if extracted_length > len(content):
            skip(relative, "file text truncated to the repository context budget")
    if not context:
        if not snapshot_complete:
            status, message = "INCOMPLETE_SNAPSHOT", "The repository exceeded the snapshot limit, and no files could be analyzed. Only the original request informs the draft."
        elif not any(not item.get("excluded") for item in captured.values()):
            status, message = "EMPTY_REPOSITORY", "The connected repository contains no files available for analysis. Only the original request was analyzed."
        elif skipped_count:
            status, message = "NO_ANALYZABLE_FILES", "No repository files could be analyzed; reasons are listed below. Only the original request will inform the draft."
        else:
            status, message = "NO_SUPPORTED_FILES", "The repository has no supported text or document files. Only the original request will inform the draft."
    elif skipped_count or not snapshot_complete:
        status, message = "PARTIAL", f"Analyzed {len(context)} repository files; {skipped_count} files were skipped or limited."
    else:
        status, message = "ANALYZED", f"Analyzed {len(context)} repository files from the captured source snapshot."
    return context, {
        "status": status,
        "analyzed_file_count": len(context),
        "skipped_file_count": skipped_count,
        "skipped_files": skipped,
        "message": message,
    }


def _review_markdown(review: dict, version_no: int, web_status: str, raw_input: str = "") -> str:
    headings = [
        ("User-stated requirements", review.get("user_requirements", [])),
        ("Repository findings", review.get("repository_findings", [])),
        ("Recommendations", review.get("recommendations", [])),
        ("Expected outcomes", review.get("outcomes", [])),
        ("Scope in", review.get("scope_in", [])), ("Scope out", review.get("scope_out", [])),
        ("Constraints", review.get("constraints", [])), ("Assumptions", review.get("assumptions", [])),
        ("Proposed flow", review.get("proposed_flow", [])), ("Acceptance criteria", review.get("acceptance_criteria", [])),
        ("Open questions", review.get("open_questions", [])),
    ]
    lines = [f"# {review.get('title', 'Requirements review')} v1.{version_no - 1}", "", f"> Web recommendations: {web_status}.", ""]
    if raw_input:
        lines.extend(["## Original user request", "", *[f"> {line}" if line else ">" for line in raw_input.splitlines()], ""])
    repository_analysis = review.get("repository_analysis", {})
    if repository_analysis:
        lines.extend(["## Repository analysis", "", repository_analysis.get("message", "Repository analysis status unavailable."), ""])
        for item in repository_analysis.get("skipped_files", []):
            lines.append(f"- `{item.get('path', 'unknown')}` — {item.get('reason', 'Skipped')}")
        if repository_analysis.get("skipped_files"):
            lines.append("")
    for title, items in headings:
        lines.extend([f"## {title}", ""])
        if not items:
            lines.extend(["- None identified", ""])
            continue
        for item in items:
            if isinstance(item, dict):
                refs = ", ".join(item.get("source_refs", [])) or "No web source"
                lines.append(f"- **{item.get('category', 'Recommendation')}: {item.get('title', '')}** — {item.get('details', '')} Rationale: {item.get('rationale', '')} Sources: {refs}")
            else:
                lines.append(f"- {item}")
        lines.append("")
    sources = review.get("web_sources", [])
    if sources:
        lines.extend(["## Recommendation sources", ""])
        for source in sources:
            source_url = source.get("url", "")
            if isinstance(source_url, str) and urlsplit(source_url).scheme == "https":
                lines.append(f"- [{source.get('source_id', 'WEB')}: {source.get('title', 'Source')}]({source_url})")
            else:
                lines.append(f"- [{source.get('source_id', 'WEB')}] {source.get('title', 'Source')}")
        lines.append("")
    return "\n".join(lines)


async def _web_recommendation_sources(raw_input: str) -> tuple[list[dict[str, str]], str]:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return [], "NOT_CONFIGURED"
    # Send a short keyword phrase only; never send the raw task or repository content.
    safe_text = re.sub(r"(?i)(?:api[_ -]?key|password|secret|private[_ -]?key|access[_ -]?token|bearer)\s*[:= ]+\S+", " ", raw_input)
    safe_text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|[A-Za-z]:\\[^\s]+|https?://\S+|(?<!\w)/(?:[^\s/]+/)+[^\s]*|\b[0-9a-f]{8}-[0-9a-f-]{27,}\b|\b[a-f0-9]{32,}\b", " ", safe_text, flags=re.I)
    terms = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}", safe_text.lower())
    stop = {"the", "and", "for", "with", "from", "that", "this", "should", "must", "build", "create", "user", "users", "project"}
    phrase = " ".join(list(dict.fromkeys(term for term in terms if term not in stop))[:18])[:160]
    if not phrase:
        return [], "NO_SEARCH_TERMS"
    try:
        import httpx
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post("https://api.tavily.com/search", json={
                "api_key": api_key, "query": phrase, "search_depth": "basic", "max_results": 5,
            })
            response.raise_for_status()
        results = response.json().get("results", [])
        return ([{"source_id": f"WEB-{i:02d}", "title": str(row.get("title", ""))[:250],
                  "url": str(row.get("url", ""))[:1500], "content": str(row.get("content", ""))[:1500],
                  "published_date": str(row.get("published_date") or "")}
                 for i, row in enumerate(results, 1)
                 if isinstance(row.get("url"), str) and urlsplit(row["url"]).scheme == "https"], "AVAILABLE")
    except Exception:
        return [], "FAILED"


@app.post("/api/tasks/{task_id}/requirements/reviews")
async def create_requirements_review(task_id: str, actor_user_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    project = db.get(Project, task.project_id) if task else None
    if not task or not project:
        raise HTTPException(404, "task not found")
    if task.user_id != actor_user_id or project.owner_user_id != actor_user_id:
        raise HTTPException(403, "actor does not own this task")
    if not project.is_authorized:
        raise HTTPException(403, "repository access has not been authorized")
    source = db.scalars(select(RequirementSourceSnapshot).where(
        RequirementSourceSnapshot.task_id == task_id
    ).order_by(RequirementSourceSnapshot.version_no.desc())).first()
    if not source:
        source = create_requirement_source_snapshot(db, task, project)
    context, repository_analysis = _repository_analysis_context(project, source)
    web_sources, web_status = await _web_recommendation_sources(task.raw_request)
    try:
        review_json = await generate_requirements_review_with_ollama(
            task.raw_request, context, web_sources, repository_analysis=repository_analysis,
            ctx=ModelContext(project_id=task.project_id, task_id=task.task_id),
        )
    except Exception as exc:
        db.rollback()
        raise HTTPException(502, f"Qwen requirements analysis failed: {exc}") from exc
    review_json["web_sources"] = web_sources
    review_json["web_search_status"] = web_status
    review_json["repository_analysis"] = repository_analysis
    version_no = (db.scalar(select(func.max(RequirementsReview.version_no)).where(
        RequirementsReview.task_id == task_id)) or 0) + 1
    markdown = _review_markdown(review_json, version_no, web_status, task.raw_request)
    markdown_hash = sha256_bytes(markdown.encode("utf-8"))
    prior = db.scalars(select(RequirementsReview).where(RequirementsReview.task_id == task_id)
                       .order_by(RequirementsReview.version_no.desc())).first()
    digest = canonical_json_hash({"review": review_json, "document_sha256": markdown_hash,
        "source_snapshot_sha256": source.snapshot_sha256,
        "parent_review_id": prior.review_id if prior else None})
    row = RequirementsReview(task_id=task_id, source_snapshot_id=source.source_snapshot_id,
        parent_review_id=prior.review_id if prior else None, version_no=version_no,
        review_json=review_json, document_markdown=markdown, document_sha256=markdown_hash,
        review_sha256=digest, model_id=review_json.get("model", INSURANCE_LLM_MODEL), state="DRAFT")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@app.get("/api/tasks/{task_id}/requirements/reviews")
def list_requirements_reviews(task_id: str, actor_user_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    project = db.get(Project, task.project_id) if task else None
    if not task or not project:
        raise HTTPException(404, "task not found")
    if task.user_id != actor_user_id or project.owner_user_id != actor_user_id:
        raise HTTPException(403, "actor does not own this task")
    return db.scalars(select(RequirementsReview).where(RequirementsReview.task_id == task_id)
                      .order_by(RequirementsReview.version_no.asc())).all()


@app.post("/api/requirements/reviews/{review_id}/revisions")
async def create_requirements_review_revision(review_id: str, payload: RequirementsReviewRevisionCreate,
                                              db: Session = Depends(get_db)):
    parent = db.get(RequirementsReview, review_id)
    if not parent:
        raise HTTPException(404, "requirements review not found")
    task = db.get(Task, parent.task_id)
    project = db.get(Project, task.project_id) if task else None
    if not project or project.owner_user_id != payload.actor_user_id:
        raise HTTPException(403, "actor does not own this task")
    if parent.state == "ACCEPTED":
        raise HTTPException(409, "accepted review is immutable; create a new analysis cycle")
    source = db.get(RequirementSourceSnapshot, parent.source_snapshot_id)
    if source is None:
        raise HTTPException(409, "requirements source snapshot is missing")
    if not project.is_authorized:
        raise HTTPException(403, "repository access has not been authorized")
    context, repository_analysis = _repository_analysis_context(project, source)
    try:
        review_json = await generate_requirements_review_with_ollama(
            source.raw_input, context, parent.review_json.get("web_sources", []),
            payload.document_markdown, repository_analysis,
            ctx=ModelContext(project_id=task.project_id, task_id=task.task_id),
        )
    except Exception as exc:
        raise HTTPException(502, f"Qwen review revision failed: {exc}") from exc
    review_json["web_sources"] = parent.review_json.get("web_sources", [])
    review_json["web_search_status"] = parent.review_json.get("web_search_status", "NOT_CONFIGURED")
    review_json["repository_analysis"] = repository_analysis
    version_no = (db.scalar(select(func.max(RequirementsReview.version_no)).where(
        RequirementsReview.task_id == parent.task_id)) or 0) + 1
    markdown = _review_markdown(review_json, version_no, review_json["web_search_status"], source.raw_input)
    markdown_hash = sha256_bytes(markdown.encode("utf-8"))
    digest = canonical_json_hash({"review": review_json, "document_sha256": markdown_hash,
        "source_snapshot_id": parent.source_snapshot_id, "parent_review_id": parent.review_id})
    row = RequirementsReview(task_id=parent.task_id, source_snapshot_id=parent.source_snapshot_id,
        parent_review_id=parent.review_id, version_no=version_no, review_json=review_json,
        document_markdown=markdown, document_sha256=markdown_hash,
        review_sha256=digest, model_id=review_json.get("model", INSURANCE_LLM_MODEL), state="DRAFT")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@app.post("/api/requirements/reviews/{review_id}/accept")
def accept_requirements_review(review_id: str, payload: RequirementsAcceptanceRequest,
                               db: Session = Depends(get_db)):
    review = db.get(RequirementsReview, review_id)
    if not review:
        raise HTTPException(404, "requirements review not found")
    task = db.get(Task, review.task_id)
    project = db.get(Project, task.project_id) if task else None
    if not project or task.user_id != payload.accepted_by or project.owner_user_id != payload.accepted_by:
        raise HTTPException(403, "actor does not own this task")
    assert task is not None and project is not None
    if review.document_sha256 != payload.document_sha256:
        raise HTTPException(409, "accepted document hash does not match current review")
    latest_review = db.scalars(select(RequirementsReview).where(
        RequirementsReview.task_id == review.task_id
    ).order_by(RequirementsReview.version_no.desc())).first()
    if not latest_review or latest_review.review_id != review.review_id:
        raise HTTPException(409, "accept the latest saved requirements review version")
    if review.state != "DRAFT":
        raise HTTPException(409, "only a draft review can be accepted")
    criteria = review.review_json.get("acceptance_criteria", [])
    if not criteria:
        raise HTTPException(409, "review must contain acceptance criteria")
    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task.task_id)).first()
    if requirement is None:
        requirement = Requirement(task_id=task.task_id,
            stable_identifier=f"REQ-{task.task_id[:8].upper()}",
            title=str(review.review_json.get("title") or "Accepted requirements")[:255])
        db.add(requirement)
        db.flush()
    existing_versions = db.scalars(select(RequirementVersion).where(
        RequirementVersion.requirement_id == requirement.requirement_id)).all()
    version_no = len(existing_versions) + 1
    formal_spec = {key: review.review_json.get(key, []) for key in
        ("recommendations", "outcomes", "scope_in", "scope_out", "constraints", "proposed_flow", "web_sources")}
    requirement_hash = canonical_requirement_hash(requirement.title, review.document_markdown, "M",
        formal_spec, review.review_json.get("assumptions", []), criteria)
    version = RequirementVersion(requirement_id=requirement.requirement_id, version_no=version_no,
        readiness_state="R2", approval_state="APPROVED", description=review.document_markdown,
        formal_spec_json=formal_spec, assumptions_json=review.review_json.get("assumptions", []),
        requirement_hash=requirement_hash, approved_at=datetime.now(UTC), approved_by_user_id=payload.accepted_by)
    db.add(version)
    db.flush()
    for index, description in enumerate(criteria, 1):
        db.add(AcceptanceCriterion(requirement_version_id=version.requirement_version_id,
            criterion_code=f"AC-{index:02d}", description=str(description), criticality="MANDATORY"))
    # A newly accepted review invalidates handoffs packaged from earlier requirements.
    for stale in db.scalars(select(HarnessHandoff).where(
        HarnessHandoff.task_id == task.task_id, HarnessHandoff.status == "READY"
    )).all():
        stale.status = "SUPERSEDED"
    review.state = "ACCEPTED"
    review.accepted_by_user_id = payload.accepted_by
    review.accepted_at = datetime.now(UTC)
    db.commit()
    return {"review_id": review.review_id, "state": review.state,
        "requirement_version_id": version.requirement_version_id, "review_sha256": review.review_sha256}


@app.post("/api/requirements/reviews/{review_id}/documents/generate")
async def generate_accepted_project_documents(review_id: str, actor_user_id: str, db: Session = Depends(get_db)):
    review = db.get(RequirementsReview, review_id)
    if not review or review.state != "ACCEPTED":
        raise HTTPException(409, "accept the requirements review before generating project documents")
    task = db.get(Task, review.task_id)
    project = db.get(Project, task.project_id) if task else None
    if not project or project.owner_user_id != actor_user_id:
        raise HTTPException(403, "actor does not own this task")
    existing_docs = db.scalars(select(ProjectDocument).where(
        ProjectDocument.review_id == review.review_id
    ).order_by(ProjectDocument.created_at.asc())).all()
    if existing_docs:
        return existing_docs
    try:
        docs = await generate_project_documents_with_ollama(
            review.review_json, ctx=ModelContext(project_id=task.project_id, task_id=task.task_id))
    except Exception as exc:
        raise HTTPException(502, f"Qwen project-document generation failed: {exc}") from exc
    rows = []
    for doc in docs:
        content = doc["content_markdown"]
        rows.append(ProjectDocument(review_id=review.review_id, document_type=doc["document_type"],
            content_markdown=content, content_sha256=sha256_bytes(content.encode("utf-8")), state="DRAFT"))
    db.add_all(rows)
    db.commit()
    for row in rows:
        db.refresh(row)
    return rows


@app.post("/api/tasks/{task_id}/documents/accept")
def accept_project_documents(task_id: str, payload: ProjectDocumentsAcceptanceRequest,
                             db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    project = db.get(Project, task.project_id) if task else None
    if not task or not project:
        raise HTTPException(404, "task not found")
    assert task is not None and project is not None
    if task.user_id != payload.accepted_by or project.owner_user_id != payload.accepted_by:
        raise HTTPException(403, "actor does not own this task")
    rows = db.scalars(select(ProjectDocument).where(ProjectDocument.document_id.in_(payload.document_ids))).all()
    if len(rows) != len(set(payload.document_ids)) or not rows:
        raise HTTPException(404, "one or more project documents were not found")
    review_ids = {row.review_id for row in rows}
    if len(review_ids) != 1:
        raise HTTPException(409, "documents must belong to one review")
    review = db.get(RequirementsReview, next(iter(review_ids)))
    if not review or review.task_id != task_id or review.state != "ACCEPTED":
        raise HTTPException(409, "documents must belong to the accepted requirements review")
    for row in rows:
        row.state = "ACCEPTED"
        row.accepted_by_user_id = payload.accepted_by
        row.accepted_at = datetime.now(UTC)
    db.commit()
    return {"task_id": task_id, "accepted_document_ids": payload.document_ids, "state": "ACCEPTED"}


@app.get("/api/tasks/{task_id}/documents")
def list_project_documents(task_id: str, actor_user_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    project = db.get(Project, task.project_id) if task else None
    if not task or not project:
        raise HTTPException(404, "task not found")
    assert task is not None and project is not None
    if task.user_id != actor_user_id or project.owner_user_id != actor_user_id:
        raise HTTPException(403, "actor does not own this task")
    review = db.scalars(select(RequirementsReview).where(RequirementsReview.task_id == task_id,
        RequirementsReview.state == "ACCEPTED").order_by(RequirementsReview.version_no.desc())).first()
    if not review:
        return []
    return db.scalars(select(ProjectDocument).where(ProjectDocument.review_id == review.review_id)
                      .order_by(ProjectDocument.created_at.asc())).all()


@app.get("/api/tasks/{task_id}/harness/handoff")
def get_harness_handoff(task_id: str, actor_user_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    project = db.get(Project, task.project_id) if task else None
    if not task or not project:
        raise HTTPException(404, "task not found")
    assert task is not None and project is not None
    if task.user_id != actor_user_id or project.owner_user_id != actor_user_id:
        raise HTTPException(403, "actor does not own this task")
    handoff = db.scalars(select(HarnessHandoff).where(HarnessHandoff.task_id == task_id)
                         .order_by(HarnessHandoff.created_at.desc())).first()
    if not handoff:
        return None
    return {"handoff_id": handoff.handoff_id, "status": handoff.status,
            "package_sha256": handoff.package_sha256, "created_at": handoff.created_at}


@app.post("/api/tasks/{task_id}/harness/handoff")
def create_harness_handoff(task_id: str, actor_user_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    project = db.get(Project, task.project_id) if task else None
    if not task or not project:
        raise HTTPException(404, "task not found")
    if task.user_id != actor_user_id or project.owner_user_id != actor_user_id:
        raise HTTPException(403, "actor does not own this task")
    existing = db.scalars(select(HarnessHandoff).where(
        HarnessHandoff.task_id == task_id, HarnessHandoff.status == "READY"
    ).order_by(HarnessHandoff.created_at.desc())).first()
    if existing:
        return {"handoff_id": existing.handoff_id, "status": existing.status,
                "model": INSURANCE_LLM_MODEL, "package_sha256": existing.package_sha256,
                "message": "Accepted package is ready for the controlled coding harness."}
    review = db.scalars(select(RequirementsReview).where(RequirementsReview.task_id == task_id,
        RequirementsReview.state == "ACCEPTED").order_by(RequirementsReview.version_no.desc())).first()
    if not review:
        raise HTTPException(409, "accept the requirements review first")
    documents = db.scalars(select(ProjectDocument).where(ProjectDocument.review_id == review.review_id)).all()
    if not documents or any(doc.state != "ACCEPTED" for doc in documents):
        raise HTTPException(409, "generate and accept the project documents before harness handoff")
    # The repository PRE snapshot is captured automatically and remains a private backend record.
    create_snapshot(task_id, db)
    source = db.get(RequirementSourceSnapshot, review.source_snapshot_id)
    package = {"schema_version": "harness-package-v1", "task_id": task_id,
        "review_id": review.review_id, "review_sha256": review.review_sha256,
        "requirements": review.review_json, "documents": [{"document_id": d.document_id,
        "document_type": d.document_type, "sha256": d.content_sha256,
        "content_markdown": d.content_markdown} for d in documents],
        "source_snapshot_sha256": source.snapshot_sha256 if source else None,
        "provider": "ollama", "model": INSURANCE_LLM_MODEL}
    digest = canonical_json_hash(package)
    handoff = HarnessHandoff(task_id=task_id, review_id=review.review_id,
        package_json=package, package_sha256=digest, status="READY")
    db.add(handoff)
    db.commit()
    db.refresh(handoff)
    return {"handoff_id": handoff.handoff_id, "status": handoff.status,
        "model": INSURANCE_LLM_MODEL, "package_sha256": handoff.package_sha256,
        "message": "Accepted package is ready for the controlled coding harness."}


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
    for index, criterion in enumerate(criteria_json, start=1):
        db.add(
            AcceptanceCriterion(
                requirement_version_id=version.requirement_version_id,
                criterion_code=criterion.get("criterion_code", f"AC-{index}"),
                description=criterion.get("description", ""),
                criticality=criterion.get("criticality", "MANDATORY"),
            )
        )
    db.flush()
    version.readiness_state = assess_readiness(db, version.requirement_version_id)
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
    assert version is not None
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
    assert version is not None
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
    assert version is not None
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
    assert task is not None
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
        status="AWAITING_APPROVAL",
    )
    pre.manifest_hash = snapshot_manifest_hash(pre.manifest_json)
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


logger = logging.getLogger(__name__)


def _automatic_task_evaluation(db: Session, task_id: str, pre_snapshot_id: str) -> dict:
    execution = db.scalars(select(WorkflowExecution).where(
        WorkflowExecution.task_id == task_id,
        WorkflowExecution.pre_snapshot_id == pre_snapshot_id,
    ).order_by(WorkflowExecution.started_at.desc())).first()
    if execution is None:
        return {"status": "NOT_ASSESSED", "reason": "No execution is linked to the pre-execution snapshot.",
                "criteria": []}
    try:
        # A savepoint keeps the snapshot and manifest if evaluation itself fails.
        with db.begin_nested():
            ctx = ModelContext(project_id=db.get(Task, task_id).project_id, task_id=task_id,
                               execution_id=execution.execution_id)
            return evaluate_execution(db, execution,
                                      model_evaluator=functools.partial(evaluate_task_with_ollama, ctx=ctx))
    except (SQLAlchemyError, KeyError, TypeError, ValueError) as exc:
        logger.exception("task evaluation failed for task %s", task_id)
        return {"status": "INCONCLUSIVE", "error": f"Evaluation failed: {type(exc).__name__}", "criteria": []}


@app.post("/api/tasks/{task_id}/snapshots/post")
def create_post_snapshot(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    assert task is not None
    project = db.get(Project, task.project_id)
    if not project or not project.is_authorized:
        raise HTTPException(403, "project is not authorized")
    handoff = db.scalars(select(HarnessHandoff).where(
        HarnessHandoff.task_id == task_id, HarnessHandoff.status == "READY"
    ).order_by(HarnessHandoff.created_at.desc())).first()
    review_exists = db.scalar(select(RequirementsReview.review_id).where(RequirementsReview.task_id == task_id))
    if review_exists and not handoff:
        raise HTTPException(409, "accepted harness handoff is required before post-snapshot capture")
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
    auto_evaluation = _automatic_task_evaluation(db, task_id, pre.project_snapshot_id)
    output_record = {"manifest_id": manifest.manifest_id, "manifest_hash": manifest.manifest_hash,
                     "after_snapshot_id": after.project_snapshot_id,
                     "changed_entries": [entry for entry in entries if entry["change_type"] != "UNCHANGED"],
                     "automatic_evaluation": auto_evaluation}
    output_hash = canonical_json_hash(output_record)
    db.add(RequirementPostSnapshot(handoff_id=handoff.handoff_id if handoff else None, output_json=output_record,
        output_sha256=output_hash, evaluation_json=auto_evaluation))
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
    assert task is not None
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
    assert task is not None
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
    assert task is not None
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
    for criterion_id in payload.results:
        criterion = db.get(AcceptanceCriterion, criterion_id)
        if criterion is None:
            raise HTTPException(404, "criterion not found")
        if criterion.requirement_version_id != requirement_version.requirement_version_id:
            raise HTTPException(409, "criterion does not belong to the approved requirement version")
    result = evaluate_execution(db, execution, submitted=payload.results)
    db.commit()
    return result


@app.get("/api/tasks/{task_id}/evaluations")
def list_task_evaluations(task_id: str, user_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    if task.user_id != user_id:
        raise HTTPException(403, "user does not own the task")
    runs = db.scalars(select(EvaluationRun).join(
        WorkflowExecution, WorkflowExecution.execution_id == EvaluationRun.execution_id
    ).where(WorkflowExecution.task_id == task_id).order_by(EvaluationRun.created_at.desc())).all()
    return [{
        "evaluation_run_id": run.evaluation_run_id,
        "execution_id": run.execution_id,
        "status": run.status,
        "created_at": run.created_at,
        "criteria": [
            {"criterion_id": row.criterion_id, "result_status": row.result_status, **(row.evidence_json or {})}
            for row in db.scalars(select(CriterionEvaluation).where(
                CriterionEvaluation.evaluation_run_id == run.evaluation_run_id))
        ],
    } for run in runs]


@app.post("/api/claims", response_model=ClaimOut)
def create_claim(payload: ClaimCreate, response: Response, db: Session = Depends(get_db)):
    if not db.get(UserAccount, payload.user_id):
        raise HTTPException(404, "user not found")
    task = db.get(Task, payload.task_id)
    if not task:
        raise HTTPException(404, "task not found")
    assert task is not None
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
    ensure_default_policy(db)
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
    assert claim is not None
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
    assert claim is not None
    if claim.user_id != payload.user_id:
        raise HTTPException(403, "claimant does not own this claim")
    existing = db.scalar(select(ClaimAppeal).where(ClaimAppeal.idempotency_key == payload.idempotency_key))
    if existing:
        if (existing.claim_id != claim_id or existing.user_id != payload.user_id
                or existing.statement != payload.statement or existing.evidence_refs_json != payload.evidence_refs):
            raise HTTPException(409, "appeal idempotency key is already in use")
        return existing
    if claim.status != "REJECTED" or claim.decision_at is None:
        raise HTTPException(409, "only a decided rejected claim can be appealed")
    if any(len(ref) > 128 for ref in payload.evidence_refs):
        raise HTTPException(422, "appeal evidence references must be 128 characters or fewer")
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
    # Re-running the advisory would overwrite a reviewer or settlement decision.
    if claim.status in {"APPROVED_PENDING_SETTLEMENT", "REJECTED", "APPEAL_PENDING", "SETTLED"}:
        raise HTTPException(409, "a decided or settled claim cannot be re-evaluated")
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
        result, llm_usage = await evaluate_with_ollama(
            context, ctx=ModelContext(project_id=task.project_id, task_id=task.task_id))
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


def ensure_default_policy(db: Session) -> PolicyVersion:
    """Ensure a simulated default policy exists so claim submission has a resolvable policy name.

    Policy IDs are server-configured and never exposed as DB credentials on the UI.
    """
    policy = db.scalars(select(PolicyVersion).where(
        PolicyVersion.policy_name == "STANDARD",
        PolicyVersion.is_simulated.is_(True),
    ).order_by(PolicyVersion.version_no.desc())).first()
    if policy:
        return policy
    policy = PolicyVersion(
        policy_name="STANDARD",
        version_no=1,
        config_json={
            "coverage_limit": "1000000",
            "deductible": "0",
            "compensation_factor": "1",
            "appeal_window_hours": int(os.getenv("INSURANCE_APPEAL_WINDOW_HOURS", "72")),
            "source": "simulated_prototype_policy",
        },
        is_simulated=True,
    )
    db.add(policy)
    db.flush()
    return policy


@app.get("/api/insurance/dashboard", response_model=InsuranceDashboardOut)
def insurance_dashboard(db: Session = Depends(get_db)):
    ensure_default_policy(db)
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


@app.get("/api/insurance/policies")
def list_insurance_policies(db: Session = Depends(get_db)):
    """List simulated policy names the UI may offer in the claims drawer policy selector.

    Policy IDs are server-configured; DB credentials are never returned.
    """
    ensure_default_policy(db)
    db.commit()

    policies = db.scalars(select(PolicyVersion).where(
        PolicyVersion.is_simulated.is_(True),
    ).order_by(PolicyVersion.policy_name.asc(), PolicyVersion.version_no.desc())).all()
    return [
        {
            "policy_name": p.policy_name,
            "version_no": p.version_no,
            "config_json": p.config_json,
            "is_simulated": p.is_simulated,
        }
        for p in policies
    ]


@app.post("/api/insurance/seed", response_model=InsuranceSeedOut)
def seed_insurance_data(payload: InsuranceSeedRequest, db: Session = Depends(get_db)):
    """Seed a complete insurance-ready dataset: user, authorized project, task,
    approved R2 requirement version, PRE snapshot, insurance pool, default policy.
    Returns the evidence hash required to submit a claim for the seeded task."""
    user = db.scalar(select(UserAccount).where(UserAccount.display_name == payload.display_name))
    if not user:
        user = UserAccount(display_name=payload.display_name, role="USER")
        db.add(user)
        db.flush()

    project = db.scalar(select(Project).where(Project.name == payload.project_name,
                                              Project.owner_user_id == user.user_id))
    if not project:
        project = Project(owner_user_id=user.user_id, name=payload.project_name,
                          repository_path="/workspace/seeded-insurance-repo", is_authorized=True)
        db.add(project)
        db.flush()

    task = db.scalar(select(Task).where(Task.project_id == project.project_id,
                                        Task.user_id == user.user_id,
                                        Task.raw_request == payload.raw_request))
    if not task:
        task = Task(project_id=project.project_id, user_id=user.user_id,
                    raw_request=payload.raw_request, state="CREATED")
        db.add(task)
        db.flush()

    requirement = db.scalar(select(Requirement).where(Requirement.task_id == task.task_id))
    if not requirement:
        requirement = Requirement(task_id=task.task_id, title="Seeded Insurance Requirement",
                                  description=payload.raw_request, formal_spec_json={})
        db.add(requirement)
        db.flush()

    req_hash = canonical_requirement_hash({"title": requirement.title, "description": requirement.description,
                                           "formal_spec": requirement.formal_spec_json})
    req_version = db.scalars(select(RequirementVersion).where(
        RequirementVersion.requirement_id == requirement.requirement_id,
        RequirementVersion.version_no == 1,
    )).first()
    if not req_version:
        req_version = RequirementVersion(
            requirement_id=requirement.requirement_id, version_no=1,
            readiness_state="R2", approval_state="APPROVED",
            description=requirement.description, formal_spec_json=requirement.formal_spec_json,
            requirement_hash=req_hash, approved_at=datetime.now(UTC), approved_by_user_id=user.user_id,
        )
        db.add(req_version)
        db.flush()

    snapshot = db.scalars(select(ProjectSnapshot).where(
        ProjectSnapshot.task_id == task.task_id,
        ProjectSnapshot.snapshot_kind == "PRE",
    )).first()
    if not snapshot:
        snapshot = ProjectSnapshot(
            task_id=task.task_id, snapshot_kind="PRE",
            snapshot_hash=sha256_bytes(b"seeded-insurance-pre-snapshot"),
            manifest_json={"seeded": True},
        )
        db.add(snapshot)
        db.flush()

    evidence_hash = core_evidence_hash(task, req_version, snapshot)

    ensure_default_policy(db)
    pool = db.scalar(select(InsurancePool))
    if not pool:
        pool = InsurancePool(name="Mock ST Pool", balance=Decimal(100000), is_simulated=True)
        db.add(pool)
        db.flush()
        db.add(PoolLedgerEntry(
            pool_id=pool.pool_id, claim_id=None, entry_type="FUNDING",
            amount=Decimal(100000), idempotency_key="seed-mock-st-pool-v1", is_simulated=True,
        ))

    wallet = db.scalar(select(Wallet).where(Wallet.user_id == user.user_id))
    if not wallet:
        wallet = Wallet(user_id=user.user_id, balance=Decimal(0), is_simulated=True)
        db.add(wallet)

    db.commit()
    return InsuranceSeedOut(
        user_id=user.user_id, project_id=project.project_id, task_id=task.task_id,
        requirement_id=requirement.requirement_id,
        requirement_version_id=req_version.requirement_version_id,
        snapshot_id=snapshot.project_snapshot_id, evidence_hash=evidence_hash,
        claim_ready=True,
    )


@app.get("/api/tasks/{task_id}/evidence-hash")
def task_evidence_hash(task_id: str, db: Session = Depends(get_db)):
    """Return the Core evidence hash for a task so the claim form can pre-fill it."""
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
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
    return {"task_id": task_id, "evidence_hash": core_evidence_hash(task, requirement_version, pre_snapshot)}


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
    if claim is None:
        raise HTTPException(404, "claim not found")
    if payload.decision in {"KEEP_OPEN", "REQUEST_EVIDENCE", "ESCALATE"}:
        action = "INVESTIGATION_CONTINUED" if payload.decision == "KEEP_OPEN" else f"INVESTIGATION_{payload.decision}"
        db.add(ClaimInteraction(claim_id=claim.claim_id, actor="REVIEWER", action=action,
                                payload_json={"investigation_id": investigation_id, "reason": payload.reason}))
        db.commit()
        return {"investigation_id": investigation_id, "status": "OPEN", "reason": payload.reason}
    if payload.decision == "APPROVE":
        require_verified_claim_calculation(db, claim)
        task = db.get(Task, claim.task_id)
        requirement = db.scalars(select(Requirement).where(Requirement.task_id == task.task_id)).first()
        if requirement is None:
            raise HTTPException(409, "claim has no linked requirement record")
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
    if claim is None:
        raise HTTPException(404, "claim not found")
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
def simulate_settlement(claim_id: str, amount: Decimal | None = None, db: Session = Depends(get_db)):
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(404, "claim not found")
    assert claim is not None
    task = db.get(Task, claim.task_id)
    if task is None:
        raise HTTPException(404, "task not found")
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
    if amount is not None:
        if not amount.is_finite():
            raise HTTPException(422, "settlement amount must be a finite decimal")
        if amount <= 0:
            raise HTTPException(422, "settlement amount must be positive")
    # Serialize settlements on the pool row so concurrent requests cannot lose balance
    # updates or pay two claims for one task.
    pool = db.scalar(select(InsurancePool).with_for_update().execution_options(populate_existing=True))
    idempotency_key = f"settle-{claim_id}"
    existing_pool = db.scalar(
        select(PoolLedgerEntry).where(PoolLedgerEntry.idempotency_key == idempotency_key)
    )
    if existing_pool:
        if amount is not None and amount != existing_pool.amount:
            raise HTTPException(409, "settlement amount differs from the existing settlement")
        return {"claim_id": claim_id, "status": "SETTLED", "amount": existing_pool.amount,
                "policy_id": claim.policy_id, "deductible_applied": claim.deductible,
                "coverage_limit": claim.coverage_limit, "simulated": True}
    calculation = db.scalars(select(Calculation).where(Calculation.claim_id == claim_id)
                              .order_by(Calculation.calculation_id.desc())).first()
    if amount is not None:
        payout = amount
    elif calculation is not None and calculation.total_amount is not None:
        payout = min(max(Decimal(0), calculation.total_amount - claim.deductible), claim.coverage_limit)
    else:
        payout = max(Decimal(0), claim.coverage_limit - claim.deductible)
    if payout > claim.coverage_limit:
        raise HTTPException(409, "settlement amount exceeds the policy coverage limit")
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
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == claim.user_id)
                       .with_for_update().execution_options(populate_existing=True))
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


@app.post("/api/tasks/{task_id}/analyze-review")
def analyze_and_generate_review(task_id: str, allow_no_repo: bool = False, db: Session = Depends(get_db)):
    import logging

    from sqlalchemy.exc import SQLAlchemyError

    logger = logging.getLogger("st_app.review")
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    project = db.get(Project, task.project_id)
    if not project or not project.is_authorized:
        raise HTTPException(403, "project repository is not authorized")

    repo_path_str = project.repository_path
    raw_request = task.raw_request
    project_id = project.project_id
    db.rollback()  # Release read transaction before slow filesystem/LLM operations.

    def _record_failure_state(failed_state: str, primary_error: str) -> None:
        db.rollback()
        try:
            t = db.get(Task, task_id)
            if t is not None:
                t.state = failed_state
                db.commit()
        except SQLAlchemyError as db_exc:
            db.rollback()
            logger.warning(
                "Failed to persist %s for task %s after primary error (%s): %s",
                failed_state,
                task_id,
                primary_error,
                db_exc,
            )

    try:
        repo_context = analyze_repository(Path(repo_path_str))
    except RepoAnalysisError as exc:
        if not allow_no_repo:
            _record_failure_state("ANALYSIS_FAILED", str(exc))
            raise HTTPException(422, str(exc)) from exc
        repo_context = {
            "repository_path": None,
            "branch": None,
            "commit": None,
            "git_dirty": None,
            "tree_hash": sha256_bytes(b"no-repo"),
            "snapshot_items": [],
            "extracted_files": [],
            "skipped_files": [],
            "is_empty": True,
        }

    try:
        review_markdown = generate_qwen_review(raw_request, repo_context, project_id=project_id, task_id=task_id)
    except ReviewGenerationError as exc:
        _record_failure_state("REVIEW_FAILED", str(exc))
        raise HTTPException(502, str(exc)) from exc

    # Short atomic write transaction after slow operations complete.
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")

    # Use the same hashing rules as the POST snapshot so the change manifest is accurate.
    if repo_context["repository_path"]:
        tree_hash, snapshot_items = snapshot_directory(Path(repo_path_str), task.project_id)
    else:
        tree_hash, snapshot_items = repo_context["tree_hash"], []
    pre = ProjectSnapshot(
        task_id=task_id,
        snapshot_kind="PRE",
        snapshot_hash=tree_hash,
        manifest_json={"items": snapshot_items},
        git_head=repo_context["commit"],
        git_dirty=repo_context["git_dirty"],
    )
    db.add(pre)
    db.flush()

    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task_id)).first()
    if requirement is None:
        requirement = Requirement(
            task_id=task_id,
            stable_identifier=f"REQ-{task_id[:8].upper()}",
            title=task.raw_request[:120],
        )
        db.add(requirement)
        db.flush()

    existing_versions = db.scalars(
        select(RequirementVersion).where(
            RequirementVersion.requirement_id == requirement.requirement_id
        ).order_by(RequirementVersion.version_no.asc())
    ).all()
    version_no = len(existing_versions) + 1
    review_version_label = f"1.{version_no - 1}"
    criteria = [
        {"criterion_code": "AC-01", "description": "Requirements review accepted and verified", "criticality": "MANDATORY"}
    ]
    formal_spec = {
        "review_version": review_version_label,
        "branch": repo_context["branch"],
        "extracted_file_count": len(repo_context["extracted_files"]),
        "skipped_files": repo_context["skipped_files"],
        "is_empty": repo_context["is_empty"],
    }
    req_hash = canonical_requirement_hash(
        requirement.title,
        review_markdown,
        "M",
        formal_spec,
        [],
        criteria,
    )
    version = RequirementVersion(
        requirement_id=requirement.requirement_id,
        version_no=version_no,
        readiness_state="R2",
        approval_state="PENDING",
        description=review_markdown,
        formal_spec_json=formal_spec,
        assumptions_json=[],
        requirement_hash=req_hash,
        supersedes_version_id=existing_versions[-1].requirement_version_id if existing_versions else None,
    )
    db.add(version)
    db.flush()
    db.add(
        AcceptanceCriterion(
            requirement_version_id=version.requirement_version_id,
            criterion_code="AC-01",
            description="Requirements review accepted and verified",
            criticality="MANDATORY",
        )
    )
    execution = WorkflowExecution(
        task_id=task_id,
        requirement_version_id=version.requirement_version_id,
        pre_snapshot_id=pre.project_snapshot_id,
        state="REVIEW_PENDING",
    )
    db.add(execution)
    task.state = "REVIEW_PENDING"
    db.commit()
    db.refresh(version)
    return {
        "task_id": task_id,
        "state": task.state,
        "review_version": review_version_label,
        "requirement_version_id": version.requirement_version_id,
        "requirement_hash": version.requirement_hash,
        "approval_state": version.approval_state,
        "markdown": version.description,
        "skipped_files": repo_context["skipped_files"],
        "is_empty": repo_context["is_empty"],
    }


@app.post("/api/tasks/{task_id}/review/reevaluate", response_model=RequirementVersionOut)
def reevaluate_review(
    task_id: str,
    payload: ReviewReevaluateRequest,
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    project = db.get(Project, task.project_id)
    if not project or project.owner_user_id != payload.actor_user_id:
        raise HTTPException(403, "actor does not own the task project")
    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task_id)).first()
    if not requirement:
        raise HTTPException(404, "requirement not found")
    previous_versions = db.scalars(
        select(RequirementVersion).where(
            RequirementVersion.requirement_id == requirement.requirement_id
        ).order_by(RequirementVersion.version_no.desc())
    ).all()
    if not previous_versions:
        raise HTTPException(404, "no prior review version found")
    latest = previous_versions[0]
    next_version_no = latest.version_no + 1
    next_label = f"1.{next_version_no - 1}"
    formal_spec = dict(latest.formal_spec_json or {})
    formal_spec["review_version"] = next_label
    formal_spec.pop("generated_documents", None)
    formal_spec.pop("documents_accepted", None)
    criteria = [{"criterion_code": "AC-01", "description": "Requirements review accepted and verified", "criticality": "MANDATORY"}]
    req_hash = canonical_requirement_hash(
        requirement.title,
        payload.markdown,
        "M",
        formal_spec,
        [],
        criteria,
    )
    successor = RequirementVersion(
        requirement_id=requirement.requirement_id,
        version_no=next_version_no,
        readiness_state="R2",
        approval_state="PENDING",
        description=payload.markdown,
        formal_spec_json=formal_spec,
        assumptions_json=[],
        requirement_hash=req_hash,
        supersedes_version_id=latest.requirement_version_id,
    )
    db.add(successor)
    db.flush()
    db.add(
        AcceptanceCriterion(
            requirement_version_id=successor.requirement_version_id,
            criterion_code="AC-01",
            description="Requirements review accepted and verified",
            criticality="MANDATORY",
        )
    )
    db.add(
        RequirementTransition(
            requirement_version_id=latest.requirement_version_id,
            transition_type="SUCCESSOR",
            actor_user_id=payload.actor_user_id,
            reason=f"Review edited and reevaluated as v{next_label}",
            prior_state=latest.approval_state,
            resulting_state="PENDING",
        )
    )
    task.state = "REVIEW_PENDING"
    db.commit()
    db.refresh(successor)
    return successor


def _template_documents_from_requirement(requirement: Requirement, version: RequirementVersion) -> list[dict]:
    """Deterministic, source-bound documents for the approved R2 requirement contract."""
    criteria = (version.formal_spec_json or {}).get("acceptance_criteria") or []
    ac_lines = "\n".join(
        f"- {item.get('criterion_code', 'AC')}: {item.get('description', '')}"
        for item in criteria if isinstance(item, dict)
    ) or "- See the approved requirement contract."
    source = f"Source: requirement version {version.version_no} (hash `{version.requirement_hash}`)."
    return [
        {"document_type": "PRD", "content_markdown": (
            f"# PRD — {requirement.title}\n\n{source}\n\n## Scope\n\n{version.description}\n\n"
            f"## Acceptance criteria\n\n{ac_lines}\n")},
        {"document_type": "ARCHITECTURE", "content_markdown": (
            f"# System Architecture — {requirement.title}\n\n{source}\n\n"
            "Aligned with approved scope and repository findings.\n")},
        {"document_type": "SDD", "content_markdown": (
            f"# Software Design Document — {requirement.title}\n\n{source}\n\n## Verification\n\n{ac_lines}\n")},
    ]


@app.post("/api/tasks/{task_id}/generate-documents")
async def generate_task_documents(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task_id)).first()
    if not requirement:
        raise HTTPException(409, "document generation blocked: requirements review is missing")
    latest = db.scalars(
        select(RequirementVersion).where(
            RequirementVersion.requirement_id == requirement.requirement_id
        ).order_by(RequirementVersion.version_no.desc())
    ).first()
    if not latest or latest.approval_state != "APPROVED" or latest.readiness_state != "R2":
        raise HTTPException(409, "document generation blocked: current requirements review version must be approved at R2")

    review = db.scalars(select(RequirementsReview).where(
        RequirementsReview.task_id == task_id,
        RequirementsReview.state == "ACCEPTED",
    ).order_by(RequirementsReview.version_no.desc())).first()
    if review:
        try:
            docs = await generate_project_documents_with_ollama(
                review.review_json, ctx=ModelContext(project_id=task.project_id, task_id=task.task_id))
        except Exception as exc:
            raise HTTPException(502, f"Qwen project-document generation failed: {exc}") from exc
    else:
        # Repository-analysis flow (no LLM review record): spec 07 requires deterministic
        # templates bound to the approved R2 contract rather than an LLM call.
        docs = _template_documents_from_requirement(requirement, latest)

    document_type_keys = {"PRD": "prd", "ARCHITECTURE": "architecture", "SDD": "sdd"}
    docs_payload = {"prd": "", "architecture": "", "sdd": ""}
    rows: list[ProjectDocument] = []
    for doc in docs:
        content = doc["content_markdown"]
        dtype = doc["document_type"]
        key = document_type_keys.get(dtype)
        if key:
            docs_payload[key] = content
        if review is not None:
            rows.append(ProjectDocument(review_id=review.review_id, document_type=dtype,
                content_markdown=content, content_sha256=sha256_bytes(content.encode("utf-8")), state="DRAFT"))
    db.add_all(rows)
    spec = dict(latest.formal_spec_json or {})
    spec["generated_documents"] = docs_payload
    spec["documents_accepted"] = False
    latest.formal_spec_json = spec
    task.state = "DOCUMENTS_GENERATED"
    db.commit()
    return {"task_id": task_id, "requirement_version_id": latest.requirement_version_id, "documents": docs_payload}


@app.post("/api/tasks/{task_id}/handoff")
def accept_documents_and_handoff(task_id: str, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    requirement = db.scalars(select(Requirement).where(Requirement.task_id == task_id)).first()
    if not requirement:
        raise HTTPException(409, "handoff blocked: requirements review is missing")
    latest = db.scalars(
        select(RequirementVersion).where(
            RequirementVersion.requirement_id == requirement.requirement_id
        ).order_by(RequirementVersion.version_no.desc())
    ).first()
    if not latest or latest.approval_state != "APPROVED" or latest.readiness_state != "R2":
        raise HTTPException(409, "handoff blocked: requirements review must be approved at R2")
    spec = dict(latest.formal_spec_json or {})
    if not spec.get("generated_documents"):
        raise HTTPException(409, "handoff blocked: generated PRD/Architecture/SDD documents are required")
    if spec.get("documents_accepted"):
        raise HTTPException(409, "handoff already completed for this requirements review version")

    spec["documents_accepted"] = True
    latest.formal_spec_json = spec
    pre_snap = db.scalars(
        select(ProjectSnapshot).where(
            ProjectSnapshot.task_id == task_id,
            ProjectSnapshot.snapshot_kind == "PRE",
        ).order_by(ProjectSnapshot.captured_at.desc())
    ).first()
    if not pre_snap:
        raise HTTPException(409, "handoff blocked: pre-execution snapshot is missing")
    # Source snapshots and reviews have their own per-task version sequences.
    source_version_no = (db.scalar(select(func.max(RequirementSourceSnapshot.version_no)).where(
        RequirementSourceSnapshot.task_id == task_id)) or 0) + 1
    review_version_no = (db.scalar(select(func.max(RequirementsReview.version_no)).where(
        RequirementsReview.task_id == task_id)) or 0) + 1
    src_snap = RequirementSourceSnapshot(
        task_id=task_id,
        version_no=source_version_no,
        raw_input=task.raw_request,
        raw_input_sha256=sha256_bytes(task.raw_request.encode("utf-8")),
        repository_json={"git_head": pre_snap.git_head, "git_dirty": pre_snap.git_dirty},
        source_items_json=pre_snap.manifest_json.get("items", []),
        snapshot_sha256=pre_snap.snapshot_hash,
    )
    db.add(src_snap)
    db.flush()
    review_row = RequirementsReview(
        task_id=task_id,
        source_snapshot_id=src_snap.source_snapshot_id,
        version_no=review_version_no,
        review_json=spec,
        document_markdown=latest.description,
        document_sha256=latest.requirement_hash,
        review_sha256=latest.requirement_hash,
        state="ACCEPTED",
        model_id=os.getenv("QWEN_MODEL", "qwen3:4b"),
    )
    db.add(review_row)
    db.flush()
    db.add(
        HarnessHandoff(
            task_id=task_id,
            review_id=review_row.review_id,
            package_json=spec["generated_documents"],
            package_sha256=canonical_json_hash({
                "task_id": task_id,
                "requirement_version_id": latest.requirement_version_id,
                "documents": spec["generated_documents"],
            }),
            status="READY",
        )
    )
    db.flush()

    execution = db.scalars(select(WorkflowExecution).where(
        WorkflowExecution.task_id == task_id,
        WorkflowExecution.requirement_version_id == latest.requirement_version_id,
        WorkflowExecution.pre_snapshot_id == pre_snap.project_snapshot_id,
    )).first()
    if execution is None:
        db.add(WorkflowExecution(
            task_id=task_id,
            requirement_version_id=latest.requirement_version_id,
            pre_snapshot_id=pre_snap.project_snapshot_id,
            state="CONTEXT_VALIDATION",
            started_at=pre_snap.captured_at,
        ))
        db.flush()

    post_res = create_post_snapshot(task_id, db)
    evaluation = post_res["automatic_evaluation"]
    task.state = "COMPLETED"
    task.final_outcome = evaluation["status"]
    db.commit()
    return {
        "task_id": task_id,
        "status": "HANDOFF_COMPLETED",
        "manifest_id": post_res["manifest_id"],
        "evaluation_run_id": evaluation.get("evaluation_run_id"),
        "evaluation_status": evaluation["status"],
        "criteria": evaluation["criteria"],
    }


@app.get("/api/policy/status")
def get_policy_status():
    from .policy_registry import (
        CLAIM_WINDOW_HOURS,
        CONFIDENCE_AUTOMATION_THRESHOLD,
        CONTROLLED_VOCABULARIES,
        UNAPPROVED_POLICY_PARAMETERS,
    )

    return {
        "confidence_automation_threshold": str(CONFIDENCE_AUTOMATION_THRESHOLD),
        "claim_window_hours": CLAIM_WINDOW_HOURS,
        "controlled_vocabularies": CONTROLLED_VOCABULARIES,
        "unapproved_parameters": UNAPPROVED_POLICY_PARAMETERS,
    }


@app.get("/api/reconciliation/summary")
def get_reconciliation_summary(db: Session = Depends(get_db)):
    from .claim_engine import reconcile_ledger

    pool_rows = [
        {"claim_id": e.claim_id, "amount": e.amount}
        for e in db.scalars(select(PoolLedgerEntry)).all()
    ]
    wallet_rows = [
        {"claim_id": e.claim_id, "amount": e.amount}
        for e in db.scalars(select(WalletLedgerEntry)).all()
    ]
    return reconcile_ledger(pool_rows, wallet_rows)
