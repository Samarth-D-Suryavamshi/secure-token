"""Automatic planner: approved R2 requirement + accepted artifacts -> validated execution DAG.

Two deterministic templates, chosen from the requirement classification:

* DEBUG  (bug / fix / failing test): DISCOVERY (reproduce + localize, read-only) -> IMPLEMENTATION (patch inside
  the localized write paths) -> TEST (run the verification command).
* BUILD  (feature / new module / new product): RESEARCH (read-only DISCOVERY) -> DESIGN (read-only INTERFACE) ->
  one IMPLEMENTATION per module -> TEST authoring -> final TEST verification.

A model may *propose* a decomposition (modules and write paths) as JSON. The proposal is only an input: every path
is normalized, the resulting specs go through harness.validate_dag and create_plan's budget/artifact/baseline gates,
and an invalid proposal silently falls back to the deterministic template (recorded in the result, never fatal).
The model never overrides a gate.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .artifacts import _criteria, extract_features
from .harness import (
    HarnessError,
    TaskSpec,
    approved_baseline,
    create_plan,
    normalize_scope_path,
)
from .harness_models import ExecutionPlan
from .identity_models import AgentGrant, AgentIdentity
from .models import utcnow

DEBUG_CATEGORIES = {"BUG", "BUGFIX", "FIX", "DEBUG", "DEFECT", "REGRESSION"}
DEBUG_HINT = re.compile(r"\b(bug\w*|fix\w*|debug\w*|failing|fails?|regression|broken|crash\w*|error\w*|incorrect|"
                        r"off[- ]by[- ]one)\b")
READ_ONLY_TOOLS = ("read_file", "list_directory", "search_code")
DEFAULT_VERIFY = "python -m pytest -q"
CODE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".rb", ".cs")
MAX_MODULES = 5

Proposer = Callable[[dict[str, Any]], dict[str, Any] | None]


@dataclass
class AutoPlanResult:
    plan: ExecutionPlan
    mode: str
    source: str  # TEMPLATE | MODEL_PROPOSAL
    rejected_proposal: list[str] = field(default_factory=list)


def classify(version: Any, features: dict[str, Any]) -> str:
    """DEBUG or BUILD; explicit task_category wins over keyword hints."""
    spec = version.formal_spec_json or {}
    category = str(spec.get("task_category") or "").upper()
    if category in DEBUG_CATEGORIES:
        return "DEBUG"
    if category:
        return "BUILD"
    text = re.sub(r"[_./]", " ", (version.description or "").lower())
    if DEBUG_HINT.search(text) and not features.get("new_subsystem") and not features.get("new_feature"):
        return "DEBUG"
    return "BUILD"


def _snapshot_paths(snapshot: Any) -> list[str]:
    items = (snapshot.manifest_json or {}).get("items", []) if snapshot is not None else []
    return sorted({str(i["path"]) for i in items if isinstance(i, dict) and i.get("path")})


def _is_test(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith(("tests/", "test/")) or name.startswith("test_") or name.endswith(("_test.py", ".test.ts"))


def _clean(paths: Any) -> list[str]:
    out: list[str] = []
    for raw in paths if isinstance(paths, list) else []:
        try:
            path = normalize_scope_path(str(raw))
        except HarnessError:
            continue
        if path not in out:
            out.append(path)
    return out


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) > 2}


def _identifiers(text: str) -> set[str]:
    """Code identifiers named in the request (page_count, verifyPassword), which are stronger evidence than words."""
    return {m for m in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", text) if "_" in m or re.search(r"[a-z][A-Z]", m)}


def localize(version: Any, snapshot: Any, root: Path | None = None) -> tuple[list[str], list[str]]:
    """(source write paths, test paths) for a DEBUG plan. Explicit spec paths win. Otherwise source files are
    scored: identifiers from the request found in the file (x5), request words in the path (x1, prefix match),
    bounded reads of the approved snapshot's files. Files scoring zero are never chosen when any file scores."""
    spec = version.formal_spec_json or {}
    paths = _snapshot_paths(snapshot)
    tests = [p for p in paths if _is_test(p) and p.endswith(CODE_SUFFIXES)]
    explicit = _clean(spec.get("write_paths") or spec.get("affected_files"))
    if explicit:
        return explicit[:MAX_MODULES], tests
    description = version.description or ""
    wanted, idents = _words(description), _identifiers(description)
    sources = [p for p in paths if p.endswith(CODE_SUFFIXES) and not _is_test(p)]

    def score(path: str) -> int:
        stems = _words(path)
        value = sum(1 for w in wanted for s in stems if s.startswith(w) or w.startswith(s))
        if root is not None and idents:
            try:
                body = (root / path).read_text(encoding="utf-8", errors="ignore")[:200_000]
            except OSError:
                body = ""
            value += 5 * sum(1 for ident in idents if ident in body)
        return value

    scored = sorted(((score(p), p) for p in sources[:400]), key=lambda item: (-item[0], item[1]))
    best = scored[0][0] if scored else 0
    if best > 0:
        return [p for s, p in scored if s * 2 >= best][:3], tests
    return [p for _, p in scored][:3], tests


def _owner(db: Session, project_id: str, role: str, fallback_user: str) -> tuple[str, str]:
    """An active agent of that role with a live grant owns the task; otherwise the requesting user does."""
    row = db.execute(select(AgentIdentity.agent_id).join(AgentGrant, AgentGrant.agent_id == AgentIdentity.agent_id)
                     .where(AgentIdentity.project_id == project_id, AgentIdentity.agent_type == role,
                            AgentIdentity.status == "ACTIVE", AgentGrant.revoked_at.is_(None),
                            AgentGrant.expires_at > utcnow())
                     .order_by(AgentIdentity.created_at).limit(1)).first()
    return ("AGENT", row[0]) if row else ("USER", fallback_user)


def _module_name(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")[:40] or "module"


def _apply_proposal(mode: str, proposal: dict[str, Any] | None, default_modules: list[dict[str, Any]]
                    ) -> tuple[list[dict[str, Any]], list[str]]:
    """Validated modules from a model proposal; reasons it was rejected (then the template is used)."""
    if proposal is None:
        return default_modules, []
    raw = proposal.get("modules")
    if not isinstance(raw, list) or not raw:
        return default_modules, ["PROPOSAL_NO_MODULES"]
    modules: list[dict[str, Any]] = []
    problems: list[str] = []
    for item in raw[:MAX_MODULES]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            problems.append("PROPOSAL_MALFORMED_MODULE")
            continue
        paths = _clean(item.get("write_paths"))
        if len(paths) != len(item.get("write_paths") or []):
            problems.append(f"PROPOSAL_PATH_REJECTED:{item['name'][:40]}")
        if not paths:
            continue
        modules.append({"name": _module_name(item["name"]), "write_paths": paths,
                        "objective": str(item.get("objective") or "")[:500]})
    names = [m["name"] for m in modules]
    if len(names) != len(set(names)):
        problems.append("PROPOSAL_DUPLICATE_MODULE")
    if problems or not modules:
        return default_modules, problems or ["PROPOSAL_NO_VALID_MODULES"]
    if mode == "DEBUG":
        modules = [{"name": "fix", "write_paths": sorted({p for m in modules for p in m["write_paths"]})[:MAX_MODULES],
                    "objective": modules[0]["objective"]}]
    return modules, []


def build_specs(db: Session, task_id: str, *, user_id: str, proposer: Proposer | None = None
                ) -> tuple[str, list[TaskSpec], str, list[str]]:
    version, snapshot = approved_baseline(db, task_id)
    if version is None or version.readiness_state != "R2":
        raise HarnessError("REQUIREMENT_NOT_APPROVED", "an approved R2 requirement version is required")
    if snapshot is None:
        raise HarnessError("SNAPSHOT_NOT_APPROVED", "an approved, current PRE snapshot is required")
    project_id = _project_id(db, task_id)
    features = extract_features(db, version)
    mode = classify(version, features)
    spec = version.formal_spec_json or {}
    verify_cmd = str(spec.get("verification_command") or DEFAULT_VERIFY)[:300]
    codes = tuple(c.criterion_code for c in _criteria(db, version))
    objective = (version.description or "").strip()[:1500]

    if mode == "DEBUG":
        from .models import Project, Task
        repo = db.get_one(Project, db.get_one(Task, task_id).project_id).repository_path
        sources, tests = localize(version, snapshot, Path(repo) if repo else None)
        default = [{"name": "fix", "write_paths": sources or ["src"], "objective": ""}]
    else:
        module_paths = _clean(spec.get("modules") or spec.get("affected_modules"))
        default = [{"name": _module_name(m), "write_paths": [m], "objective": ""} for m in module_paths[:MAX_MODULES]] \
            or [{"name": "core", "write_paths": ["src"], "objective": ""}]
        tests = []
    context = {"mode": mode, "objective": objective, "files": _snapshot_paths(snapshot)[:200],
               "default_modules": default, "acceptance_criteria": list(codes)}
    proposal: dict[str, Any] | None = None
    if proposer is not None:
        try:
            proposal = proposer(context)
        except Exception as error:  # noqa: BLE001 - a failed proposal is a fallback, never a plan failure
            proposal, rejected = None, [f"PROPOSAL_FAILED:{type(error).__name__}"]
        else:
            rejected = []
    else:
        rejected = []
    modules, problems = _apply_proposal(mode, proposal, default)
    rejected += problems
    source = "MODEL_PROPOSAL" if proposal is not None and not problems and not rejected else "TEMPLATE"

    def own(role: str) -> dict[str, Any]:
        owner_type, owner_id = _owner(db, project_id, role, user_id)
        return {"owner_type": owner_type, "owner_id": owner_id}

    verification = {"command": verify_cmd, "timeout_seconds": 300}
    module_cmd = spec.get("module_verification_command")  # before tests exist, a module must at least build

    def module_verification(paths: list[str]) -> dict[str, Any]:
        if module_cmd:
            return {"command": str(module_cmd)[:300], "timeout_seconds": 300}
        # the sandbox mounts the workspace read-only, so the check must not write bytecode: import with -B
        modules = [re.sub(r"\.py$", "", p).replace("/", ".") for p in paths]
        modules = [m for m in modules if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*", m)]
        if not modules:
            return verification
        return {"command": "python -B -c", "arguments": [f"import {', '.join(modules)}"], "timeout_seconds": 300}
    specs: list[TaskSpec] = []
    if mode == "DEBUG":
        fix = modules[0]
        specs.append(TaskSpec(task_key="discover", title="Reproduce and localize the defect", task_type="DISCOVERY",
                              role="CONTEXT_CURATOR", allowed_tools=READ_ONLY_TOOLS, **own("CONTEXT_CURATOR"),
                              objective=f"Reproduce the reported defect and localize it. Report the failing test, "
                                        f"root cause and the files to change. Request: {objective}"))
        specs.append(TaskSpec(task_key="fix", title="Patch the defect", task_type="IMPLEMENTATION", role="IMPLEMENTER",
                              depends_on=("discover",), write_paths=tuple(fix["write_paths"]),
                              allowed_tools=(*READ_ONLY_TOOLS, "apply_patch", "create_file", "modify_file"),
                              acceptance_criteria=codes, verification=verification, **own("IMPLEMENTER"),
                              objective=fix["objective"] or f"Apply the minimal fix for: {objective}. "
                                                            f"Change only {', '.join(fix['write_paths'])}; "
                                                            f"related tests: {', '.join(tests[:5]) or 'none found'}."))
        specs.append(TaskSpec(task_key="verify", title="Run the test suite", task_type="TEST", role="TESTER",
                              depends_on=("fix",), allowed_tools=(*READ_ONLY_TOOLS, "run_tests"),
                              acceptance_criteria=codes, verification=verification, **own("TESTER"),
                              objective="Run the verification command and confirm the defect is fixed "
                                        "with no regressions."))
    else:
        specs.append(TaskSpec(task_key="research", title="Research the codebase and constraints",
                              task_type="DISCOVERY", role="CONTEXT_CURATOR", allowed_tools=READ_ONLY_TOOLS,
                              **own("CONTEXT_CURATOR"),
                              objective=f"Survey the repository, existing conventions and dependencies relevant to: "
                                        f"{objective}. Report findings only."))
        specs.append(TaskSpec(task_key="design", title="Design modules and interfaces", task_type="INTERFACE",
                              role="PLANNER", depends_on=("research",), allowed_tools=READ_ONLY_TOOLS,
                              acceptance_criteria=codes, **own("PLANNER"),
                              objective="Define module boundaries, public interfaces and the test plan for: "
                                        + ", ".join(m["name"] for m in modules)))
        impl_keys: list[str] = []
        for module in modules:
            key = f"impl-{module['name']}"
            impl_keys.append(key)
            specs.append(TaskSpec(task_key=key, title=f"Implement {module['name']}", task_type="IMPLEMENTATION",
                                  role="IMPLEMENTER", depends_on=("design",), write_paths=tuple(module["write_paths"]),
                                  allowed_tools=(*READ_ONLY_TOOLS, "create_file", "modify_file", "apply_patch"),
                                  # a compile check is not evidence for a criterion; tests/verify carry the codes
                                  verification=module_verification(module["write_paths"]),
                                  **own("IMPLEMENTER"),
                                  objective=module["objective"] or f"Implement module {module['name']} inside "
                                                                    f"{', '.join(module['write_paths'])} for: {objective}"))
        specs.append(TaskSpec(task_key="tests", title="Author tests", task_type="IMPLEMENTATION", role="IMPLEMENTER",
                              depends_on=tuple(impl_keys), write_paths=("tests",),
                              allowed_tools=(*READ_ONLY_TOOLS, "create_file", "modify_file", "apply_patch"),
                              acceptance_criteria=codes, verification=verification, **own("IMPLEMENTER"),
                              objective="Write automated tests under tests/ covering every acceptance criterion."))
        specs.append(TaskSpec(task_key="verify", title="Verify the build", task_type="TEST", role="TESTER",
                              depends_on=("tests",), allowed_tools=(*READ_ONLY_TOOLS, "run_tests"),
                              acceptance_criteria=codes, verification=verification, **own("TESTER"),
                              objective="Run the full verification command; every acceptance criterion must pass."))
    return mode, specs, source, rejected


def _project_id(db: Session, task_id: str) -> str:
    from .models import Task
    return db.get_one(Task, task_id).project_id


def auto_plan(db: Session, task_id: str, *, user_id: str, actor_role: str, proposer: Proposer | None = None,
              max_concurrency: int = 2) -> AutoPlanResult:
    """Build, validate and persist a plan. If a model proposal yields an invalid DAG, the deterministic template
    is used instead; if the template itself is invalid, the request fails with the validation errors."""
    mode, specs, source, rejected = build_specs(db, task_id, user_id=user_id, proposer=proposer)
    if source == "MODEL_PROPOSAL":
        savepoint = db.begin_nested()
        try:
            plan = create_plan(db, task_id, specs, created_by_user_id=user_id, actor_role=actor_role,
                               max_concurrency=max_concurrency)
        except HarnessError as error:
            savepoint.rollback()
            if error.code != "DAG_INVALID":
                raise
            errors = (getattr(error, "details", None) or {}).get("errors", [])
            rejected = [f"PROPOSAL_DAG_INVALID:{e}" for e in errors[:5]] or ["PROPOSAL_DAG_INVALID"]
            mode, specs, source, _ = build_specs(db, task_id, user_id=user_id, proposer=None)
        else:
            savepoint.commit()
            return AutoPlanResult(plan=plan, mode=mode, source=source, rejected_proposal=rejected)
    plan = create_plan(db, task_id, specs, created_by_user_id=user_id, actor_role=actor_role,
                       max_concurrency=max_concurrency)
    return AutoPlanResult(plan=plan, mode=mode, source=source, rejected_proposal=rejected)


PROPOSAL_SCHEMA = {"type": "object", "required": ["modules"], "properties": {"modules": {
    "type": "array", "minItems": 1, "maxItems": MAX_MODULES, "items": {
        "type": "object", "required": ["name", "write_paths"],
        "properties": {"name": {"type": "string", "maxLength": 60},
                       "write_paths": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "string"}},
                       "objective": {"type": "string", "maxLength": 500}}}}}}


def model_proposer(project_id: str, task_id: str) -> Proposer:
    """A proposer backed by the provider gateway (routed LOCAL by default). Schema-invalid output is a failed call
    (the gateway repairs/retries, then raises), which build_specs turns into a template fallback."""
    import json

    from . import core_llm
    from .gateway import CallRequest

    def propose(context: dict[str, Any]) -> dict[str, Any] | None:
        prompt = ("You are planning work in a software repository. Propose the implementation modules.\n"
                  f"Mode: {context['mode']}\nRequest: {context['objective']}\n"
                  f"Repository files: {json.dumps(context['files'][:120])}\n"
                  f"Default modules: {json.dumps(context['default_modules'])}\n"
                  "Write paths must be relative POSIX paths inside the repository (no '..', no wildcards).\n"
                  'Reply with JSON only: {"modules": [{"name": str, "write_paths": [str], "objective": str}]}')
        result = core_llm.GATEWAY.call(CallRequest(
            project_id=project_id, task_id=task_id, stage="PLANNING", task_class="PLAN", call_role="PLANNER",
            prompt=prompt, response_schema=PROPOSAL_SCHEMA, capabilities=["structured_output"],
            prompt_template_version="auto-plan-v1", pinned_model_key=core_llm.local_model_key(),
            max_output_tokens=1024, temperature=0.0, idempotency_key=f"auto-plan:{task_id}:{utcnow().isoformat()}"))
        parsed = json.loads(core_llm._strip_reasoning(result.text))
        return parsed if isinstance(parsed, dict) else None
    return propose
