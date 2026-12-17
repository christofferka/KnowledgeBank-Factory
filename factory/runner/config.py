import os
from pathlib import Path

_HERE = Path(__file__).parent

RUNNER_TOKEN = os.environ.get("RUNNER_TOKEN", "")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "christofferka/KnowledgeBank-Factory")
ALLOWED_ISSUE_AUTHOR = os.environ.get("ALLOWED_ISSUE_AUTHOR", "christofferka")
REQUIRED_LABEL = os.environ.get("REQUIRED_LABEL", "Building")

WORK_ROOT = Path(os.environ.get("RUNNER_WORK_DIR", _HERE / "work"))
RESULTS_FILE = Path(os.environ.get("RUNNER_RESULTS_FILE", _HERE / "results.json"))
METRICS_FILE = Path(os.environ.get("RUNNER_METRICS_FILE", _HERE / "metrics.json"))

AGENT_TIMEOUT_SECONDS = int(os.environ.get("AGENT_TIMEOUT_SECONDS", "1800"))
CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")

TEST_TIMEOUT_SECONDS = int(os.environ.get("TEST_TIMEOUT_SECONDS", "300"))
VALIDATION_PYTHON = os.environ.get("VALIDATION_PYTHON", "python3")

GIT_USER_NAME = os.environ.get("GIT_USER_NAME", "KnowledgeBank Runner")
GIT_USER_EMAIL = os.environ.get("GIT_USER_EMAIL", "runner@knowledgebank.local")

# Docker isolation. When DOCKER_AGENT_IMAGE is set, the agent runs in a
# container on DOCKER_AGENT_NETWORK with HTTP(S)_PROXY pointing at
# DOCKER_PROXY_HOST:PORT. When unset, the runner falls back to invoking the
# local `claude` CLI (used by the unit test suite and local dev).
DOCKER_AGENT_IMAGE = os.environ.get("DOCKER_AGENT_IMAGE", "")
DOCKER_VALIDATOR_IMAGE = os.environ.get("DOCKER_VALIDATOR_IMAGE", "")
DOCKER_AGENT_NETWORK = os.environ.get("DOCKER_AGENT_NETWORK", "kbf-agent-net")
DOCKER_PROXY_HOST = os.environ.get("DOCKER_PROXY_HOST", "kbf-agent-proxy")
DOCKER_PROXY_PORT = int(os.environ.get("DOCKER_PROXY_PORT", "8888"))
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
