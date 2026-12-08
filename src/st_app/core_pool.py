"""Core side of the simulated Pool boundary (child 16 §16.6–16.7, §B9; child 13 export tables).

Core never adjudicates claims and the Pool never changes Core: this module only (1) records the
per-project integration and explicit consent, (2) builds a bounded, signed evidence export from
existing Core records, (3) delivers it to the provider over HTTP outside any DB transaction, and
(4) accepts signed status callbacks into an inbox + status-only projection. No function here
writes to task, requirement, evaluation, model_call or token usage tables.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .authz import Principal, current_principal, require_project_role
from .core_pool_models import (
    CoreEvidenceExport,
    CoreEvidenceExportItem,
    CorePoolIntegration,
    CoreSigningKey,
    ExportConsent,
    PoolCallbackInbox,
    PoolClaimStatusProjection,
)
from .crypto_primitives import (
    canonical_hash,
    canonical_json,
    decrypt_secret,
    encrypt_secret,
    generate_ed25519,
    new_token,
    sha256_hex,
    sign_detached,
    store_private_key,
    utcnow,
    verify_detached,
)
from .database import get_db
from .identity import IdentityError, audit
from .models import (
    AcceptanceCriterion,
    CriterionEvaluation,
    EvaluationRun,
    FailureCause,
    FailureInvestigation,
    ModelCall,
    ProjectSnapshot,
    Requirement,
    RequirementVersion,
    Task,
    TokenUsageSnapshot,
    WorkflowExecution,
)
from .pool.rules import SCHEMA_VERSION

ISSUER = os.getenv("ST_CORE_ISSUER", "st-core-local")
MANIFEST_VERSION = "st-export-manifest/1"
EXPORT_TTL = timedelta(hours=48)
CONSENT_VERSION = "consent-v1"
EVIDENCE_CATEGORIES = ["TASK_OUTCOME", "REQUIREMENT_HASH", "SNAPSHOT_HASHES", "AC_RESULTS", "USAGE",
                       "FAILURE_ATTRIBUTION"]
RETENTION_SCHEDULE = "payload-90d-metadata-365d"
TERMINAL_OUTCOMES = {"FAIL": "FAILED", "PASS": "SUCCEEDED", "INCONCLUSIVE": "FAILED", "NOT_ASSESSED": "FAILED"}
CERTAINTY = {"CONFIRMED": "CERTAIN", "CERTAIN": "CERTAIN", "PROBABLE": "PROBABLE", "LIKELY": "PROBABLE",
             "MIXED": "MIXED", "CONTESTED": "CONTESTED"}
USAGE_STATUS = {"REPORTED": "VERIFIED", "VERIFIED": "VERIFIED", "ZERO": "VERIFIED"}

# (method, url, json body, headers) -> (http status or None, response json or None)
Sender = Callable[[str, str, dict, dict], tuple[int | None, dict | None]]


def http_sender(method: str, url: str, body: dict, headers: dict) -> tuple[int | None, dict | None]:
    import httpx
    try:
        response = httpx.request(method, url, json=body, headers=headers, timeout=15.0)
    except httpx.HTTPError:
        return None, None
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, None


def _error(status: int, code: str, message: str | None = None) -> IdentityError:
    return IdentityError(status, code, message)


# ------------------------------------------------------------------ Core signing key
def active_signing_key(db: Session) -> CoreSigningKey:
    key = db.scalar(select(CoreSigningKey).where(CoreSigningKey.status == "ACTIVE").order_by(CoreSigningKey.created_at))
    if key is not None:
        return key
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('core_signing_key'))"))
    key = db.scalar(select(CoreSigningKey).where(CoreSigningKey.status == "ACTIVE"))
    if key is None:
        key_id = "core-" + new_token(12).replace("-", "x").replace("_", "y")[:16]
        pem, public = generate_ed25519()
        store_private_key(key_id, pem)  # private half never enters the database
        key = CoreSigningKey(key_id=key_id, public_key=public)
        db.add(key)
        db.flush()
    return key


# ------------------------------------------------------------------ integration + consent
def _integration(db: Session, project_id: str, integration_id: str) -> CorePoolIntegration:
    integration = db.get(CorePoolIntegration, integration_id)
    if integration is None or integration.project_id != project_id:
        raise _error(404, "NOT_FOUND")
    return integration


def enable_integration(db: Session, principal: Principal, project_id: str, body: dict,
                       send: Sender) -> dict:
    if not body.get("simulation_acknowledged"):
        raise _error(422, "SIMULATION_ACK_REQUIRED",
                     "The Pool is an internal simulation: acknowledge that no real money or insurance is involved")
    integration = CorePoolIntegration(
        project_id=project_id, provider_org_id=body["provider_org_id"],
        provider_integration_id=body["provider_integration_id"], provider_name=body["provider_name"],
        provider_base_url=body["provider_base_url"].rstrip("/"), processing_region=body.get("processing_region", "sim-1"),
        client_ref=body["client_ref"], callback_public_keys=[{"key_id": body["callback_key_id"],
                                                              "public_key": body["callback_public_key"]}],
        service_token_encrypted=encrypt_secret(body["service_token"]), simulation_acknowledged=True,
        enabled_by_user_id=principal.user_id, core_owner_confirmed_at=utcnow())
    db.add(integration)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _error(409, "INTEGRATION_EXISTS")
    audit(db, "pool_integration.enable", "core_pool_integration", integration.integration_id,
          actor_id=principal.user_id, project_id=project_id)
    db.commit()
    status, _ = send("POST", f"{integration.provider_base_url}/api/provider/v1/integrations/"
                             f"{integration.provider_integration_id}/confirm", {},
                     _service_headers(integration, f"confirm-{integration.integration_id}"))
    if status == 200:
        integration.status, integration.provider_confirmed_at = "ACTIVE", utcnow()
        db.commit()
    return integration_view(integration)


def _service_headers(integration: CorePoolIntegration, idempotency_key: str) -> dict:
    token = decrypt_secret(integration.service_token_encrypted or "")
    if not token:
        raise _error(409, "INTEGRATION_CREDENTIAL_UNAVAILABLE")
    return {"Authorization": f"Bearer {token}", "Idempotency-Key": idempotency_key}


def integration_view(integration: CorePoolIntegration) -> dict:
    return {"integration_id": integration.integration_id, "project_id": integration.project_id,
            "provider_name": integration.provider_name, "provider_org_id": integration.provider_org_id,
            "client_ref": integration.client_ref, "status": integration.status,
            "processing_region": integration.processing_region, "simulated": True}


def grant_consent(db: Session, principal: Principal, project_id: str, task_id: str, integration_id: str,
                  capacity: str) -> dict:
    task = db.get(Task, task_id)
    if task is None or task.project_id != project_id:
        raise _error(404, "NOT_FOUND")
    integration = _integration(db, project_id, integration_id)
    if capacity == "PROJECT_OWNER" and principal.project_role != "OWNER":
        raise _error(403, "FORBIDDEN", "Only the project owner grants owner consent")
    if capacity == "CLAIMANT" and principal.user_id != task.user_id:
        raise _error(403, "FORBIDDEN", "Only the task's own user may consent as claimant")
    if capacity not in ("PROJECT_OWNER", "CLAIMANT"):
        raise _error(422, "INVALID_INPUT")
    granted = utcnow()
    record = {"project_id": project_id, "task_id": task_id, "integration_id": integration.integration_id,
              "user_id": principal.user_id, "capacity": capacity, "purpose": "CLAIM_ADJUDICATION",
              "categories": EVIDENCE_CATEGORIES, "retention": RETENTION_SCHEDULE, "version": CONSENT_VERSION,
              "granted_at": granted.isoformat()}
    consent = ExportConsent(project_id=project_id, task_id=task_id, integration_id=integration.integration_id,
                            consenter_user_id=principal.user_id, consenter_capacity=capacity,
                            purpose="CLAIM_ADJUDICATION", evidence_categories=EVIDENCE_CATEGORIES,
                            retention_schedule=RETENTION_SCHEDULE, consent_version=CONSENT_VERSION,
                            consent_hash=canonical_hash(record), granted_at=granted)
    db.add(consent)
    db.flush()
    audit(db, "pool_consent.grant", "export_consent", consent.consent_id, actor_id=principal.user_id,
          project_id=project_id, metadata={"capacity": capacity})
    db.commit()
    return consent_view(consent)


def consent_view(consent: ExportConsent) -> dict:
    return {"consent_id": consent.consent_id, "task_id": consent.task_id, "integration_id": consent.integration_id,
            "capacity": consent.consenter_capacity, "purpose": consent.purpose,
            "evidence_categories": consent.evidence_categories, "retention_schedule": consent.retention_schedule,
            "granted_at": consent.granted_at.isoformat(),
            "withdrawn_at": consent.withdrawn_at.isoformat() if consent.withdrawn_at else None}


def withdraw_consent(db: Session, principal: Principal, project_id: str, consent_id: str, send: Sender) -> dict:
    consent = db.get(ExportConsent, consent_id)
    if consent is None or consent.project_id != project_id:
        raise _error(404, "NOT_FOUND")
    if consent.consenter_user_id != principal.user_id and principal.project_role != "OWNER":
        raise _error(403, "FORBIDDEN")
    consent.withdrawn_at = consent.withdrawn_at or utcnow()
    exports = db.scalars(select(CoreEvidenceExport).where(
        (CoreEvidenceExport.owner_consent_id == consent_id) | (CoreEvidenceExport.claimant_consent_id == consent_id),
        CoreEvidenceExport.revoked_at.is_(None))).all()
    for export in exports:
        export.status, export.revoked_at = "REVOKED", utcnow()
    audit(db, "pool_consent.withdraw", "export_consent", consent_id, actor_id=principal.user_id,
          project_id=project_id)
    db.commit()
    for export in exports:  # provider notified after commit; revocation blocks new processing only
        integration = db.get(CorePoolIntegration, export.integration_id)
        send("POST", f"{integration.provider_base_url}/api/provider/v1/exports/{export.export_id}/revoke", {},
             _service_headers(integration, f"revoke-{export.export_id}"))
    return {**consent_view(consent), "revoked_exports": [e.export_id for e in exports]}


def _active_consent(db: Session, task_id: str, integration_id: str, capacity: str, user_id: str | None = None):
    query = select(ExportConsent).where(ExportConsent.task_id == task_id,
                                        ExportConsent.integration_id == integration_id,
                                        ExportConsent.consenter_capacity == capacity,
                                        ExportConsent.withdrawn_at.is_(None))
    if user_id:
        query = query.where(ExportConsent.consenter_user_id == user_id)
    return db.scalar(query.order_by(ExportConsent.granted_at.desc()))


# ------------------------------------------------------------------ bounded export payload
def build_payload(db: Session, task: Task, integration: CorePoolIntegration, *, export_id: str, nonce: str,
                  issued_at, expires_at, owner_consent: ExportConsent, claimant_consent: ExportConsent) -> dict:
    """Hashes, statuses, criteria outcomes and usage counts only — never source, prompts or secrets."""
    execution = db.scalar(select(WorkflowExecution).where(WorkflowExecution.task_id == task.task_id)
                          .order_by(WorkflowExecution.started_at.desc()))
    if execution is None:
        raise _error(409, "TASK_NOT_TERMINAL", "The task never reached execution")
    terminal_status = TERMINAL_OUTCOMES.get(task.final_outcome or "")
    if task.state == "CANCELLED":
        terminal_status = "CANCELLED"
    if terminal_status is None:
        raise _error(409, "TASK_NOT_TERMINAL", "Only terminal tasks can be exported")
    terminal_at = execution.completed_at or task.updated_at
    version = db.get(RequirementVersion, execution.requirement_version_id) if execution.requirement_version_id else None
    newer = False
    if version is not None:
        newest = db.scalar(select(func.max(RequirementVersion.version_no)).where(
            RequirementVersion.requirement_id == version.requirement_id))
        newer = bool(newest and newest > version.version_no)
    pre = db.get(ProjectSnapshot, execution.pre_snapshot_id) if execution.pre_snapshot_id else None
    post = db.scalar(select(ProjectSnapshot).where(ProjectSnapshot.task_id == task.task_id,
                                                   ProjectSnapshot.snapshot_kind == "POST")
                     .order_by(ProjectSnapshot.captured_at.desc()))
    run = db.scalar(select(EvaluationRun).where(EvaluationRun.execution_id == execution.execution_id)
                    .order_by(EvaluationRun.created_at.desc()))
    acceptance = []
    if run is not None:
        rows = db.execute(select(CriterionEvaluation, AcceptanceCriterion).join(
            AcceptanceCriterion, AcceptanceCriterion.criterion_id == CriterionEvaluation.criterion_id).where(
            CriterionEvaluation.evaluation_run_id == run.evaluation_run_id)
            .order_by(AcceptanceCriterion.criterion_code)).all()
        for evaluation, criterion in rows:
            outcome = evaluation.result_status if evaluation.result_status in ("PASS", "FAIL") else "NOT_ASSESSED"
            deterministic = bool((evaluation.evidence_json or {}).get("deterministic"))
            acceptance.append({"criterion_ref": criterion.criterion_code, "criticality": criterion.criticality,
                               "outcome": outcome, "deterministic": deterministic,
                               "evidence_hash": canonical_hash(_jsonable(evaluation.evidence_json))
                               if deterministic else None})
    cause = None
    investigation = db.scalar(select(FailureInvestigation).where(
        FailureInvestigation.execution_id == execution.execution_id).order_by(FailureInvestigation.created_at.desc()))
    if investigation is not None:
        cause = db.scalar(select(FailureCause).where(FailureCause.investigation_id == investigation.investigation_id)
                          .order_by(FailureCause.cause_role.desc(), FailureCause.confidence.desc()))
    linked_calls = set((cause.evidence_json or {}).get("model_call_ids", [])) if cause else set()
    failure_event = f"cause-{cause.cause_id}" if cause else None
    calls = []
    for call in db.scalars(select(ModelCall).where(ModelCall.execution_id == execution.execution_id)
                           .order_by(ModelCall.started_at, ModelCall.model_call_id)).all():
        usage = db.scalar(select(TokenUsageSnapshot).where(TokenUsageSnapshot.model_call_id == call.model_call_id))
        status = USAGE_STATUS.get(usage.usage_status, usage.usage_status) if usage else "MISSING"
        calls.append({
            "call_ref": call.model_call_id, "execution_ref": execution.execution_id, "provider": call.provider_id,
            "model": call.model_id, "model_version": call.model_id, "execution_class": call.execution_class,
            "started_at": call.started_at.isoformat(), "usage_status": status,
            "usage_payload_hash": canonical_hash(_jsonable(call.raw_usage_json)) if call.raw_usage_json else None,
            "token_categories": {"input": usage.input_tokens if usage else None,
                                 "output": usage.output_tokens if usage else None},
            "causally_linked": call.model_call_id in linked_calls,
            "linked_failure_event_ref": failure_event if call.model_call_id in linked_calls else None,
        })
    return {
        "schema_version": SCHEMA_VERSION, "export_id": export_id, "issuer": ISSUER,
        "audience": integration.provider_org_id, "project_ref": integration.project_id, "task_ref": task.task_id,
        "claimant_ref": sha256_hex(f"{integration.integration_id}:{task.user_id}"),
        "issued_at": issued_at.isoformat(), "expires_at": expires_at.isoformat(), "nonce": nonce, "simulated": True,
        "consent": {"owner_consent_hash": owner_consent.consent_hash,
                    "claimant_consent_hash": claimant_consent.consent_hash, "purpose": "CLAIM_ADJUDICATION",
                    "categories": EVIDENCE_CATEGORIES, "version": CONSENT_VERSION},
        "task": {"terminal_status": terminal_status, "reached_running": True, "terminal_at": terminal_at.isoformat(),
                 "cancelled_by_user": task.state == "CANCELLED", "requirement_modified_after_r2": newer},
        "requirement": {"approved": bool(version and version.approval_state == "APPROVED"),
                        "readiness": version.readiness_state if version else None,
                        "requirement_hash": version.requirement_hash if version else None},
        "snapshots": {"pre": {"hash": pre.snapshot_hash if pre else None, "valid": pre is not None,
                              "defect_attribution": "NONE" if pre else "UNKNOWN"},
                      "post": {"hash": post.snapshot_hash if post else None, "present": post is not None}},
        "acceptance": acceptance,
        "failure": {"category": cause.cause_category if cause else None,
                    "attribution_certainty": CERTAINTY.get(cause.attribution_status, "UNKNOWN") if cause else "UNKNOWN",
                    "causal_event_refs": [failure_event] if failure_event else []},
        "model_calls": calls,
        "flags": {"duplicate_suspected": False},
    }


def _jsonable(value):
    """Canonical JSON forbids floats; hash a string-normalised copy of arbitrary Core JSON."""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, float):
        return repr(value)
    return value


def create_export(db: Session, principal: Principal, project_id: str, task_id: str, integration_id: str) -> dict:
    task = db.get(Task, task_id)
    if task is None or task.project_id != project_id:
        raise _error(404, "NOT_FOUND")
    if principal.user_id != task.user_id:
        raise _error(403, "FORBIDDEN", "Only the task's own user can export evidence for a claim")
    integration = _integration(db, project_id, integration_id)
    if integration.status != "ACTIVE":
        raise _error(409, "INTEGRATION_INACTIVE")
    owner_consent = _active_consent(db, task_id, integration_id, "PROJECT_OWNER")
    claimant_consent = _active_consent(db, task_id, integration_id, "CLAIMANT", principal.user_id)
    if owner_consent is None or claimant_consent is None:
        raise _error(409, "CONSENT_REQUIRED", "Owner and claimant consent are both required")
    key = active_signing_key(db)
    issued = utcnow()
    expires = issued + EXPORT_TTL
    from .models import uuid_string
    export_id, nonce = uuid_string(), new_token(24)
    payload = build_payload(db, task, integration, export_id=export_id, nonce=nonce, issued_at=issued,
                            expires_at=expires, owner_consent=owner_consent, claimant_consent=claimant_consent)
    claim_token = "ct_" + new_token()
    binding = sha256_hex(claim_token)
    manifest = {"version": MANIFEST_VERSION, "alg": "Ed25519", "key_id": key.key_id, "issuer": ISSUER,
                "audience": integration.provider_org_id, "export_id": export_id, "nonce": nonce,
                "issued_at": payload["issued_at"], "expires_at": payload["expires_at"],
                "schema_version": SCHEMA_VERSION, "payload_hash": canonical_hash(payload),
                "claimant_binding_hash": binding}
    signature = sign_detached(key.key_id, canonical_json(manifest))
    export = CoreEvidenceExport(
        export_id=export_id, project_id=project_id, task_id=task_id, claimant_user_id=principal.user_id,
        integration_id=integration_id, schema_version=SCHEMA_VERSION, issuer=ISSUER,
        audience=integration.provider_org_id, nonce=nonce, issued_at=issued, expires_at=expires, key_id=key.key_id,
        payload_json={"manifest": manifest, "payload": payload}, payload_hash=manifest["payload_hash"],
        signature=signature, claimant_binding_hash=binding, owner_consent_id=owner_consent.consent_id,
        claimant_consent_id=claimant_consent.consent_id)
    db.add(export)
    db.flush()
    items = [("TASK_OUTCOME", task_id, None), ("REQUIREMENT_HASH", task_id, payload["requirement"]["requirement_hash"]),
             ("SNAPSHOT_HASHES", task_id, payload["snapshots"]["pre"]["hash"])]
    items += [("AC_RESULT", ac["criterion_ref"], ac["evidence_hash"]) for ac in payload["acceptance"]]
    items += [("USAGE", call["call_ref"], call["usage_payload_hash"]) for call in payload["model_calls"]]
    for ordinal, (kind, ref, digest) in enumerate(items, start=1):
        db.add(CoreEvidenceExportItem(export_id=export_id, ordinal=ordinal, evidence_type=kind, evidence_ref=ref[:128],
                                      evidence_hash=digest, permitted_purpose="CLAIM_ADJUDICATION",
                                      redaction_status="BOUNDED"))
    audit(db, "pool_export.create", "core_evidence_export", export_id, actor_id=principal.user_id,
          project_id=project_id, metadata={"payload_hash": manifest["payload_hash"]})
    db.commit()
    return {"export_id": export_id, "status": export.status, "payload_hash": manifest["payload_hash"],
            "expires_at": payload["expires_at"], "claim_token": claim_token, "provider_org_id": integration.provider_org_id,
            "simulated": True}


def deliver_export(db: Session, principal: Principal, project_id: str, export_id: str, send: Sender) -> dict:
    export = db.get(CoreEvidenceExport, export_id)
    if export is None or export.project_id != project_id or export.claimant_user_id != principal.user_id:
        raise _error(404, "NOT_FOUND")
    if export.status not in ("SIGNED", "DELIVERED"):
        raise _error(409, "EXPORT_NOT_DELIVERABLE")
    integration = db.get(CorePoolIntegration, export.integration_id)
    envelope = {"manifest": export.payload_json["manifest"], "payload": export.payload_json["payload"],
                "signature": export.signature}
    db.commit()  # no transaction is held across the network call
    status, body = send("POST", f"{integration.provider_base_url}/api/provider/v1/exports/verify", envelope,
                        _service_headers(integration, f"export-{export_id}"))
    if status == 200:
        export.status, export.delivered_at, export.delivery_error = "DELIVERED", utcnow(), None
    else:
        export.delivery_error = (body or {}).get("code") or ("NETWORK_ERROR" if status is None else f"HTTP_{status}")
    db.commit()
    return {"export_id": export_id, "status": export.status, "delivery_error": export.delivery_error}


# ------------------------------------------------------------------ callbacks (§B9)
def receive_callback(db: Session, body: dict) -> dict:
    payload = body.get("payload") or {}
    integration = db.scalar(select(CorePoolIntegration).where(
        CorePoolIntegration.provider_integration_id == str(payload.get("integration_id")),
        CorePoolIntegration.provider_org_id == str(payload.get("provider_org_id"))))
    keys = {k["key_id"]: k["public_key"] for k in (integration.callback_public_keys if integration else [])}
    public = keys.get(str(body.get("key_id")))
    try:
        message = canonical_json(payload)
    except (TypeError, ValueError):
        message = b""
    if integration is None or public is None or body.get("alg") != "Ed25519" or \
            not verify_detached(public, message, str(body.get("signature", ""))):
        raise _error(401, "CALLBACK_SIGNATURE_INVALID")
    if integration.status != "ACTIVE":
        raise _error(409, "INTEGRATION_INACTIVE")
    event_id = str(payload["event_id"])
    if db.get(PoolCallbackInbox, event_id) is not None:
        return {"event_id": event_id, "result": "DUPLICATE"}  # idempotent: acknowledged, not re-applied
    projection = db.get(PoolClaimStatusProjection, payload["claim_id"])
    stale = projection is not None and projection.state_version >= int(payload["state_version"])
    db.add(PoolCallbackInbox(event_id=event_id, integration_id=integration.integration_id,
                             claim_ref=payload["claim_id"], state_version=int(payload["state_version"]),
                             status=str(payload["status"])[:32], outcome="STALE_IGNORED" if stale else "APPLIED"))
    if not stale:
        if projection is None:
            projection = PoolClaimStatusProjection(claim_ref=payload["claim_id"], integration_id=integration.integration_id)
            db.add(projection)
        projection.export_id = payload.get("export_id")
        projection.status = str(payload["status"])[:32]
        projection.state_version = int(payload["state_version"])
        projection.decision_ref = payload.get("decision_id")
        projection.updated_at = utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"event_id": event_id, "result": "DUPLICATE"}
    return {"event_id": event_id, "result": "STALE_IGNORED" if stale else "APPLIED"}


def project_claims(db: Session, project_id: str, principal: Principal) -> list[dict]:
    query = select(PoolClaimStatusProjection, CoreEvidenceExport).join(
        CoreEvidenceExport, CoreEvidenceExport.export_id == PoolClaimStatusProjection.export_id).where(
        CoreEvidenceExport.project_id == project_id)
    if principal.project_role not in ("OWNER", "ADMIN"):
        query = query.where(CoreEvidenceExport.claimant_user_id == principal.user_id)
    return [{"claim_ref": p.claim_ref, "export_id": p.export_id, "task_id": e.task_id, "status": p.status,
             "state_version": p.state_version, "updated_at": p.updated_at.isoformat(), "simulated": True}
            for p, e in db.execute(query.order_by(PoolClaimStatusProjection.updated_at.desc())).all()]


# ------------------------------------------------------------------ routes
router = APIRouter(tags=["pool-core-bridge"])
SENDER: dict[str, Sender] = {"send": http_sender}  # replaced in tests by an in-process transport


def _send() -> Sender:
    return SENDER["send"]


class IntegrationIn(BaseModel):
    provider_org_id: str
    provider_integration_id: str
    provider_name: str = Field(max_length=255)
    provider_base_url: str
    client_ref: str
    callback_key_id: str
    callback_public_key: str
    service_token: str
    processing_region: str = "sim-1"
    simulation_acknowledged: bool = False


class ConsentIn(BaseModel):
    integration_id: str
    capacity: str


class ExportIn(BaseModel):
    integration_id: str


@router.get("/api/v1/pool/core-signing-key")
def signing_key(principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    key = active_signing_key(db)
    db.commit()
    return {"key_id": key.key_id, "alg": key.algorithm, "public_key": key.public_key, "issuer": ISSUER}


@router.post("/api/v1/projects/{project_id}/pool-integrations")
def enable(project_id: str, payload: IntegrationIn, principal: Principal = Depends(require_project_role("OWNER")),
           db: Session = Depends(get_db)):
    return enable_integration(db, principal, project_id, payload.model_dump(), _send())


@router.get("/api/v1/projects/{project_id}/pool-integrations")
def integrations(project_id: str, principal: Principal = Depends(require_project_role("OWNER", "ADMIN", "MEMBER")),
                 db: Session = Depends(get_db)):
    rows = db.scalars(select(CorePoolIntegration).where(CorePoolIntegration.project_id == project_id)).all()
    return [integration_view(row) for row in rows]


@router.post("/api/v1/projects/{project_id}/tasks/{task_id}/pool-consents")
def consent(project_id: str, task_id: str, payload: ConsentIn,
            principal: Principal = Depends(require_project_role("OWNER", "ADMIN", "MEMBER")),
            db: Session = Depends(get_db)):
    return grant_consent(db, principal, project_id, task_id, payload.integration_id, payload.capacity)


@router.get("/api/v1/projects/{project_id}/tasks/{task_id}/pool-consents")
def consents(project_id: str, task_id: str,
             principal: Principal = Depends(require_project_role("OWNER", "ADMIN", "MEMBER")),
             db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if task is None or task.project_id != project_id:
        raise _error(404, "NOT_FOUND")
    rows = db.scalars(select(ExportConsent).where(ExportConsent.task_id == task_id)
                      .order_by(ExportConsent.granted_at)).all()
    return [consent_view(row) for row in rows]


@router.post("/api/v1/projects/{project_id}/pool-consents/{consent_id}/withdraw")
def withdraw(project_id: str, consent_id: str,
             principal: Principal = Depends(require_project_role("OWNER", "ADMIN", "MEMBER")),
             db: Session = Depends(get_db)):
    return withdraw_consent(db, principal, project_id, consent_id, _send())


@router.post("/api/v1/projects/{project_id}/tasks/{task_id}/pool-exports")
def export(project_id: str, task_id: str, payload: ExportIn,
           principal: Principal = Depends(require_project_role("OWNER", "ADMIN", "MEMBER")),
           db: Session = Depends(get_db)):
    created = create_export(db, principal, project_id, task_id, payload.integration_id)
    delivered = deliver_export(db, principal, project_id, created["export_id"], _send())
    return {**created, "status": delivered["status"], "delivery_error": delivered["delivery_error"]}


@router.get("/api/v1/projects/{project_id}/pool-claims")
def claims(project_id: str, principal: Principal = Depends(require_project_role("OWNER", "ADMIN", "MEMBER", "VIEWER")),
           db: Session = Depends(get_db)):
    return project_claims(db, project_id, principal)


@router.post("/core/v1/pool-callbacks/claim-status")
async def callback(request: Request, db: Session = Depends(get_db)):
    """Authenticated by the provider's Ed25519 callback signature, not by a Core session."""
    try:
        body = await request.json()
    except ValueError:
        body = {}
    return receive_callback(db, body if isinstance(body, dict) else {})
