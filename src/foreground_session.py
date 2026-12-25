"""Shared lifecycle for foreground-only ok-script feature sessions.

Card-game and coffee sessions differ in their calibrated vision code, click
timing and exit type, but their stop/pause/focus checks, frame acquisition,
input wrappers, timing, redaction and screenshot handling are the same.  The
feature adapters supply those few differences through class attributes and
hooks instead of copying the lifecycle.
"""
from __future__ import annotations

import re
import time

from src.frame_geometry import REF_HEIGHT, REF_WIDTH
from src.input_timing import KEY_HOLD_SECONDS
from src.runtime_clock import active_monotonic, wait_while_paused
from src.task_control import is_task_cancel, task_is_disabled

_UID_RE = re.compile(r"(?i)UID\s*[:：]?\s*\d+")


def redact_uid(message: str) -> str:
    return _UID_RE.sub("UID:****", message)


class ForegroundSession:
    """Foreground-only session backed by a running ``BaseTask``.

    Subclasses must set :attr:`EXIT_ERROR`, implement :meth:`_normalize_frame`
    and may override the message/click/screenshot attributes or hooks.
    """

    EXIT_ERROR = RuntimeError
    STOPPED_MESSAGE = "任务已停止"
    NOT_FOREGROUND_MESSAGE = "游戏不在前台"
    CLICK_DOWN_TIME = 0.05
    CLICK_AFTER_SLEEP = 0.08
    # Same reason as TaskRewardsSession.KEY_HOLD_SECONDS: ok's 20 ms default
    # is shorter than a frame of the game's render loop.
    KEY_DOWN_TIME = KEY_HOLD_SECONDS
    SCREENSHOT_PREFIX = "session"

    def __init__(self, task):
        self.task = task

    def _fail(self, message: str):
        raise self.EXIT_ERROR(message)

    def _on_foreground_ready(self):
        """Hook for feature state to restore after the focus checks pass."""

    def _ensure_running(self):
        if task_is_disabled(self.task):
            self._fail(self.STOPPED_MESSAGE)
        if not wait_while_paused(self.task):
            self._fail(self.STOPPED_MESSAGE)
        if self.task.exit_is_set():
            self._fail(self.STOPPED_MESSAGE)
        if not self.task._is_foreground():
            self._fail(self.NOT_FOREGROUND_MESSAGE)
        self._on_foreground_ready()

    def _normalize_frame(self, frame):
        raise NotImplementedError

    def screen(self):
        self._ensure_running()
        frame = self.task.next_frame()
        if frame is None:
            if self.task.exit_is_set():
                self._fail(self.STOPPED_MESSAGE)
            self._fail("未捕获到游戏画面，已停止")
        return self._normalize_frame(frame)

    def click(self, x, y, delay=None):
        self._ensure_running()
        self.task.click_relative(
            x / REF_WIDTH,
            y / REF_HEIGHT,
            down_time=self.CLICK_DOWN_TIME,
            after_sleep=self.CLICK_AFTER_SLEEP,
        )
        self._ensure_running()
        if delay is not None:
            self.sleep(max(0.0, float(delay)))

    def press(self, name):
        self._ensure_running()
        self.task.send_key(name, down_time=self.KEY_DOWN_TIME, after_sleep=0.08)
        self._ensure_running()

    def _active_sleep(self, seconds):
        sleep = getattr(self.task, "sleep", None)
        if callable(sleep):
            sleep(max(0.0, float(seconds)))
        else:
            time.sleep(max(0.0, float(seconds)))

    def _active_now(self):
        return active_monotonic(self.task)

    def sleep(self, seconds):
        self._active_sleep(seconds)

    def now(self):
        return self._active_now()

    def log(self, *args):
        self.task.log_info(redact_uid(" ".join(map(str, args))))

    def save(self, frame, tag):
        """Best-effort diagnostic screenshot; failure never stops gameplay."""
        safe = re.sub(r"[^0-9A-Za-z_-]+", "_", str(tag))[:48] or "state"
        try:
            self.task.screenshot(
                name=f"{self.SCREENSHOT_PREFIX}_{safe}",
                frame=frame,
            )
        except Exception as exc:
            if is_task_cancel(exc):
                raise
            pass
