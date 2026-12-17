import threading
import uuid

import agent
import config
import git_ops
import metrics
import storage
import validator

_state_lock = threading.Lock()
_busy = False


def is_busy() -> bool:
    with _state_lock:
        return _busy


def try_start(task: dict) -> bool:
    """Reserve the runner for a task. Fails if busy or unacked results pending."""
    global _busy
    with _state_lock:
        if _busy or storage.has_unacked():
            return False
        _busy = True
    threading.Thread(target=_execute, args=(task,), daemon=True).start()
    return True


def _record(task: dict, branch: str, status: str, **fields) -> None:
    storage.add({
        "result_id": str(uuid.uuid4()),
        "issue_number": task["issue_number"],
        "status": status,
        "branch": branch,
        "summary": fields.get("summary"),
        "test_results": fields.get("test_results"),
        "question": fields.get("question"),
        "error": fields.get("error"),
        "duration_seconds": fields.get("duration_seconds", 0),
        # Advanced fields (backward-compatible: old n8n ignores unknown keys).
        "flagged": fields.get("flagged", False),
        "flag_reasons": fields.get("flag_reasons", []),
        "agent_test_results": fields.get("agent_test_results"),
    })
    metrics.record_event(
        issue_number=task["issue_number"],
        outcome=status,
        duration_seconds=fields.get("duration_seconds", 0),
        flagged=fields.get("flagged", False),
        validation=fields.get("validation", "not_run"),
    )


def _execute(task: dict) -> None:
    global _busy
    issue_number = task["issue_number"]
    branch = f"issue-{issue_number}"
    work_dir = config.WORK_ROOT / f"issue-{issue_number}"

    try:
        try:
            git_ops.ensure_checkout(work_dir, branch)
        except Exception as exc:
            _record(task, branch, "stuck", error=f"git setup failed: {exc}")
            return

        outcome = agent.run_agent(
            work_dir=work_dir,
            issue_number=issue_number,
            title=task["title"],
            specification=task["specification"],
            feedback=task.get("feedback", ""),
        )

        status = outcome["status"]

        # Non-done statuses are reported as-is. No validation, no commit.
        if status != "done":
            _record(
                task, branch, status,
                summary=outcome.get("summary"),
                test_results=outcome.get("test_results"),
                question=outcome.get("question"),
                error=outcome.get("error"),
                duration_seconds=outcome["duration_seconds"],
            )
            return

        # --- Independent validation of a "done" result ---

        agent_test_results = outcome.get("test_results")
        duration = outcome["duration_seconds"]

        result_file = work_dir / agent.RESULT_FILENAME
        if result_file.exists():
            result_file.unlink()

        try:
            changes = validator.collect_changes(work_dir)
        except Exception as exc:
            _record(
                task, branch, "stuck",
                summary=outcome.get("summary"),
                agent_test_results=agent_test_results,
                error=f"could not inspect changes: {exc}",
                duration_seconds=duration,
            )
            return

        if not changes:
            _record(
                task, branch, "stuck",
                summary=outcome.get("summary"),
                agent_test_results=agent_test_results,
                error="agent reported done but produced no implementation changes",
                duration_seconds=duration,
            )
            return

        flag_reasons = validator.detect_flags(changes)
        flagged = bool(flag_reasons)

        pytest_result = validator.run_pytest(work_dir)
        verified = pytest_result["report"]

        if pytest_result["timed_out"]:
            _record(
                task, branch, "stuck",
                summary=outcome.get("summary"),
                test_results=verified,
                agent_test_results=agent_test_results,
                flagged=flagged,
                flag_reasons=flag_reasons,
                error=f"pytest timed out after {config.TEST_TIMEOUT_SECONDS}s",
                duration_seconds=duration,
                validation="failed",
            )
            return

        if pytest_result["exit_code"] == 5:
            _record(
                task, branch, "stuck",
                summary=outcome.get("summary"),
                test_results=verified,
                agent_test_results=agent_test_results,
                flagged=flagged,
                flag_reasons=flag_reasons,
                error="pytest collected no tests",
                duration_seconds=duration,
                validation="failed",
            )
            return

        if pytest_result["exit_code"] != 0:
            _record(
                task, branch, "stuck",
                summary=outcome.get("summary"),
                test_results=verified,
                agent_test_results=agent_test_results,
                flagged=flagged,
                flag_reasons=flag_reasons,
                error=f"pytest failed (exit code {pytest_result['exit_code']})",
                duration_seconds=duration,
                validation="failed",
            )
            return

        try:
            git_ops.commit_and_push(work_dir, branch, f"#{issue_number}: {task['title']}")
        except Exception as exc:
            _record(
                task, branch, "stuck",
                summary=outcome.get("summary"),
                test_results=verified,
                agent_test_results=agent_test_results,
                flagged=flagged,
                flag_reasons=flag_reasons,
                error=f"commit/push failed: {exc}",
                duration_seconds=duration,
                validation="passed",
            )
            return

        _record(
            task, branch, "done",
            summary=outcome.get("summary"),
            test_results=verified,
            agent_test_results=agent_test_results,
            flagged=flagged,
            flag_reasons=flag_reasons,
            duration_seconds=duration,
            validation="passed",
        )
    finally:
        with _state_lock:
            _busy = False
