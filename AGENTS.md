# AGENTS.md — Conventions for coding agents and humans

This file is the single source of truth for how work is done in this repository.
It applies to both the human developer and any AI coding agent (Claude Code, Codex, etc.)
invoked by the factory runner.

## 1. Repository layout

- `knowledgebank/` — the Flask + SQLite + Jinja app being **built by the factory**.
  - `app.py` entry point, `templates/` Jinja templates, `static/` assets, `tests/` pytest tests.
- `factory/` — the factory itself.
  - `runner/` FastAPI service that checks out the repo, runs the agent, reports results.
  - `workflows/` exported n8n workflow JSON (task refinement, initiation, PR tracking).
  - `prompts/` prompt templates used by n8n and the runner (refinement, agent system prompt).
- `docs/` — architecture diagram, specification template, report drafts.

## 2. Issue state machine (GitHub labels)

`Ideas` → `Refining` → `Ready for approval` → **`Approved`** → `Building`
→ (`Waiting for you` | `Stuck` | `Your QA`) → `Done`. `Flagged` is used for anything exceptional.

Hard rules:

- **Only the human moves an issue to `Approved`.** The AI refines but never approves.
- **No PR is merged automatically.** The human reviews `Your QA` PRs before merge.
- Every task ends either `Done` (merged) or is explicitly closed with a reason.

## 3. Branch and PR conventions

- One branch per issue: `issue-<number>-<kebab-slug>`.
- PR title: `#<issue>: <imperative summary>`. PR body links the issue with `Closes #<n>`.
- Agent commits are signed as the agent user; the human reviews before merge.

## 4. Agent restrictions

An agent invoked by the runner **must**:

1. Work only inside its assigned branch and only on files relevant to the issue.
2. Stop after 30 minutes wall-clock (`AGENT_TIMEOUT_SECONDS`) and report partial progress.
3. Run `pytest` locally and include the result in the PR body.
4. Never touch `factory/` when the issue concerns `knowledgebank/`, and vice versa,
   unless the issue explicitly says so.
5. Never read, print, or commit secrets. `.env` is gitignored; use `.env.example` as the
   contract for required variables.
6. Never force-push, never rewrite history on shared branches, never merge its own PR.
7. If blocked, label the issue `Stuck` with a comment explaining why, and stop.

## 5. Specification template (what the AI must produce before `Ready for approval`)

Every refined issue body must contain:

- **Objective** — one sentence, user-visible outcome.
- **Scope / out of scope** — bullet list.
- **Constraints** — tech stack, files allowed to change, security notes.
- **Acceptance criteria** — numbered, each independently testable (pytest or manual).
- **Test plan** — which tests will be added or updated.

## 6. Code conventions

- Python 3.11+, PEP 8, type hints where they clarify intent.
- KnowledgeBank uses Flask, SQLite (file DB in `knowledgebank/`), Jinja templates, pytest.
- Runner uses FastAPI; endpoints are small and synchronous unless clearly I/O bound.
- Keep the architecture explainable in one sentence — this is an exam project.

## 7. Security

- Credentials live only in `.env` (local) or the runner's process environment.
- The GitHub token is held by the **runner**, not by the agent process.
- n8n basic auth is enabled locally; do not expose port 5678 publicly.
