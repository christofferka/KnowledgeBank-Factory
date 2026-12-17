"""Git operations owned by the runner.

The GitHub token is NEVER written into a remote URL (and therefore never
lands in `.git/config`). Instead the runner passes it to `git` via
`GIT_ASKPASS` + a short env variable that only lives inside the git
subprocess. The on-disk state of the work dir contains no credentials,
so mounting it into a container cannot leak the token.
"""
import os
import subprocess
from pathlib import Path

import config

_ASKPASS_SCRIPT = Path(__file__).parent / "scripts" / "git-askpass.sh"


def _git_env() -> dict:
    """Env passed to every `git` subprocess the runner spawns.

    - GIT_ASKPASS points at a script that answers the token from env.
    - GIT_TERMINAL_PROMPT=0 makes git fail fast if askpass somehow fails,
      so we never block on an interactive password prompt.
    - RUNNER_GIT_TOKEN is read by the askpass script; it lives only for
      the lifetime of this subprocess.
    """
    env = dict(os.environ)
    env["GIT_ASKPASS"] = str(_ASKPASS_SCRIPT)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["RUNNER_GIT_TOKEN"] = config.GITHUB_TOKEN
    return env


def _run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, cwd=cwd, check=True, capture_output=True, text=True,
        env=_git_env(),
    )


def _repo_url() -> str:
    """Remote URL with no embedded credentials. Auth is handled by GIT_ASKPASS."""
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
