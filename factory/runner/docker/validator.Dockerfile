# Minimal container used by the runner to independently execute pytest
# against the agent's work tree.
# - Non-root user.
# - No network (`docker run --network none`).
# - No Anthropic key, no GitHub token, no runner token.
# - No Claude CLI, no Node.js — only Python + Flask + pytest.
FROM python:3.13-slim

ENV PIP_NO_CACHE_DIR=1

RUN pip install --no-cache-dir Flask==3.1.3 pytest==9.2.0

RUN useradd --create-home --uid 1000 --shell /bin/bash validator
USER validator
WORKDIR /workspace

CMD ["python", "-m", "pytest", "--version"]
