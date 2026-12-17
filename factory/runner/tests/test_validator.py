import subprocess
import textwrap
from pathlib import Path

import pytest

import validator


# --- collect_changes ---

def _init_repo(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=work, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=work, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=work, check=True)
    (work / "knowledgebank").mkdir()
    (work / "knowledgebank" / "tests").mkdir()
    (work / "knowledgebank" / "app.py").write_text("x = 1\n")
    (work / "knowledgebank" / "tests" / "test_old.py").write_text("def test_old(): assert 1\n")
    subprocess.run(["git", "add", "-A"], cwd=work, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=work, check=True)
    return work


def test_collect_changes_detects_new_file(tmp_path):
    work = _init_repo(tmp_path)
    (work / "knowledgebank" / "articles.py").write_text("x = 2\n")
    changes = validator.collect_changes(work)
    assert ("A", "knowledgebank/articles.py") in changes


def test_collect_changes_detects_modification(tmp_path):
    work = _init_repo(tmp_path)
    (work / "knowledgebank" / "app.py").write_text("x = 99\n")
    changes = validator.collect_changes(work)
    assert ("M", "knowledgebank/app.py") in changes


def test_collect_changes_detects_deletion(tmp_path):
    work = _init_repo(tmp_path)
    (work / "knowledgebank" / "app.py").unlink()
    changes = validator.collect_changes(work)
    assert ("D", "knowledgebank/app.py") in changes


def test_collect_changes_excludes_runtime_artifacts(tmp_path):
    work = _init_repo(tmp_path)
    (work / "agent_result.json").write_text("{}")
    (work / "knowledgebank" / "db.sqlite").write_bytes(b"x")
    (work / ".venv").mkdir()
    (work / ".venv" / "pyvenv.cfg").write_text("x")
    (work / "__pycache__").mkdir()
    (work / "__pycache__" / "x.pyc").write_bytes(b"y")
    paths = [p for _, p in validator.collect_changes(work)]
    assert "agent_result.json" not in paths
    assert not any("sqlite" in p for p in paths)
    assert not any(".venv" in p for p in paths)
    assert not any("__pycache__" in p for p in paths)


def test_collect_changes_empty_when_nothing_done(tmp_path):
    work = _init_repo(tmp_path)
    assert validator.collect_changes(work) == []


# --- detect_flags ---

def test_flags_github_changes():
    changes = [("A", ".github/workflows/ci.yml")]
    assert validator.detect_flags(changes)


def test_flags_modified_existing_test():
    changes = [("M", "knowledgebank/tests/test_app.py")]
    assert validator.detect_flags(changes)


def test_flags_deleted_existing_test():
    changes = [("D", "knowledgebank/tests/test_app.py")]
    assert validator.detect_flags(changes)


def test_does_not_flag_new_test_file():
    changes = [("A", "knowledgebank/tests/test_new.py")]
    assert validator.detect_flags(changes) == []


def test_does_not_flag_new_implementation_file():
    changes = [("A", "knowledgebank/articles.py"), ("M", "knowledgebank/app.py")]
    assert validator.detect_flags(changes) == []


# --- run_pytest ---

def _write_pytest_project(tmp_path: Path, test_body: str) -> Path:
    work = tmp_path / "proj"
    (work / "knowledgebank" / "tests").mkdir(parents=True)
    (work / "knowledgebank" / "tests" / "test_sample.py").write_text(
        textwrap.dedent(test_body)
    )
    return work


def test_run_pytest_passing(tmp_path, monkeypatch):
    work = _write_pytest_project(tmp_path, "def test_ok(): assert 1 == 1\n")
    r = validator.run_pytest(work)
    assert r["exit_code"] == 0
    assert r["timed_out"] is False
    assert "RUNNER-VERIFIED pytest" in r["report"]


def test_run_pytest_failing(tmp_path):
    work = _write_pytest_project(tmp_path, "def test_bad(): assert 1 == 2\n")
    r = validator.run_pytest(work)
    assert r["exit_code"] != 0
    assert r["timed_out"] is False


def test_run_pytest_no_tests(tmp_path):
    work = tmp_path / "proj"
    (work / "knowledgebank" / "tests").mkdir(parents=True)
    r = validator.run_pytest(work)
    assert r["exit_code"] == 5  # pytest's "no tests collected"


def test_run_pytest_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_TIMEOUT_SECONDS", "1")
    import importlib, config as config_mod
    importlib.reload(config_mod)
    importlib.reload(validator)

    work = _write_pytest_project(
        tmp_path,
        "import time\ndef test_sleep(): time.sleep(30)\n",
    )
    r = validator.run_pytest(work)
    assert r["timed_out"] is True
    assert r["exit_code"] == -1


def test_run_pytest_sanitizes_env(tmp_path, monkeypatch):
    captured = {}

    def fake_popen(cmd, cwd=None, stdout=None, stderr=None, env=None, start_new_session=None):
        captured["env"] = env
        class P:
            returncode = 0
            def communicate(self, timeout=None):
                return (b"ok", b"")
        return P()

    monkeypatch.setenv("GITHUB_TOKEN", "secret-gh")
    monkeypatch.setenv("RUNNER_TOKEN", "secret-runner")
    monkeypatch.setenv("KEEP_ME", "yes")
    monkeypatch.setattr(validator.subprocess, "Popen", fake_popen)

    validator.run_pytest(tmp_path)

    env = captured["env"]
    assert "GITHUB_TOKEN" not in env
    assert "RUNNER_TOKEN" not in env
    assert env.get("KEEP_ME") == "yes"
