import json
import os
import subprocess
from pathlib import Path

import agent


class _FakeProc:
    def __init__(self, write_result: dict | None = None, raise_timeout: bool = False):
        self._write_result = write_result
        self._raise_timeout = raise_timeout
        self.pid = 999999  # not a real pid; killpg is monkeypatched out
        self.returncode = 0

    def communicate(self, timeout=None):
        if self._raise_timeout:
            self._raise_timeout = False  # only on first call
            raise subprocess.TimeoutExpired(cmd="claude", timeout=timeout or 0)
        return (b"stdout", b"stderr")


def _patch_subprocess(monkeypatch, write_result: dict | None = None, raise_timeout: bool = False):
    captured = {}

    def fake_popen(cmd, cwd=None, stdout=None, stderr=None, env=None, start_new_session=None):
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        captured["env"] = env
        captured["start_new_session"] = start_new_session
        if write_result is not None:
            (Path(cwd) / agent.RESULT_FILENAME).write_text(json.dumps(write_result))
        return _FakeProc(raise_timeout=raise_timeout)

    monkeypatch.setattr(agent.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(agent.os, "killpg", lambda *a, **kw: None)
    return captured


def test_run_agent_parses_done_result(monkeypatch, tmp_path):
    captured = _patch_subprocess(monkeypatch, write_result={
        "status": "done",
        "summary": "built",
        "test_results": "7 passed",
        "question": None,
        "error": None,
    })
    tmp_path.mkdir(exist_ok=True)

    result = agent.run_agent(tmp_path, 2, "t", "spec", "")

    assert result["status"] == "done"
    assert result["summary"] == "built"
    assert result["test_results"] == "7 passed"
    assert result["duration_seconds"] >= 0
    assert captured["start_new_session"] is True


def test_run_agent_stuck_when_no_result_file(monkeypatch, tmp_path):
    _patch_subprocess(monkeypatch, write_result=None)
    result = agent.run_agent(tmp_path, 2, "t", "spec", "")
    assert result["status"] == "stuck"
    assert "did not produce" in result["error"]


def test_run_agent_stuck_on_invalid_status(monkeypatch, tmp_path):
    _patch_subprocess(monkeypatch, write_result={"status": "bogus"})
    result = agent.run_agent(tmp_path, 2, "t", "spec", "")
    assert result["status"] == "stuck"
    assert "invalid status" in result["error"]


def test_run_agent_stuck_on_invalid_json(monkeypatch, tmp_path):
    def fake_popen(cmd, cwd=None, **kw):
        (Path(cwd) / agent.RESULT_FILENAME).write_text("not json {")
        return _FakeProc()
    monkeypatch.setattr(agent.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(agent.os, "killpg", lambda *a, **kw: None)

    result = agent.run_agent(tmp_path, 2, "t", "spec", "")
    assert result["status"] == "stuck"
    assert "not valid JSON" in result["error"]


def test_run_agent_times_out(monkeypatch, tmp_path):
    _patch_subprocess(monkeypatch, write_result=None, raise_timeout=True)
    result = agent.run_agent(tmp_path, 2, "t", "spec", "")
    assert result["status"] == "stuck"
    assert "timed out" in result["error"]


def test_run_agent_removes_stale_result_file(monkeypatch, tmp_path):
    stale = tmp_path / agent.RESULT_FILENAME
    stale.write_text("stale")
    _patch_subprocess(monkeypatch, write_result={
        "status": "done", "summary": "ok", "test_results": None,
        "question": None, "error": None,
    })
    result = agent.run_agent(tmp_path, 2, "t", "spec", "")
    assert result["status"] == "done"


def test_run_agent_sanitizes_env(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_TOKEN", "secret-gh")
    monkeypatch.setenv("RUNNER_TOKEN", "secret-runner")
    monkeypatch.setenv("OTHER", "keep-me")
    captured = _patch_subprocess(monkeypatch, write_result={
        "status": "done", "summary": None, "test_results": None,
        "question": None, "error": None,
    })

    agent.run_agent(tmp_path, 2, "t", "spec", "")

    env = captured["env"]
    assert "GITHUB_TOKEN" not in env
    assert "RUNNER_TOKEN" not in env
    assert env.get("OTHER") == "keep-me"


def test_tool_restrictions_present_in_cmd(monkeypatch, tmp_path):
    captured = _patch_subprocess(monkeypatch, write_result={
        "status": "done", "summary": None, "test_results": None,
        "question": None, "error": None,
    })
    agent.run_agent(tmp_path, 2, "t", "spec", "")

    cmd = captured["cmd"]
    assert "--allowedTools" in cmd
    assert "--disallowedTools" in cmd
    allowed = cmd[cmd.index("--allowedTools") + 1]
    disallowed = cmd[cmd.index("--disallowedTools") + 1]
    assert "Bash(git *)" not in allowed
    assert "Bash(git *)" in disallowed
    assert "WebFetch" in disallowed
    assert "Bash(pytest *)" in allowed
