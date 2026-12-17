# KnowledgeBank Software Factory

Individual exam project: a small **software factory** that turns GitHub Issues into
pull requests using n8n, a FastAPI runner and a Claude coding agent. The factory's
first product is **KnowledgeBank**, a tiny Flask + SQLite knowledge app that will be
developed entirely through the factory's own issue flow.

## Architecture

```
          ┌──────────────┐        ┌──────────┐        ┌──────────────┐
  Human → │ GitHub Issue │ ─────▶ │   n8n    │ ─────▶ │   Runner     │
          │  (labels =   │  web   │ workflows│  HTTP  │  (FastAPI)   │
          │ state machine)│ hook  │          │        │              │
          └──────▲───────┘        └────┬─────┘        └──────┬───────┘
                 │                     │                     │
                 │ PR / comments       │ refine spec         │ git checkout
                 │                     ▼                     ▼
                 │              ┌────────────┐        ┌────────────┐
                 └────────────  │  Claude    │  ◀───  │  Claude    │
                                │ (refiner)  │        │ (coder)    │
                                └────────────┘        └────────────┘
```

**Flow.** A human writes a rough idea → labels it `Ideas`. n8n refines it with Claude
into a structured spec (`Refining` → `Ready for approval`). The human reviews and
moves it to `Approved`. n8n tells the runner to check out a branch, invoke Claude as
a coding agent, run `pytest`, open a PR, and label it `Your QA`. The human reviews
and merges → `Done`. No step is automatic past `Approved`, and no PR is auto-merged.

## Repository layout

| Path | Purpose |
| --- | --- |
| `knowledgebank/` | The Flask/SQLite/Jinja app (built by the factory, not by hand). |
| `factory/runner/` | FastAPI service: checkout, agent invocation, result reporting. |
| `factory/workflows/` | Exported n8n workflow JSON files. |
| `factory/prompts/` | Prompt templates (refinement, agent system prompt). |
| `docs/` | Architecture diagram, spec template, report. |
| `docker-compose.yml` | Runs n8n locally on port 5678. |
| `AGENTS.md` | Conventions and restrictions for humans and AI agents. |

## Issue state machine

`Ideas` → `Refining` → `Ready for approval` → **`Approved`** → `Building`
→ (`Waiting for you` | `Stuck` | `Your QA`) → `Done`. `Flagged` for exceptions.
Only the human moves an issue to `Approved`; only the human merges PRs.

## Local setup

**Prerequisites:** Docker, Python 3.11+, a GitHub fine-grained token, an Anthropic API key.

```bash
# 1. Clone and configure
git clone git@github.com:christofferka/KnowledgeBank-Factory.git
cd KnowledgeBank-Factory
cp .env.example .env            # then edit .env with real values

# 2. Start n8n
docker compose up -d
# UI at http://localhost:5678 (basic auth from .env)
# Workflows are mounted read-only at /workflows inside the container.

# 3. (Later) Start the runner
cd factory/runner
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host $RUNNER_HOST --port $RUNNER_PORT
```

To stop n8n: `docker compose down`. Data persists in the `n8n_data` volume.

## Security

- `.env` is gitignored; `.env.example` holds only placeholders.
- The GitHub token is held by the runner, not passed to the coding agent.
- n8n basic auth is enabled locally; do not expose port 5678 publicly.
- No PR is merged automatically. The human approves issues and merges PRs.

See `AGENTS.md` for full conventions and agent restrictions.
