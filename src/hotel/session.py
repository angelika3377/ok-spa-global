"""Foreground-only connection between the hotel/coffee runners and one ok-script task."""
from __future__ import annotations

import time

import cv2
import numpy as np

from src.daily_rewards import RewardsError, TaskRewardsSession
from src.foreground_session import ForegroundSession, redact_uid
from src.frame_geometry import FrameGeometryError, client_area, resize_reference
from src.input_timing import KEY_HOLD_SECONDS

_TURN_CHUNK = 30      # Mouse counts per step: a smooth turn instead of one jump.
_FOCUS_WAIT = 20.0    # The focus pause normally takes over within a moment.
_USER_WAIT = 60.0


class HotelExit(Exception):
    """A user-facing stop; nothing more is sent to the game."""


def cursor_visible():
    """Whether Windows shows a cursor: menus do, the 3D world does not."""
    try:
        import win32gui
        return bool(win32gui.GetCursorInfo()[0] & 1)
    except Exception:
        return False


def ocr_rows(task, crop):
    """ok-script OCR of one crop as plain rows for :class:`HotelVision`."""
    boxes = task.ocr(frame=np.ascontiguousarray(crop), threshold=.55,
                     log=False, screenshot=False) or ()
    return [(box.name or "", getattr(box, "confidence", 1.0), box.x, box.y,
             box.x + box.width, box.y + box.height) for box in boxes]


class GlobalSession(ForegroundSession):
    """Guarded input for the English-client runners.

    Unlike the older sessions a lost focus does not end the run: it waits for
    the game to return, and every input first asks the task's input guard.
    """

    STOPPED_MESSAGE = "The task was stopped."
    NOT_FOREGROUND_MESSAGE = "The game window did not return to the front."
    FRAME_SIZE = (1920, 1080)

    def _normalize_frame(self, frame):
        try:
            client = client_area(frame)
        except FrameGeometryError:
            self._fail("Set the game window to 16:9; stopped without input.")
        return np.ascontiguousarray(
            resize_reference(client, self.FRAME_SIZE, interpolation=cv2.INTER_AREA)[:, :, :3])

    def _ensure_running(self):
        since = self.now()
        while True:
            try:
                return super()._ensure_running()
            except self.EXIT_ERROR as exc:
                if str(exc) != self.NOT_FOREGROUND_MESSAGE or self.now() - since > _FOCUS_WAIT:
                    raise
            self.sleep(.3)

    def screen(self):
        # next_frame() may return None once when a focus pause used up its limit.
        for _ in range(3):
            self._ensure_running()
            frame = self.task.next_frame()
            if frame is not None:
                return self._normalize_frame(frame)
        self._fail("No game picture was captured.")

    def _ready(self):
        """Before every input: running, in front, and the player holds no button."""
        since = self.now()
        while True:
            self._ensure_running()
            decision = self.task._input_guard_check()
            if decision.ok:
                return
            if decision.code not in ("user_busy", "not_foreground") or self.now() - since > _USER_WAIT:
                self._fail(decision.detail or "The input guard refused input.")
            self.sleep(.1)

    def click(self, nx, ny, delay=None):
        """Click at fractions of the client area."""
        self._ready()
        self.task.click_relative(nx, ny, down_time=.06, after_sleep=.08)
        if delay:
            self.sleep(delay)

    def press(self, key):
        self._ready()
        self.task.send_key(key, down_time=KEY_HOLD_SECONDS, after_sleep=.05)

    def hold(self, key, seconds):
        self._ready()
        self.task.send_key(key, down_time=seconds)

    def turn(self, counts):
        """Turn the camera; positive counts look right."""
        self._ready()
        import win32api
        import win32con
        sign = 1 if counts > 0 else -1
        left = abs(counts)
        while left > 0:
            if not self.task._is_foreground():
                return
            step = min(left, _TURN_CHUNK)
            win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, sign * step, 0, 0, 0)
            left -= step
            time.sleep(.01)
        self.sleep(.08)

    def log(self, *args):
        self.task.log_info(redact_uid(" ".join(map(str, args))))

    def status(self, text):
        self.task.info_set("State", redact_uid(str(text)))


class HotelSession(GlobalSession):
    EXIT_ERROR = HotelExit
    SCREENSHOT_PREFIX = "hotel"

    def wheel(self, notches):
        """Wheel without moving the cursor, which would turn the camera."""
        self._ready()
        import win32api
        import win32con
        for _ in range(abs(notches)):
            win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, 120 if notches > 0 else -120, 0)
            time.sleep(.03)
        self.sleep(.12)

    def scroll(self, nx, ny, notches):
        self._ready()
        self.task.scroll_relative(nx, ny, notches)

    def cursor_visible(self):
        return cursor_visible()

    def combat_tasks(self):
        try:
            return TaskRewardsSession(self.task).combat_tasks()
        except RewardsError:
            self._fail("Turn on Auto Battle (and Auto Dodge, Auto Resolve) before starting.")

    def fight(self, tasks, seconds):
        """Let the combat assistance play; ends early when a menu opens."""
        shown = self.cursor_visible()
        deadline = self.now() + seconds
        while self.now() < deadline:
            self.screen()
            visible = self.cursor_visible()
            if visible and not shown:
                self.end_fight(tasks, "menu")
                return
            shown = visible
            if not tasks[-1].enabled:
                self._fail("Auto Battle was turned off.")
            for task in tasks:
                if task.enabled and task.run():
                    break
            self.sleep(.02)

    def end_fight(self, tasks, reason="end"):
        tasks[-1]._release_inputs(f"hotel_{reason}")
