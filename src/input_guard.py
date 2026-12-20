"""Read-only safety probe shared by automation tasks.

Before sending any synthetic input the task asks this probe three questions:
has the task been stopped, is it safe to send input to the game window (either
the window is in the foreground or the selected interaction targets the game
window directly in the background), and is the user physically holding a key
or mouse button while using the foreground game?  Nothing here sends input; a
failed probe fails closed (refuse input) instead of assuming it is safe.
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


def is_background_interaction(interaction):
    """Whether ``interaction`` is ok-script's window-message (PostMessage) backend.

    That backend posts mouse/keyboard messages straight to the game window, so
    it does not need the game to own the OS foreground.  Match by class path
    without importing win32 modules so unit tests stay portable and mock
    interactions never qualify accidentally.
    """
    if interaction is None:
        return False
    try:
        return any(
            cls.__name__ == "PostMessageInteraction"
            and cls.__module__ == "ok.device.interaction_methods.post_message"
            for cls in type(interaction).__mro__
        )
    except Exception:
        return False


def is_child_session_interaction(interaction):
    """Whether ``interaction`` is ok-script's ChildSession backend.

    That backend forwards every mouse/key event to the agent running inside a
    separate Windows session.  The host's cursor, keyboard state and window
    handles are irrelevant to it: code that would normally drive the host
    pointer directly (pynput, win32api, SetCursorPos) must instead go through
    the interaction object.  Match by class path so unit-test doubles and mock
    interactions never qualify accidentally.
    """
    if interaction is None:
        return False
    try:
        return any(
            cls.__name__ == "ChildSessionInteraction"
            and cls.__module__ == "ok.device.interaction_methods.child_session"
            for cls in type(interaction).__mro__
        )
    except Exception:
        return False


class InputGuard:
    """Decide whether one more synthetic input may be sent right now."""

    def __init__(self, *, stopped, foreground, user_controls=None):
        self._stopped = stopped
        self._foreground = foreground
        self._user_controls = user_controls or (lambda: ())

    def check(self, *, owned_controls=()):
        """Check whether another synthetic action is allowed.

        ``owned_controls`` names buttons this task itself is currently holding.
        Win32's physical key probe cannot distinguish our injected left-button
        down from the user's own press.  A caller may therefore exclude the
        exact button it owns while still checking stop, foreground and *all
        other* buttons.  When the hold is released the caller must stop passing
        that exemption, so a real press still stops the task on the next check.
        """
        try:
            if self._stopped():
                return GuardDecision.deny("stopped", "The task was stopped; no further input was sent.")
            if not self._foreground():
                return GuardDecision.deny(
                    "not_foreground", "The game window is not in the foreground; no input was sent.")
            owned = frozenset(owned_controls or ())
            held = tuple(name for name in (self._user_controls() or ()) if name not in owned)
            if held:
                return GuardDecision.deny(
                    "user_busy", "The user is holding " + ", ".join(held)
                    + "; no synthetic input was sent.")
        except Exception as error:
            return GuardDecision.deny(
                "guard_error", f"The input guard check failed ({type(error).__name__}); no input was sent.")
        return GuardDecision.allow()
