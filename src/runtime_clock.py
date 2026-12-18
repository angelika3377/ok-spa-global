"""A pause-aware monotonic clock shared with foreground tasks.

ok-script's own ``sleep`` resumes with its deadline shortened while a task is
paused.  That is useful for interactive jobs, but a focus pause must not turn
a still-valid screenshot timeout into an immediate failure.  The helpers here
make only the project's long-running task timing pause-aware; framework jobs
that explicitly ignore pause are left alone.
"""
from __future__ import annotations

import threading
import time
from types import MethodType


class ActiveClock:
    """Wall monotonic time minus the intervals spent paused."""

    def __init__(self, monotonic=None):
        # Resolve the default on each read so tests that patch time.monotonic
        # remain authoritative even after the GUI has installed an ActiveClock.
        self._monotonic = monotonic
        self._lock = threading.RLock()
        self._paused = False
        self._paused_at = 0.0
        self._paused_total = 0.0

    @property
    def paused(self):
        with self._lock:
            return self._paused

    def now(self):
        raw = float((self._monotonic or time.monotonic)())
        with self._lock:
            if self._paused:
                raw = self._paused_at
            return raw - self._paused_total

    __call__ = now

    def pause(self):
        with self._lock:
            if self._paused:
                return False
            self._paused_at = float((self._monotonic or time.monotonic)())
            self._paused = True
            return True

    def resume(self):
        with self._lock:
            if not self._paused:
                return False
            current = float((self._monotonic or time.monotonic)())
            self._paused_total += max(0.0, current - self._paused_at)
            self._paused = False
            return True

    def sync(self, paused):
        return self.pause() if paused else self.resume()


def clock_of(subject):
    """Return the project clock attached to a task/executor, if any."""
    if subject is None:
        return None
    executor = getattr(subject, "executor", None)
    clock = getattr(executor, "_automation_clock", None)
    if clock is None:
        clock = getattr(subject, "_automation_clock", None)
    return clock if isinstance(clock, ActiveClock) else None


def active_monotonic(subject):
    """Monotonic time that stays frozen while a foreground task is paused."""
    clock = clock_of(subject)
    return clock.now() if clock is not None else time.monotonic()


def timing_paused(task=None, executor=None):
    """Whether this task/executor is not consuming active timers right now.

    A global pause sets ``executor.paused``.  Pausing one onetime task through
    ``BaseTask.pause`` only sets ``task.paused``, so both forms must freeze
    gameplay deadlines.  Either way, unpausing is the only way they advance.
    """
    if executor is None:
        executor = getattr(task, "executor", None)
    if executor is None:
        return getattr(task, "paused", False) is True
    if getattr(executor, "paused", False) is True:
        return True
    current = getattr(executor, "current_task", None)
    return getattr(current, "paused", False) is True


def wait_while_paused(task, poll=0.1):
    """Block a foreground runner while its executor is paused.

    Runner guards historically reported a paused executor as "not foreground".
    Waiting here preserves the in-progress task across a focus pause instead
    of converting it into a terminal task failure.  ``task.sleep`` still
    observes task disable/exit while it is waiting.
    """
    sleep = getattr(task, "sleep", None)
    while timing_paused(task):
        if getattr(task, "exit_is_set", lambda: False)():
            return False
        if callable(sleep):
            sleep(poll)
        else:
            time.sleep(poll)
    return True


def install_executor_clock(executor, clock):
    """Attach ``clock`` and make task.sleep/next_frame keep their active time."""
    if executor is None:
        return False
    if getattr(executor, "_automation_clock", None) is not None:
        # A second Globals in tests must not wrap the same executor twice.
        old = executor._automation_clock
        if isinstance(old, ActiveClock):
            clock = old
    try:
        executor._automation_clock = clock
        if getattr(executor, "_automation_clock_hooks", False):
            clock.sync(timing_paused(executor=executor))
            return True
        original_sleep = executor.sleep
        original_next_frame = executor.next_frame
        if not callable(original_sleep) or not callable(original_next_frame):
            return False
        exit_event = getattr(executor, "exit_event", None)
        if exit_event is None:
            return False
    except (AttributeError, TypeError):
        return False

    def active_sleep(self, timeout):
        if timeout <= 0 or getattr(self, "debug_mode", False):
            return original_sleep(timeout)
        remaining = float(timeout)
        while remaining > 0:
            if self.exit_event.is_set():
                return original_sleep(remaining)
            started = clock.now()
            original_sleep(remaining)
            consumed = max(0.0, clock.now() - started)
            remaining -= consumed
            if remaining <= 1e-4:
                return None
            if self.exit_event.is_set():
                return None
            if self.blocked_by_pause() or getattr(self, "debug_mode", False):
                # The framework deadline may have expired during the pause;
                # retry on the next iteration with only unconsumed active time.
                continue
            # A task sleep_check or a manual sleep wake-up returned early.
            # Keep sleeping for the remaining active interval.
        return None

    def active_next_frame(self, time_out=6):
        if time_out is None or getattr(self, "debug_mode", False):
            return original_next_frame(time_out)
        remaining = float(time_out)
        while True:
            if self.exit_event.is_set():
                return original_next_frame(0)
            started = clock.now()
            frame = original_next_frame(remaining)
            if frame is not None:
                return frame
            remaining -= max(0.0, clock.now() - started)
            if remaining <= 1e-4 or self.exit_event.is_set():
                return None

    try:
        executor.sleep = MethodType(active_sleep, executor)
        executor.next_frame = MethodType(active_next_frame, executor)
        executor._automation_clock_hooks = True
        clock.sync(timing_paused(executor=executor))
        return True
    except (AttributeError, TypeError):
        return False
