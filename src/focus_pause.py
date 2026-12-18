"""Pause foreground automation when the game loses focus, resume on return.

Only pauses owned by this controller are resumed automatically.  A manual
pause/stop, an exclusive runner (for example MCP), startup/device switching
and a background PostMessage backend are deliberately never overridden.
"""
from __future__ import annotations

import threading

from ok import Logger

from src.held_inputs import release_held_inputs
from src.input_guard import is_background_interaction
from src.runtime_clock import ActiveClock, install_executor_clock, timing_paused

logger = Logger.get_logger(__name__)


class FocusPauseController:
    """Small Qt-timer friendly controller with injectable clock and probe."""

    def __init__(self, executor, start_controller=None, *, window_getter=None,
                 clock=None):
        self.executor = executor
        self.start_controller = start_controller
        self._window_getter = window_getter
        self.clock = clock if clock is not None else ActiveClock()
        self._lock = threading.RLock()
        self._auto_paused = False
        self._resume_override = False
        self._last_focus = None
        self._was_timing_paused = timing_paused(executor=executor)
        if not isinstance(self.clock, ActiveClock):
            # Tests sometimes inject a tiny clock stub; do not attach it to the
            # real executor, only use it for this controller's ownership tests.
            self.clock = self.clock
        else:
            try:
                install_executor_clock(executor, self.clock)
            except Exception as exc:
                logger.warning(f"could not install pause-aware executor timing: {exc}")
        try:
            executor._focus_pause_controller = self
        except Exception:
            pass

    @property
    def auto_paused(self):
        with self._lock:
            return self._auto_paused

    def _is_blocked(self):
        executor = self.executor
        if getattr(executor, "exit_event", None) is not None:
            try:
                if executor.exit_event.is_set():
                    return True
            except Exception:
                return True
        if getattr(executor, "exclusive_owner", None) is not None:
            return True
        if self.start_controller is not None and getattr(self.start_controller, "starting", False):
            return True
        return bool(getattr(executor, "debug_mode", False))

    def _has_work(self):
        executor = self.executor
        try:
            tasks = list(getattr(executor, "onetime_tasks", ()) or ()) + list(
                getattr(executor, "trigger_tasks", ()) or ())
        except Exception:
            tasks = []
        return any(bool(getattr(task, "enabled", False)) for task in tasks) if tasks else True

    def _window_focused(self):
        """True/False for a known game window; None when auto-pause is unsupported."""
        if self._window_getter is not None:
            try:
                value = self._window_getter(self.executor)
            except Exception:
                return None
            return None if value is None else bool(value)
        executor = self.executor
        interaction = getattr(executor, "interaction", None)
        if interaction is None or is_background_interaction(interaction):
            return None
        manager = getattr(executor, "device_manager", None)
        window = getattr(manager, "hwnd_window", None)
        probe = getattr(window, "is_foreground", None)
        if not callable(probe):
            return None
        try:
            return bool(probe())
        except Exception:
            return None

    def cancel_auto_resume(self):
        """Disarm the pending resume; used by the explicit stop hotkey."""
        with self._lock:
            if not self._auto_paused:
                return False
            self._auto_paused = False
            if isinstance(self.clock, ActiveClock):
                self.clock.resume()
            return True

    def tick(self):
        """Observe one poll interval; returns True if this call paused or resumed."""
        with self._lock:
            executor = self.executor
            if executor is None:
                return False
            paused_now = timing_paused(executor=executor)
            if isinstance(self.clock, ActiveClock) and not self._auto_paused:
                self.clock.sync(paused_now)
            if paused_now and not self._was_timing_paused:
                # A manual pause (whole executor or just a onetime task) does
                # not wait for the next framework sleep boundary.  Release any
                # held keys/buttons now, through the raw backend, and let
                # listeners reset their logical hold before it becomes stale.
                release_held_inputs(executor)
            self._was_timing_paused = paused_now
            if self._is_blocked():
                if self._auto_paused:
                    self.cancel_auto_resume()
                return False

            if self._auto_paused:
                if not bool(getattr(executor, "paused", False)):
                    # Someone explicitly resumed while we owned the pause.
                    # If this happened off-focus, respect that manual override
                    # until the game regains focus; otherwise the next timer
                    # tick would immediately undo the user's resume and trap
                    # the run-bar control in a pause/resume fight.
                    self._auto_paused = False
                    if isinstance(self.clock, ActiveClock):
                        self.clock.resume()
                    if self._window_focused() is not True:
                        self._resume_override = True
                    return False
                if self._window_focused() is not True:
                    return False
                self._auto_paused = False
                if isinstance(self.clock, ActiveClock):
                    self.clock.resume()
                try:
                    executor.start()
                except Exception as exc:
                    if isinstance(self.clock, ActiveClock):
                        self.clock.pause()
                    logger.error(f"automatic focus resume failed: {exc}", exc)
                    return False
                logger.info("game focus restored; automation resumed")
                return True

            if paused_now or not self._has_work():
                return False
            focused = self._window_focused()
            if self._resume_override:
                if focused is not True:
                    return False
                # The previous run was explicitly resumed while off-focus.
                # Re-arm normal focus tracking only after the game has come
                # back once, so a later loss of focus pauses as usual.
                self._resume_override = False
            if focused is None or focused:
                return False

            # Freeze the project's active-time clock and release inputs *before*
            # executor.pause emits its Qt signal (where foreground mouse_up is
            # already blocked by the capture backend).
            if isinstance(self.clock, ActiveClock):
                self.clock.pause()
            self._auto_paused = True
            try:
                release_held_inputs(executor)
                executor.pause()
            except Exception as exc:
                self._auto_paused = False
                if isinstance(self.clock, ActiveClock):
                    self.clock.resume()
                logger.error(f"automatic focus pause failed: {exc}", exc)
                return False
            if not bool(getattr(executor, "paused", False)):
                self._auto_paused = False
                self._was_timing_paused = timing_paused(executor=executor)
                if isinstance(self.clock, ActiveClock):
                    self.clock.resume()
                return False
            self._was_timing_paused = True
            logger.info("game lost focus; automation paused until the game returns")
            return True
