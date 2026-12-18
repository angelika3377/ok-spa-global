"""ok-script adapter for the Coffee Workshop state machine.

The original desktop script (Gloaming02/silverpalace-auto, MIT) drove Win32
capture and input directly.  This adapter supplies the same foreground-only
behaviour through ok-script's task frame/OCR/input APIs; the state machine and
the calibrated 1920x1080 vision code live in ``engine.py`` and ``vision.py``.
"""
from __future__ import annotations

import re
import threading
import time

import cv2

from .engine import CoffeeExit
from src.held_inputs import _raw_release, mark_released, register_pause_listener
from src.runtime_clock import active_monotonic, wait_while_paused

REF_WIDTH = 1920
REF_HEIGHT = 1080
_UID_RE = re.compile(r"(?i)UID\s*[:：]?\s*\d+")


def reference_frame(frame):
    """Return a BGR 1920x1080 frame, or raise CoffeeExit for unusable input."""
    if frame is None:
        raise CoffeeExit("未捕获到游戏画面，已停止")
    # Some ok-script capture paths include the Windows title bar.  The estate
    # reader handles the same observed 1924x1134 shape the same way.
    if getattr(frame, "shape", None) is not None and frame.shape[:2] == (1134, 1924):
        frame = frame[52:1132, ...]
    if getattr(frame, "shape", None) is None or len(frame.shape) < 2:
        raise CoffeeExit("游戏画面格式无效，已停止")
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0 or abs(width / height - 16 / 9) > 0.015:
        raise CoffeeExit("请将游戏客户区设为 16:9（咖啡工坊按 1920×1080 标定），已停止")
    if width == REF_WIDTH and height == REF_HEIGHT:
        return frame
    return cv2.resize(frame, (REF_WIDTH, REF_HEIGHT), interpolation=cv2.INTER_LINEAR)


def redact_uid(message: str) -> str:
    return _UID_RE.sub("UID:****", message)


class CoffeeSession:
    """Foreground-only session backed by a running ``BaseTask``."""

    def __init__(self, task):
        self.task = task
        # Logical holds survive a focus/manual pause.  The pause controller
        # releases the real key at once; after resuming we press it again
        # before the engine's next frame, because the engine still believes
        # its long-lived key (for example the heat control) is down.
        self._hold_lock = threading.RLock()
        self._down_keys = {}
        self._physical_down = set()
        self._pause_unregister = register_pause_listener(task, self._on_pause_release)
        # The engine's original session interface uses no-argument methods.
        # Keep the class's static helpers for callers outside a running task,
        # while a real instance uses task timing that freezes on focus pause.
        self.sleep = self._active_sleep
        self.now = self._active_now

    def _on_pause_release(self):
        """The controller has just released our physical keys via its backend."""
        with self._hold_lock:
            interaction = getattr(getattr(self.task, "executor", None), "interaction", None)
            for name in list(self._physical_down):
                # Also covers a key_down that raced the controller's snapshot.
                try:
                    _raw_release(interaction, "key", self._down_keys.get(name, name))
                except Exception:
                    pass
                mark_released(self.task, "key", self._down_keys.get(name, name))
            self._physical_down.clear()

    def close(self):
        """Stop listening once this run's session is no longer used."""
        unregister = getattr(self, "_pause_unregister", None)
        if unregister is not None:
            unregister()
            self._pause_unregister = None

    def _active_sleep(self, seconds):
        sleep = getattr(self.task, "sleep", None)
        if callable(sleep):
            sleep(max(0.0, float(seconds)))
        else:
            time.sleep(max(0.0, float(seconds)))

    def _active_now(self):
        return active_monotonic(self.task)

    def _ensure_running(self):
        if not wait_while_paused(self.task):
            raise CoffeeExit("任务已停止")
        if self.task.exit_is_set():
            raise CoffeeExit("任务已停止")
        if not self.task._is_foreground():
            raise CoffeeExit("游戏失去焦点或任务已暂停，已停止")
        self._restore_physical()

    def _restore_physical(self):
        """Re-press logical holds which a pause released on our behalf."""
        with self._hold_lock:
            for normalized, name in list(self._down_keys.items()):
                if normalized not in self._physical_down:
                    self.task.send_key_down(name)
                    self._physical_down.add(normalized)

    def screen(self):
        self._ensure_running()
        frame = self.task.next_frame()
        if frame is None:
            if self.task.exit_is_set():
                raise CoffeeExit("任务已停止")
            raise CoffeeExit("未捕获到游戏画面，已停止")
        return reference_frame(frame)

    def click(self, x, y):
        self._ensure_running()
        # The reference holds the button for 0.045 s and sleeps 0.08 s after
        # releasing it.  Coordinates are in the calibrated 1920x1080 frame.
        self.task.click_relative(
            x / REF_WIDTH,
            y / REF_HEIGHT,
            down_time=0.045,
            after_sleep=0.08,
        )
        self._ensure_running()

    def park_cursor(self):
        """Best-effort move to the reference's neutral (70%, 78%) position."""
        try:
            self._ensure_running()
            self.task.move_relative(0.70, 0.78)
        except CoffeeExit:
            raise
        except Exception:
            # Parking the cursor is cosmetic for tile selection; the click has
            # already happened and the engine still performs the 0.115 s wait.
            pass

    def key_down(self, name):
        self._ensure_running()
        with self._hold_lock:
            self.task.send_key_down(name)
            normalized = str(name).strip().lower()
            self._down_keys[normalized] = name
            self._physical_down.add(normalized)

    def key_up(self, name):
        with self._hold_lock:
            normalized = str(name).strip().lower()
            try:
                self.task.send_key_up(name)
            finally:
                self._down_keys.pop(normalized, None)
                self._physical_down.discard(normalized)

    def press(self, name):
        self._ensure_running()
        self.task.send_key(name, down_time=0.05, after_sleep=0.08)
        self._ensure_running()

    @staticmethod
    def sleep(seconds):
        time.sleep(max(0.0, float(seconds)))

    @staticmethod
    def now():
        return time.monotonic()

    def log(self, *args):
        self.task.log_info(redact_uid(" ".join(map(str, args))))

    def save(self, frame, tag):
        safe = re.sub(r"[^0-9A-Za-z_-]+", "_", str(tag))[:48] or "state"
        try:
            self.task.screenshot(name=f"coffee_{safe}", frame=frame)
        except Exception:
            pass

    def on_exit(self, message):
        """Called by the engine once with its final user-facing reason."""
        self.task.info_set("Coffee Reason", message)
