"""Harness worker (child 08 §scheduler/worker): ``python -m src.st_app.worker --worker-id w1 [--once]``.

Each cycle: recover expired leases -> claim one READY task (SKIP LOCKED) -> execute -> verify.
Executors:
- Deterministic (no model call): TEST tasks and any task whose only work is its verification command.
- Agent loop: an AGENT-owned task gets an agent_run; the agent asks the metered gateway for a bounded
  JSON action list (registered tools only), the harness applies it through run_tool (grant, path, lock,
  fence and budget re-checked per call), then runs the deterministic verification command.
Model output never decides success: verification evidence and an independent review do.
"""
from __future__ import annotations

import argparse
import json
import time

from sqlalchemy import select

from . import core_llm
from .agents import agent_gateway_preflight, end_agent_run, start_agent_run
from .context_service import ContextError, PacketRequest, build_context_packet
from .database import SessionLocal
from .gateway import BudgetExceeded, CallRequest, GatewayError
from .harness import (
    Cancelled,
    HarnessError,
    TaskBudget,
    acquire_lock,
    checkpoint,
    claim_next,
    exhaust_budget,
    finish_cancel,
    record_event,
    record_verification,
    recover_expired_leases,
    run_tool,
    submit_for_verification,
    transition,
)
from .harness_models import ExecutionPlan, PlanTask
from .identity_models import AgentGrant

MAX_AGENT_STEPS = 4
ACTION_SCHEMA = {"type": "object", "required": ["actions", "summary", "done"],
                 "properties": {"actions": {"type": "array", "maxItems": 10, "items": {
                     "type": "object", "required": ["tool", "arguments"],
                     "properties": {"tool": {"type": "string"}, "arguments": {"type": "object"}}}},
                     "summary": {"type": "string", "maxLength": 2000}, "done": {"type": "boolean"}}}


def _valid_actions(text_: str) -> bool:
    try:
        data = json.loads(text_)
    except ValueError:
        return False
    return isinstance(data, dict) and isinstance(data.get("actions"), list) and isinstance(data.get("done"), bool) \
        and all(isinstance(a, dict) and isinstance(a.get("tool"), str) and isinstance(a.get("arguments"), dict)
                for a in data["actions"][:10])


def verify(db, task: PlanTask, worker_id: str, agent_run_id: str | None = None) -> PlanTask:
    command = task.verification or {}
    if not command.get("command"):
        return record_verification(db, task, worker_id=worker_id, passed=True,
                                   evidence={"method": "NONE_REQUIRED", "task_type": task.task_type})
    tool = "run_tests"
    if tool not in task.allowed_tools:
        task.allowed_tools = [*task.allowed_tools, tool]  # verification is coordinator-run, not agent-chosen
        db.flush()
    executable, *arguments = str(command["command"]).split()
    result = run_tool(db, task, worker_id=worker_id, tool_name=tool,
                      arguments={"executable": executable, "arguments": arguments + list(command.get("arguments", [])),
                                 "timeout_seconds": int(command.get("timeout_seconds", 300))})
    db.refresh(task)
    exit_code = result["output"].get("exit_code")
    evidence = {"method": "COMMAND", "command": command["command"], "exit_code": exit_code,
                "operation_id": result["operation_id"], "output_hash": result["audit"]["output_hash"],
                "isolation": result["audit"]["isolation_level"]}
    return record_verification(db, task, worker_id=worker_id, passed=result["status"] == "SUCCESS" and exit_code == 0,
                               evidence=evidence)


def _agent_loop(db, task: PlanTask, worker_id: str) -> None:
    plan = db.get(ExecutionPlan, task.plan_id)
    grant = db.scalar(select(AgentGrant).where(AgentGrant.agent_id == task.owner_id,
                                               AgentGrant.project_id == task.project_id,
                                               AgentGrant.revoked_at.is_(None)).order_by(AgentGrant.created_at.desc()))
    if grant is None:
        transition(db, task, "BLOCKED", actor_type="WORKER", actor_id=worker_id, reason="no active grant for agent",
                   blocker_type="AGENT_GRANT_MISSING", blocker_next_actor="PROJECT_OWNER")
        return
    run = start_agent_run(db, task, agent_id=task.owner_id, grant_id=grant.grant_id, assigned_by_type="SYSTEM",
                          assigned_by_id=worker_id)
    try:
        packet = build_context_packet(db, PacketRequest(task_id=plan.task_id, actor_type="AGENT", actor_id=task.owner_id,
                                                        stage="IMPLEMENTATION", query=task.objective,
                                                        explicit_paths=list(task.write_paths), locality="LOCAL",
                                                        model_context_window=32768))
    except ContextError as error:
        packet = {"status": "BLOCKED", "blocked_reason": error.code}
    if packet["status"] == "BLOCKED":
        end_agent_run(db, run, "FAILED", packet["blocked_reason"])
        transition(db, task, "BLOCKED", actor_type="WORKER", actor_id=worker_id, reason=packet["blocked_reason"],
                   blocker_type=packet["blocked_reason"][:40], blocker_next_actor="PROJECT_OWNER")
        return
    task.context_packet_id = packet["context_packet_id"]
    for path in task.write_paths:
        acquire_lock(db, task, path)
    db.commit()
    observations: list[dict] = []
    for step in range(MAX_AGENT_STEPS):
        checkpoint(db, task, worker_id)
        db.commit()  # lease/heartbeat durable and row locks released before the external model call
        prompt = (f"{packet['text']}\n\n# Task\n{task.objective}\nAllowed tools: {', '.join(task.allowed_tools)}\n"
                  f"Write paths: {', '.join(task.write_paths) or 'none (read-only)'}\n"
                  f"Previous tool results (hashes only): {json.dumps(observations[-6:])}\n"
                  "Reply with JSON {\"actions\": [{\"tool\": str, \"arguments\": {}}], \"summary\": str, \"done\": bool}.")
        result = core_llm.GATEWAY.call(CallRequest(
            project_id=task.project_id, task_id=plan.task_id, agent_run_id=run.agent_run_id, stage="IMPLEMENTATION",
            task_class="CODE", call_role=task.role, prompt=prompt, context_packet_id=packet["context_packet_id"],
            prompt_template_version="agent-loop-v1", response_schema=ACTION_SCHEMA, validator=_valid_actions,
            max_output_tokens=2048, idempotency_key=f"{task.idempotency_key}:a{task.attempt_no}:s{step}",
            preflight=[agent_gateway_preflight(SessionLocal, run.agent_run_id, task.plan_task_id, None)],
            budget=TaskBudget(SessionLocal, task.plan_task_id, "IMPLEMENTATION")))
        db.refresh(task)
        decision = json.loads(result.text)
        locks = {lock.resource_key: lock.fencing_token for lock in _locks(db, task)}
        for action in decision["actions"][:10]:
            path = action["arguments"].get("path", "")
            try:
                out = run_tool(db, task, worker_id=worker_id, tool_name=action["tool"], arguments=action["arguments"],
                               agent_run_id=run.agent_run_id, fencing_token=locks.get(path))
                observations.append({"tool": action["tool"], "status": out["status"],
                                     "output_hash": out["audit"]["output_hash"]})
            except HarnessError as error:  # refused actions are evidence, never silently retried
                observations.append({"tool": action["tool"], "refused": error.code})
                if error.code in ("PERMISSION_DENIED", "LEASE_LOST", "CANCELLED"):
                    raise
        record_event(db, task, "AGENT_STEP", actor_type="AGENT", actor_id=run.agent_run_id,
                     reason=decision.get("summary", "")[:255], evidence={"step": step, "observations": observations[-10:],
                                                                          "model_call_id": result.model_call_id})
        db.commit()
        if decision["done"]:
            break
    end_agent_run(db, run, "SUCCEEDED", "proposal ready for verification")
    submit_for_verification(db, task, worker_id=worker_id, summary=f"agent proposal after {len(observations)} actions")
    verify(db, task, worker_id, run.agent_run_id)


def _locks(db, task):
    from .harness_models import ResourceLock
    return db.scalars(select(ResourceLock).where(ResourceLock.owner_plan_task_id == task.plan_task_id,
                                                 ResourceLock.released_at.is_(None))).all()


def execute(db, task: PlanTask, worker_id: str) -> PlanTask:
    transition(db, task, "RUNNING", actor_type="WORKER", actor_id=worker_id, reason="executing")
    db.commit()
    try:
        if task.owner_type == "AGENT":
            _agent_loop(db, task, worker_id)
        else:
            if task.task_type not in ("TEST",) and not task.verification.get("command"):
                # human-owned work: the worker parks it for the human owner instead of pretending to do it
                transition(db, task, "WAITING_INPUT", actor_type="WORKER", actor_id=worker_id,
                           reason="human-owned task awaits its owner")
            else:
                submit_for_verification(db, task, worker_id=worker_id, summary="deterministic verification")
                verify(db, task, worker_id)
    except Cancelled:
        db.rollback()
        db.refresh(task)
        finish_cancel(db, task, worker_id, {"state_at_checkpoint": task.state})
    except BudgetExceeded as error:
        db.rollback()
        db.refresh(task)
        if task.state in ("RUNNING", "VERIFYING"):
            exhaust_budget(db, task, worker_id, str(error))
    except (GatewayError, HarnessError) as error:
        db.rollback()
        db.refresh(task)
        code = getattr(error, "error_class", None) or getattr(error, "code", "WORKER_ERROR")
        if task.state in ("RUNNING", "VERIFYING"):
            if code in ("PERMISSION_DENIED", "HUMAN_REQUIRED") or str(code).startswith("STALE_BASELINE"):
                transition(db, task, "BLOCKED", actor_type="WORKER", actor_id=worker_id, reason=str(error)[:255],
                           blocker_type=str(code)[:40], blocker_next_actor="PROJECT_OWNER")
            elif task.attempt_no <= task.retry_cap:
                transition(db, task, "RETRY_WAIT", actor_type="WORKER", actor_id=worker_id, reason=str(error)[:255],
                           failure_code=str(code)[:48])
            else:
                transition(db, task, "FAILED", actor_type="WORKER", actor_id=worker_id, reason=str(error)[:255],
                           failure_code=str(code)[:48])
    db.commit()
    db.refresh(task)
    if task.state == "REVIEW_REQUIRED":
        auto_evaluate(db, task, worker_id)
    return task


def auto_evaluate(db, task: PlanTask, worker_id: str) -> None:
    """Deterministic evaluation right after verification; a FAIL is diagnosed and, when policy allows, a
    bounded correction is scheduled (no human needed only for non-sensitive, evidence-supported causes)."""
    from .quality import close_correction, evaluate_plan_task, propose_correction
    from .quality_models import FailureEvent

    evaluation = evaluate_plan_task(db, task, actor_type="WORKER", actor_id=worker_id)
    close_correction(db, task, evaluation)
    if evaluation.overall_status == "FAIL":
        failure = db.scalar(select(FailureEvent).where(FailureEvent.evaluation_id == evaluation.evaluation_id))
        if failure is not None:
            propose_correction(db, failure, proposed_fix="Address failing criteria: "
                               + ", ".join(failure.evidence.get("failed_criteria", [])))
    db.commit()


def run_once(worker_id: str, project_id: str | None = None) -> dict:
    with SessionLocal() as db:
        recovered = recover_expired_leases(db, actor_id=worker_id)
        retry = db.scalars(select(PlanTask).where(PlanTask.state == "RETRY_WAIT")).all()
        from .harness import retry_from_wait
        for task in retry:
            retry_from_wait(db, task, actor_id=worker_id)
        db.commit()
        task = claim_next(db, worker_id, project_id=project_id)
        db.commit()
        if task is None:
            return {"claimed": None, "recovered": recovered}
        execute(db, task, worker_id)
        return {"claimed": task.plan_task_id, "state": task.state, "recovered": recovered}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Secure Token harness worker")
    parser.add_argument("--worker-id", required=True)
    parser.add_argument("--project-id")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--idle-seconds", type=float, default=5.0)
    args = parser.parse_args(argv)
    while True:
        result = run_once(args.worker_id, args.project_id)
        print(json.dumps(result))
        if args.once:
            return
        if result["claimed"] is None:
            time.sleep(args.idle_seconds)


if __name__ == "__main__":
    main()
