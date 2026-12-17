"""Durable action journal shared by unattended claim clicks.

A pending record is written (atomic replace + fsync) before a click and removed
only after the screen proves the expected result.  Any crash, timeout, ambiguous
reading or unexpected screen leaves the record in place so the next run refuses
to send more input until a human checks the game and deletes the file.
"""
import json
import os
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path


def _plain(value):
    """JSON-friendly copy: dataclasses become dicts, everything else is kept."""
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    return value


class ActionJournal:
    def __init__(self, path):
        self.path = Path(path)

    @staticmethod
    def _now():
        return datetime.now().astimezone().isoformat(timespec="seconds")

    def load(self):
        """Return state; unreadable or malformed state counts as a closed gate."""
        blank = {"version": 1, "pending": None, "last_verified": None}
        if not self.path.exists():
            return blank
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {**blank, "pending": {"invalid": True}}
        if not isinstance(data, dict):
            return {**blank, "pending": {"invalid": True}}
        pending = data.get("pending")
        if pending is not None and not isinstance(pending, dict):
            pending = {"invalid": True}
        return {"version": 1, "pending": pending, "last_verified": data.get("last_verified")}

    def pending(self):
        return self.load().get("pending")

    def _write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.path)

    def arm(self, kind, before=None, **detail):
        """Close the gate before a click; raises if the state cannot be stored."""
        data = self.load()
        if data.get("pending"):
            raise RuntimeError("A pending claim submission already exists.")
        data["pending"] = {
            "armed_at": self._now(),
            "kind": kind,
            "before": _plain(before),
            **detail,
        }
        self._write(data)

    def confirm(self, kind, before=None, after=None, note="", **detail):
        """Open the gate and keep a compact last-verified record."""
        data = self.load()
        data["pending"] = None
        data["last_verified"] = {
            "at": self._now(),
            "kind": kind,
            "before": _plain(before),
            "after": _plain(after),
            "note": note,
            **detail,
        }
        self._write(data)

    def annotate(self, note):
        """Keep the gate closed and record why the outcome is uncertain."""
        data = self.load()
        pending = data.get("pending")
        if not isinstance(pending, dict):
            pending = {}
        pending["uncertain"] = note
        pending["checked_at"] = self._now()
        data["pending"] = pending
        self._write(data)
