"""Metrics counters derived from a persistent event log.

One JSON file (configurable via `METRICS_FILE`) stores the raw events that
the worker emits at the end of every task attempt. The /metrics endpoint
computes the summary on demand from this log. Keeping the raw events means
we can add new derived counters later without replaying history.

The runner tracks execution outcomes. Whether a pull request was eventually
reviewed and merged by a human is **not** stored here — that lives in
GitHub. The summary is explicit about the difference.
"""
import json
import threading
import time
from typing import Any

import config

_lock = threading.Lock()


def _load() -> dict:
    if not config.METRICS_FILE.exists():
        return {"events": []}
    try:
        data = json.loads(config.METRICS_FILE.read_text())
    except Exception:
        return {"events": []}
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        return {"events": []}
    return data


def _save(data: dict) -> None:
    config.METRICS_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.METRICS_FILE.write_text(json.dumps(data, indent=2))


def record_event(
    *,
    issue_number: int,
    outcome: str,                   # "done" | "question" | "stuck"
    duration_seconds: int,
    flagged: bool = False,
    validation: str = "not_run",    # "passed" | "failed" | "not_run"
) -> None:
    """Append one event to the persistent log."""
    event = {
        "ts": time.time(),
        "issue_number": issue_number,
        "outcome": outcome,
        "duration_seconds": duration_seconds,
        "flagged": bool(flagged),
        "validation": validation,
    }
    with _lock:
        data = _load()
        data["events"].append(event)
        _save(data)


def summary() -> dict[str, Any]:
    """Compute the current metric snapshot from the event log."""
    with _lock:
        events = list(_load().get("events", []))

    attempts = len(events)
    done = [e for e in events if e["outcome"] == "done"]
    question = [e for e in events if e["outcome"] == "question"]
    stuck = [e for e in events if e["outcome"] == "stuck"]
    flagged = [e for e in events if e.get("flagged")]

    by_issue: dict[int, list[dict]] = {}
    for e in events:
        by_issue.setdefault(e["issue_number"], []).append(e)

    unique_issues = set(by_issue)
    issues_with_a_success = {
        issue for issue, es in by_issue.items() if any(x["outcome"] == "done" for x in es)
    }
    first_attempt_success = sum(
        1 for es in by_issue.values() if es and es[0]["outcome"] == "done"
    )

    total_time = sum(e.get("duration_seconds", 0) for e in events)
    time_per_issue = {
        issue: sum(e.get("duration_seconds", 0) for e in es)
        for issue, es in by_issue.items()
    }

    return {
        "total_attempts": attempts,
        "total_unique_tasks_attempted": len(unique_issues),
        "successful_executions": len(done),
        "unique_tasks_completed_successfully": len(issues_with_a_success),
        "tasks_successful_on_first_attempt": first_attempt_success,
        "questions": len(question),
        "stuck": len(stuck),
        "flagged": len(flagged),
        "total_execution_time_seconds": total_time,
        "average_execution_time_per_attempt_seconds": (
            round(total_time / attempts, 2) if attempts else 0
        ),
        "average_execution_time_per_task_seconds": (
            round(sum(time_per_issue.values()) / len(time_per_issue), 2)
            if time_per_issue else 0
        ),
        "independent_validation": {
            "passed": sum(1 for e in events if e.get("validation") == "passed"),
            "failed": sum(1 for e in events if e.get("validation") == "failed"),
            "not_run": sum(1 for e in events if e.get("validation") == "not_run"),
        },
        "note": (
            "A 'successful execution' means the runner validated the task and "
            "pushed the branch. Whether the resulting pull request was approved "
            "and merged by a human is tracked in GitHub, not here."
        ),
    }
