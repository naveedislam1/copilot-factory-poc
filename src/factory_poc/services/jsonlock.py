"""Read-modify-write of a shared JSON file under an exclusive lock (parallel jobs write the same file)."""

import fcntl
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any


def update(path: Path, change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(path.suffix + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = json.loads(path.read_text()) if path.is_file() else {}
        except ValueError:  # an empty or truncated file counts as no data
            data = {}
        change(data)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True))
        tmp.replace(path)
    return data
