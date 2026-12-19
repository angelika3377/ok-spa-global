"""Rotating structured diagnostics for task decisions and input/recognition calls.

Unlike ``event_log`` (a sparse connection/lifecycle timeline), this log is meant
to answer "why did the task do nothing on this frame?".  It never stores OCR
text, typed text, screenshots, or absolute paths, and every failure in the
logger is swallowed so diagnostics cannot break a task.
"""

from __future__ import annotations

import json
import math
import re
import threading
import time
from atexit import register as _register_atexit
from datetime import datetime
from logging import INFO, LogRecord
from logging.handlers import RotatingFileHandler
from pathlib import Path


DIAGNOSTIC_FILE = Path("logs/ok-spa-diagnostics.jsonl")
MAX_BYTES = 1024 * 1024
BACKUP_COUNT = 2
_MAX_STRING = 240
_MAX_ITEMS = 12
_PATH_PATTERN = re.compile(r"(?i)(?:[a-z]:[\\/]|\\\\)[^\s'\"<>]+")
_lock = threading.Lock()
_throttle_state: dict[tuple[str, str, str], tuple[float, int]] = {}
_handler: RotatingFileHandler | None = None
_handler_key: tuple[str, int, int] | None = None


def _close_handler_locked() -> None:
    global _handler, _handler_key
    handler, _handler, _handler_key = _handler, None, None
    if handler is not None:
        try:
            handler.close()
        except OSError:
            pass


def close_diagnostic_handler() -> None:
    """Close the cached handler so tests can remove its file on Windows."""
    with _lock:
        _close_handler_locked()


_register_atexit(close_diagnostic_handler)


def _handler_for(path: Path) -> RotatingFileHandler:
    """Return one reusable handler; replace it only when its target changes."""
    global _handler, _handler_key
    key = (str(path), MAX_BYTES, BACKUP_COUNT)
    if _handler is not None and _handler_key == key:
        return _handler
    _close_handler_locked()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        path,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    _handler, _handler_key = handler, key
    return handler


def _plain(value, depth=0):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value, 4) if math.isfinite(value) else str(value)
    if isinstance(value, str):
        text = _PATH_PATTERN.sub("<path>", value)
        return text if len(text) <= _MAX_STRING else text[: _MAX_STRING - 1] + "…"
    if depth >= 3:
        return _plain(str(value), depth + 1)
    if isinstance(value, (list, tuple)):
        items = [_plain(item, depth + 1) for item in value[:_MAX_ITEMS]]
        if len(value) > _MAX_ITEMS:
            items.append(f"...(+{len(value) - _MAX_ITEMS})")
        return items
    if isinstance(value, dict):
        return {
            str(key)[:60]: _plain(item, depth + 1)
            for key, item in list(value.items())[:_MAX_ITEMS]
        }
    return _plain(str(value), depth + 1)


def record_diagnostic(task, event, *, throttle_key=None, interval=0.0, **fields):
    """Append one JSON line, optionally throttling identical event/key pairs.

    ``interval`` is measured with a monotonic clock.  The first event is
    written immediately, then at most one heartbeat per interval; the next
    written line carries the number of suppressed repetitions in ``suppressed``.
    """
    try:
        task_name = task if isinstance(task, str) else type(task).__name__
        bucket = (task_name, str(event), str(throttle_key) if throttle_key is not None else "")
        suppressed = 0
        now = time.monotonic()
        with _lock:
            if interval and interval > 0:
                previous = _throttle_state.get(bucket)
                if previous is not None and now - previous[0] < interval:
                    _throttle_state[bucket] = (previous[0], previous[1] + 1)
                    return False
                if previous is not None:
                    suppressed = previous[1]
                _throttle_state[bucket] = (now, 0)
            else:
                _throttle_state.pop(bucket, None)

        entry = {
            "time": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "task": task_name,
            "event": str(event),
        }
        if suppressed:
            entry["suppressed"] = suppressed
        for name, value in fields.items():
            if name not in {"time", "task", "event", "suppressed"}:
                entry[str(name)] = _plain(value)
        line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))

        with _lock:
            try:
                handler = _handler_for(DIAGNOSTIC_FILE)
                handler.emit(LogRecord("ok-spa-diagnostics", INFO, "", 0, line, (), None))
            except OSError:
                # A locked file or read-only installation must not stop a task.
                return False
        return True
    except Exception:
        return False


def reset_throttle_state():
    """Clear in-memory throttle counters and close the cached handler."""
    with _lock:
        _throttle_state.clear()
        _close_handler_locked()
