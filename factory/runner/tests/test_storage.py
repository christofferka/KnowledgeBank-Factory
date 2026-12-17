import storage


def _result(rid: str, issue: int = 1) -> dict:
    return {
        "result_id": rid,
        "issue_number": issue,
        "status": "done",
        "branch": f"issue-{issue}",
        "summary": "s",
        "test_results": "t",
        "question": None,
        "error": None,
        "duration_seconds": 1,
    }


def test_add_and_get():
    storage.add(_result("a"))
    storage.add(_result("b"))
    all_ = storage.get_all()
    assert [r["result_id"] for r in all_] == ["a", "b"]


def test_ack_removes_only_matching_result():
    storage.add(_result("a"))
    storage.add(_result("b"))
    assert storage.ack("a") is True
    assert [r["result_id"] for r in storage.get_all()] == ["b"]


def test_ack_unknown_returns_false():
    assert storage.ack("missing") is False


def test_has_unacked_reflects_state():
    assert storage.has_unacked() is False
    storage.add(_result("a"))
    assert storage.has_unacked() is True
    storage.ack("a")
    assert storage.has_unacked() is False
