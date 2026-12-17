import threading
import uuid

import agent
import config
import git_ops
import storage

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
    })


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

        if status == "done":
            result_file = work_dir / agent.RESULT_FILENAME
            if result_file.exists():
                result_file.unlink()
            try:
                git_ops.commit_and_push(work_dir, branch, f"#{issue_number}: {task['title']}")
            except Exception as exc:
                _record(
                    task, branch, "stuck",
                    summary=outcome.get("summary"),
                    test_results=outcome.get("test_results"),
                    error=f"commit/push failed: {exc}",
                    duration_seconds=outcome["duration_seconds"],
                )
                return

        _record(
            task, branch, status,
            summary=outcome.get("summary"),
            test_results=outcome.get("test_results"),
            question=outcome.get("question"),
            error=outcome.get("error"),
            duration_seconds=outcome["duration_seconds"],
        )
    finally:
        with _state_lock:
            _busy = False
