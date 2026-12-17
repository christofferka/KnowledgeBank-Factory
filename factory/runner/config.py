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

AGENT_TIMEOUT_SECONDS = int(os.environ.get("AGENT_TIMEOUT_SECONDS", "1800"))
CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")

TEST_TIMEOUT_SECONDS = int(os.environ.get("TEST_TIMEOUT_SECONDS", "300"))
VALIDATION_PYTHON = os.environ.get("VALIDATION_PYTHON", "python3")

GIT_USER_NAME = os.environ.get("GIT_USER_NAME", "KnowledgeBank Runner")
GIT_USER_EMAIL = os.environ.get("GIT_USER_EMAIL", "runner@knowledgebank.local")
