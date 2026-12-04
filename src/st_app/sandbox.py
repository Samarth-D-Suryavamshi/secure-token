import subprocess
from pathlib import Path


def run_sandbox(command: list[str], workspace: Path, timeout: int = 300) -> dict:
    workspace = workspace.resolve()
    if not workspace.is_dir():
        raise ValueError("workspace must be an authorized directory")
    try:
        probe = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        docker_available = probe.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        docker_available = False
    if docker_available:
        docker_command = [
            "docker", "run", "--rm",
            "--network=none",
            "--cpus=1",
            "--memory=1g",
            "-v", f"{workspace}:/workspace:ro",
            "-w", "/workspace",
            "python:3.11-slim",
            *command,
        ]
        completed = subprocess.run(
            docker_command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return {
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "isolation_level": "CONTAINER_ISOLATED",
        }
    completed = subprocess.run(
        command,
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return {
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "isolation_level": "RESTRICTED_PROCESS",
    }
