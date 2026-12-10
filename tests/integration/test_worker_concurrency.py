# ruff: noqa: F811  (the shared ctx fixture is imported, so test parameters shadow it by design)
"""Many workers at once: claims never duplicate, the per-project parallelism cap holds under a real race."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from src.st_app import harness as h
from src.st_app.database import SessionLocal
from tests.integration.test_context_retrieval import ctx  # noqa: F401
from tests.integration.test_harness import make_plan, spec, tasks

WORKERS = 10


def _race(project_id: str, n: int) -> list[str | None]:
    barrier = threading.Barrier(n)

    def claim(i: int) -> str | None:
        with SessionLocal() as db:
            barrier.wait(timeout=30)
            task = h.claim_next(db, f"w{i}", project_id=project_id)
            db.commit()
            return task.plan_task_id if task else None

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(claim, range(n)))


def test_simultaneous_claims_are_unique_and_capped(ctx):
    plan_id = make_plan(ctx, [spec(f"t{i}", owner=ctx["owner"]) for i in range(WORKERS)])
    claimed = [c for c in _race(ctx["project_id"], WORKERS) if c]
    assert len(claimed) == len(set(claimed)), "a task was claimed twice"
    assert 1 <= len(claimed) <= 3, f"parallelism cap broken: {len(claimed)} claimed at once"
    leased = [t for t in tasks(plan_id).values() if t.lease_owner]
    assert len(leased) == len(claimed)


def test_repeated_races_drain_every_task_exactly_once(ctx):
    """Workers keep racing; each round, claimed tasks finish (fail terminally) and free their slot."""
    plan_id = make_plan(ctx, [spec(f"t{i}", owner=ctx["owner"]) for i in range(9)])
    seen: list[str] = []
    for _ in range(10):
        won = [c for c in _race(ctx["project_id"], WORKERS) if c]
        if not won:
            break
        assert len(won) <= 3
        seen += won
        with SessionLocal() as db:
            for task_id in won:
                task = db.get(h.PlanTask, task_id)
                h.transition(db, task, "CANCELLED", actor_type="SYSTEM", actor_id="test", reason="done")
            db.commit()
    assert len(seen) == len(set(seen)) == 9
    assert all(t.state == "CANCELLED" for t in tasks(plan_id).values())
