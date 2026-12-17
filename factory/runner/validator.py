"""Independent validation of an agent's 'done' result.

Runs after the agent finishes and before the runner commits. Collects the
diff against the base branch, decides whether to flag the task, and runs
pytest in a subprocess so the runner — not the agent — decides whether the
implementation really works.
"""
import os
import signal
import subprocess
import time
from pathlib import Path

import config
import docker_exec

RUNTIME_EXCLUDE = (
    "agent_result.json",
    "/.venv/",
    "/__pycache__/",
    "/.pytest_cache/",
    ".pyc",
    ".sqlite",
    ".sqlite3",
    ".db",
)


def _is_excluded(path: str) -> bool:
    p = "/" + path
    return any(pat in p or p.endswith(pat) for pat in RUNTIME_EXCLUDE)


def _sanitize_env() -> dict:
    blocked = {"GITHUB_TOKEN", "RUNNER_TOKEN"}
    return {k: v for k, v in os.environ.items() if k not in blocked}


def collect_changes(work_dir: Path) -> list[tuple[str, str]]:
    """Return list of (status, path) for everything the agent did in the work dir.

    status is one of 'A', 'M', 'D', 'R'. Runtime artifacts and
    agent_result.json are excluded.
    """
    out = subprocess.run(
        ["git", "status", "--porcelain=v1", "--untracked-files=all"],
        cwd=work_dir, capture_output=True, text=True, check=True,
    ).stdout

    changes: list[tuple[str, str]] = []
    for line in out.splitlines():
        if len(line) < 3:
            continue
        code, path = line[:2], line[3:]
        if _is_excluded(path):
            continue
        if "?" in code:
            status = "A"
        elif "D" in code:
            status = "D"
        elif "A" in code:
            status = "A"
        elif "R" in code:
            status = "R"
        else:
            status = "M"
        changes.append((status, path))
    return changes


def detect_flags(changes: list[tuple[str, str]]) -> list[str]:
    """Return human-readable reasons the task should be flagged for review."""
    reasons: list[str] = []
    for status, path in changes:
        if path.startswith(".github/"):
            reasons.append(f".github/ touched: {status} {path}")
            continue
        is_test_file = "/tests/" in ("/" + path) and path.endswith(".py")
        if is_test_file and status in ("M", "D"):
            reasons.append(f"existing test {status}: {path}")
    return reasons


def _format_pytest_result(exit_code: int, stdout: str, stderr: str,
                          duration: int, timed_out: bool) -> str:
    """One compact block the runner stores as the 'verified' test result."""
    header = "RUNNER-VERIFIED pytest\n"
    header += f"exit_code: {exit_code}  duration: {duration}s"
    if timed_out:
        header += "  TIMED OUT"
    tail = "\n".join(stdout.splitlines()[-80:])
    err = "\n".join(stderr.splitlines()[-20:])
    parts = [header, "--- stdout (tail) ---", tail]
    if err.strip():
        parts += ["--- stderr (tail) ---", err]
    return "\n".join(parts)


def _run_pytest_local(work_dir: Path) -> dict:
    """Legacy path: pytest on the host via the configured Python. Used by
    the unit test suite and when DOCKER_VALIDATOR_IMAGE is unset."""
    cmd = [config.VALIDATION_PYTHON, "-m", "pytest", "knowledgebank/tests/", "-v", "--tb=short"]
    start = time.time()
    proc = subprocess.Popen(
        cmd, cwd=str(work_dir),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=_sanitize_env(),
        start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=config.TEST_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            stdout, stderr = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            stdout, stderr = proc.communicate()
    return {
        "exit_code": -1 if timed_out else proc.returncode,
        "stdout": stdout.decode(errors="replace") if stdout else "",
        "stderr": stderr.decode(errors="replace") if stderr else "",
        "duration_seconds": int(time.time() - start),
        "timed_out": timed_out,
    }


def _run_pytest_docker(work_dir: Path) -> dict:
    """Run pytest in a container with no network and no secrets.

    `--network none` is the actual sandbox — the agent's tests cannot
    reach out even if they tried.
    """
    return docker_exec.run_container(
        image=config.DOCKER_VALIDATOR_IMAGE,
        command=["python", "-m", "pytest", "knowledgebank/tests/", "-v", "--tb=short"],
        work_dir=work_dir,
        timeout_seconds=config.TEST_TIMEOUT_SECONDS,
        network="none",
        env_extra=None,
        name_prefix="kbf-validator",
    )


def run_pytest(work_dir: Path) -> dict:
    """Run pytest on knowledgebank/tests/ with a bounded timeout.

    Returns a dict with exit_code, stdout, stderr, duration_seconds, timed_out
    and a pre-formatted 'report' field suitable for storing on the result.
    """
    if config.DOCKER_VALIDATOR_IMAGE:
        res = _run_pytest_docker(work_dir)
    else:
        res = _run_pytest_local(work_dir)

    res["report"] = _format_pytest_result(
        res["exit_code"], res["stdout"], res["stderr"],
        res["duration_seconds"], res["timed_out"],
    )
    return res
