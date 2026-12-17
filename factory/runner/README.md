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

### Build the Docker images and start the proxy

```bash
cd factory/runner/docker
docker build -f agent.Dockerfile -t knowledgebank-agent:latest .
docker build -f validator.Dockerfile -t knowledgebank-validator:latest .
docker compose up -d       # starts kbf-agent-proxy and creates kbf-agent-net
docker ps --filter name=kbf-agent-proxy    # should show Up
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

# metrics summary
curl -H "X-Runner-Token: $T" http://localhost:8000/metrics
```

## Run the tests

```bash
cd factory/runner
source .venv/bin/activate
pytest -v
```

Tests mock the Claude CLI and all Git operations; no network or real agent
execution happens during the test run.

## Docker isolation (Advanced)

When `DOCKER_AGENT_IMAGE` and `DOCKER_VALIDATOR_IMAGE` are set, the runner
executes the agent and the pytest validator in short-lived containers
instead of invoking local binaries.

- **Agent container** (`knowledgebank-agent:latest`) runs non-root (`uid
  1000`) on the internal network `kbf-agent-net`, which has no external
  gateway. Its only route out is `HTTPS_PROXY=http://kbf-agent-proxy:8888`,
  a `tinyproxy` container whose filter list permits exactly one hostname:
  `api.anthropic.com`.
- **Validator container** (`knowledgebank-validator:latest`) runs
  `--network none`, with no `ANTHROPIC_API_KEY`, no `GITHUB_TOKEN`, no
  `RUNNER_TOKEN`. It can only read and write the mounted workspace.
- **Mount surface**: only `work/issue-N/` is bind-mounted into
  `/workspace`. No source outside the task work dir is exposed. The
  Docker socket is never mounted. Git stays entirely in the runner process.
- **Cleanup**: `docker run --rm` deletes the container after exit. On
  timeout the runner issues `docker kill <name>` which triggers the same
  removal.

### Verified behaviour (`docker compose up` + ad-hoc probes)

Six integration probes run against the images and the proxy network:

| # | Probe | Expectation | Observed |
|---|-------|-------------|----------|
| 1 | `curl https://api.anthropic.com` via proxy | reaches Anthropic (fake key → 401) | **HTTP 401** ✓ |
| 2 | `curl https://www.google.com` via proxy | proxy filter denies | **HTTP 403** ✓ |
| 3 | `curl https://www.google.com` direct on `kbf-agent-net` | no DNS / no route | **DNS failure** ✓ |
| 4 | `grep host user /etc/passwd` inside container | host passwd not visible | **"host user not visible"** ✓ |
| 5 | `id` in both images | non-root uid 1000 | **uid=1000(agent) / uid=1000(validator)** ✓ |
| 6 | `GITHUB_TOKEN=secret docker run …` | token not inherited into container | **GITHUB_TOKEN=\<unset\>** ✓ |

Real Claude API calls were not exercised in CI — that requires a real
`ANTHROPIC_API_KEY`. Probe #1 proves the *network path* works.

## Metrics (Advanced)

`GET /metrics` (requires `X-Runner-Token`) returns a JSON summary computed
from an append-only event log at `RUNNER_METRICS_FILE`. One event is written
per task attempt, independent of commit success. The log survives runner
restarts.

Fields:

- `total_attempts`, `total_unique_tasks_attempted`
- `successful_executions`, `unique_tasks_completed_successfully`
- `tasks_successful_on_first_attempt`
- `questions`, `stuck`, `flagged`
- `total_execution_time_seconds`,
  `average_execution_time_per_attempt_seconds`,
  `average_execution_time_per_task_seconds`
- `independent_validation` → `{passed, failed, not_run}`
- `note`: explicit statement that *merged by human* is tracked in GitHub,
  not here. "Successful execution" means the runner validated and pushed.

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

### Credential isolation (post-fix)

The runner never writes the GitHub token into a remote URL. It talks to
GitHub via `GIT_ASKPASS=scripts/git-askpass.sh` + a short-lived
`RUNNER_GIT_TOKEN` env var that lives only for the `git` subprocess. As
a result `work/issue-N/.git/config` contains `url = https://github.com/
<owner>/<repo>.git` — no token. As a second line of defence, every
container the runner starts has `--tmpfs /workspace/.git:size=1m,mode=755`
so even a stale work dir cloned by the old code path is masked by an
empty tmpfs inside the container. Verify with:

```bash
cd factory/runner
.venv/bin/python scripts/check_credentials.py            # scan
.venv/bin/python scripts/check_credentials.py --cleanup  # scan + rm leaky dirs
```

### Rotating a potentially exposed token

If a token was previously stored in `.git/config` (pre-fix work dirs),
treat it as exposed:

1. GitHub → Settings → Developer settings → Personal access tokens →
   find the token → **Revoke**.
2. Generate a new token with `repo` scope.
3. Update `factory/runner/.env`: `GITHUB_TOKEN=<new value>`.
4. `cd factory/runner && .venv/bin/python scripts/check_credentials.py --cleanup`.
5. Restart the runner. Subsequent clones leave no token in `.git/config`.

**Residual risks.**
- `Edit`/`Write` tools let the agent in principle write files anywhere
  inside `/workspace`. Since `/workspace` is a short-lived checkout owned by
  the runner, the blast radius is one task's work dir — not the host.
- `results.json` and `metrics.json` use in-process locks; a crash between
  read and write could corrupt a file. Easy to repair by hand.
- No audit log of API calls; a reverse proxy would add that if needed.
- **The restricted proxy restricts destinations, not credentials.** HTTPS
  CONNECT tunnels are opaque TCP, so the proxy cannot inject the
  `ANTHROPIC_API_KEY` after the fact — the key must live in the agent
  container's env. A compromised agent can exfiltrate the key *to Anthropic*
  but not to anywhere else.
- **Validator container has no network** (`--network none`), no Anthropic
  key, no GitHub token, no runner token — a hostile pytest file cannot
  phone home. It can still consume CPU/disk inside the container until the
  bounded timeout fires.
- The Docker socket is **never** mounted. The agent cannot start its own
  containers or escape to the host via `docker.sock`.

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
