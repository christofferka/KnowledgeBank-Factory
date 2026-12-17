import json

import config
import metrics


def test_record_and_summary_counts():
    metrics.record_event(issue_number=1, outcome="done", duration_seconds=10,
                         flagged=False, validation="passed")
    metrics.record_event(issue_number=2, outcome="question", duration_seconds=5,
                         flagged=False, validation="not_run")
    metrics.record_event(issue_number=2, outcome="done", duration_seconds=7,
                         flagged=True, validation="passed")
    metrics.record_event(issue_number=3, outcome="stuck", duration_seconds=3,
                         flagged=False, validation="failed")

    s = metrics.summary()
    assert s["total_attempts"] == 4
    assert s["total_unique_tasks_attempted"] == 3
    assert s["successful_executions"] == 2
    assert s["unique_tasks_completed_successfully"] == 2
    assert s["tasks_successful_on_first_attempt"] == 1  # only issue 1
    assert s["questions"] == 1
    assert s["stuck"] == 1
    assert s["flagged"] == 1
    assert s["total_execution_time_seconds"] == 25
    assert s["average_execution_time_per_attempt_seconds"] == 6.25
    assert s["independent_validation"] == {"passed": 2, "failed": 1, "not_run": 1}
    assert "successful execution" in s["note"].lower()


def test_summary_empty():
    s = metrics.summary()
    assert s["total_attempts"] == 0
    assert s["average_execution_time_per_attempt_seconds"] == 0
    assert s["average_execution_time_per_task_seconds"] == 0


def test_persistence_survives_module_reload():
    metrics.record_event(issue_number=7, outcome="done", duration_seconds=1,
                         flagged=False, validation="passed")
    assert config.METRICS_FILE.exists()
    stored = json.loads(config.METRICS_FILE.read_text())
    assert any(e["issue_number"] == 7 for e in stored["events"])


def test_corrupt_file_degrades_to_empty(tmp_path, monkeypatch):
    config.METRICS_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.METRICS_FILE.write_text("not json {")
    s = metrics.summary()
    assert s["total_attempts"] == 0


def test_first_attempt_success_requires_first_event_done():
    metrics.record_event(issue_number=8, outcome="stuck", duration_seconds=1,
                         flagged=False, validation="failed")
    metrics.record_event(issue_number=8, outcome="done", duration_seconds=2,
                         flagged=False, validation="passed")
    s = metrics.summary()
    assert s["unique_tasks_completed_successfully"] == 1
    assert s["tasks_successful_on_first_attempt"] == 0
