"""Verify agent.py switches to the Docker exec path when DOCKER_AGENT_IMAGE
is set, forwards the right env and sanitizes secrets."""
import json
from pathlib import Path

import agent
import docker_exec


def _write_done_result(work_dir: Path):
    (work_dir / agent.RESULT_FILENAME).write_text(json.dumps({
        "status": "done", "summary": "ok", "test_results": "t",
        "question": None, "error": None,
    }))


def test_docker_mode_runs_in_container(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKER_AGENT_IMAGE", "knowledgebank-agent:latest")
    monkeypatch.setenv("DOCKER_AGENT_NETWORK", "kbf-agent-net")
    monkeypatch.setenv("DOCKER_PROXY_HOST", "kbf-agent-proxy")
    monkeypatch.setenv("DOCKER_PROXY_PORT", "8888")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")

    import importlib
    import config as config_mod
    importlib.reload(config_mod)
    importlib.reload(docker_exec)
    importlib.reload(agent)

    captured = {}

    def fake_run_container(**kw):
        captured.update(kw)
        _write_done_result(kw["work_dir"])
        return {"exit_code": 0, "stdout": "", "stderr": "",
                "duration_seconds": 1, "timed_out": False, "container_name": "x"}

    monkeypatch.setattr(agent.docker_exec, "run_container", fake_run_container)
    monkeypatch.setattr(agent.docker_exec, "ensure_network", lambda *a, **kw: None)

    result = agent.run_agent(tmp_path, 2, "t", "spec", "")

    assert result["status"] == "done"
    assert captured["image"] == "knowledgebank-agent:latest"
    assert captured["network"] == "kbf-agent-net"
    env = captured["env_extra"]
    assert env["HTTPS_PROXY"] == "http://kbf-agent-proxy:8888"
    assert env["HTTP_PROXY"] == "http://kbf-agent-proxy:8888"
    assert env["ANTHROPIC_API_KEY"] == "sk-test"
    # Runner-only secrets must not appear in the container env.
    assert "GITHUB_TOKEN" not in env
    assert "RUNNER_TOKEN" not in env
    # Claude command uses --bare mode in the container.
    assert "--bare" in captured["command"]


def test_docker_mode_timeout_is_stuck(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKER_AGENT_IMAGE", "knowledgebank-agent:latest")
    import importlib, config as config_mod
    importlib.reload(config_mod)
    importlib.reload(docker_exec)
    importlib.reload(agent)

    monkeypatch.setattr(agent.docker_exec, "ensure_network", lambda *a, **kw: None)
    monkeypatch.setattr(agent.docker_exec, "run_container", lambda **kw: {
        "exit_code": -1, "stdout": "", "stderr": "", "duration_seconds": 1,
        "timed_out": True, "container_name": "x",
    })

    r = agent.run_agent(tmp_path, 2, "t", "spec", "")
    assert r["status"] == "stuck"
    assert "timed out" in r["error"]
