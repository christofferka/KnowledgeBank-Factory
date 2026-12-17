# KnowledgeBank Runner

Minimal FastAPI runner that executes approved GitHub issues via Claude Code,
commits and pushes the result to a per-issue branch, and exposes completed
results to n8n until they are explicitly acknowledged.

## Architecture (one sentence)

HTTP endpoints enqueue one task at a time; a background thread checks out the
branch, runs Claude non-interactively with a restricted tool allowlist, parses
the structured `agent_result.json`, and — only on `done` AND after the runner
has independently diff-checked the work and re-executed pytest — commits and
pushes to `issue-N`. n8n is responsible for opening the pull request.

## Independent validation (Advanced)

The agent's `done` is not trusted. When the agent returns `done`, the runner:

1. Collects the diff against the base branch via `git status --porcelain`,
   excluding runtime artifacts (`agent_result.json`, `.venv/`, caches, SQLite
   files, `*.pyc`).
2. If there are **no implementation changes**, the result is converted to
   `stuck` — the agent cannot report success without shipping anything.
3. Classifies the changes for **flags**:
   - `.github/` touched → flag.
   - An existing test is modified or deleted → flag.
   - Adding new test files alone does not flag.
4. Runs `python -m pytest knowledgebank/tests/ -v` in a subprocess with a
   bounded timeout (`TEST_TIMEOUT_SECONDS`, default 300 s), sanitized env
   (no `GITHUB_TOKEN`, no `RUNNER_TOKEN`), and its own process group so
   timeout → `SIGTERM` → `SIGKILL` kills every child.
5. Failed tests, pytest timeout, and "no tests collected" (exit 5) are all
   converted to `stuck`. Failed work is **not** committed, but is left in
   `work/issue-N/` for inspection or retry.
6. On success, the agent-reported `test_results` is preserved as
   `agent_test_results` and the runner's verified output replaces the
   `test_results` field.
7. The result also includes `flagged: bool` and `flag_reasons: string[]`.
   Flagging does **not** block the commit if validation itself passed — n8n
   just adds a `Flagged` label on the issue and a warning to the PR.

## Requirements

- Python 3.11+
- Git
- [Claude Code CLI](https://docs.anthropic.com/claude/docs/claude-code) on `PATH`
- A GitHub token with `repo` scope on the target repository

## Install

```bash
cd factory/runner
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configure

```bash
cp .env.example .env
# edit .env — set RUNNER_TOKEN and GITHUB_TOKEN at minimum
set -a; source .env; set +a
```

Secrets live only in environment variables; `.env` is gitignored.

## Start

Bind to `0.0.0.0` so n8n in Docker can reach the runner via
`host.docker.internal:8000`:

```bash
cd factory/runner
source .venv/bin/activate
set -a; source .env; set +a
uvicorn app:app --host 0.0.0.0 --port 8000
```

From an n8n HTTP Request node use the URL
`http://host.docker.internal:8000/...`.

## API

All task/result endpoints require the header `X-Runner-Token: <RUNNER_TOKEN>`.
`/health` is unauthenticated.

### Example curl commands

Replace `$T` with your `RUNNER_TOKEN` value.

```bash
# health check
curl http://localhost:8000/health

# submit a task (issue must be authored by you and labelled "Building")
curl -X POST http://localhost:8000/tasks \
  -H "Content-Type: application/json" \
  -H "X-Runner-Token: $T" \
  -d '{
    "issue_number": 2,
    "title": "Create articles",
    "specification": "Approved specification goes here",
    "feedback": ""
  }'

# poll results
curl -H "X-Runner-Token: $T" http://localhost:8000/results

# acknowledge a result so it is no longer returned
curl -X POST \
  -H "X-Runner-Token: $T" \
  http://localhost:8000/results/<result_id>/ack
```

## Run the tests

```bash
cd factory/runner
source .venv/bin/activate
pytest -v
```

Tests mock the Claude CLI and all Git operations; no network or real agent
execution happens during the test run.

## The factory loop

The runner is one link in a human-controlled loop. Steps marked (R) are owned
by this runner; (N) by n8n; (H) by the human.

1. (H) Create a rough GitHub issue.
2. (N) Refine it into a spec with an AI step; post as a comment.
3. (H) Review the spec and move the issue label to `Approved`, then `Building`.
4. (N) POST `/tasks` to the runner with the approved spec.
5. (R) Verify issue (repo, author, label), check out `issue-N`, run Claude.
6. (R) Parse `agent_result.json`. On `done`, commit and push to `issue-N`.
7. (R) Append a result (status + branch + summary + test output) to `/results`.
8. (N) Poll `/results`, open the pull request, label the issue `Your QA`.
9. (H) Review the pull request. Merge → label `Done`. Request changes → label
   `Building` again with feedback; n8n POSTs a new task and the runner resumes
   the branch.
10. (N) ACK the result via `/results/{id}/ack`.

The runner never creates pull requests, never merges, and never pushes to
`main`.

## Design decisions

- **One task at a time via `threading.Lock`.** The factory is a single-user
  exam project; a queue, celery, or a DB-backed job table would be overkill.
  A lock + 409 on contention is explainable in one sentence.
- **Per-issue working directory (`work/issue-N/`).** Lets a `question` result
  leave half-finished edits in place so the next run (with feedback) resumes
  on the same branch. No worktrees, no clone-per-task.
- **JSON file for unacked results.** No database, no schema migration; the
  file survives restarts, which is enough to deliver a result even if the
  runner was bounced between completion and ACK.
- **Claude with `acceptEdits`, not `--dangerously-skip-permissions`.** The
  CLI help explicitly warns against the blanket bypass. `acceptEdits` keeps
  the per-tool allow/deny list in force and only waives per-edit prompts.
- **Explicit allow/deny tool list.** `Bash(python *|pip *|pytest *|...)` is
  allowed; `Bash(git *)`, `Bash(gh *)`, `WebFetch`, `WebSearch` are denied.
  The runner — not the agent — owns version control and external network.
- **Structured result via a file, not stdout parsing.** The agent writes
  `agent_result.json` as its last action. Parsing stdout from an LLM is
  unreliable; a contract file is trivial to validate and easy to explain.
- **Env-var sanitization for the subprocess.** `GITHUB_TOKEN` and
  `RUNNER_TOKEN` are stripped before `subprocess.Popen` so the agent cannot
  read, log, or commit them even by accident.
- **Process group + SIGTERM/SIGKILL on timeout.** `start_new_session=True`
  plus `os.killpg` guarantees the agent and every subprocess it spawned are
  terminated when the 1800 s budget is reached.

## Security

**Trust boundary.** The runner is trusted. The agent is semi-trusted: it can
read/write inside its work dir and run a fixed set of shell commands, but it
has no git credentials, no GitHub API access, and no outbound HTTP.

**Secrets.**
- `GITHUB_TOKEN` — held by the runner, used to clone/push over HTTPS and to
  verify issues. Never passed to the agent process.
- `RUNNER_TOKEN` — shared secret required on every `/tasks`, `/results`, and
  `/results/{id}/ack` call. `/health` is unauthenticated on purpose so a
  liveness probe doesn't need the token.
- Both live only in `.env` (gitignored) or the runner's process environment.

**What a compromised agent can do.**
- Modify files inside `work/issue-N/` — contained by review before merge.
- Run `python`, `pip`, `pytest`, `ls`, `cat`, `mkdir`, `find` — enough to
  install project deps and run the test suite, no more.
- Write `agent_result.json` — validated against a fixed schema; invalid →
  `stuck`, no commit.

**What it cannot do.**
- Push, merge, open PRs, read any token, reach the network via Claude's tool
  interface, or escape the work dir via `git` tricks.

**Residual risks.**
- `Edit`/`Write` tools let the agent in principle target absolute paths
  outside the work dir. We mitigate by prompt and cwd only, not by a hard
  sandbox — acceptable for an exam, not for production.
- `results.json` uses an in-process lock; a crash between read and write
  could corrupt the file. Easy to repair by hand, cheap for the exam scope.
- No audit log of API calls; a reverse proxy would add that if needed.
- **Independent validation executes untrusted tests locally.** The runner
  reduces one risk (an agent lying about test results) by taking on another
  (running the agent's test code in the runner's user context). No
  container isolation is provided. Mitigations: `GITHUB_TOKEN` /
  `RUNNER_TOKEN` are stripped from the pytest subprocess env, the pytest
  command is fixed (`python -m pytest knowledgebank/tests/ -v`) and not
  supplied by the agent, and the subprocess is bounded by
  `TEST_TIMEOUT_SECONDS` and its own process group. For production use,
  the validator should run in a disposable Docker container or a sandbox
  such as `firejail`.

## Limitations

- Results are persisted to a local JSON file; there is no database.
- Only one task runs at a time; concurrent POSTs to `/tasks` receive HTTP 409.
- The runner never creates pull requests and never pushes to `main`.
- Real Claude and n8n integration has not been automatically tested — only the
  subprocess and HTTP contracts have.
- Issue verification trusts the current label, not who set it. The AGENTS.md
  state machine assumes only the human can set `Building`/`Approved`.
- Independent validation runs tests directly on the host; there is no
  container isolation. See **Security → residual risks**.
