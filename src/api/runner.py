import json
import sys
from pathlib import Path
from typing import Any

from src.domain.processor import execute_task


def validate_task(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("input must be a JSON object")

    required = {"task_id", "operation", "payload"}
    allowed = required | {"dry_run"}
    missing = sorted(required - data.keys())
    unknown = sorted(data.keys() - allowed)
    if missing:
        raise ValueError("missing required fields: " + ", ".join(missing))
    if unknown:
        raise ValueError("unknown fields: " + ", ".join(unknown))
    if not isinstance(data["task_id"], str) or not data["task_id"].strip():
        raise ValueError("task_id must be a non-empty string")
    if not isinstance(data["operation"], str) or not data["operation"].strip():
        raise ValueError("operation must be a non-empty string")
    if not isinstance(data["payload"], dict):
        raise ValueError("payload must be an object")
    if "dry_run" in data and not isinstance(data["dry_run"], bool):
        raise ValueError("dry_run must be a boolean")
    return data


def run_from_file(input_path: str) -> int:
    try:
        data = validate_task(json.loads(Path(input_path).read_text(encoding="utf-8-sig")))
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        print(f"Invalid input: {exc}", file=sys.stderr)
        return 2

    result = execute_task(
        task_id=data["task_id"],
        operation=data["operation"],
        payload=data["payload"],
        dry_run=data.get("dry_run", False),
    )
    print(json.dumps({"task_id": result.task_id, "status": result.status, "output": result.output}))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m src.api.runner <path-to-json>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run_from_file(sys.argv[1]))
