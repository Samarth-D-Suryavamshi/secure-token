from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ExecutionResult:
    task_id: str
    status: str
    output: dict[str, Any]


def execute_task(
    task_id: str,
    operation: str,
    payload: dict[str, Any],
    dry_run: bool = False,
) -> ExecutionResult:
    if not task_id or not task_id.strip():
        raise ValueError("task_id must be a non-empty string")
    if not operation or not operation.strip():
        raise ValueError("operation must be a non-empty string")

    normalized = {key: value for key, value in payload.items() if value is not None}
    status = "DRY_RUN_OK" if dry_run else "COMPLETED"
    return ExecutionResult(
        task_id=task_id.strip(),
        status=status,
        output={"operation": operation.strip(), "data": normalized},
    )
