# Isolated environment for the coding agent (Claude Code CLI).
# - Non-root user (uid 1000).
# - Python 3.13, Flask and pytest preinstalled so the agent can run tests
#   during exploration. The runner-authoritative validation happens in a
#   separate container (see validator.Dockerfile).
# - Claude Code CLI installed globally via npm.
# - No Git, no GitHub tokens, no SSH keys — the runner owns version control.
FROM python:3.13-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    NPM_CONFIG_UPDATE_NOTIFIER=false \
    NPM_CONFIG_FUND=false

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates gnupg \
 && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir Flask==3.1.3 pytest==9.2.0

RUN npm install -g @anthropic-ai/claude-code \
 && npm cache clean --force

# Non-root user matches host uid so bind-mounted /workspace files are writable
# without widening permissions on the host.
RUN useradd --create-home --uid 1000 --shell /bin/bash agent
USER agent
WORKDIR /workspace

# Default command is overridden by `docker run`.
CMD ["claude", "--help"]
