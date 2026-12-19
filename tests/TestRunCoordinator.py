"""Regression tests for the single run-pause/stop coordinator."""
from __future__ import annotations

import unittest

from src.focus_pause import FocusPauseController
from src.run_controls import stop_tasks
from src.run_coordinator import (
    PAUSE_EXCLUSIVE,
    PAUSE_FOCUS,
    PAUSE_MANUAL,
    RunCoordinator,
)
from src.runtime_clock import ActiveClock
from tests.TestFocusPause import FakeExecutor, FakeTask


class StoppableTask(FakeTask):
    """Matches BaseTask.disable()/unpause() effects that matter to the executor."""

    def disable(self):
        self.enabled = False
        self.executor.current_task = None

    def unpause(self):
        self.paused = False
        # The real Task.unpause() calls executor.start().
        self.executor.start()


class RunCoordinatorTests(unittest.TestCase):
    def make(self, focus=False):
        executor = FakeExecutor()
        task = StoppableTask(executor)
        executor.current_task = task
        executor.onetime_tasks = [task]
        state = {"focus": focus}
        coordinator = RunCoordinator(
            executor,
            window_getter=lambda _executor: state["focus"],
            clock=ActiveClock(executor.time),
        )
        executor.controller = coordinator
        return executor, task, coordinator, state

    def test_focus_controller_is_a_thin_adapter_for_one_coordinator(self):
        executor = FakeExecutor()
        controller = FocusPauseController(
            executor,
            window_getter=lambda _executor: True,
            clock=ActiveClock(executor.time),
        )
        self.assertIs(executor._run_coordinator, controller.coordinator)
        self.assertIs(executor._focus_pause_controller, controller)
        self.assertIs(controller.clock, controller.coordinator.clock)
        self.assertIs(executor._run_coordinator.executor, executor)

    def test_pause_reasons_report_owned_focus_and_external_holds(self):
        executor, _task, coordinator, state = self.make(focus=True)
        self.assertEqual(coordinator.pause_reasons(), frozenset())

        state["focus"] = False
        self.assertTrue(coordinator.tick())
        self.assertEqual(coordinator.pause_reasons(), frozenset({PAUSE_FOCUS}))

        state["focus"] = True
        self.assertTrue(coordinator.tick())
        self.assertEqual(coordinator.pause_reasons(), frozenset())

        # An external pause is visible as "manual" and is never claimed.
        executor.pause()
        self.assertEqual(coordinator.pause_reasons(), frozenset({PAUSE_MANUAL}))
        self.assertFalse(coordinator.auto_paused)

        executor.paused = False
        executor.exclusive_owner = "mcp:test"
        self.assertIn(PAUSE_EXCLUSIVE, coordinator.pause_reasons())

    def test_stop_during_focus_pause_never_auto_resumes_when_focus_returns(self):
        executor, task, coordinator, state = self.make(focus=False)
        self.assertTrue(coordinator.tick())
        self.assertTrue(coordinator.auto_paused)
        self.assertTrue(coordinator.clock.paused)

        # F8 while unfocused: the coordinator owns cancelling the focus pause,
        # disabling tasks, and re-asserting the manual pause.
        self.assertTrue(stop_tasks(executor, None))
        self.assertFalse(task.enabled)
        self.assertFalse(coordinator.auto_paused)
        self.assertTrue(executor.paused)
        self.assertTrue(coordinator.clock.paused)
        self.assertEqual(executor.start_calls, [True])  # only Task.unpause()
        self.assertEqual(coordinator.pause_reasons(), frozenset({PAUSE_MANUAL}))

        frozen = coordinator.clock.now()
        state["focus"] = True
        for _ in range(3):
            executor.time.value += 10.0
            self.assertFalse(coordinator.tick())
        self.assertEqual(executor.start_calls, [True])
        self.assertTrue(executor.paused)
        self.assertTrue(coordinator.clock.paused)
        self.assertEqual(coordinator.clock.now(), frozen)

    def test_stop_hotkey_ignores_exclusive_owner_and_shutdown(self):
        executor, task, coordinator, _state = self.make(focus=False)
        coordinator.tick()
        executor.exclusive_owner = "mcp:test"
        self.assertFalse(stop_tasks(executor, None))
        self.assertTrue(task.enabled)
        executor.exclusive_owner = None
        executor.exit_event.set()
        self.assertFalse(stop_tasks(executor, None))
        self.assertTrue(task.enabled)


if __name__ == "__main__":
    unittest.main()
