"""Verify validator.py switches to the Docker exec path for pytest when
DOCKER_VALIDATOR_IMAGE is set and the container has no network."""
import validator
import docker_exec


def test_pytest_runs_in_container_without_network(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKER_VALIDATOR_IMAGE", "knowledgebank-validator:latest")

    import importlib, config as config_mod
    importlib.reload(config_mod)
    importlib.reload(docker_exec)
    importlib.reload(validator)

    captured = {}

    def fake_run_container(**kw):
        captured.update(kw)
        return {"exit_code": 0, "stdout": "pass", "stderr": "",
                "duration_seconds": 1, "timed_out": False, "container_name": "v"}

    monkeypatch.setattr(validator.docker_exec, "run_container", fake_run_container)

    r = validator.run_pytest(tmp_path)

    assert r["exit_code"] == 0
    assert captured["image"] == "knowledgebank-validator:latest"
    assert captured["network"] == "none"
    assert captured["env_extra"] is None
    assert captured["command"][:2] == ["python", "-m"]
    assert "pytest" in captured["command"]
