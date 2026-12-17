import subprocess
from pathlib import Path

import config


def _run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def _repo_url() -> str:
    token = config.GITHUB_TOKEN
    if token:
        return f"https://x-access-token:{token}@github.com/{config.GITHUB_REPO}.git"
    return f"https://github.com/{config.GITHUB_REPO}.git"


def ensure_checkout(work_dir: Path, branch: str) -> None:
    """Fresh clone on first run; on resume just fetch and keep local state."""
    if not (work_dir / ".git").exists():
        work_dir.parent.mkdir(parents=True, exist_ok=True)
        _run(["git", "clone", "--branch", "main", _repo_url(), str(work_dir)], cwd=work_dir.parent)
        current = _run(["git", "branch", "--show-current"], cwd=work_dir).stdout.strip()
        if current != branch:
            _run(["git", "checkout", "-b", branch], cwd=work_dir)
    else:
        _run(["git", "fetch", "origin"], cwd=work_dir)


def commit_and_push(work_dir: Path, branch: str, message: str) -> bool:
    """Stage, commit and push. Returns True if a new commit was created."""
    _run(["git", "add", "-A"], cwd=work_dir)
    status = _run(["git", "status", "--porcelain"], cwd=work_dir).stdout.strip()
    if not status:
        return False

    _run(
        [
            "git",
            "-c", f"user.email={config.GIT_USER_EMAIL}",
            "-c", f"user.name={config.GIT_USER_NAME}",
            "commit", "-m", message,
        ],
        cwd=work_dir,
    )
    _run(["git", "push", "origin", branch], cwd=work_dir)
    return True
