import subprocess
from pathlib import Path

import git_ops


def _fake_runner():
    calls = []

    def _run(cmd, cwd):
        calls.append((cmd, str(cwd)))
        # emulate "git status --porcelain" output when asked
        if cmd[:3] == ["git", "status", "--porcelain"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=" M knowledgebank/app.py\n", stderr="")
        if cmd[:3] == ["git", "branch", "--show-current"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    return calls, _run


def test_ensure_checkout_clones_when_missing(monkeypatch, tmp_path):
    calls, runner = _fake_runner()
    monkeypatch.setattr(git_ops, "_run", runner)

    work = tmp_path / "work" / "issue-2"
    git_ops.ensure_checkout(work, "issue-2")

    cmds = [c[0] for c in calls]
    assert any(c[:2] == ["git", "clone"] for c in cmds)
    assert any(c[:3] == ["git", "checkout", "-b"] and "issue-2" in c for c in cmds)


def test_ensure_checkout_only_fetches_on_resume(monkeypatch, tmp_path):
    work = tmp_path / "work" / "issue-2"
    (work / ".git").mkdir(parents=True)

    calls, runner = _fake_runner()
    monkeypatch.setattr(git_ops, "_run", runner)

    git_ops.ensure_checkout(work, "issue-2")

    cmds = [c[0] for c in calls]
    assert cmds == [["git", "fetch", "origin"]]


def test_commit_and_push_commits_when_dirty(monkeypatch, tmp_path):
    calls, runner = _fake_runner()
    monkeypatch.setattr(git_ops, "_run", runner)

    created = git_ops.commit_and_push(tmp_path, "issue-2", "#2: msg")

    assert created is True
    cmds = [c[0] for c in calls]
    assert ["git", "add", "-A"] in cmds
    assert any(c[0] == "git" and "commit" in c and "-m" in c for c in cmds)
    assert ["git", "push", "origin", "issue-2"] in cmds


def test_commit_and_push_noops_when_clean(monkeypatch, tmp_path):
    def runner(cmd, cwd):
        if cmd[:3] == ["git", "status", "--porcelain"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(git_ops, "_run", runner)

    assert git_ops.commit_and_push(tmp_path, "issue-2", "#2: msg") is False
