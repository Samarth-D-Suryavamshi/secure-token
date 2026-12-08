"""/api/v1 identity, membership, invitation, agent-grant and role-dashboard routes (child 02, 14)."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import identity as svc
from .authz import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    Principal,
    current_principal,
    require_project_role,
)
from .database import get_db
from .identity_models import (
    AGENT_TYPES,
    AgentGrant,
    AgentIdentity,
    ProjectInvitation,
    SecurityEvent,
)
from .models import ModelCall, Project, Task, TokenUsageSnapshot, WorkflowExecution

router = APIRouter(prefix="/api/v1")
COOKIE_SECURE = os.getenv("ST_COOKIE_SECURE", "false").lower() == "true"
DASHBOARD_PATHS = {"OWNER": "owner", "ADMIN": "admin", "MEMBER": "work", "VIEWER": "read"}
NAVIGATION = {
    "OWNER": ["overview", "tasks", "members", "invitations", "agents", "usage", "security", "settings"],
    "ADMIN": ["overview", "tasks", "members", "invitations", "agents", "usage", "security", "settings"],
    "MEMBER": ["overview", "tasks", "reviews", "usage"],
    "VIEWER": ["overview", "tasks", "usage"],
}


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    totp: str | None = Field(default=None, max_length=12)


class RegisterIn(BaseModel):
    invitation_token: str = Field(min_length=10, max_length=256)
    email: str = Field(min_length=3, max_length=320)
    display_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=256)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ReauthIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    totp: str | None = Field(default=None, max_length=12)


class TotpConfirmIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    repository_path: str = Field(default="", max_length=4096)


class InvitationIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: str


class RoleChangeIn(BaseModel):
    role: str
    row_version: int


class OwnershipTransferIn(BaseModel):
    membership_id: str


class AgentIn(BaseModel):
    agent_name: str = Field(min_length=1, max_length=128)
    agent_type: str


class AgentGrantIn(BaseModel):
    agent_id: str
    task_id: str | None = None
    allowed_tools: list[str] | None = None
    allowed_paths: list[str] | None = None
    model_classes: list[str] | None = None
    central_token_cap: int | None = Field(default=None, ge=0)
    local_token_cap: int | None = Field(default=None, ge=0)
    max_calls: int | None = Field(default=None, ge=1)
    expires_in_minutes: int | None = Field(default=None, ge=1, le=120)


def _ctx(request: Request) -> svc.ClientContext:
    return svc.client_context(request.client.host if request.client else None,
                              request.headers.get("user-agent"), request.headers.get("x-request-id"))


def _set_session_cookies(response: Response, issued: svc.IssuedSession) -> None:
    max_age = int(svc.SESSION_ABSOLUTE.total_seconds())
    response.set_cookie(SESSION_COOKIE, issued.raw_token, max_age=max_age, httponly=True,
                        secure=COOKIE_SECURE, samesite="lax", path="/")
    # Readable by the SPA so it can echo the synchronizer token in X-CSRF-Token.
    response.set_cookie(CSRF_COOKIE, issued.csrf_token, max_age=max_age, httponly=False,
                        secure=COOKIE_SECURE, samesite="lax", path="/")


def _resolved(request: Request) -> svc.ResolvedSession:
    resolved = getattr(request.state, "auth_session", None)
    if resolved is None:
        raise svc.IdentityError(401, "AUTHENTICATION_REQUIRED")
    return resolved


def _account(db: Session, user) -> dict:
    return {
        "user_id": user.user_id, "email": user.email, "display_name": user.display_name,
        "account_status": user.account_status, "totp_enabled": svc.totp_enabled(db, user.user_id),
    }


def _project_entries(db: Session, user_id: str) -> list[dict]:
    return [
        {"project_id": project.project_id, "name": project.name, "role": membership.role,
         "dashboard_route": f"/p/{project.project_id}/{DASHBOARD_PATHS[membership.role]}"}
        for membership, project in svc.memberships_for(db, user_id)
    ]


# ------------------------------------------------------------------ authentication
@router.post("/auth/login")
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    issued = svc.login(db, payload.email, payload.password, payload.totp, _ctx(request))
    _set_session_cookies(response, issued)
    return {"account": _account(db, issued.user), "csrf_token": issued.csrf_token,
            "projects": _project_entries(db, issued.user.user_id)}


@router.post("/auth/register", status_code=201)
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    user = svc.register_with_invitation(db, payload.invitation_token, payload.email, payload.display_name,
                                        payload.password)
    db.commit()
    return {"user_id": user.user_id, "email": user.email, "next": "login_then_accept_invitation"}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    svc.logout(db, _resolved(request).session, _ctx(request))
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"status": "LOGGED_OUT"}


@router.post("/auth/invitations/accept")
def accept_invitation(payload: TokenIn, request: Request, db: Session = Depends(get_db)):
    membership = svc.accept_invitation(db, _resolved(request), payload.token)
    db.commit()
    return {"project_id": membership.project_id, "role": membership.role,
            "dashboard_route": f"/p/{membership.project_id}/{DASHBOARD_PATHS[membership.role]}"}


@router.post("/auth/password/change")
def change_password(payload: PasswordChangeIn, request: Request, response: Response,
                    db: Session = Depends(get_db)):
    issued = svc.change_password(db, _resolved(request), payload.current_password, payload.new_password,
                                 _ctx(request))
    _set_session_cookies(response, issued)
    return {"status": "PASSWORD_CHANGED", "csrf_token": issued.csrf_token}


@router.post("/auth/reauthenticate")
def reauthenticate(payload: ReauthIn, request: Request, db: Session = Depends(get_db)):
    svc.reauthenticate(db, _resolved(request), payload.password, payload.totp)
    db.commit()
    return {"status": "REAUTHENTICATED", "valid_for_seconds": int(svc.REAUTH_WINDOW.total_seconds())}


@router.post("/auth/totp/enroll")
def totp_enroll(request: Request, db: Session = Depends(get_db)):
    result = svc.begin_totp_enrollment(db, _resolved(request).user)
    db.commit()
    return result


@router.post("/auth/totp/confirm")
def totp_confirm(payload: TotpConfirmIn, request: Request, db: Session = Depends(get_db)):
    svc.confirm_totp_enrollment(db, _resolved(request).user, payload.code)
    db.commit()
    return {"status": "TOTP_ENABLED"}


@router.get("/me")
def me(request: Request, db: Session = Depends(get_db)):
    resolved = _resolved(request)
    return {"account": _account(db, resolved.user), "projects": _project_entries(db, resolved.user.user_id)}


# ------------------------------------------------------------------ projects
@router.get("/projects")
def list_projects(principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return _project_entries(db, principal.user_id)


@router.post("/projects", status_code=201)
def create_project(payload: ProjectIn, principal: Principal = Depends(current_principal),
                   db: Session = Depends(get_db)):
    repository_path = payload.repository_path.strip()
    project = Project(owner_user_id=principal.user_id, name=payload.name.strip(),
                      repository_path=repository_path or str(Path.cwd()), is_authorized=bool(repository_path))
    db.add(project)
    db.flush()
    svc.add_owner_membership(db, project, principal.user_id)  # same transaction (child 14)
    svc.audit(db, "PROJECT_CREATED", "project", project.project_id, actor_id=principal.user_id,
              project_id=project.project_id)
    db.commit()
    return {"project_id": project.project_id, "name": project.name, "role": "OWNER",
            "dashboard_route": f"/p/{project.project_id}/owner"}


def _usage_aggregate(db: Session, project_id: str, user_id: str | None = None) -> dict:
    stmt = (select(ModelCall.execution_class, func.count(ModelCall.model_call_id),
                   func.sum(TokenUsageSnapshot.input_tokens), func.sum(TokenUsageSnapshot.output_tokens),
                   func.count(TokenUsageSnapshot.input_tokens))
            .join(WorkflowExecution, WorkflowExecution.execution_id == ModelCall.execution_id)
            .join(Task, Task.task_id == WorkflowExecution.task_id)
            .outerjoin(TokenUsageSnapshot, TokenUsageSnapshot.model_call_id == ModelCall.model_call_id)
            .where(Task.project_id == project_id).group_by(ModelCall.execution_class))
    if user_id:
        stmt = stmt.where(Task.user_id == user_id)
    usage = {}
    for execution_class, calls, input_tokens, output_tokens, reported in db.execute(stmt).all():
        usage[execution_class or "UNKNOWN"] = {
            "calls": calls,
            # NULL stays NULL when nothing was reported (DEC-003): never coerce to zero.
            "input_tokens": int(input_tokens) if reported else None,
            "output_tokens": int(output_tokens) if reported else None,
            "calls_with_reported_usage": reported,
        }
    return usage


@router.get("/projects/{project_id}/dashboard")
def dashboard(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    role = principal.project_role
    project = db.get(Project, project_id)
    task_rows = db.execute(select(Task.state, func.count()).where(Task.project_id == project_id)
                           .group_by(Task.state)).all()
    data: dict = {
        "project": {"project_id": project.project_id, "name": project.name},
        "role": role, "dashboard_route": f"/p/{project_id}/{DASHBOARD_PATHS[role]}",
        "navigation": NAVIGATION[role],
        "task_counts": {state: count for state, count in task_rows},
        "usage": _usage_aggregate(db, project_id),
    }
    if role in ("OWNER", "ADMIN"):
        data["members"] = svc.list_members(db, project_id, role)
        data["pending_invitations"] = db.scalar(select(func.count()).select_from(ProjectInvitation).where(
            ProjectInvitation.project_id == project_id, ProjectInvitation.status == "PENDING"))
        data["agents"] = db.scalar(select(func.count()).select_from(AgentIdentity).where(
            AgentIdentity.project_id == project_id))
        data["active_agent_grants"] = db.scalar(select(func.count()).select_from(AgentGrant).where(
            AgentGrant.project_id == project_id, AgentGrant.revoked_at.is_(None),
            AgentGrant.expires_at > func.now()))
    if role == "MEMBER":
        data["my_tasks"] = [
            {"task_id": t.task_id, "state": t.state, "raw_request": t.raw_request[:200]}
            for t in db.scalars(select(Task).where(Task.project_id == project_id, Task.user_id == principal.user_id)
                                .order_by(Task.created_at.desc()).limit(50))
        ]
        data["my_usage"] = _usage_aggregate(db, project_id, principal.user_id)
    if role == "VIEWER":
        data["mutations_allowed"] = False
    return data


@router.get("/projects/{project_id}/members")
def members(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return svc.list_members(db, project_id, principal.project_role)


@router.post("/projects/{project_id}/invitations", status_code=201)
def invite(project_id: str, payload: InvitationIn, request: Request,
           principal: Principal = Depends(require_project_role("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    invitation, raw = svc.create_invitation(db, _resolved(request), project_id, principal.project_role,
                                            payload.email, payload.role)
    db.commit()
    # Demo has no mail delivery: the one-time token is shown once to the inviter, never stored raw.
    return {"invitation_id": invitation.invitation_id, "email": invitation.email_normalized,
            "role": invitation.role, "expires_at": invitation.expires_at, "token": raw}


@router.get("/projects/{project_id}/invitations")
def invitations(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return [
        {"invitation_id": i.invitation_id, "email": i.email_normalized, "role": i.role, "status": i.status,
         "created_at": i.created_at, "expires_at": i.expires_at, "accepted_at": i.accepted_at}
        for i in svc.list_invitations(db, project_id, principal.project_role)
    ]


@router.post("/projects/{project_id}/invitations/{invitation_id}/revoke")
def revoke_invitation(project_id: str, invitation_id: str, request: Request,
                      principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    svc.revoke_invitation(db, _resolved(request), project_id, principal.project_role, invitation_id)
    db.commit()
    return {"status": "REVOKED"}


@router.patch("/projects/{project_id}/members/{membership_id}")
def change_role(project_id: str, membership_id: str, payload: RoleChangeIn, request: Request,
                principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    membership = svc.change_member_role(db, _resolved(request), project_id, principal.project_role,
                                        membership_id, payload.role, payload.row_version)
    db.commit()
    return {"membership_id": membership.membership_id, "role": membership.role,
            "row_version": membership.row_version}


@router.delete("/projects/{project_id}/members/{membership_id}")
def remove_member(project_id: str, membership_id: str, request: Request,
                  principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    svc.remove_member(db, _resolved(request), project_id, principal.project_role, membership_id)
    db.commit()
    return {"status": "REMOVED"}


@router.post("/projects/{project_id}/ownership-transfer")
def transfer_ownership(project_id: str, payload: OwnershipTransferIn, request: Request,
                       principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    svc.transfer_ownership(db, _resolved(request), project_id, principal.project_role, payload.membership_id)
    db.commit()
    return {"status": "OWNERSHIP_TRANSFERRED"}


# ------------------------------------------------------------------ agents
@router.get("/projects/{project_id}/agents")
def list_agents(project_id: str, principal: Principal = Depends(require_project_role("OWNER", "ADMIN", "MEMBER")),
                db: Session = Depends(get_db)):
    return [
        {"agent_id": a.agent_id, "agent_name": a.agent_name, "agent_type": a.agent_type, "status": a.status}
        for a in db.scalars(select(AgentIdentity).where(AgentIdentity.project_id == project_id))
    ]


@router.post("/projects/{project_id}/agents", status_code=201)
def create_agent(project_id: str, payload: AgentIn, request: Request,
                 principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    if payload.agent_type not in AGENT_TYPES:
        raise svc.IdentityError(422, "INVALID_AGENT_TYPE")
    agent = svc.create_agent(db, _resolved(request), project_id, principal.project_role,
                             payload.agent_name, payload.agent_type)
    db.commit()
    return {"agent_id": agent.agent_id, "agent_name": agent.agent_name, "agent_type": agent.agent_type}


def _grant_out(grant: AgentGrant) -> dict:
    return {
        "grant_id": grant.grant_id, "agent_id": grant.agent_id, "task_id": grant.task_id,
        "allowed_tools": grant.allowed_tools, "allowed_paths": grant.allowed_paths,
        "model_classes": grant.model_classes, "central_token_cap": grant.central_token_cap,
        "local_token_cap": grant.local_token_cap, "max_calls": grant.max_calls,
        "expires_at": grant.expires_at, "revoked_at": grant.revoked_at, "grant_version": grant.grant_version,
    }


@router.get("/projects/{project_id}/agent-grants")
def list_grants(project_id: str, principal: Principal = Depends(require_project_role("OWNER", "ADMIN")),
                db: Session = Depends(get_db)):
    return [_grant_out(g) for g in db.scalars(select(AgentGrant).where(AgentGrant.project_id == project_id)
                                              .order_by(AgentGrant.created_at.desc()))]


@router.post("/projects/{project_id}/agent-grants", status_code=201)
def create_grant(project_id: str, payload: AgentGrantIn, request: Request,
                 principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    grant = svc.create_agent_grant(
        db, _resolved(request), project_id, principal.project_role, agent_id=payload.agent_id,
        task_id=payload.task_id, allowed_tools=payload.allowed_tools, allowed_paths=payload.allowed_paths,
        model_classes=payload.model_classes, central_token_cap=payload.central_token_cap,
        local_token_cap=payload.local_token_cap, max_calls=payload.max_calls,
        expires_in_minutes=payload.expires_in_minutes)
    db.commit()
    return _grant_out(grant)


@router.post("/projects/{project_id}/agent-grants/{grant_id}/revoke")
def revoke_grant(project_id: str, grant_id: str, request: Request,
                 principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    grant = svc.revoke_agent_grant(db, _resolved(request), project_id, principal.project_role, grant_id)
    db.commit()
    return _grant_out(grant)


@router.get("/projects/{project_id}/security-events")
def security_events(project_id: str, principal: Principal = Depends(current_principal),
                    db: Session = Depends(get_db)):
    if principal.project_role == "VIEWER":
        raise svc.IdentityError(403, "FORBIDDEN")
    stmt = select(SecurityEvent).where(SecurityEvent.project_id == project_id)
    if principal.project_role == "MEMBER":
        stmt = stmt.where(SecurityEvent.actor_id == principal.user_id)  # own access events only
    rows = db.scalars(stmt.order_by(SecurityEvent.occurred_at.desc()).limit(200))
    return [
        {"event_type": e.event_type, "actor_type": e.actor_type, "actor_id": e.actor_id, "outcome": e.outcome,
         "reason_code": e.reason_code, "target_type": e.target_type, "target_id": e.target_id,
         "occurred_at": e.occurred_at}
        for e in rows
    ]
