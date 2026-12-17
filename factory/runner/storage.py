import json
import threading
from typing import Any

import config

_file_lock = threading.Lock()


def _load() -> list[dict]:
    if not config.RESULTS_FILE.exists():
        return []
    try:
        data = json.loads(config.RESULTS_FILE.read_text())
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _save(data: list[dict]) -> None:
    config.RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.RESULTS_FILE.write_text(json.dumps(data, indent=2))


def get_all() -> list[dict]:
    with _file_lock:
        return _load()


def add(result: dict[str, Any]) -> None:
    with _file_lock:
        data = _load()
        data.append(result)
        _save(data)


def ack(result_id: str) -> bool:
    with _file_lock:
        data = _load()
        remaining = [r for r in data if r.get("result_id") != result_id]
        if len(remaining) == len(data):
            return False
        _save(remaining)
        return True


def has_unacked() -> bool:
    with _file_lock:
        return bool(_load())
