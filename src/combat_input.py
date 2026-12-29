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


def send_lock_click(button="middle", hold_seconds=0.045, interaction=None):
    """Send the configured target-lock click through the selected input backend.

    The lock action is deliberately independent of ok-script's selectable
    foreground backend: PyDirect only exposes left/right buttons and maps a
    middle-button request to right.  Pynput sends the real mouse button event;
    PostMessage posts the button-down/up to the game window without focus;
    ChildSession forwards the press to the agent inside the child session, so
    the host's own cursor and buttons are never touched.
    """
    from src.input_guard import is_background_interaction, is_child_session_interaction

    name = str(button).strip().lower()
    if name not in ("left", "middle", "right"):
        raise ValueError(f"unsupported lock button: {button!r}")
    if is_background_interaction(interaction) or is_child_session_interaction(interaction):
        # PostMessage 的 Down 复用上次鼠标位置；子会话的 Down 若不带坐标则按
        # agent 内当前指针位置按下。两者都先移到画面中央确保有有效坐标。
        # 真实 ok-script 交互对象把画面尺寸放在 capture 上；width/height 是
        # 供轻量测试替身直接声明尺寸的兼容路径。
        capture = getattr(interaction, "capture", None)
        width = int(getattr(capture, "width", 0) or getattr(interaction, "width", 0) or 0)
        height = int(getattr(capture, "height", 0) or getattr(interaction, "height", 0) or 0)
        if width > 0 and height > 0:
            interaction.move(width // 2, height // 2)
        interaction.mouse_down(key=name)
        try:
            time.sleep(float(hold_seconds))
        finally:
            interaction.mouse_up(key=name)
        return

    from pynput.mouse import Button, Controller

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


def supports_stationary_click(interaction):
    """Whether ``right_click(-1, -1)`` presses at the current cursor position.

    Only ok-script's real foreground backends use (-1, -1) as that sentinel.
    Background backends instead reuse an earlier posted position, so they must
    keep receiving the prompt coordinates.  Match class paths without importing
    GUI modules so mocks and test doubles never qualify accidentally.
    """
    if interaction is None:
        return False
    try:
        return any(
            (cls.__module__, cls.__name__) in {
                ("ok.device.interaction_methods.pynput", "PynputInteraction"),
                ("ok.device.interaction_methods.pydirect", "PyDirectInteraction"),
            }
            for cls in type(interaction).__mro__
        )
    except Exception:
        return False


# Slow screen checks that cannot apply during a fight stay off this long after
# the combat HUD was last seen, so they do not delay dodge / resolve prompts.
COMBAT_ACTIVE_SECONDS = 2.0
# Cynthia II's timing dial returns for every bounce, 1.1-1.5 s after the last
# press.  Any other E or Q in between would end her skill.
DIAL_ACTIVE_SECONDS = 2.0


# GetAsyncKeyState virtual-key codes for controls that break a held combo.
# Right-click is Resolve and Shift is Dodge: a manual press of either makes
# the game drop the combo even though our left button is still physically
# down.  The left button itself is tracked separately.
_LEFT_BUTTON_VK = 0x01
_INTERRUPT_KEYS = (("right_button", 0x02), ("shift", 0x10))
_KEY_DOWN = 0x8000
_KEY_PRESSED_SINCE_LAST = 0x0001


def _async_key_state(vk):
    """Raw GetAsyncKeyState word, or None when the OS state is unavailable."""
    try:
        import ctypes
        return int(ctypes.windll.user32.GetAsyncKeyState(vk))
    except Exception:
        return None


def host_left_button_down():
    """Whether the OS sees the left mouse button held, or None if unknown.

    AutoBattle's ``_holding_attack`` flag only knows about releases the task
    made itself.  A manual left click releases the button behind its back, so
    the game stops receiving the hold while the flag still says "held".  Only
    the "currently down" bit is used; Pynput/PyDirect synthetic input updates
    the same state, so the task's own hold reads as down.
    """
    state = _async_key_state(_LEFT_BUTTON_VK)
    if state is None:
        return None
    return bool(state & _KEY_DOWN)


def host_key_down(vk):
    """Whether the OS sees this key held; False when the state is unavailable."""
    state = _async_key_state(vk)
    return bool(state and state & _KEY_DOWN)


def drain_interrupt_presses():
    """Names of dodge/resolve controls pressed since the previous call.

    ``GetAsyncKeyState`` sets the low bit once per press, for real and
    synthetic input alike, and clears it when read.  A user tapping Shift or
    right-click during AutoBattle's hold breaks the game's combo; reporting
    that press lets AutoBattle release and re-press left to start a new one.
    The low bit (not the down bit) is used so holding a key down does not
    re-trigger on every poll.  Returns None when the OS state cannot be read.
    """
    pressed = []
    for name, vk in _INTERRUPT_KEYS:
        state = _async_key_state(vk)
        if state is None:
            return None
        if state & _KEY_PRESSED_SINCE_LAST:
            pressed.append(name)
    return tuple(pressed)


def clear_interrupt_presses():
    """Forget presses already accounted for, such as our own synthetic input."""
    drain_interrupt_presses()


class CombatInputCoordinator:
    def __init__(self):
        self._lock = RLock()
        self._attacker = None
        self._suspended_attacker = None
        self._exclusive_owner = None
        self._exclusive_depth = 0
        self._response_depth = 0
        self._last_combat_at = None
        self._last_dial_at = None

    def mark_combat(self):
        """Note that a fight is visible on screen right now."""
        self._last_combat_at = time.monotonic()

    def in_combat(self):
        """Whether a fight was visible within the last moments."""
        seen = self._last_combat_at
        return seen is not None and time.monotonic() - seen < COMBAT_ACTIVE_SECONDS

    def mark_dial(self):
        """Note that the skill dial is visible: its E press is timed elsewhere."""
        self._last_dial_at = time.monotonic()

    def dial_active(self):
        """Whether the skill dial was visible within the last moments."""
        seen = self._last_dial_at
        return seen is not None and time.monotonic() - seen < DIAL_ACTIVE_SECONDS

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

    def can_drive(self, owner):
        """Return whether ``owner`` may send combat input right now.

        A one-shot training run takes exclusive ownership of the simplified
        combat for the duration of its fight.  Trigger tasks must then yield
        instead of adding a second attacker (or a second target-lock click).
        Outside such a run every task may drive as before.
        """
        with self._lock:
            return self._exclusive_owner in (None, owner)

    @contextmanager
    def exclusive_input(self, owner):
        """Temporarily make ``owner`` the only combat input driver.

        The lock is not held while the fight runs: it is used only to change
        ownership and suspend an already-held trigger attack.  Otherwise the
        trigger loop would block on ``guard()`` and could not observe that it
        is supposed to yield.  Re-entering from the same owner is harmless.
        """
        with self._lock:
            current = self._exclusive_owner
            if current is not None and current is not owner:
                raise RuntimeError("另一个战斗流程正在使用自动战斗输入")
            first = current is None
            if first:
                self._exclusive_owner = owner
            self._exclusive_depth += 1
            if first:
                attacker = self._attacker
                if attacker is not None and attacker is not owner:
                    try:
                        # The trigger starts again from a fresh frame after the
                        # one-shot fight; do not resume its old hold here.
                        attacker.suspend_attack_for_prompt()
                    except Exception:
                        logger.exception("failed to suspend trigger attack for training")
        try:
            yield
        finally:
            with self._lock:
                self._exclusive_depth = max(0, self._exclusive_depth - 1)
                if self._exclusive_depth == 0:
                    if self._exclusive_owner is owner:
                        self._exclusive_owner = None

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
