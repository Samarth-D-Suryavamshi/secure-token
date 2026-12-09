"""Seed demo users for local testing and write their credentials to docs/USERS_INFO.md.

DEVELOPMENT ONLY. Idempotent: re-running resets every demo account to the documented password, so the file is
always correct. The existing project owner (you) is kept as-is and is never given a new password.

    python scripts/seed_demo.py               # users, demo projects, tasks, feedback and insurance claims
    python scripts/seed_demo.py --users-only  # just the accounts
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from st_app import dotenv

dotenv.load()

from sqlalchemy import select

from st_app.crypto_primitives import hash_password
from st_app.database import SessionLocal
from st_app.identity import add_owner_membership, create_account
from st_app.identity_models import AuthCredential, ProjectMembership
from st_app.models import Project, UserAccount
from st_app.pool.auth import ProviderActor, bootstrap_organization, create_user
from st_app.pool.db import auth_lookup_scope, tenant_scope
from st_app.pool.models import ProviderCredential, ProviderRoleGrant, ProviderUser

DOMAIN = "demo.securetoken.local"
CORE_USERS = [  # (email local part, display name, project role, password)
    ("owner", "Demo Owner", "OWNER", "Demo-Owner-Pass-2026"),
    ("admin", "Avery Admin", "ADMIN", "Demo-Admin-Pass-2026"),
    ("member", "Morgan Member", "MEMBER", "Demo-Member-Pass-2026"),
    ("member2", "Riley Member", "MEMBER", "Demo-Member2-Pass-2026"),
    ("viewer", "Vic Viewer", "VIEWER", "Demo-Viewer-Pass-2026"),
]
PROVIDER_ORG = "Demo Insurance Pool"
PROVIDER_OWNER = ("pool-owner", "Pat Pool-Owner", "Demo-PoolOwner-Pass-2026")
PROVIDER_USERS = [  # (local part, display name, roles, password)
    ("pool-admin", "Alex Pool-Admin", ["POOL_ADMIN"], "Demo-PoolAdmin-Pass-2026"),
    ("claimant", "Casey Claimant", ["CLAIMANT"], "Demo-Claimant-Pass-2026"),
    ("reviewer", "Robin Reviewer", ["CLAIM_REVIEWER"], "Demo-Reviewer-Pass-2026"),
    ("senior-reviewer", "Sam Senior-Reviewer", ["SENIOR_REVIEWER"], "Demo-Senior-Pass-2026"),
    ("policy-author", "Parker Policy-Author", ["POLICY_AUTHOR"], "Demo-Author-Pass-2026"),
    ("policy-approver", "Quinn Policy-Approver", ["POLICY_APPROVER"], "Demo-Approver-Pass-2026"),
    ("auditor", "Ash Auditor", ["POOL_AUDITOR"], "Demo-Auditor-Pass-2026"),
]


def _email(local: str) -> str:
    return f"{local}@{DOMAIN}"


def _core_user(db, local: str, name: str, password: str) -> UserAccount:
    user = db.scalar(select(UserAccount).where(UserAccount.email == _email(local)))
    if user is None:
        return create_account(db, _email(local), name, password)
    credential = db.scalar(select(AuthCredential).where(AuthCredential.user_id == user.user_id))
    if credential is not None:  # keep the documented password true; demo accounts never require TOTP
        credential.password_hash = hash_password(password)
        credential.totp_secret_encrypted = credential.totp_pending_secret_encrypted = None
        credential.totp_enabled_at = None
    user.account_status = "ACTIVE"
    return user


def seed_core() -> tuple[list[dict], dict]:
    rows: list[dict] = []
    with SessionLocal() as db:
        # The oldest project owned by a real person (an account with an email that is not a demo account); test
        # leftovers without an owner email are skipped.
        project = db.scalar(select(Project).join(UserAccount, UserAccount.user_id == Project.owner_user_id)
                            .where(UserAccount.email.is_not(None),
                                   UserAccount.email.not_like(f"%{DOMAIN}"))
                            .order_by(Project.created_at).limit(1))
        demo_owner = _core_user(db, "owner", "Demo Owner", CORE_USERS[0][3])
        if project is None:
            project = Project(name="Demo project", owner_user_id=demo_owner.user_id, repository_path=str(ROOT),
                              is_authorized=True)
            db.add(project)
            db.flush()
            add_owner_membership(db, project, demo_owner.user_id)
        real_owner = db.get(UserAccount, project.owner_user_id)
        for local, name, role, password in CORE_USERS:
            user = demo_owner if local == "owner" else _core_user(db, local, name, password)
            membership = db.scalar(select(ProjectMembership).where(
                ProjectMembership.project_id == project.project_id, ProjectMembership.user_id == user.user_id))
            # The demo owner is an ADMIN on a project someone else owns: a project has exactly one OWNER.
            wanted = "ADMIN" if role == "OWNER" and user.user_id != project.owner_user_id else role
            if membership is None:
                db.add(ProjectMembership(project_id=project.project_id, user_id=user.user_id, role=wanted,
                                         membership_status="ACTIVE", invited_by_user_id=project.owner_user_id))
            elif membership.role != "OWNER":
                membership.role, membership.membership_status, membership.removed_at = wanted, "ACTIVE", None
            rows.append({"email": _email(local), "password": password, "role": wanted, "name": name, "key": local})
        db.commit()
        info = {"project": project.name, "project_id": project.project_id,
                "owner": (real_owner.email or real_owner.display_name or "unknown") if real_owner else "",
                "owner_is_demo": real_owner is demo_owner,
                "owner_id": real_owner.user_id if real_owner else None}
    return rows, info


def seed_provider() -> list[dict]:
    local, name, password = PROVIDER_OWNER
    with auth_lookup_scope() as db:
        owner = db.scalar(select(ProviderUser).where(ProviderUser.email == _email(local)))
        org_id, owner_id = (owner.provider_org_id, owner.provider_user_id) if owner else (None, None)
    if org_id is None:
        org_id, owner_id = bootstrap_organization(PROVIDER_ORG, _email(local), name, password)
    rows = [{"email": _email(local), "password": password, "role": "PROVIDER_ORG_OWNER", "name": name}]
    actor = ProviderActor(provider_org_id=org_id, user_id=owner_id, kind="HUMAN", roles={"PROVIDER_ORG_OWNER"})
    for user_local, user_name, roles, user_password in PROVIDER_USERS:
        with tenant_scope(org_id) as db:
            existing = db.scalar(select(ProviderUser).where(ProviderUser.email == _email(user_local)))
            if existing is None:
                create_user(db, actor, _email(user_local), user_name, roles, user_password)
            else:
                for credential in db.scalars(select(ProviderCredential).where(
                        ProviderCredential.provider_user_id == existing.provider_user_id)):
                    credential.password_hash = hash_password(user_password)
                held = {g.role for g in db.scalars(select(ProviderRoleGrant).where(
                    ProviderRoleGrant.provider_user_id == existing.provider_user_id))}
                for role in set(roles) - held:
                    db.add(ProviderRoleGrant(provider_org_id=org_id, provider_user_id=existing.provider_user_id,
                                             role=role, granted_by=owner_id))
                db.commit()
        rows.append({"email": _email(user_local), "password": user_password, "role": ", ".join(roles),
                     "name": user_name})
    with tenant_scope(org_id) as db:  # the owner's password is reset too, so the file stays true
        for credential in db.scalars(select(ProviderCredential).where(
                ProviderCredential.provider_user_id == owner_id)):
            credential.password_hash = hash_password(password)
        db.commit()
    return rows


def write_doc(core: list[dict], info: dict, provider: list[dict], demo: dict | None = None) -> Path:
    def table(rows: list[dict]) -> str:
        lines = ["| Name | Email | Password | Role |", "|---|---|---|---|"]
        lines += [f"| {r['name']} | `{r['email']}` | `{r['password']}` | {r['role']} |" for r in rows]
        return "\n".join(lines)

    owner_line = ("The project owner is the **Demo Owner** account below." if info["owner_is_demo"] else
                  "The project owner is **the person who created it** (their own account; not listed here, and its "
                  "password is unchanged). "
                  "The Demo Owner account joins the project as an ADMIN, because a project has exactly one owner.")
    text = f"""# Demo users

> **Development and testing only.** These accounts and passwords are public. Never run
> `scripts/seed_demo.py` against a production database, and delete these accounts before going live.

Regenerate at any time with `python scripts/seed_demo.py` (or `.\\scripts\\start.ps1 -Seed`). Re-running
resets each demo account to the password shown here. None of the demo accounts has two-factor sign-in (TOTP)
enabled.

## Secure Token workspace

Sign in at the main app (http://localhost:5173). Project: **{info['project']}** (`{info['project_id']}`).
{owner_line}

{table(core)}

What each role can do: **Owner** - everything, including ownership transfer and insurance; **Admin** -
team, agents, approvals and usage; **Member** - create and work their own tasks; **Viewer** - read-only.

## Insurance provider portal

Sign in at the provider portal (http://localhost:5173/provider). Organization: **{PROVIDER_ORG}**.

{table(provider)}
{demo_section(demo)}"""
    path = ROOT / "docs" / "USERS_INFO.md"
    path.write_text(text, encoding="utf-8")
    return path


def demo_section(demo: dict | None) -> str:
    if not demo or not demo.get("projects"):
        return ""
    projects = "\n".join(f"| {p['name']} | `{p['project_id']}` | `{p['repo']}` |" for p in demo["projects"])
    claims = "\n".join(f"| {c['project']} | {c['task']} | `{c['claim_id'][:8]}` | {c['status']} | "
                       f"{c['credits'] or '-'} | {c['settled'] or '-'} |" for c in demo.get("claims", [])) \
        or "| | No claims yet | | | | |"
    return f"""
## Demo data

Two demo projects are owned by **Demo Owner**. Admin, both members and the viewer belong to both, and so do
you (as ADMIN) if you already had an account. Each project has a small git repository you can open in an editor.

| Project | ID | Local repository |
|---|---|---|
{projects}

Each project has seven tasks:

| Task | State | Use it to try |
|---|---|---|
| A question ("How does checkout apply coupons?") | ANSWERED | Chat replies, "Not satisfied" feedback |
| A fix in review (TypeError in `shop/cart.py`) | REVIEW_PENDING, with an open question | Answering questions, approving a spec |
| A change ready to run (SAVE20 coupon) | READY_FOR_EXECUTION | Snapshot approval, planning, the live agent feed |
| A finished change (rename `Cart.add`) | COMPLETED, PASS | Usage by stage, exact token counts |
| A failed build (`/orders` endpoint) | COMPLETED, FAIL (schema) | Filing an insurance claim |
| A failed fix (checkout rounding) | COMPLETED, FAIL (timeout) | Filing an insurance claim |
| A failed change (cart speed-up) | COMPLETED, FAIL (suspected) | Manual review on the provider side |

There are also three "Not satisfied" feedback reports (Governance > Feedback).

### Insurance claims

These were filed through the real flow: signed export, then the claimant files, a reviewer decides and the
ledger settles. Status callbacks then came back to Secure Token.

| Project | Task | Claim | Status | Approved credits | Settled |
|---|---|---|---|---|---|
{claims}

**Try it:**
- As **Demo Owner** or **Avery Admin**, open Demo Web App > Insurance to see the claims, their status and the
  settled credits. Click a claim to see exactly what was sent and its status history.
- As **Morgan Member**, open the same page: you can follow the claims on your own tasks, but you cannot file one.
- As **Casey Claimant** in the provider portal, see the same claims from the provider side.
- As **Robin Reviewer** or **Sam Senior-Reviewer**, work the review queue.
- As **Alex Pool-Admin**, see the ledger and reserves.
"""


def main() -> None:
    core, info = seed_core()
    provider = seed_provider()
    demo = None
    if "--users-only" not in sys.argv:
        from seed_demo_data import seed

        real_owner = None if info["owner_is_demo"] else info.get("owner_id")
        demo = seed({r["key"]: r["email"] for r in core}, {r["key"]: r["password"] for r in core},
                    {"owner": _email(PROVIDER_OWNER[0]), "admin": _email("pool-admin"),
                     "author": _email("policy-author"), "approver": _email("policy-approver"),
                     "claimant": _email("claimant")}, real_owner)
    path = write_doc(core, info, provider, demo)
    print(f"Seeded {len(core)} workspace and {len(provider)} provider demo users; credentials in {path}")
    if demo:
        print(f"Demo data: {len(demo['projects'])} projects, {len(demo['claims'])} insurance claims")


if __name__ == "__main__":
    main()
