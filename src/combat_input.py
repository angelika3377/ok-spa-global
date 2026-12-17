"""Coordinate the held light attack with dodge / resolve prompt responses.

The game's simplified combat expects a held left mouse button for its combo.
Shift (dodge) and right-click (resolve) interrupt that hold, so prompt tasks
temporarily release the button, send their own input, then let AutoBattle
press and hold left again immediately after the response.
"""

from contextlib import contextmanager
from threading import RLock
import time

from ok import Logger

logger = Logger.get_logger(__name__)


def send_lock_click(button="middle", hold_seconds=0.045):
    """Send the configured target-lock click through the desktop input backend.

    The lock action is deliberately independent of ok-script's selectable
    foreground backend: PyDirect only exposes left/right buttons and maps a
    middle-button request to right.  Pynput sends the real mouse button event
    needed by simplified combat.
    """
    from pynput.mouse import Button, Controller

    name = str(button).strip().lower()
    if name not in ("left", "middle", "right"):
        raise ValueError(f"unsupported lock button: {button!r}")
    mouse_button = getattr(Button, name)
    mouse = Controller()
    pressed = False
    try:
        mouse.press(mouse_button)
        pressed = True
        # The game needs a held key, not an instantaneous synthetic pulse.
        time.sleep(float(hold_seconds))
    finally:
        if pressed:
            mouse.release(mouse_button)


def send_middle_click(hold_seconds=0.045):
    """Backward-compatible helper for the default middle-button lock."""
    send_lock_click("middle", hold_seconds=hold_seconds)


class CombatInputCoordinator:
    def __init__(self):
        self._lock = RLock()
        self._attacker = None
        self._suspended_attacker = None
        self._response_depth = 0

    def bind_attacker(self, task):
        with self._lock:
            self._attacker = task

    def unbind_attacker(self, task):
        with self._lock:
            if self._attacker is task:
                self._attacker = None
            if self._suspended_attacker is task:
                self._suspended_attacker = None

    def is_prompt_response_active(self):
        with self._lock:
            return self._response_depth > 0

    @contextmanager
    def guard(self):
        """Serialize an auto-battle input decision with prompt responses."""
        with self._lock:
            yield

    @contextmanager
    def prompt_response(self):
        """Release a held attack around one prompt action and chain it back."""
        with self._lock:
            self._response_depth += 1
            attacker = self._attacker
            if attacker is not None and self._suspended_attacker is None:
                try:
                    if attacker.suspend_attack_for_prompt():
                        self._suspended_attacker = attacker
                except Exception:
                    logger.exception("failed to suspend held attack for prompt response")
        try:
            yield
        finally:
            attacker = None
            with self._lock:
                self._response_depth = max(0, self._response_depth - 1)
                if self._response_depth == 0 and self._suspended_attacker is not None:
                    attacker = self._suspended_attacker
                    self._suspended_attacker = None
            if attacker is not None:
                try:
                    attacker.resume_attack_after_prompt()
                except Exception:
                    logger.exception("failed to resume held attack after prompt response")


combat_input = CombatInputCoordinator()
