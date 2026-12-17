import time

import agent
import git_ops
import storage
import worker


TASK = {"issue_number": 5, "title": "t", "specification": "spec", "feedback": ""}


def _wait_until_idle(timeout: float = 2.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not worker.is_busy():
            return
        time.sleep(0.01)
    raise AssertionError("worker never finished")


def test_done_task_commits_and_records(monkeypatch):
    calls = []
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: calls.append(("checkout", a)))
    monkeypatch.setattr(git_ops, "commit_and_push", lambda *a, **kw: calls.append(("push", a)) or True)
    monkeypatch.setattr(agent, "run_agent", lambda **kw: {
        "status": "done", "summary": "s", "test_results": "t",
        "question": None, "error": None, "duration_seconds": 3,
    })

    assert worker.try_start(TASK) is True
    _wait_until_idle()

    results = storage.get_all()
    assert len(results) == 1
    r = results[0]
    assert r["status"] == "done"
    assert r["branch"] == "issue-5"
    assert r["summary"] == "s"
    assert any(c[0] == "push" for c in calls)


def test_question_result_does_not_commit(monkeypatch):
    pushed = []
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push", lambda *a, **kw: pushed.append(a))
    monkeypatch.setattr(agent, "run_agent", lambda **kw: {
        "status": "question", "summary": None, "test_results": None,
        "question": "which python?", "error": None, "duration_seconds": 1,
    })

    worker.try_start(TASK)
    _wait_until_idle()

    assert pushed == []
    assert storage.get_all()[0]["status"] == "question"


def test_second_task_rejected_while_busy(monkeypatch):
    gate = {"release": False}

    def slow_agent(**kw):
        while not gate["release"]:
            time.sleep(0.01)
        return {"status": "done", "summary": None, "test_results": None,
                "question": None, "error": None, "duration_seconds": 0}

    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push", lambda *a, **kw: True)
    monkeypatch.setattr(agent, "run_agent", slow_agent)

    assert worker.try_start(TASK) is True
    assert worker.try_start(TASK) is False
    gate["release"] = True
    _wait_until_idle()


def test_rejected_while_unacked_result_exists(monkeypatch):
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push", lambda *a, **kw: True)
    monkeypatch.setattr(agent, "run_agent", lambda **kw: {
        "status": "done", "summary": None, "test_results": None,
        "question": None, "error": None, "duration_seconds": 0,
    })

    worker.try_start(TASK)
    _wait_until_idle()

    assert worker.try_start(TASK) is False  # unacked result blocks new task


def test_stuck_when_git_setup_fails(monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("no network")
    monkeypatch.setattr(git_ops, "ensure_checkout", boom)
    monkeypatch.setattr(agent, "run_agent", lambda **kw: None)  # should not be called

    worker.try_start(TASK)
    _wait_until_idle()

    r = storage.get_all()[0]
    assert r["status"] == "stuck"
    assert "git setup failed" in r["error"]
