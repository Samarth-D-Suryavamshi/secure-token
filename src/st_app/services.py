import hashlib
import json
import re
import subprocess
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    AcceptanceCriterion,
    CriterionEvaluation,
    EvaluationRun,
    Project,
    ProjectSnapshot,
    Requirement,
    RequirementVersion,
    Task,
    WorkflowExecution,
)

SECRET_PATTERN = re.compile(
    r"(?i)(?:api[_-]?key|password|secret|private[_-]?key|access[_-]?token)\s*[:=]",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_requirement_hash(
    title: str,
    description: str,
    priority: str,
    formal_spec_json: dict,
    assumptions_json: list,
    acceptance_criteria: list,
) -> str:
    payload = {
        "title": title,
        "description": description,
        "priority": priority,
        "formal_spec_json": formal_spec_json,
        "assumptions_json": assumptions_json,
        "acceptance_criteria": acceptance_criteria,
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256_bytes(canonical.encode("utf-8"))


def snapshot_directory(root: Path, project_id: str) -> tuple[str, list[dict]]:
    root = root.resolve()
    items: list[dict] = []
    if not root.exists() or not root.is_dir():
        return sha256_bytes(b"missing"), items
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if any(part.startswith(".") for part in Path(relative).parts):
            continue
        if relative.startswith(("node_modules/", "dist/", "build/", ".venv/", "venv/")):
            continue
        if path.is_symlink():
            try:
                link_value = str(path.readlink())
                escaped = not path.resolve(strict=False).is_relative_to(root)
            except (OSError, RuntimeError):
                link_value = "unresolved"
                escaped = True
            items.append({
                "path": relative,
                "sha256": sha256_bytes(link_value.encode("utf-8")),
                "redacted": False,
                "excluded": True,
                "classification": "EXCLUDED",
                "reason": "Symbolic link escaped authorized workspace" if escaped else "Symbolic link excluded from file snapshot",
                "symlink_escape": escaped,
            })
            continue
        try:
            content = path.read_bytes()
        except OSError:
            continue
        lowered = content.decode("utf-8", errors="ignore").lower()
        redacted = SECRET_PATTERN.search(lowered) is not None
        items.append({
            "path": relative,
            "sha256": sha256_bytes(content),
            "redacted": redacted,
            "excluded": False,
            "classification": "CURRENT",
            "reason": "Secret marker detected; only the content hash is stored" if redacted else "Repository file captured",
            "symlink_escape": False,
        })
    root_payload = json.dumps(items, sort_keys=True, separators=(",", ":")).encode()
    return sha256_bytes(root_payload), items


def normalize_usage(provider: str, raw_usage: dict | None) -> dict:
    if not raw_usage:
        return {
            "usage_status": "NOT_REPORTED",
            "usage_provenance": "PROVIDER_NOT_REPORTED",
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "breakdown_json": {},
        }
    provider = provider.lower()
    if provider == "anthropic":
        uncached = raw_usage.get("input_tokens")
        cached_read = raw_usage.get("cache_read_input_tokens")
        cache_write = raw_usage.get("cache_creation_input_tokens")
        if uncached is None and cached_read is None and cache_write is None:
            input_tokens = None
        else:
            input_tokens = (uncached or 0) + (cached_read or 0) + (cache_write or 0)
        output_tokens = raw_usage.get("output_tokens")
    else:
        input_tokens = raw_usage.get("prompt_tokens")
        output_tokens = raw_usage.get("completion_tokens")
    if input_tokens is None or output_tokens is None:
        status = "NOT_REPORTED"
        provenance = "PARTIALLY_PROVIDER_REPORTED"
    elif input_tokens == 0 and output_tokens == 0:
        status = "ZERO"
        provenance = "PROVIDER_REPORTED"
    else:
        status = "REPORTED"
        provenance = "PROVIDER_REPORTED"
    total = None if input_tokens is None or output_tokens is None else input_tokens + output_tokens
    return {
        "usage_status": status,
        "usage_provenance": provenance,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total,
        "breakdown_json": raw_usage,
    }


def fixed_route(policy: str, task_features: dict) -> dict:
    experimental = policy != "fixed"
    model_id = "qwen3:4b"
    provider_id = "ollama"
    return {
        "policy": policy,
        "model_id": model_id,
        "provider_id": provider_id,
        "experimental": experimental,
    }


def hard_gate(db: Session, evaluation_run_id: str) -> str:
    rows = db.query(CriterionEvaluation).filter(
        CriterionEvaluation.evaluation_run_id == evaluation_run_id
    ).all()
    if not rows:
        return "NOT_ASSESSED"
    run = db.get(EvaluationRun, evaluation_run_id)
    execution = db.get(WorkflowExecution, run.execution_id)
    required = db.query(AcceptanceCriterion).filter(
        AcceptanceCriterion.requirement_version_id == execution.requirement_version_id,
        AcceptanceCriterion.criticality.in_(["MANDATORY", "CRITICAL"]),
    ).all()
    submitted = {row.criterion_id: row.result_status for row in rows}
    statuses = [submitted.get(criterion.criterion_id, "NOT_ASSESSED") for criterion in required]
    if "FAIL" in statuses:
        return "FAIL"
    if any(status != "PASS" for status in statuses):
        return "INCONCLUSIVE"
    return "PASS"


def latest_requirement_versions_for_task(
    db: Session,
    task_id: str,
) -> list[RequirementVersion]:
    requirements = db.scalars(
        select(Requirement)
        .where(Requirement.task_id == task_id)
        .order_by(Requirement.created_at.desc(), Requirement.requirement_id.desc())
    ).all()
    versions = []
    for requirement in requirements:
        version = db.scalars(
            select(RequirementVersion)
            .where(RequirementVersion.requirement_id == requirement.requirement_id)
            .order_by(RequirementVersion.version_no.desc())
        ).first()
        if version is None:
            return []
        versions.append(version)
    return versions


def latest_requirement_version_for_task(
    db: Session,
    task_id: str,
) -> RequirementVersion | None:
    """Return the newest version for the most recently created task requirement."""
    requirement = db.scalars(
        select(Requirement)
        .where(Requirement.task_id == task_id)
        .order_by(Requirement.created_at.desc(), Requirement.requirement_id.desc())
    ).first()
    if requirement is None:
        return None
    return db.scalars(
        select(RequirementVersion)
        .where(RequirementVersion.requirement_id == requirement.requirement_id)
        .order_by(RequirementVersion.version_no.desc())
    ).first()


def is_explicitly_approved_r2_requirement_version(
    db: Session,
    task_id: str,
    version: RequirementVersion,
) -> bool:
    requirement = db.get(Requirement, version.requirement_id)
    latest_version = db.scalars(
        select(RequirementVersion)
        .where(RequirementVersion.requirement_id == version.requirement_id)
        .order_by(RequirementVersion.version_no.desc())
    ).first()
    if (
        requirement is None
        or requirement.task_id != task_id
        or latest_version is None
        or latest_version.requirement_version_id != version.requirement_version_id
        or version.readiness_state != "R2"
        or version.approval_state != "APPROVED"
        or version.approved_by_user_id is None
        or version.approved_at is None
    ):
        return False

    task = db.get(Task, task_id)
    project = db.get(Project, task.project_id) if task is not None else None
    return project is not None and version.approved_by_user_id == project.owner_user_id


def core_evidence_hash(
    task: Task,
    requirement_version: RequirementVersion | None,
    pre_snapshot: ProjectSnapshot | None,
) -> str:
    payload = {
        "task_id": task.task_id,
        "raw_request": task.raw_request,
        "requirement_version_id": (
            requirement_version.requirement_version_id if requirement_version else None
        ),
        "requirement_hash": requirement_version.requirement_hash if requirement_version else None,
        "pre_snapshot_hash": pre_snapshot.snapshot_hash if pre_snapshot else None,
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256_bytes(canonical.encode("utf-8"))


def analyze_requirement_text(description: str, formal_spec_json: dict, acceptance_criteria: list) -> list[dict]:
    findings: list[dict] = []
    lowered = description.lower()
    if description.strip():
        findings.append({
            "finding_type": "MISSING_TECHNICAL_CONSTRAINT",
            "category": "FACT",
            "description": f"Confirmed requirement statement: {description.strip()}",
            "resolved": True,
        })
    if not description.strip():
        findings.append({
            "finding_type": "MISSING_INFORMATION",
            "category": "UNRESOLVED",
            "description": "The requirement description is missing.",
            "resolved": False,
        })
    if any(marker in lowered for marker in ("tbd", "unknown", "maybe", "unclear")):
        findings.append({
            "finding_type": "AMBIGUITY",
            "category": "UNRESOLVED",
            "description": "The requirement contains an explicit ambiguity marker.",
            "resolved": False,
        })
    if "always" in lowered and "never" in lowered:
        findings.append({
            "finding_type": "CONTRADICTION",
            "category": "UNRESOLVED",
            "description": "The requirement contains potentially conflicting absolute constraints.",
            "resolved": False,
        })
    if any(marker in lowered for marker in ("assume", "assumed", "likely", "presumed", "should")):
        findings.append({
            "finding_type": "UNVERIFIED_ASSUMPTION",
            "category": "ASSUMPTION",
            "description": "The requirement contains an unverified assumption.",
            "resolved": False,
        })
    if not acceptance_criteria:
        findings.append({
            "finding_type": "INCOMPLETE_CRITERION",
            "category": "UNRESOLVED",
            "description": "No measurable acceptance criteria were supplied.",
            "resolved": False,
        })
    if not formal_spec_json:
        findings.append({
            "finding_type": "MISSING_TECHNICAL_CONSTRAINT",
            "category": "UNRESOLVED",
            "description": "Formal technical constraints are not yet specified.",
            "resolved": False,
        })
    return findings


def assess_readiness(db: Session, requirement_version_id: str) -> str:
    from sqlalchemy import select

    from .models import ClarificationQuestion, RequirementFinding

    unresolved = db.scalars(
        select(RequirementFinding).where(
            RequirementFinding.requirement_version_id == requirement_version_id,
            RequirementFinding.resolved.is_(False),
        )
    ).all()
    open_questions = db.scalars(
        select(ClarificationQuestion).where(
            ClarificationQuestion.requirement_version_id == requirement_version_id,
            ClarificationQuestion.status == "OPEN",
        )
    ).all()
    blockers = {
            "AMBIGUITY",
            "MISSING_INFORMATION",
            "CONTRADICTION",
            "INCOMPLETE_CRITERION",
            "MISSING_TECHNICAL_CONSTRAINT",
    }
    if open_questions or any(finding.finding_type in blockers for finding in unresolved):
        return "R0"
    if unresolved:
        return "R1"
    return "R2"


def git_repository_state(workspace: Path) -> dict:
    if not workspace.exists():
        return {"git_head": None, "git_dirty": None, "changed_files": [], "health": "UNAVAILABLE"}
    try:
        head = subprocess.run(
            ["git", "-C", str(workspace), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        return {"git_head": None, "git_dirty": None, "changed_files": [], "health": "UNAVAILABLE"}
    status = subprocess.run(
        ["git", "-C", str(workspace), "status", "--porcelain"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    ).stdout
    changed_files = [line[3:] for line in status.splitlines() if len(line) > 3]
    return {
        "git_head": head,
        "git_dirty": bool(status.strip()),
        "changed_files": changed_files,
        "health": "NOT_RUN",
    }


def manifest_hash(entries: list[dict]) -> str:
    canonical = json.dumps(entries, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256_bytes(canonical.encode("utf-8"))


def restricted_command(command: list[str], cwd: Path, timeout: int = 300) -> dict:
    resolved_cwd = cwd.resolve()
    if not resolved_cwd.exists():
        raise ValueError("authorized workspace does not exist")
    completed = subprocess.run(
        command,
        cwd=resolved_cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return {
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "isolation_level": "RESTRICTED_PROCESS",
    }
