"""Demo projects, tasks, feedback and insurance claims for local testing (DEVELOPMENT ONLY).

Called by scripts/seed_demo.py after the demo users exist. Idempotent: each part is skipped when its marker
already exists (the demo project, its tasks, the Core-provider integration), so re-running never duplicates data.

Insurance claims go through the real flow, in process: Core signs and delivers an evidence export, the provider
verifies it and the claimant files the claim, a reviewer decides, the ledger settles, and the signed status
callbacks come back to Core. No network is used; nothing here is real money or insurance.
"""
from __future__ import annotations

import os
import subprocess
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from st_app import core_pool
from st_app.context_service import index_repository
from st_app.core_pool_models import CorePoolIntegration
from st_app.crypto_primitives import utcnow
from st_app.database import SessionLocal
from st_app.feedback_models import FeedbackEvent
from st_app.identity import add_owner_membership
from st_app.identity_models import ProjectMembership
from st_app.main import app
from st_app.models import (
    AcceptanceCriterion,
    ClarificationQuestion,
    CriterionEvaluation,
    EvaluationRun,
    FailureCause,
    FailureInvestigation,
    ModelCall,
    Project,
    ProjectSnapshot,
    Requirement,
    RequirementVersion,
    Task,
    TokenUsageSnapshot,
    UserAccount,
    WorkflowExecution,
)
from st_app.pool import service, workers
from st_app.pool.auth import PoolError, ProviderActor, active_roles, create_user
from st_app.pool.db import auth_lookup_scope, tenant_scope
from st_app.pool.fixtures import SYNTHETIC_RATE_CARD
from st_app.pool.models import (
    PoolClaim,
    PoolReserve,
    ProviderPolicyVersion,
    ProviderUser,
)
from st_app.pool.rules import default_policy_config

ROOT = Path(__file__).resolve().parents[1]


def _rates(provider: str, model: str, inp: str, out: str) -> list[dict]:
    return [{"provider": provider, "model": model, "category": category, "rate_per_million": rate, "billable": True,
             "effective_from": "2026-01-01T00:00:00Z", "effective_to": None}
            for category, rate in (("input", inp), ("output", out))]


# Simulated prices (SIMCUR, not real money) for the cloud models the demo tasks used.
DEMO_RATE_CARD = {**SYNTHETIC_RATE_CARD, "version": "demo-rate-card-2026-12-v2",
                  "rates": [*SYNTHETIC_RATE_CARD["rates"], *_rates("anthropic", "claude-opus-5-5", "5.00", "25.00"),
                            *_rates("openai", "gpt-5", "1.25", "10.00"),
                            *_rates("mistral", "mistral-medium-latest", "0.40", "2.00")]}
# Older seeds used categories the policy does not cover; tasks not yet claimed are moved to covered ones.
CATEGORY_FIXES = {"TOOL_TIMEOUT": "MODEL_TIMEOUT", "VERIFICATION_FAILED": "TEST_FAILURE"}
API_BASE = os.getenv("ST_PUBLIC_API_URL", "http://127.0.0.1:8000")

SHOP_FILES = {
    "README.md": "# Demo Shop API\n\nA tiny shop service used by the Secure Token demo. `cart.total()` has a bug.\n",
    "shop/__init__.py": "",
    "shop/cart.py": (
        '"""Shopping cart."""\n\n\nclass Cart:\n    def __init__(self):\n        self.items = []\n\n'
        "    def add(self, name, price, quantity=1):\n        self.items.append({\"name\": name, \"price\": price, "
        "\"quantity\": quantity})\n\n    def total(self):\n        # BUG: price arrives as a string from the API\n"
        "        return sum(item[\"price\"] * item[\"quantity\"] for item in self.items)\n"),
    "shop/checkout.py": (
        '"""Checkout."""\nfrom .cart import Cart\n\n\ndef checkout(cart: Cart, coupon: str | None = None) -> dict:\n'
        "    total = cart.total()\n    if coupon == \"SAVE10\":\n        total = total * 0.9\n"
        "    return {\"total\": round(total, 2), \"items\": len(cart.items)}\n"),
    "tests/test_cart.py": (
        "from shop.cart import Cart\n\n\ndef test_total():\n    cart = Cart()\n    cart.add(\"pen\", 2.5, 2)\n"
        "    assert cart.total() == 5.0\n"),
}
WEB_FILES = {
    "README.md": "# Demo Web App\n\nA small front end for the demo shop.\n",
    "src/app.js": ("export function formatPrice(value) {\n  return `$${value.toFixed(2)}`;\n}\n\n"
                   "export function renderCart(items) {\n  return items.map((i) => `${i.name}: ${formatPrice(i.price)}`)"
                   ".join(\"\\n\");\n}\n"),
    "src/index.html": "<!doctype html><title>Demo Web App</title><main id=\"app\"></main>\n",
}


# ------------------------------------------------------------------ repositories
def _sample_repo(name: str, files: dict[str, str]) -> Path:
    root = Path(os.getenv("ST_REPOSITORY_ROOT") or ROOT / ".st_repositories") / name
    if (root / ".git").exists():
        return root
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git = ["git", "-C", str(root)]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "-c", "user.name=Secure Token Demo", "-c", "user.email=demo@demo.securetoken.local",
                    "add", "-A"], check=True)
    subprocess.run([*git, "-c", "user.name=Secure Token Demo", "-c", "user.email=demo@demo.securetoken.local",
                    "commit", "-q", "-m", "Initial demo commit"], check=True)
    return root


def _user(db, email: str) -> UserAccount:
    return db.scalars(select(UserAccount).where(UserAccount.email == email)).one()


def _project(db, name: str, repo: Path, owner: UserAccount, team: list[tuple[UserAccount, str]]) -> Project:
    project = db.scalar(select(Project).where(Project.name == name, Project.owner_user_id == owner.user_id))
    if project is None:
        project = Project(name=name, owner_user_id=owner.user_id, repository_path=str(repo), is_authorized=True)
        db.add(project)
        db.flush()
        add_owner_membership(db, project, owner.user_id)
    for user, role in team:
        membership = db.scalar(select(ProjectMembership).where(ProjectMembership.project_id == project.project_id,
                                                               ProjectMembership.user_id == user.user_id))
        if membership is None:
            db.add(ProjectMembership(project_id=project.project_id, user_id=user.user_id, role=role,
                                     membership_status="ACTIVE", invited_by_user_id=owner.user_id))
        elif membership.role != "OWNER":
            membership.role, membership.membership_status, membership.removed_at = role, "ACTIVE", None
    db.flush()
    return project


# ------------------------------------------------------------------ tasks
def _requirement(db, task: Task, title: str, readiness: str, approved: bool, by: str, criteria: list[str]):
    requirement = Requirement(task_id=task.task_id, stable_identifier=f"REQ-{task.task_id[:6]}", title=title)
    db.add(requirement)
    db.flush()
    now = utcnow()
    version = RequirementVersion(requirement_id=requirement.requirement_id, version_no=1, readiness_state=readiness,
                                 approval_state="APPROVED" if approved else "PENDING", description=title,
                                 requirement_hash=uuid4().hex + uuid4().hex,
                                 approved_at=now - timedelta(hours=3) if approved else None,
                                 approved_by_user_id=by if approved else None)
    db.add(version)
    db.flush()
    rows = [AcceptanceCriterion(requirement_version_id=version.requirement_version_id, criterion_code=f"AC-{i:02d}",
                                description=text, criticality="MANDATORY") for i, text in enumerate(criteria, 1)]
    db.add_all(rows)
    db.flush()
    return version, rows


def _calls(db, task: Task, execution: WorkflowExecution, usage: list[tuple[str, str, str, int, int]]):
    """(provider, model, CENTRAL|LOCAL, input, output) model calls with provider-reported usage."""
    created = []
    for i, (provider, model, locality, tokens_in, tokens_out) in enumerate(usage):
        call = ModelCall(project_id=task.project_id, task_id=task.task_id, execution_id=execution.execution_id,
                         stage="IMPLEMENTATION", status="SUCCEEDED", provider_id=provider, model_id=model,
                         execution_class=locality, request_hash=uuid4().hex + uuid4().hex, latency_ms=1800 + 400 * i,
                         raw_usage_json={"input_tokens": tokens_in, "output_tokens": tokens_out},
                         started_at=utcnow() - timedelta(hours=2, minutes=-i))
        db.add(call)
        db.flush()
        db.add(TokenUsageSnapshot(model_call_id=call.model_call_id, usage_status="REPORTED",
                                  usage_provenance="PROVIDER_REPORTED", input_tokens=tokens_in,
                                  output_tokens=tokens_out, total_tokens=tokens_in + tokens_out))
        created.append(call)
    return created


def _finished(db, project: Project, user: UserAccount, request: str, kind: str, outcome: str, *,
              criteria: list[str], usage, failure: tuple[str, str] | None = None) -> Task:
    """A task that ran: approved requirement, PRE/POST snapshots, execution, evaluation, model calls, failure."""
    now = utcnow()
    task = Task(project_id=project.project_id, user_id=user.user_id, raw_request=request, state="COMPLETED",
                final_outcome=outcome, task_kind=kind)
    db.add(task)
    db.flush()
    version, acs = _requirement(db, task, request, "R2", True, user.user_id, criteria)
    pre = ProjectSnapshot(task_id=task.task_id, snapshot_kind="PRE", snapshot_hash=uuid4().hex + uuid4().hex)
    db.add(pre)
    db.flush()
    execution = WorkflowExecution(task_id=task.task_id, requirement_version_id=version.requirement_version_id,
                                  pre_snapshot_id=pre.project_snapshot_id, state="EVALUATED",
                                  started_at=now - timedelta(hours=2), completed_at=now - timedelta(hours=1))
    db.add(execution)
    db.add(ProjectSnapshot(task_id=task.task_id, snapshot_kind="POST", snapshot_hash=uuid4().hex + uuid4().hex))
    db.flush()
    run = EvaluationRun(execution_id=execution.execution_id, status=outcome)
    db.add(run)
    db.flush()
    for i, ac in enumerate(acs):
        passed = outcome == "PASS" or i > 0
        db.add(CriterionEvaluation(evaluation_run_id=run.evaluation_run_id, criterion_id=ac.criterion_id,
                                   result_status="PASS" if passed else "FAIL",
                                   evidence_json={"deterministic": True, "check": "pytest"}))
    calls = _calls(db, task, execution, usage)
    if failure:
        category, attribution = failure
        investigation = FailureInvestigation(execution_id=execution.execution_id, status="CLOSED", summary=category)
        db.add(investigation)
        db.flush()
        db.add(FailureCause(investigation_id=investigation.investigation_id, attribution_status=attribution,
                            cause_category=category, cause_role="PRIMARY", confidence=Decimal("0.92"),
                            evidence_json={"model_call_ids": [c.model_call_id for c in calls
                                                              if c.execution_class == "CENTRAL"]}))
    db.flush()
    return task


def seed_tasks(db, project: Project, people: dict[str, UserAccount], *, shop: bool) -> list[Task]:
    if db.scalar(select(Task.task_id).where(Task.project_id == project.project_id).limit(1)):
        return []
    owner, admin, member = people["owner"], people["admin"], people["member"]
    tasks: list[Task] = []
    question = Task(project_id=project.project_id, user_id=member.user_id, state="ANSWERED", task_kind="QUESTION",
                    raw_request="How does checkout apply coupons?" if shop else "Where is the price formatted?")
    db.add(question)
    db.flush()
    tasks.append(question)
    review = Task(project_id=project.project_id, user_id=member.user_id, state="REVIEW_PENDING", task_kind="FIX",
                  raw_request=("Fix the TypeError in shop/cart.py: total() fails when price is a string"
                               if shop else "Fix formatPrice crashing on undefined prices in src/app.js"))
    db.add(review)
    db.flush()
    version, _ = _requirement(db, review, review.raw_request, "R1", False, member.user_id,
                              ["total() returns a number for string prices", "Existing tests still pass"])
    db.add(ClarificationQuestion(requirement_version_id=version.requirement_version_id,
                                 question="Should invalid prices raise an error or be treated as 0?"))
    tasks.append(review)
    ready = Task(project_id=project.project_id, user_id=admin.user_id, state="READY_FOR_EXECUTION", task_kind="CHANGE",
                 raw_request="Add a SAVE20 coupon to checkout" if shop else "Show the cart total under the list")
    db.add(ready)
    db.flush()
    _requirement(db, ready, ready.raw_request, "R2", True, admin.user_id, ["SAVE20 takes 20% off", "SAVE10 unchanged"])
    tasks.append(ready)
    tasks.append(_finished(db, project, admin, "Rename Cart.add to Cart.add_item and update callers" if shop
                           else "Extract renderCart into its own module", "CHANGE", "PASS",
                           criteria=["All callers updated", "Tests pass"],
                           usage=[("ollama", "qwen3:4b", "LOCAL", 6200, 900), ("ollama", "qwen3:4b", "LOCAL", 3100, 450)]))
    tasks.append(_finished(db, project, owner, "Build a /orders endpoint with pagination" if shop
                           else "Build a checkout page with form validation", "BUILD", "FAIL",
                           criteria=["Endpoint returns pages of 20", "Response matches the schema"],
                           usage=[("mistral", "mistral-medium-latest", "CENTRAL", 38000, 7000),
                                  ("ollama", "qwen3:4b", "LOCAL", 900, 120)],
                           failure=("OUTPUT_SCHEMA_INVALID", "CONFIRMED")))
    tasks.append(_finished(db, project, member, "Fix rounding in checkout totals" if shop
                           else "Fix currency symbol for EUR prices", "FIX", "FAIL",
                           criteria=["Totals round half up to cents", "Coupons apply before rounding"],
                           usage=[("anthropic", "claude-opus-5-5", "CENTRAL", 21000, 3500)],
                           failure=("MODEL_TIMEOUT", "CONFIRMED")))
    tasks.append(_finished(db, project, member, "Speed up the cart total for large carts" if shop
                           else "Lazy-load the cart widget", "CHANGE", "FAIL",
                           criteria=["Total of 10k items under 50 ms"],
                           usage=[("openai", "gpt-5", "CENTRAL", 15000, 2600)],
                           failure=("TEST_FAILURE", "SUSPECTED")))
    for task, who, category, reason in [
            (tasks[4], member, "WRONG", "The endpoint ignores the page size and returns everything."),
            (tasks[5], people["viewer"], "INCOMPLETE", "Rounding is fixed for USD but not for EUR."),
            (tasks[0], member, "INCOMPLETE", "The answer did not mention SAVE10 expiry.")]:
        db.add(FeedbackEvent(project_id=project.project_id, task_id=task.task_id, target_type="TASK",
                             target_id=task.task_id, actor_id=who.user_id, category=category, severity="MEDIUM",
                             reason=reason))
    db.flush()
    return tasks


# ------------------------------------------------------------------ insurance
class _InProcess:
    """Core <-> provider HTTP routed into this same app, so the real signed flow runs without a network."""

    def __init__(self):
        self.client = TestClient(app)

    def core_sender(self, method, url, body, headers):
        response = self.client.request(method, url.removeprefix(API_BASE), json=body, headers=headers)
        return response.status_code, response.json()

    def provider_sender(self, url, body):
        return self.client.post(url.removeprefix(API_BASE), json=body).status_code, None


def _actor(org_id: str, email: str) -> ProviderActor:
    with tenant_scope(org_id) as db:
        user = db.scalars(select(ProviderUser).where(ProviderUser.email == email)).one()
        return ProviderActor(org_id, user.provider_user_id, "HUMAN", active_roles(db, org_id, user.provider_user_id))


def _login(email: str, password: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    response.raise_for_status()
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return client


def _review(org_id: str, admin: ProviderActor, claim_id: str, *, approve: bool) -> str:
    with tenant_scope(org_id) as db:
        view = service.claim_view(db, admin, db.get_one(PoolClaim, claim_id))
    reviewers = view.get("assigned_reviewers") or []
    if not reviewers:
        return view["status"]
    with tenant_scope(org_id) as db:
        reviewer = ProviderActor(org_id, reviewers[0], "HUMAN", active_roles(db, org_id, reviewers[0]))
        decided = service.decide(
            db, reviewer, claim_id, outcome="APPROVE" if approve else "REJECT",
            rationale=("Deterministic acceptance failures and confirmed model fault; billable tokens are covered."
                       if approve else "Attribution is only suspected and the change itself made the totals wrong."),
            evidence_refs=["AC-01"], expected_version=view["state_version"])
    return decided["status"]


def seed_insurance(project_id: str, owner_login: tuple[str, str], provider_emails: dict[str, str],
                   claim_tasks: list[tuple[str, str]]) -> list[dict]:
    """claim_tasks: (task_id, request) of failed tasks to claim for."""
    with SessionLocal() as db:
        if db.scalar(select(CorePoolIntegration).where(CorePoolIntegration.project_id == project_id)):
            return []
    with auth_lookup_scope() as db:
        org_id = db.scalars(select(ProviderUser.provider_org_id).where(
            ProviderUser.email == provider_emails["admin"])).one()
    admin, author = _actor(org_id, provider_emails["admin"]), _actor(org_id, provider_emails["author"])
    approver, owner = _actor(org_id, provider_emails["approver"]), _actor(org_id, provider_emails["owner"])
    suffix = uuid4().hex[:6]
    services: dict[str, ProviderActor] = {}
    tokens: dict[str, str] = {}
    for name, role in (("integration", "INTEGRATION_SERVICE"), ("ledger", "SYSTEM_LEDGER")):
        with tenant_scope(org_id) as db:
            created = create_user(db, owner, f"{name}-{suffix}@service.demo.securetoken.local",
                                  f"Demo {name} service", [role], password=None)
        services[name] = ProviderActor(org_id, created["provider_user_id"], "SERVICE", {role})
        tokens[name] = created["service_token"]
    with tenant_scope(org_id) as db:
        active = db.scalar(select(ProviderPolicyVersion).where(ProviderPolicyVersion.state == "ACTIVE"))
        current_card = ((active.config_json or {}).get("rate_card") or {}).get("version") if active else None
    if current_card != DEMO_RATE_CARD["version"]:  # a new version supersedes the active one; history is kept
        with tenant_scope(org_id) as db:
            draft = service.create_policy_draft(db, author, "Demo coverage", default_policy_config(DEMO_RATE_CARD))
        with tenant_scope(org_id) as db:
            submitted = service.submit_policy(db, author, draft["policy_version_id"], draft["state_version"])
        with tenant_scope(org_id) as db:
            approved = service.approve_policy(db, approver, draft["policy_version_id"], submitted["state_version"])
        with tenant_scope(org_id) as db:
            service.activate_policy(db, admin, draft["policy_version_id"], approved["state_version"])
    client_ref = f"demo-{project_id[:8]}"
    transport = _InProcess()
    core_pool.SENDER["send"] = transport.core_sender
    core = _login(*owner_login)
    key = core.get("/api/v1/pool/core-signing-key").json()
    with tenant_scope(org_id) as db:
        registered = service.register_integration(
            db, admin, core_issuer=key["issuer"], client_ref=client_ref, allowed_project_refs=[project_id],
            callback_url=f"{API_BASE}/core/v1/pool-callbacks/claim-status", core_key_id=key["key_id"],
            core_public_key=key["public_key"])
    with tenant_scope(org_id) as db:
        service.confirm_integration(db, services["integration"], registered["integration_id"])
    enabled = core.post(f"/api/v1/projects/{project_id}/pool-integrations", json={
        "provider_org_id": org_id, "provider_integration_id": registered["integration_id"],
        "provider_name": "Demo Insurance Pool", "provider_base_url": API_BASE, "client_ref": client_ref,
        "callback_key_id": registered["callback_key_id"], "callback_public_key": registered["callback_public_key"],
        "service_token": tokens["integration"], "simulation_acknowledged": True})
    enabled.raise_for_status()
    with tenant_scope(org_id) as db:
        reserve = db.scalar(select(PoolReserve).where(PoolReserve.client_ref == client_ref))
    if reserve is None:
        now = utcnow()
        with tenant_scope(org_id) as db:
            service.open_reserve_cycle(db, services["ledger"], client_ref=client_ref, currency="SIMCUR",
                                       monthly_limit=Decimal(5000), funding=Decimal(5000),
                                       cycle_start=now - timedelta(days=1), cycle_end=now + timedelta(days=29))
    claimant = _actor(org_id, provider_emails["claimant"])
    reasons = ["The agent's output never matched the response schema, so the endpoint could not ship.",
               "The test run timed out twice while the cloud model was still billing tokens.",
               "Verification failed; the speed-up made the totals wrong for large carts."]
    results = []
    for (task_id, request), reason in zip(claim_tasks, reasons, strict=False):
        exported = core.post(f"/api/v1/projects/{project_id}/tasks/{task_id}/pool-exports", json={
            "integration_id": enabled.json()["integration_id"], "reason": reason}).json()
        with tenant_scope(org_id) as db:
            claim = service.submit_claim(db, claimant, export_id=exported["export_id"],
                                         claim_token=exported["claim_token"], idempotency_key=f"demo-{uuid4().hex}")
        results.append({"task": request, "claim_id": claim["claim_id"], "status": claim["status"]})
    # Drive the claims to a realistic mix: the first is approved and settled, the second waits for settlement,
    # the third is rejected by a reviewer. Whatever the policy engine decided first is kept if a step is refused.
    for index, entry in enumerate(results):
        try:
            if entry["status"] == "MANUAL_REVIEW":
                entry["status"] = _review(org_id, admin, entry["claim_id"], approve=index < 2)
            if index == 0 and entry["status"] == "SETTLEMENT_PENDING":
                with tenant_scope(org_id) as db:
                    entry["status"] = service.settle(db, services["ledger"], entry["claim_id"])["status"]
        except PoolError as exc:
            print(f"  (claim {entry['claim_id'][:8]} stays {entry['status']}: {exc})")
    workers.deliver_outbox(transport.provider_sender, org_ids=[org_id])
    core_pool.SENDER["send"] = core_pool.http_sender
    return results


def seed(core_people: dict[str, str], passwords: dict[str, str], provider_emails: dict[str, str],
         real_owner_id: str | None) -> dict:
    """Create the demo projects, tasks, feedback and claims. Returns a summary for docs/USERS_INFO.md."""
    shop_repo = _sample_repo("demo-shop", SHOP_FILES)
    web_repo = _sample_repo("demo-web", WEB_FILES)
    summary: dict = {"projects": [], "claims": []}
    with SessionLocal() as db:
        people = {role: _user(db, email) for role, email in core_people.items()}
        team = [(people["admin"], "ADMIN"), (people["member"], "MEMBER"), (people["member2"], "MEMBER"),
                (people["viewer"], "VIEWER")]
        if real_owner_id and real_owner_id != people["owner"].user_id:
            team.append((db.get_one(UserAccount, real_owner_id), "ADMIN"))  # you can open the demo projects too
        shop = _project(db, "Demo Shop API", shop_repo, people["owner"], team)
        web = _project(db, "Demo Web App", web_repo, people["owner"], team)
        seed_tasks(db, shop, people, shop=True)
        seed_tasks(db, web, people, shop=False)
        db.commit()
        for project, repo in ((shop, shop_repo), (web, web_repo)):
            try:
                index_repository(db, project.project_id, actor_type="SYSTEM", actor_id="seed", root=repo)
                db.commit()
            except Exception as exc:  # noqa: BLE001 - the code index is optional for the demo; report and continue
                db.rollback()
                print(f"  (code index skipped for {project.name}: {exc})")
            summary["projects"].append({"name": project.name, "project_id": project.project_id, "repo": str(repo)})
        targets = []
        for project in (shop, web):
            integrated = db.scalar(select(CorePoolIntegration.integration_id).where(
                CorePoolIntegration.project_id == project.project_id))
            if integrated:
                continue
            failed = db.scalars(select(Task).where(Task.project_id == project.project_id, Task.final_outcome == "FAIL")
                                .order_by(Task.created_at)).all()
            for cause in db.scalars(select(FailureCause).join(
                    FailureInvestigation, FailureInvestigation.investigation_id == FailureCause.investigation_id).join(
                    WorkflowExecution, WorkflowExecution.execution_id == FailureInvestigation.execution_id).where(
                    WorkflowExecution.task_id.in_([t.task_id for t in failed]))).all():
                cause.cause_category = CATEGORY_FIXES.get(cause.cause_category, cause.cause_category)
            targets.append((project.project_id, [(t.task_id, t.raw_request) for t in failed]))
        db.commit()
    for project_id, claim_tasks in targets:
        if claim_tasks:
            seed_insurance(project_id, (core_people["owner"], passwords["owner"]), provider_emails, claim_tasks)
    summary["claims"] = demo_claims([p["project_id"] for p in summary["projects"]])
    return summary


def demo_claims(project_ids: list[str]) -> list[dict]:
    """Every claim on the demo projects as Core sees it now (so re-runs keep the doc complete)."""
    from st_app.core_pool_models import CoreEvidenceExport, PoolClaimStatusProjection

    with SessionLocal() as db:
        rows = db.execute(select(PoolClaimStatusProjection, CoreEvidenceExport, Task, Project).join(
            CoreEvidenceExport, CoreEvidenceExport.export_id == PoolClaimStatusProjection.export_id).join(
            Task, Task.task_id == CoreEvidenceExport.task_id).join(Project, Project.project_id == Task.project_id).where(
            Project.project_id.in_(project_ids)).order_by(Project.name, CoreEvidenceExport.issued_at)).all()
        return [{"project": project.name, "task": task.raw_request, "claim_id": claim.claim_ref,
                 "status": claim.status, "credits": core_pool._amount(claim.credit_quantity),
                 "settled": core_pool._amount(claim.settled_credits)} for claim, _e, task, project in rows]
