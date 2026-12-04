import json

import pytest

from src.api.runner import run_from_file, validate_task


def test_validate_task_accepts_contract_payload():
    data = {
        "task_id": "task-1",
        "operation": "normalize",
        "payload": {"key": "value"},
        "dry_run": True,
    }
    assert validate_task(data) == data


@pytest.mark.parametrize(
    "data,error",
    [
        ([], "input must be a JSON object"),
        (
            {"task_id": "task", "operation": "normalize", "payload": {}, "extra": 1},
            "unknown fields",
        ),
        (
            {"task_id": "", "operation": "normalize", "payload": {}},
            "task_id",
        ),
        (
            {"task_id": "task", "operation": "", "payload": {}},
            "operation",
        ),
        (
            {"task_id": "task", "operation": "normalize", "payload": []},
            "payload",
        ),
        (
            {"task_id": "task", "operation": "normalize", "payload": {}, "dry_run": "yes"},
            "dry_run",
        ),
    ],
)
def test_validate_task_rejects_malformed_payloads(data, error):
    with pytest.raises(ValueError, match=error):
        validate_task(data)


def test_run_from_file_success(tmp_path, capsys):
    path = tmp_path / "task.json"
    path.write_text(
        json.dumps(
            {
                "task_id": "direct-1",
                "operation": "normalize",
                "payload": {"value": 42},
                "dry_run": False,
            }
        ),
        encoding="utf-8",
    )

    assert run_from_file(str(path)) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "COMPLETED"


@pytest.mark.parametrize(
    "content",
    [
        "{",
        json.dumps({"task_id": "task"}),
    ],
)
def test_run_from_file_rejects_invalid_input(tmp_path, content, capsys):
    path = tmp_path / "invalid.json"
    path.write_text(content, encoding="utf-8")

    assert run_from_file(str(path)) == 2
    assert "Invalid input" in capsys.readouterr().err
