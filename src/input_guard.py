"""Read-only safety probe shared by foreground automation tasks.

Before sending any synthetic input the task asks this probe three questions:
has the task been stopped, is the game window still in the foreground, and is
the user physically holding a key or mouse button?  Nothing here sends input;
a failed probe fails closed (refuse input) instead of assuming it is safe.
"""
from dataclasses import dataclass

# Virtual-key codes (Win32 User32).  Modifiers, Win keys and mouse buttons are
# the only controls whose release we cannot confirm, so they are all checked.
_USER_CONTROLS = (
    ("Ctrl", 0x11),
    ("Alt", 0x12),
    ("Shift", 0x10),
    ("Win", 0x5B),
    ("Win", 0x5C),
    ("Left mouse button", 0x01),
    ("Right mouse button", 0x02),
    ("Middle mouse button", 0x04),
    ("Mouse button 4", 0x05),
    ("Mouse button 5", 0x06),
)


@dataclass(frozen=True)
class GuardDecision:
    ok: bool
    code: str = ""
    detail: str = ""

    @classmethod
    def allow(cls):
        return cls(True)

    @classmethod
    def deny(cls, code, detail):
        return cls(False, code, detail)


def held_user_controls():
    """Names of modifier keys / mouse buttons the user is holding right now.

    Read-only (GetAsyncKeyState never consumes input).  On a platform without
    Win32 the probe reports nothing held; the foreground/stop checks still run.
    """
    try:
        import ctypes
        user32 = ctypes.windll.user32
    except Exception:
        return ()
    held = []
    for name, vk in _USER_CONTROLS:
        try:
            if user32.GetAsyncKeyState(vk) & 0x8000:
                held.append(name)
        except Exception:
            held.append("unknown")
    return tuple(held)


class InputGuard:
    """Decide whether one more synthetic input may be sent right now."""

    def __init__(self, *, stopped, foreground, user_controls=None):
        self._stopped = stopped
        self._foreground = foreground
        self._user_controls = user_controls or (lambda: ())

    def check(self):
        try:
            if self._stopped():
                return GuardDecision.deny("stopped", "The task was stopped; no further input was sent.")
            if not self._foreground():
                return GuardDecision.deny(
                    "not_foreground", "The game window is not in the foreground; no input was sent.")
            held = tuple(self._user_controls() or ())
            if held:
                return GuardDecision.deny(
                    "user_busy", "The user is holding " + ", ".join(held)
                    + "; no synthetic input was sent.")
        except Exception as error:
            return GuardDecision.deny(
                "guard_error", f"The input guard check failed ({type(error).__name__}); no input was sent.")
        return GuardDecision.allow()
