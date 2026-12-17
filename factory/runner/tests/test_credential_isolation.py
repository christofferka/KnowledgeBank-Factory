"""Regression tests for the "no GitHub token in .git/config" guarantee.

Covers three defenses in depth:
1. git_ops never puts the token into the remote URL.
2. git_ops passes the token via GIT_ASKPASS env instead.
3. docker_exec shadows /workspace/.git with a tmpfs so even a stale work
   dir created by the old code path cannot leak credentials to a container.
"""
import os
import subprocess

import docker_exec
import git_ops


# --- (1) remote URL carries no credentials ---

def test_repo_url_contains_no_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_super_secret_xxxxxxxxxxxxxxxxxxxxxxxxx")
    import importlib, config
    importlib.reload(config)
    importlib.reload(git_ops)

    url = git_ops._repo_url()
    assert "ghp_" not in url
    assert "x-access-token" not in url
    assert "@github.com" not in url
    assert url.startswith("https://github.com/")


# --- (2) git subprocess env wires GIT_ASKPASS instead ---

def test_git_env_sets_askpass_and_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test_token_abcdef")
    import importlib, config
    importlib.reload(config)
    importlib.reload(git_ops)

    env = git_ops._git_env()
    assert env.get("GIT_ASKPASS", "").endswith("git-askpass.sh")
    assert env.get("GIT_TERMINAL_PROMPT") == "0"
    assert env.get("RUNNER_GIT_TOKEN") == "ghp_test_token_abcdef"


def test_askpass_script_exists_and_executable():
    assert git_ops._ASKPASS_SCRIPT.exists()
    assert os.access(git_ops._ASKPASS_SCRIPT, os.X_OK)


def test_askpass_script_returns_user_and_password(tmp_path):
    """Run the shell script exactly the way git invokes it."""
    env = {"RUNNER_GIT_TOKEN": "ghp_live_fake_token"}
    user_out = subprocess.run(
        [str(git_ops._ASKPASS_SCRIPT), "Username for 'https://github.com': "],
        capture_output=True, text=True, env=env, check=True,
    ).stdout
    pw_out = subprocess.run(
        [str(git_ops._ASKPASS_SCRIPT), "Password for 'https://x-access-token@github.com': "],
        capture_output=True, text=True, env=env, check=True,
    ).stdout
    assert user_out == "x-access-token"
    assert pw_out == "ghp_live_fake_token"


# --- (3) docker_exec masks .git with a tmpfs in every container ---

def test_run_container_adds_tmpfs_for_dot_git(monkeypatch, tmp_path):
    captured = {}

    def fake_popen(cmd, stdout=None, stderr=None, env=None):
        captured["cmd"] = cmd
        class P:
            returncode = 0
            def communicate(self, timeout=None):
                return b"", b""
        return P()

    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(docker_exec.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(docker_exec.subprocess, "run", fake_run)

    docker_exec.run_container(
        image="img", command=["x"], work_dir=tmp_path,
        timeout_seconds=1, network="none",
    )

    cmd = captured["cmd"]
    assert "--tmpfs" in cmd
    tmpfs_arg = cmd[cmd.index("--tmpfs") + 1]
    assert tmpfs_arg.startswith("/workspace/.git:")


# --- (4) check_credentials.py scanner correctness ---

def test_check_credentials_flags_token_marker(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_WORK_DIR", str(tmp_path))
    import importlib, config
    importlib.reload(config)

    import sys
    sys.path.insert(0, str(git_ops._ASKPASS_SCRIPT.parent))
    import check_credentials
    importlib.reload(check_credentials)

    git_cfg = tmp_path / "issue-7" / ".git" / "config"
    git_cfg.parent.mkdir(parents=True)
    git_cfg.write_text('[remote "origin"]\n    url = https://x-access-token:ghp_abc@github.com/x/y.git\n')

    assert check_credentials.scan() == [git_cfg]


def test_check_credentials_clean_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_WORK_DIR", str(tmp_path))
    import importlib, config
    importlib.reload(config)

    import sys
    sys.path.insert(0, str(git_ops._ASKPASS_SCRIPT.parent))
    import check_credentials
    importlib.reload(check_credentials)

    git_cfg = tmp_path / "issue-7" / ".git" / "config"
    git_cfg.parent.mkdir(parents=True)
    git_cfg.write_text('[remote "origin"]\n    url = https://github.com/x/y.git\n')

    assert check_credentials.scan() == []
