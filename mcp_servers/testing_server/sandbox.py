"""Run a FIXED command in a disposable, locked-down container."""

import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

PROFILES = {
    "pytest": ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"],
    "ruff_check": ["ruff", "check", "--no-cache", "."],
    "mypy": ["mypy", "--cache-dir=/dev/null", "."],
}
MAX_OUTPUT = 8_000


def docker_command(profile: str, workspace: Path, name: str, image: str) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--network",
        "none",
        "--user",
        "10001:10001",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m,mode=1777",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--memory",
        "512m",
        "--memory-swap",
        "512m",
        "--cpus",
        "1",
        "--pids-limit",
        "128",
        "--pull",
        "never",
        "--mount",
        f"type=bind,source={workspace},target=/workspace,readonly",
        "--workdir",
        "/workspace",
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        image,
        *PROFILES[profile],
    ]


def run_profile(profile: str, workspace: Path) -> dict:
    if profile not in PROFILES:
        raise ValueError("Unknown test profile")
    if shutil.which("docker") is None:
        return {"status": "error", "output": "Docker is not installed. Tests were not run."}
    name = f"critiqly-{uuid.uuid4().hex[:12]}"
    image = os.environ.get("SANDBOX_IMAGE", "critiqly-sandbox:latest")
    timeout = int(os.environ.get("SANDBOX_TIMEOUT_SECONDS", "120"))
    # output goes to a file so a noisy test cannot exhaust host memory
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(
            docker_command(profile, workspace, name, image),
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        try:
            code = process.wait(timeout=timeout)
            status = "passed" if code == 0 else "failed"
            if code >= 125 and code <= 127:
                status = "error"
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True, check=False)
            process.wait(timeout=30)
            status = "timeout"
        size = log.seek(0, os.SEEK_END)
        log.seek(max(0, size - MAX_OUTPUT))
        output = log.read().decode("utf-8", errors="replace")
    return {"status": status, "output": output}
