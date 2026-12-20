"""Extra diagnostic documents bundled with "Export Logs".

Three small, self-describing JSON files are added next to the logs:

* ``diagnostics/environment.json`` — app / framework / Python / OS versions,
  process id, configured capture methods and the backend that actually ran;
* ``diagnostics/capture-health.json`` — the passive counters from
  :mod:`src.capture_health` (success / empty / error counts per backend,
  consecutive failures, timings, frame-change ratio);
* ``diagnostics/config-redacted.json`` — the app config and per-task configs
  with sensitive-looking keys, paths, e-mail addresses and URLs replaced by
  placeholders, and long text truncated.

Nothing here talks to the game or changes runtime behaviour; building any
document is best-effort and never prevents the archive from being written.
"""

from __future__ import annotations

import importlib.metadata
import json
import math
import os
import platform
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from src import capture_health

ENVIRONMENT_NAME = "diagnostics/environment.json"
CAPTURE_NAME = "diagnostics/capture-health.json"
CONFIG_NAME = "diagnostics/config-redacted.json"

_MAX_STRING = 300
_MAX_ITEMS = 200
_MAX_DEPTH = 8
_MAX_TASK_FILES = 200

_PATH_RE = re.compile(r"(?i)(?:[a-z]:[\\/]|\\\\)[^\s'\"<>]+")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL_RE = re.compile(r"(?i)\b(?:https?|ftp|wss?)://[^\s'\"<>]+")

# A key is redacted when any word in its name is in this set.  The list is
# deliberately conservative: losing a harmless timing option in the snapshot
# is fine, leaking a token or a path is not.
_SENSITIVE_WORDS = {
    "password", "passwd", "pwd", "passphrase", "pass", "secret", "secrets",
    "token", "tokens", "cookie", "cookies", "session", "sessions", "auth",
    "authorization", "credential", "credentials", "key", "keys", "apikey",
    "apikeys", "cdk", "license", "account", "accounts", "username", "user",
    "users", "userid", "email", "mail", "phone", "mobile", "uid", "openid",
    "unionid", "webhook", "url", "urls", "endpoint", "path", "paths", "folder",
    "folders", "dir", "directory", "file", "files", "launch", "command", "args",
    "address", "host", "server", "proxy",
}


def _timestamp(now: float | None = None) -> str:
    return (
        datetime.fromtimestamp(time.time() if now is None else now)
        .astimezone()
        .isoformat(timespec="seconds")
    )


def _package_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except Exception:
        return "unknown"


def _key_words(key) -> set[str]:
    words = set()
    for part in re.findall(r"[A-Za-z0-9]+", str(key)):
        words.add(part.lower())
        for piece in re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", part).split("_"):
            if piece:
                words.add(piece.lower())
    return words


def _redact_text(text: str) -> str:
    # URLs first: "https://..." would otherwise partly match the drive-letter path pattern.
    text = _URL_RE.sub("<url>", text)
    text = _PATH_RE.sub("<path>", text)
    text = _EMAIL_RE.sub("<email>", text)
    if len(text) > _MAX_STRING:
        text = text[: _MAX_STRING - 1] + "…"
    return text


def redact_config_value(value, depth: int = 0):
    """Return a JSON-safe, redacted copy of a config value."""

    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, str):
        return _redact_text(value)
    if depth >= _MAX_DEPTH:
        return f"<{type(value).__name__}>"
    if isinstance(value, (list, tuple)):
        items = [redact_config_value(item, depth + 1) for item in value[:_MAX_ITEMS]]
        if len(value) > _MAX_ITEMS:
            items.append(f"…(+{len(value) - _MAX_ITEMS})")
        return items
    if isinstance(value, dict):
        result = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= _MAX_ITEMS:
                result["…"] = f"+{len(value) - _MAX_ITEMS} keys"
                break
            name = str(key)
            if _key_words(name) & _SENSITIVE_WORDS:
                result[name] = "<redacted>"
            else:
                result[name] = redact_config_value(item, depth + 1)
        return result
    return f"<{type(value).__name__}>"


def environment_snapshot(now: float | None = None) -> dict:
    """Runtime environment without paths, user/host names or OCR content."""

    configured = []
    app_version = "unknown"
    try:
        from src.config import config as app_config

        app_version = str(app_config.get("version") or "unknown")
        windows = app_config.get("windows") or {}
        methods = windows.get("capture_method") if isinstance(windows, dict) else None
        if isinstance(methods, (list, tuple)):
            configured = [str(method) for method in methods]
        elif methods:
            configured = [str(methods)]
    except Exception:
        pass
    active = capture_health.snapshot().get("active_backend")
    return {
        "captured_at": _timestamp(now),
        "app": {"name": "ok-spa", "version": app_version},
        "framework": {"name": "ok-script", "version": _package_version("ok-script")},
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "frozen": bool(getattr(sys, "frozen", False)),
        },
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "process": {"pid": os.getpid()},
        "capture": {"configured": configured, "active_backend": active},
    }


def redacted_config_snapshot(*, config_dir=None, now: float | None = None) -> dict:
    """App config plus per-task config files, redacted before serialisation."""

    from src.config import config as app_config

    snapshot = {
        "captured_at": _timestamp(now),
        "note": (
            "Sensitive-looking keys, paths, e-mail addresses and URLs are "
            "replaced; long text is truncated."
        ),
        "app": redact_config_value(dict(app_config)),
    }
    directory = (
        Path(config_dir)
        if config_dir is not None
        else Path(str(app_config.get("config_folder") or "configs"))
    )
    task_configs = {}
    try:
        if directory.is_dir():
            for path in sorted(directory.glob("*.json"))[:_MAX_TASK_FILES]:
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    task_configs[path.name] = {"__unreadable__": True}
                    continue
                task_configs[path.name] = redact_config_value(raw)
    except OSError:
        pass
    snapshot["task_configs"] = task_configs
    return snapshot


def diagnostic_documents(*, config_dir=None, now: float | None = None) -> list[tuple[str, bytes]]:
    """Return ``(archive_name, json_bytes)`` pairs; never raises."""

    builders = (
        (ENVIRONMENT_NAME, lambda: environment_snapshot(now)),
        (CAPTURE_NAME, capture_health.snapshot),
        (CONFIG_NAME, lambda: redacted_config_snapshot(config_dir=config_dir, now=now)),
    )
    documents = []
    for name, builder in builders:
        try:
            payload = builder()
        except Exception as exc:
            payload = {"captured_at": _timestamp(now), "error": f"unavailable ({type(exc).__name__})"}
        data = (json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n").encode("utf-8")
        documents.append((name, data))
    return documents
