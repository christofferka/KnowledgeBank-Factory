import time

import agent
import git_ops
import storage
import validator
import worker


TASK = {"issue_number": 5, "title": "t", "specification": "spec", "feedback": ""}


def _wait_until_idle(timeout: float = 2.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not worker.is_busy():
            return
        time.sleep(0.01)
    raise AssertionError("worker never finished")


def _done_agent(test_results="agent-reported-ok"):
    return lambda **kw: {
        "status": "done",
        "summary": "s",
        "test_results": test_results,
        "question": None, "error": None,
        "duration_seconds": 3,
    }


def _patch_validation(monkeypatch, *, changes=None, flags=None,
                      exit_code=0, timed_out=False):
    monkeypatch.setattr(validator, "collect_changes",
                        lambda *a, **kw: changes if changes is not None
                        else [("A", "knowledgebank/articles.py")])
    monkeypatch.setattr(validator, "detect_flags", lambda *a, **kw: flags or [])
    monkeypatch.setattr(validator, "run_pytest", lambda *a, **kw: {
        "exit_code": exit_code, "stdout": "", "stderr": "",
        "duration_seconds": 1, "timed_out": timed_out,
        "report": f"RUNNER-VERIFIED pytest\nexit_code: {exit_code}",
    })


def test_done_task_validates_commits_and_records(monkeypatch):
    pushed = []
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push",
                        lambda *a, **kw: pushed.append(a) or True)
    monkeypatch.setattr(agent, "run_agent", _done_agent())
    _patch_validation(monkeypatch)

    worker.try_start(TASK)
    _wait_until_idle()

    r = storage.get_all()[0]
    assert r["status"] == "done"
    assert r["branch"] == "issue-5"
    assert "RUNNER-VERIFIED" in r["test_results"]
    assert r["agent_test_results"] == "agent-reported-ok"
    assert r["flagged"] is False
    assert r["flag_reasons"] == []
    assert pushed  # commit+push happened


def test_done_without_changes_is_stuck_no_push(monkeypatch):
    pushed = []
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push",
                        lambda *a, **kw: pushed.append(a) or True)
    monkeypatch.setattr(agent, "run_agent", _done_agent())
    _patch_validation(monkeypatch, changes=[])

    worker.try_start(TASK)
    _wait_until_idle()

    assert pushed == []
    r = storage.get_all()[0]
    assert r["status"] == "stuck"
    assert "no implementation changes" in r["error"]


def test_done_with_failing_tests_is_stuck_no_push(monkeypatch):
    pushed = []
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push",
                        lambda *a, **kw: pushed.append(a) or True)
    monkeypatch.setattr(agent, "run_agent", _done_agent())
    _patch_validation(monkeypatch, exit_code=1)

    worker.try_start(TASK)
    _wait_until_idle()

    assert pushed == []
    r = storage.get_all()[0]
    assert r["status"] == "stuck"
    assert "pytest failed" in r["error"]
    assert "RUNNER-VERIFIED" in r["test_results"]


def test_done_with_pytest_timeout_is_stuck(monkeypatch):
    pushed = []
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push",
                        lambda *a, **kw: pushed.append(a) or True)
    monkeypatch.setattr(agent, "run_agent", _done_agent())
    _patch_validation(monkeypatch, exit_code=-1, timed_out=True)

    worker.try_start(TASK)
    _wait_until_idle()

    assert pushed == []
    r = storage.get_all()[0]
    assert r["status"] == "stuck"
    assert "timed out" in r["error"]


def test_done_with_pytest_no_tests_collected_is_stuck(monkeypatch):
    pushed = []
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push",
                        lambda *a, **kw: pushed.append(a) or True)
    monkeypatch.setattr(agent, "run_agent", _done_agent())
    _patch_validation(monkeypatch, exit_code=5)

    worker.try_start(TASK)
    _wait_until_idle()

    assert pushed == []
    r = storage.get_all()[0]
    assert r["status"] == "stuck"
    assert "no tests" in r["error"]


def test_flagged_done_still_commits_but_marks_result(monkeypatch):
    pushed = []
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push",
                        lambda *a, **kw: pushed.append(a) or True)
    monkeypatch.setattr(agent, "run_agent", _done_agent())
    _patch_validation(
        monkeypatch,
        changes=[("A", "knowledgebank/x.py"), ("M", "knowledgebank/tests/test_app.py")],
        flags=["existing test M: knowledgebank/tests/test_app.py"],
    )

    worker.try_start(TASK)
    _wait_until_idle()

    r = storage.get_all()[0]
    assert r["status"] == "done"
    assert r["flagged"] is True
    assert r["flag_reasons"] == ["existing test M: knowledgebank/tests/test_app.py"]
    assert pushed  # flagging does not block commit when validation passes


def test_question_result_does_not_validate_or_commit(monkeypatch):
    called = {"collect": False, "pytest": False, "push": False}

    def _mark(name):
        def inner(*a, **kw):
            called[name] = True
        return inner

    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push",
                        lambda *a, **kw: called.update(push=True) or True)
    monkeypatch.setattr(validator, "collect_changes",
                        lambda *a, **kw: called.update(collect=True) or [])
    monkeypatch.setattr(validator, "run_pytest",
                        lambda *a, **kw: called.update(pytest=True) or {})
    monkeypatch.setattr(agent, "run_agent", lambda **kw: {
        "status": "question", "summary": None, "test_results": None,
        "question": "which python?", "error": None, "duration_seconds": 1,
    })

    worker.try_start(TASK)
    _wait_until_idle()

    assert called == {"collect": False, "pytest": False, "push": False}
    assert storage.get_all()[0]["status"] == "question"


def test_rejected_while_unacked_result_exists(monkeypatch):
    monkeypatch.setattr(git_ops, "ensure_checkout", lambda *a, **kw: None)
    monkeypatch.setattr(git_ops, "commit_and_push", lambda *a, **kw: True)
    monkeypatch.setattr(agent, "run_agent", _done_agent())
    _patch_validation(monkeypatch)

    worker.try_start(TASK)
    _wait_until_idle()

    assert worker.try_start(TASK) is False


def test_stuck_when_git_setup_fails(monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("no network")
    monkeypatch.setattr(git_ops, "ensure_checkout", boom)
    monkeypatch.setattr(agent, "run_agent", lambda **kw: None)

    worker.try_start(TASK)
    _wait_until_idle()

    r = storage.get_all()[0]
    assert r["status"] == "stuck"
    assert "git setup failed" in r["error"]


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
    _patch_validation(monkeypatch)

    assert worker.try_start(TASK) is True
    assert worker.try_start(TASK) is False
    gate["release"] = True
    _wait_until_idle()
