from fastapi.testclient import TestClient

import app as app_module
import github_client
import storage
import worker


def _client(monkeypatch, *, busy=False, issue_ok=True, start_accepts=True):
    monkeypatch.setattr(worker, "is_busy", lambda: busy)
    monkeypatch.setattr(worker, "try_start", lambda task: start_accepts)
    monkeypatch.setattr(
        github_client, "verify_issue",
        lambda n: (True, "ok") if issue_ok else (False, "nope"),
    )
    monkeypatch.setattr(app_module, "worker", worker)
    monkeypatch.setattr(app_module, "github_client", github_client)
    return TestClient(app_module.app)


def _task():
    return {
        "issue_number": 2,
        "title": "t",
        "specification": "spec",
        "feedback": "",
    }


def test_health_is_public_and_reports_busy(monkeypatch):
    client = _client(monkeypatch, busy=True)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "busy": True}


def test_tasks_requires_token(monkeypatch):
    client = _client(monkeypatch)
    r = client.post("/tasks", json=_task())
    assert r.status_code == 401


def test_tasks_accepted(monkeypatch):
    client = _client(monkeypatch)
    r = client.post("/tasks", json=_task(), headers={"X-Runner-Token": "test-token"})
    assert r.status_code == 202
    assert r.json()["accepted"] is True


def test_tasks_rejects_invalid_issue(monkeypatch):
    client = _client(monkeypatch, issue_ok=False)
    r = client.post("/tasks", json=_task(), headers={"X-Runner-Token": "test-token"})
    assert r.status_code == 400


def test_tasks_returns_409_when_worker_refuses(monkeypatch):
    client = _client(monkeypatch, start_accepts=False)
    r = client.post("/tasks", json=_task(), headers={"X-Runner-Token": "test-token"})
    assert r.status_code == 409


def test_results_requires_token(monkeypatch):
    client = _client(monkeypatch)
    assert client.get("/results").status_code == 401


def test_results_returns_stored(monkeypatch):
    client = _client(monkeypatch)
    storage.add({"result_id": "x", "issue_number": 2, "status": "done",
                 "branch": "issue-2", "summary": None, "test_results": None,
                 "question": None, "error": None, "duration_seconds": 0})
    r = client.get("/results", headers={"X-Runner-Token": "test-token"})
    assert r.status_code == 200
    assert [x["result_id"] for x in r.json()] == ["x"]


def test_ack_removes_result(monkeypatch):
    client = _client(monkeypatch)
    storage.add({"result_id": "x", "issue_number": 2, "status": "done",
                 "branch": "issue-2", "summary": None, "test_results": None,
                 "question": None, "error": None, "duration_seconds": 0})
    r = client.post("/results/x/ack", headers={"X-Runner-Token": "test-token"})
    assert r.status_code == 200
    assert storage.get_all() == []


def test_ack_unknown_returns_404(monkeypatch):
    client = _client(monkeypatch)
    r = client.post("/results/missing/ack", headers={"X-Runner-Token": "test-token"})
    assert r.status_code == 404


def test_metrics_requires_token(monkeypatch):
    client = _client(monkeypatch)
    assert client.get("/metrics").status_code == 401


def test_metrics_returns_summary(monkeypatch):
    import metrics
    metrics.record_event(issue_number=1, outcome="done",
                         duration_seconds=5, flagged=False, validation="passed")
    client = _client(monkeypatch)
    r = client.get("/metrics", headers={"X-Runner-Token": "test-token"})
    assert r.status_code == 200
    body = r.json()
    assert body["total_attempts"] == 1
    assert body["successful_executions"] == 1
    assert "note" in body
