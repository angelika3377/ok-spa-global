"""Passive capture-health counters for ok-spa diagnostics.

Observes every frame request that goes through ``BaseCaptureMethod.get_frame``
and keeps small in-memory aggregates: per-backend attempts / frames / empty
results / errors, consecutive failures, attempt duration, interval between
successful frames, backend switches and how often consecutive sampled frames
look identical.  Nothing here holds frames, changes timeouts, skips frames or
retries captures: a slow or failing backend must keep behaving exactly as
before; it only becomes visible in the exported diagnostics.

Snapshot data never contains image pixels or file paths (error messages are
passed through the diagnostic log's path scrubber).
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque

from src.diagnostic_log import _plain

_WINDOW = 240
_MARKER = "_ok_spa_capture_health_original"


def _percentile(ordered: list[float], fraction: float) -> float | None:
    if not ordered:
        return None
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return round(ordered[index], 2)


def _timing(values) -> dict:
    ordered = sorted(values)
    if not ordered:
        return {"samples": 0, "p50": None, "p95": None, "max": None}
    return {
        "samples": len(ordered),
        "p50": _percentile(ordered, 0.50),
        "p95": _percentile(ordered, 0.95),
        "max": round(ordered[-1], 2),
    }


def _new_backend() -> dict:
    return {
        "attempts": 0,
        "frames": 0,
        "empty": 0,
        "errors": 0,
        "consecutive_failures": 0,
        "last_ok_at": None,
        "last_error_at": None,
        "last_duration_ms": None,
        "last_error": None,
    }


def _frame_signature(frame):
    """A cheap, coarse fingerprint of a frame (every 24th pixel)."""

    try:
        sample = frame[::24, ::24]
        payload = sample.tobytes() if hasattr(sample, "tobytes") else bytes(sample)
        return (getattr(sample, "shape", None), payload)
    except Exception:
        return None


class CaptureHealth:
    """Thread-safe counters; one process-wide instance is used by the wrapper."""

    def __init__(self, window: int = _WINDOW):
        self._window = max(1, int(window))
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._started_at = time.time()
            self._backends: dict[str, dict] = {}
            self._active_backend: str | None = None
            self._switches = 0
            self._attempt_ms = deque(maxlen=self._window)
            self._interval_ms = deque(maxlen=self._window)
            self._attempts = 0
            self._frames = 0
            self._empty = 0
            self._errors = 0
            self._consecutive_failures = 0
            self._last_frame_at: float | None = None
            self._previous_signature = None
            self._sampled_frames = 0
            self._comparisons = 0
            self._unchanged = 0

    def record(self, backend: str, *, started: float, frame=None, error=None) -> None:
        now = time.perf_counter()
        duration_ms = max(0.0, (now - started) * 1000.0)
        signature = None
        if error is None and frame is not None:
            signature = _frame_signature(frame)
        wall = time.time()
        with self._lock:
            self._attempts += 1
            self._attempt_ms.append(duration_ms)
            if self._active_backend != backend:
                if self._active_backend is not None:
                    self._switches += 1
                self._active_backend = backend
            stats = self._backends.setdefault(backend, _new_backend())
            stats["attempts"] += 1
            stats["last_duration_ms"] = round(duration_ms, 2)
            if error is not None:
                self._errors += 1
                self._consecutive_failures += 1
                stats["errors"] += 1
                stats["consecutive_failures"] += 1
                stats["last_error_at"] = round(wall, 3)
                stats["last_error"] = {
                    "type": type(error).__name__,
                    "message": _plain(str(error)),
                }
            elif frame is None:
                self._empty += 1
                self._consecutive_failures += 1
                stats["empty"] += 1
                stats["consecutive_failures"] += 1
            else:
                self._frames += 1
                self._consecutive_failures = 0
                stats["frames"] += 1
                stats["consecutive_failures"] = 0
                stats["last_ok_at"] = round(wall, 3)
                if self._last_frame_at is not None:
                    self._interval_ms.append(max(0.0, (now - self._last_frame_at) * 1000.0))
                self._last_frame_at = now
                if signature is not None:
                    self._sampled_frames += 1
                    if self._previous_signature is not None:
                        self._comparisons += 1
                        if signature == self._previous_signature:
                            self._unchanged += 1
                    self._previous_signature = signature
                else:
                    self._previous_signature = None

    def snapshot(self) -> dict:
        with self._lock:
            backends = {}
            for name, stats in self._backends.items():
                entry = dict(stats)
                if entry["last_error"] is not None:
                    entry["last_error"] = dict(entry["last_error"])
                backends[name] = entry
            ratio = (
                round(self._unchanged / self._comparisons, 4)
                if self._comparisons
                else None
            )
            return {
                "since": round(self._started_at, 3),
                "attempts": self._attempts,
                "frames": self._frames,
                "empty": self._empty,
                "errors": self._errors,
                "consecutive_failures": self._consecutive_failures,
                "backend_switches": self._switches,
                "active_backend": self._active_backend,
                "backends": backends,
                "attempt_ms": _timing(self._attempt_ms),
                "frame_interval_ms": _timing(self._interval_ms),
                "frame_change": {
                    "sampled_frames": self._sampled_frames,
                    "comparisons": self._comparisons,
                    "unchanged": self._unchanged,
                    "unchanged_ratio": ratio,
                },
                "note": "Passive counters only: frames are never held, skipped or retried here.",
            }


_health = CaptureHealth()


def reset() -> None:
    """Clear all counters (tests and manual diagnostics reset)."""

    _health.reset()


def snapshot() -> dict:
    return _health.snapshot()


def _backend_name(capture) -> str:
    try:
        getter = getattr(capture, "get_name", None)
        name = getter() if callable(getter) else None
        if name:
            return str(name)
    except Exception:
        pass
    return type(capture).__name__


def install_capture_health(base_class=None) -> bool:
    """Instrument ``BaseCaptureMethod.get_frame`` once; idempotent.

    ``base_class`` can be injected by tests.  Returns ``False`` when ok-script's
    capture base class is unavailable.
    """

    if base_class is None:
        try:
            from ok.device.capture_methods.base import BaseCaptureMethod as base_class
        except ImportError:
            return False
    current = getattr(base_class, "get_frame", None)
    if not callable(current):
        return False
    if getattr(current, _MARKER, None) is not None:
        return True
    original = current

    def get_frame(self, *args, **kwargs):
        started = time.perf_counter()
        backend = _backend_name(self)
        try:
            frame = original(self, *args, **kwargs)
        except BaseException as exc:
            _health.record(backend, started=started, error=exc)
            raise
        _health.record(backend, started=started, frame=frame)
        return frame

    setattr(get_frame, _MARKER, original)
    base_class.get_frame = get_frame
    return True
