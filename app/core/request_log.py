import json
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

LOG_PATH = Path(__file__).resolve().parents[2] / "client_requests.jsonl"
current_request_id = ContextVar("current_request_id", default=None)
_write_lock = Lock()


def save_request_log(record):
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), **record}
    request_id = current_request_id.get()
    if request_id is not None:
        entry["request_id"] = request_id
    with _write_lock, LOG_PATH.open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
