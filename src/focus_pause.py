"""Qt-timer adapter for :class:`src.run_coordinator.RunCoordinator`.

The coordinator owns focus-pause state and all pause/resume decisions.  This
class keeps the small ``tick()`` / ``auto_paused`` surface used by ``globals``
and the existing tests, and attaches the coordinator to the executor.
"""
from __future__ import annotations

from src.run_coordinator import RunCoordinator


class FocusPauseController:
    """Small Qt-timer friendly controller with injectable clock and probe."""

    def __init__(self, executor, start_controller=None, *, window_getter=None,
                 clock=None):
        self.executor = executor
        self.start_controller = start_controller
        self.coordinator = RunCoordinator(
            executor,
            start_controller,
            window_getter=window_getter,
            clock=clock,
        )
        self.clock = self.coordinator.clock
        try:
            executor._focus_pause_controller = self
        except Exception:
            pass

    @property
    def auto_paused(self):
        return self.coordinator.auto_paused

    def pause_reasons(self):
        return self.coordinator.pause_reasons()

    def cancel_auto_resume(self):
        """Disarm the pending resume; used by the explicit stop hotkey."""
        return self.coordinator.cancel_auto_resume()

    def tick(self):
        """Observe one poll interval; returns True if this call paused or resumed."""
        return self.coordinator.tick()
