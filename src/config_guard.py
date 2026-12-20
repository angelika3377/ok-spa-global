"""Crash-safe JSON config I/O for ok-script.

The framework's JSON helpers open the target file with ``"w"`` and turn any
decode error into ``None``.  A crash in the middle of a save therefore leaves
a truncated file, and the next ``Config`` load silently replaces that file with
defaults.  This module keeps the same call contract but:

* writes to a temporary file in the same folder, flushes it, then atomically
  replaces the target (the previous content survives a failed save);
* copies a corrupt file aside before reporting it as unreadable, so the user
  can recover or inspect the original instead of losing it to the default
  reset that ``Config.__init__`` performs next.

Only the two framework helpers are wrapped; callers keep their existing API.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

logger = logging.getLogger(__name__)

_MARKER = "_ok_spa_config_guard_original"
BACKUP_TAG = ".corrupt-"


def _backup_path(path: Path, now: float | None = None) -> Path:
    stamp = time.strftime(
        "%Y%m%d-%H%M%S", time.localtime(time.time() if now is None else now)
    )
    candidate = path.with_name(f"{path.stem}{BACKUP_TAG}{stamp}{path.suffix}")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(
            f"{path.stem}{BACKUP_TAG}{stamp}-{counter}{path.suffix}"
        )
        counter += 1
    return candidate


def backup_corrupt_json(file_path, *, now: float | None = None) -> Path | None:
    """Copy an unreadable config next to itself; return the copy or ``None``.

    The original path is left untouched (the framework decides whether to
    reset it).  Backup failures never raise: diagnostics must not make a bad
    config worse.
    """

    path = Path(file_path)
    try:
        if not path.is_file():
            return None
        backup = _backup_path(path, now)
        shutil.copy2(path, backup)
        return backup
    except OSError:
        logger.warning("could not back up corrupt config %s", path, exc_info=True)
        return None


def atomic_write_json(file_path, data, *, indent: int = 4) -> bool:
    """Write ``data`` as UTF-8 JSON via a same-folder temp file and replace."""

    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            json.dump(data, file, indent=indent, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, path)
        return True
    except BaseException:
        try:
            temp_path.unlink()
        except OSError:
            pass
        raise


def read_json_file_safely(file_path) -> dict | None:
    """Read JSON like ``ok.util.file.read_json_file``, preserving corrupt files."""

    path = Path(file_path)
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except (json.JSONDecodeError, UnicodeDecodeError):
        backup = backup_corrupt_json(path)
        if backup is not None:
            logger.warning("unreadable JSON config %s backed up to %s", path, backup)
        return None


def install_config_guard(modules=None) -> bool:
    """Route the framework's JSON config helpers through this module.

    ``modules`` maps module names to module objects (for tests).  When omitted
    the live ``ok.util.file`` is patched and every already-loaded ``ok.*``
    module that imported the helpers by value (notably ``ok.util.config``) is
    redirected as well.  Returns ``False`` if the helpers are unavailable.
    """

    if modules is None:
        try:
            import ok.util.file as file_module
        except ImportError:
            return False
        candidates = list(sys.modules.values())
    else:
        file_module = modules.get("ok.util.file")
        if file_module is None:
            return False
        candidates = list(modules.values())

    current_read = getattr(file_module, "read_json_file", None)
    current_write = getattr(file_module, "write_json_file", None)
    if not callable(current_read) or not callable(current_write):
        return False
    original_read = getattr(current_read, _MARKER, None)
    if original_read is None:
        original_read = current_read

        def safe_read(file_path, _original=original_read):
            return read_json_file_safely(file_path)

        setattr(safe_read, _MARKER, original_read)
        file_module.read_json_file = safe_read
    else:
        safe_read = current_read

    current_write = file_module.write_json_file
    original_write = getattr(current_write, _MARKER, None)
    if original_write is None:
        original_write = current_write

        def safe_write(file_path, data, _original=original_write):
            return atomic_write_json(file_path, data)

        setattr(safe_write, _MARKER, original_write)
        file_module.write_json_file = safe_write
    else:
        safe_write = current_write

    for module in candidates:
        if module is None or module is file_module:
            continue
        name = getattr(module, "__name__", "")
        if name != "ok" and not name.startswith("ok."):
            continue
        namespace = getattr(module, "__dict__", None)
        if not isinstance(namespace, dict):
            continue
        for attribute, value in list(namespace.items()):
            if value is original_read:
                setattr(module, attribute, safe_read)
            elif value is original_write:
                setattr(module, attribute, safe_write)
    return True
