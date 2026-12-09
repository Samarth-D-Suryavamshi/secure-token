import os
import subprocess
import uuid
from pathlib import Path

UNSANDBOXED_OPT_IN = "ST_ALLOW_UNSANDBOXED"
SAFE_ENVIRONMENT_KEYS = (
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC",
    "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
)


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
        container_name = f"st-sandbox-{uuid.uuid4().hex}"
        docker_command = [
            "docker", "run", "--rm",
            "--name", container_name,
            "--network=none",
            "--cpus=1",
            "--memory=1g",
            "-v", f"{workspace}:/workspace:ro",
            "-w", "/workspace",
            os.getenv("ST_SANDBOX_IMAGE", "python:3.11-slim"),  # needs git/node for those commands
            *command,
        ]
        try:
            completed = subprocess.run(
                docker_command,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            # Killing the docker client does not stop the container.
            subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, timeout=300, check=False)
            return {
                "returncode": None,
                "stdout": "",
                "stderr": "Sandbox execution timed out",
                "isolation_level": "CONTAINER_ISOLATED",
            }
        return {
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "isolation_level": "CONTAINER_ISOLATED",
        }
    if os.getenv(UNSANDBOXED_OPT_IN, "").lower() != "true":
        raise RuntimeError(
            "Docker is unavailable, so the command was not run. "
            f"Set {UNSANDBOXED_OPT_IN}=true to run commands without isolation."
        )
    environment = {key: os.environ[key] for key in SAFE_ENVIRONMENT_KEYS if key in os.environ}
    try:
        completed = subprocess.run(
            command,
            cwd=workspace,
            env=environment,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "returncode": None,
            "stdout": "",
            "stderr": "Sandbox execution timed out",
            "isolation_level": "RESTRICTED_PROCESS",
        }
    return {
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "isolation_level": "RESTRICTED_PROCESS",
    }
