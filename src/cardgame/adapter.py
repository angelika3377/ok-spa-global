"""Foreground-only ok-script session for the card-game runner.

The driver in :mod:`src.cardgame.runner` is ported from silverpalace-auto
(MIT).  It is deliberately unaware of screenshots, input backends or ok-script;
this adapter supplies those through the runner's small session protocol.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

import cv2

from .runner import CardGameExit
from src.runtime_clock import active_monotonic, wait_while_paused

REF_WIDTH = 1920
REF_HEIGHT = 1080
_UID_RE = re.compile(r"(?i)UID\s*[:：]?\s*\d+")
_CJK_SPACE_RE = re.compile(r"(?<=[^\x00-\x7f]) (?=[^\x00-\x7f])")


def reference_frame(frame):
    """Return the BGR 1920x1080 frame the reference driver was calibrated for."""
    if frame is None or getattr(frame, "shape", None) is None or len(frame.shape) < 2:
        raise CardGameExit("未捕获到游戏画面，已停止")
    # WGC can include the Windows title bar.  The Estate reader and Coffee
    # adapter already use this crop for the observed 1924x1134 shape.
    if frame.shape[:2] == (1134, 1924):
        frame = frame[52:1132, ...]
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0 or abs(width / height - 16 / 9) > 0.015:
        raise CardGameExit("请将游戏客户区设为 16:9（竞秘按 1920×1080 标定），已停止")
    if width == REF_WIDTH and height == REF_HEIGHT:
        return frame
    return cv2.resize(frame, (REF_WIDTH, REF_HEIGHT), interpolation=cv2.INTER_LINEAR)


def clean_ocr_text(text: str) -> str:
    """Match the reference's whitespace between CJK characters (UIDs excluded)."""
    return _CJK_SPACE_RE.sub("", " ".join(str(text).splitlines())).strip()


def redact_uid(message: str) -> str:
    return _UID_RE.sub("UID:****", message)


class CardSession:
    """Connect :class:`CardGameRunner` to one running ok-script task."""

    def __init__(self, task, state_dir=None):
        self.task = task
        self.state_dir = Path(state_dir) if state_dir is not None else Path("configs") / "cardgame"

    def _ensure_running(self):
        if not wait_while_paused(self.task):
            raise CardGameExit("任务已停止")
        if self.task.exit_is_set():
            raise CardGameExit("任务已停止")
        if not self.task._is_foreground():
            raise CardGameExit("游戏不在前台（失去焦点或被暂停），稍后重试")

    def screen(self):
        self._ensure_running()
        frame = self.task.next_frame()
        if frame is None:
            if self.task.exit_is_set():
                raise CardGameExit("任务已停止")
            raise CardGameExit("未捕获到游戏画面，已停止")
        return reference_frame(frame)

    def click(self, x, y, delay=0.7):
        self._ensure_running()
        # The upstream clicker moves, waits, holds the left button for 0.06 s,
        # releases it and pauses briefly.  click_relative uses the task's real
        # foreground input backend; callers pass the post-click settle delay.
        self.task.click_relative(
            x / REF_WIDTH,
            y / REF_HEIGHT,
            down_time=0.06,
            after_sleep=0.08,
        )
        self._ensure_running()
        sleep = getattr(self.task, "sleep", None)
        (sleep if callable(sleep) else time.sleep)(max(0.0, float(delay)))

    def key_down(self, name):
        self._ensure_running()
        self.task.send_key_down(name)

    def key_up(self, name):
        self.task.send_key_up(name)

    def press(self, name):
        self._ensure_running()
        self.task.send_key(name, down_time=0.05, after_sleep=0.08)
        self._ensure_running()

    def ocr(self, frame):
        """Return the reference look() line shape for ``frame`` (BGR ndarray)."""
        self._ensure_running()
        if frame is None or getattr(frame, "shape", None) is None or len(frame.shape) < 2:
            return []
        boxes = self.task.ocr(frame=frame) or ()
        lines = []
        for box in boxes:
            name = clean_ocr_text(getattr(box, "name", "") or "")
            if not name or "UID" in name.upper():
                continue
            x = int(round(float(getattr(box, "x", 0))))
            y = int(round(float(getattr(box, "y", 0))))
            width = float(getattr(box, "width", 0) or 0)
            height = float(getattr(box, "height", 0) or 0)
            cx = int(round(x + width / 2))
            cy = int(round(y + height / 2))
            # The reference removes the bottom-left account corner from OCR
            # entirely: its digits must never be copied into state or logs.
            if cx < 420 and cy > 1035:
                continue
            lines.append({"t": name, "x": x, "y": y, "cx": cx, "cy": cy})
        return lines

    def sleep(self, seconds):
        sleep = getattr(self.task, "sleep", None)
        if callable(sleep):
            sleep(max(0.0, float(seconds)))
        else:
            time.sleep(max(0.0, float(seconds)))

    def now(self):
        return active_monotonic(self.task)

    def log(self, *args):
        self.task.log_info(redact_uid(" ".join(map(str, args))))

    def save(self, frame, tag):
        """Best-effort diagnostic screenshot; failure never stops gameplay."""
        safe = re.sub(r"[^0-9A-Za-z_-]+", "_", str(tag))[:48] or "state"
        try:
            self.task.screenshot(name=f"cardgame_{safe}", frame=frame)
        except Exception:
            pass
