"""System notifications for ok-spa toggled by the Start/Stop hotkey.

The run bar already shows the executor state inside the window, so clicking
its button needs no extra feedback.  When the same toggle comes from the
global Start/Stop hotkey (F9 by default) the ok-spa window is often in the
background; a tray notification then tells the user whether ok-spa ended up
on or off.

Only the hotkey path is announced.  Clicking the run bar button keeps the
framework's original behavior and sends no notification.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject

from ok import Logger
from ok.core.events import communicate
from src.ui_text import tr

logger = Logger.get_logger(__name__)

_PENDING_START = "start"
_PENDING_CANCEL = "cancel"


def _current_executor():
    from ok import og

    return getattr(og, "executor", None)


class RunToggleNotifier(QObject):
    """Announce the resulting executor state after the Start/Stop hotkey.

    ``run_bar.toggle_requested`` normally calls ``run_bar.toggle_executor``
    directly.  :meth:`install` moves that connection here so the hotkey action
    can be observed; the actual start/pause/cancel work still happens in the
    run bar.
    """

    def __init__(
        self,
        run_bar,
        notify_system: Callable[..., bool],
        *,
        executor: Callable[[], object | None] | None = None,
        translate: Callable[[str, str], str] | None = None,
        title: str = "ok-spa",
    ):
        super().__init__(run_bar)
        self._run_bar = run_bar
        self._notify_system = notify_system
        self._executor = executor if executor is not None else _current_executor
        self._translate = translate or tr
        self._title = title or "ok-spa"
        self._pending: str | None = None
        self._installed = False
        self._disposed = False

    # -- installation ---------------------------------------------------------

    def install(self) -> bool:
        if self._installed or self._disposed:
            return self._installed
        signal = self._run_bar.toggle_requested
        original = getattr(self._run_bar, "toggle_executor", None)
        if original is None:
            logger.warning("Run bar has no toggle_executor; hotkey state notifications are unavailable.")
            return False
        signal.disconnect(original)
        signal.connect(self._on_hotkey)
        communicate.executor_paused.connect(self._on_executor_paused)
        communicate.starting_emulator.connect(self._on_starting_emulator)
        self._installed = True
        return True

    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        self._pending = None
        if not self._installed:
            return
        communicate.executor_paused.disconnect(self._on_executor_paused)
        communicate.starting_emulator.disconnect(self._on_starting_emulator)
        try:
            self._run_bar.toggle_requested.disconnect(self._on_hotkey)
        except (RuntimeError, TypeError):
            pass

    # -- hotkey handling ------------------------------------------------------

    def _on_hotkey(self) -> None:
        if self._disposed:
            return
        bar = self._run_bar
        action = None
        try:
            state = getattr(bar, "_state", None) or bar._compute_state()
            action = getattr(state, "button", None)
        except Exception:
            logger.exception("Could not read the run bar state for the hotkey notification")
        if action == "disabled":
            return
        if action == "pause":
            self._toggle(bar)
            if self._is_paused():
                self._announce(False)
            return
        if action == "cancel":
            if self._pending is None:
                self._pending = _PENDING_CANCEL
            self._toggle(bar)
            return
        if action == "start":
            self._pending = _PENDING_START
            self._toggle(bar)
            if self._pending == _PENDING_START and not self._is_paused():
                self._settle(True)
            return
        # Unknown state (e.g. upstream renamed the button actions): keep F9 working.
        self._toggle(bar)

    def _toggle(self, bar) -> None:
        try:
            bar.toggle_executor()
        except Exception:
            logger.exception("Run bar toggle failed")
            self._pending = None

    def _on_executor_paused(self, paused=False) -> None:
        if self._disposed or self._pending != _PENDING_START:
            return
        if not paused:
            self._settle(True)

    def _on_starting_emulator(self, done=False, error=None, seconds_left=0) -> None:
        if self._disposed or not done or self._pending is None:
            return
        if error:
            # The framework already shows launch errors; don't add a second toast.
            self._pending = None
            return
        self._settle(not self._is_paused())

    # -- notifications --------------------------------------------------------

    def _settle(self, running: bool) -> None:
        self._pending = None
        self._announce(running)

    def _announce(self, running: bool) -> None:
        message = self._translate("已开启", "On") if running else self._translate("已关闭", "Off")
        try:
            self._notify_system(self._title, message)
        except Exception:
            logger.exception("Could not show the ok-spa run state notification")

    def _is_paused(self) -> bool:
        executor = self._executor()
        return True if executor is None else bool(getattr(executor, "paused", True))


def install_run_toggle_notifications(window) -> RunToggleNotifier | None:
    """Route ``window``'s Start/Stop hotkey through a :class:`RunToggleNotifier`.

    Safe to call for every window: a replacement window (e.g. after a language
    change) gets its own notifier, and the previous one is disconnected when the
    old window is disposed or destroyed.
    """
    run_bar = getattr(window, "run_bar", None)
    manager = getattr(window, "notification_manager", None)
    if run_bar is None or manager is None:
        return None
    existing = getattr(run_bar, "_run_toggle_notifier", None)
    if existing is not None:
        return existing
    notifier = RunToggleNotifier(
        run_bar,
        manager.notify_system,
        title=getattr(manager, "app_name", None) or "ok-spa",
    )
    if not notifier.install():
        notifier.deleteLater()
        return None
    run_bar._run_toggle_notifier = notifier
    return notifier
