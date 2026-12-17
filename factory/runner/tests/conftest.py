import sys
from pathlib import Path

import pytest

RUNNER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNNER_DIR))


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Point config paths and tokens at a fresh tmp location for every test."""
    monkeypatch.setenv("RUNNER_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
    monkeypatch.setenv("GITHUB_REPO", "christofferka/KnowledgeBank-Factory")
    monkeypatch.setenv("ALLOWED_ISSUE_AUTHOR", "christofferka")
    monkeypatch.setenv("REQUIRED_LABEL", "Building")
    monkeypatch.setenv("AGENT_TIMEOUT_SECONDS", "1800")
    monkeypatch.setenv("TEST_TIMEOUT_SECONDS", "300")
    # Use the runner's own venv Python for validator pytest runs so tests have pytest available.
    monkeypatch.setenv("VALIDATION_PYTHON", sys.executable)
    monkeypatch.setenv("RUNNER_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setenv("RUNNER_RESULTS_FILE", str(tmp_path / "results.json"))
    monkeypatch.setenv("RUNNER_METRICS_FILE", str(tmp_path / "metrics.json"))
    # Clear docker toggles so unit tests use the local paths by default.
    monkeypatch.delenv("DOCKER_AGENT_IMAGE", raising=False)
    monkeypatch.delenv("DOCKER_VALIDATOR_IMAGE", raising=False)

    import importlib
    import config
    importlib.reload(config)

    # modules that cached `config` values at import time
    for mod_name in ("github_client", "git_ops", "docker_exec", "agent", "storage", "validator", "metrics", "worker", "app"):
        if mod_name in sys.modules:
            importlib.reload(sys.modules[mod_name])

    yield
