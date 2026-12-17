"""Thin wrapper around `docker run` used by the agent and validator paths.

The runner never gives the agent raw host access. All agent work happens in
a short-lived container on an internal network with egress only via a
restricted proxy. Independent validation runs in a second short-lived
container with no network at all.
"""
import os
import subprocess
import time
import uuid
from pathlib import Path


def _runner_env_sanitized() -> dict:
    """Env for the local `docker` CLI call itself (not the container env).

    Strip tokens so an inherited shell session cannot leak them even into
    the docker client's log output or process listing.
    """
    blocked = {"GITHUB_TOKEN", "RUNNER_TOKEN"}
    return {k: v for k, v in os.environ.items() if k not in blocked}


def ensure_network(name: str, internal: bool = True) -> None:
    """Create the named network if it does not already exist (idempotent)."""
    inspect = subprocess.run(
        ["docker", "network", "inspect", name],
        capture_output=True,
        env=_runner_env_sanitized(),
    )
    if inspect.returncode == 0:
        return
    cmd = ["docker", "network", "create"]
    if internal:
        cmd.append("--internal")
    cmd.append(name)
    subprocess.run(cmd, check=True, capture_output=True, env=_runner_env_sanitized())


def run_container(
    *,
    image: str,
    command: list[str],
    work_dir: Path,
    timeout_seconds: int,
    network: str,
    env_extra: dict[str, str] | None = None,
    user: str = "1000:1000",
    name_prefix: str = "kbf",
    extra_args: list[str] | None = None,
) -> dict:
    """Run a one-shot container with `--rm` and bounded wall-clock time.

    Returns a dict with exit_code, stdout, stderr, duration_seconds,
    timed_out and the chosen container name (useful for debugging).

    On timeout, `docker kill <name>` terminates the container; because we
    launched it with `--rm`, Docker removes it as well. `--rm` also removes
    containers that exit normally, so no cleanup is needed in the happy path.
    """
    name = f"{name_prefix}-{uuid.uuid4().hex[:12]}"

    cmd = [
        "docker", "run", "--rm",
        "--name", name,
        "--network", network,
        "--user", user,
        "--workdir", "/workspace",
        "-v", f"{work_dir}:/workspace",
        # Shadow the host's .git/ with an ephemeral tmpfs so the container
        # cannot read any Git metadata (including `.git/config` which used
        # to contain the push token). The tmpfs is empty, small, and
        # discarded when the container exits.
        "--tmpfs", "/workspace/.git:size=1m,mode=755",
    ]
    for k, v in (env_extra or {}).items():
        cmd += ["-e", f"{k}={v}"]
    if extra_args:
        cmd += list(extra_args)
    cmd.append(image)
    cmd.extend(command)

    start = time.time()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_runner_env_sanitized(),
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        subprocess.run(
            ["docker", "kill", name],
            capture_output=True,
            env=_runner_env_sanitized(),
        )
        try:
            stdout, stderr = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()

    duration = int(time.time() - start)
    return {
        "exit_code": -1 if timed_out else proc.returncode,
        "stdout": stdout.decode(errors="replace") if stdout else "",
        "stderr": stderr.decode(errors="replace") if stderr else "",
        "duration_seconds": duration,
        "timed_out": timed_out,
        "container_name": name,
    }
