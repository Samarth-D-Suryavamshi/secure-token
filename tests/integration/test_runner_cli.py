import json
import subprocess
import sys


def test_runner_cli_end_to_end(tmp_path):
    payload_file = tmp_path / "input.json"
    payload_file.write_text(
        json.dumps(
            {
                "task_id": "int-1",
                "operation": "sync",
                "payload": {"k": "v"},
            }
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, "-m", "src.api.runner", str(payload_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout.strip())
    assert out["task_id"] == "int-1"
    assert out["status"] == "COMPLETED"


def test_runner_cli_rejects_missing_fields(tmp_path):
    payload_file = tmp_path / "invalid.json"
    payload_file.write_text(json.dumps({"task_id": "int-2"}), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "src.api.runner", str(payload_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    assert "missing required fields" in proc.stderr
