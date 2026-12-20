"""Deterministic tests for focus/manual pause, active time and held inputs."""
from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.coffee.adapter import CoffeeSession
from src.focus_pause import FocusPauseController
from src.held_inputs import (
    _raw_release,
    held_controls,
    mark_held,
    mark_released,
    register_pause_listener,
    release_held_inputs,
)
from src.runtime_clock import ActiveClock, wait_while_paused


class FakeTime:
    def __init__(self, value=100.0):
        self.value = float(value)

    def __call__(self):
        return self.value


class FakeRawInteraction:
    """Only exposes the raw controller used by pause-time release."""

    def __init__(self):
        self.key_releases = []
        self._controller = self

    def _key_controller(self, name):
        return self, str(name).strip().lower()

    def release(self, parsed):
        self.key_releases.append(parsed)


class FakeTask:
    def __init__(self, executor):
        self.executor = executor
        self.enabled = True
        self.paused = False
        self.logs = []

    def log_info(self, message):
        self.logs.append(message)


class FakeExecutor:
    """Mimics only executor controls relevant to pausing and timing."""

    def __init__(self):
        self.time = FakeTime()
        self.paused = False
        self.exclusive_owner = None
        self.debug_mode = False
        self.exit_event = threading.Event()
        self.current_task = FakeTask(self)
        self.onetime_tasks = [self.current_task]
        self.trigger_tasks = []
        self.interaction = FakeRawInteraction()
        self.pause_calls = []
        self.start_calls = []
        self.sleep_calls = []
        self.controller = None
        self.device_manager = SimpleNamespace(
            hwnd_window=SimpleNamespace(is_foreground=lambda: True)
        )

    def pause(self):
        self.pause_calls.append(True)
        self.paused = True

    def start(self):
        self.start_calls.append(True)
        self.paused = False

    def blocked_by_pause(self):
        return bool(self.paused or self.current_task.paused)

    def sleep(self, timeout):
        """Stand-in for framework sleep, including its wall-clock deadline."""
        self.sleep_calls.append(float(timeout))
        if self.blocked_by_pause():
            # The framework returns only after unpause, with its wall-clock
            # deadline already expired.  Model the controller visiting while
            # this sleep was blocked and advancing the wall clock.
            self.time.value += 5.0
            self.controller.tick()
            return
        self.time.value += float(timeout)

    def next_frame(self, time_out=6):
        self.time.value += min(float(time_out), 0.1)
        return object()


class PauseControllerTests(unittest.TestCase):
    def make_controller(self, focus=True, **kwargs):
        executor = FakeExecutor()
        state = {"focus": focus}
        controller = FocusPauseController(
            executor,
            window_getter=kwargs.pop("window_getter", lambda _executor: state["focus"]),
            clock=kwargs.pop("clock", ActiveClock(executor.time)),
            **kwargs,
        )
        executor.controller = controller
        return executor, controller, state

    def test_focus_loss_pauses_once_freezes_time_and_releases_raw_controls(self):
        executor, controller, state = self.make_controller()
        listener_calls = []
        unregister = register_pause_listener(
            executor.current_task, lambda: listener_calls.append("pause")
        )
        mark_held(executor.current_task, "mouse", "Left")
        mark_held(executor.current_task, "key", "SPACE")
        state["focus"] = False

        self.assertTrue(controller.tick())
        self.assertTrue(executor.paused)
        self.assertEqual(executor.pause_calls, [True])
        self.assertTrue(controller.clock.paused)
        self.assertEqual(executor.interaction.key_releases, ["left", "space"])
        self.assertEqual(held_controls(executor), frozenset())
        self.assertEqual(listener_calls, ["pause"])

        # Repeated timer visits while unfocused must not restart or extend
        # anything, nor call executor.start() behind the user's back.
        for _ in range(4):
            executor.time.value += 30.0
            self.assertFalse(controller.tick())
        self.assertTrue(executor.paused)
        self.assertEqual(executor.start_calls, [])
        self.assertEqual(executor.interaction.key_releases, ["left", "space"])
        self.assertEqual(listener_calls, ["pause"])
        self.assertEqual(controller.clock.now(), 100.0)

        state["focus"] = True
        self.assertTrue(controller.tick())
        self.assertFalse(executor.paused)
        self.assertEqual(executor.start_calls, [True])
        self.assertFalse(controller.auto_paused)
        self.assertFalse(controller.clock.paused)
        # The two minutes spent off-focus are not active task time.
        self.assertEqual(controller.clock.now(), 100.0)
        executor.time.value += 5.0
        self.assertEqual(controller.clock.now(), 105.0)

        # A later focus loss is a new pause cycle and again releases holds.
        mark_held(executor.current_task, "mouse", "left")
        state["focus"] = False
        self.assertTrue(controller.tick())
        self.assertEqual(executor.interaction.key_releases, ["left", "space", "left"])
        unregister()

    def test_manual_global_pause_is_never_resumed_by_focus(self):
        executor, controller, state = self.make_controller()
        listener_calls = []
        register_pause_listener(executor.current_task, lambda: listener_calls.append(1))
        mark_held(executor.current_task, "key", "space")
        state["focus"] = False

        executor.paused = True  # a UI pause, not owned by the controller
        self.assertFalse(controller.tick())
        self.assertFalse(controller.auto_paused)
        self.assertTrue(controller.clock.paused)
        self.assertEqual(executor.interaction.key_releases, ["space"])
        self.assertEqual(listener_calls, [1])
        self.assertEqual(executor.pause_calls, [])
        for _ in range(5):
            executor.time.value += 4.0
            self.assertFalse(controller.tick())
        self.assertTrue(executor.paused)
        self.assertEqual(executor.start_calls, [])
        self.assertEqual(controller.clock.now(), 100.0)

        state["focus"] = True
        executor.paused = False  # the user resumes it, not the controller
        executor.time.value += 2.0
        self.assertFalse(controller.tick())
        self.assertFalse(controller.auto_paused)
        self.assertEqual(executor.start_calls, [])
        self.assertEqual(controller.clock.now(), 100.0)

    def test_manual_onetime_task_pause_freezes_timing_and_does_not_auto_resume(self):
        executor, controller, state = self.make_controller(focus=False)
        listener_calls = []
        register_pause_listener(executor.current_task, lambda: listener_calls.append(1))
        mark_held(executor.current_task, "key", "space")

        executor.current_task.paused = True
        self.assertFalse(controller.tick())
        self.assertFalse(executor.paused)
        self.assertFalse(controller.auto_paused)
        self.assertTrue(controller.clock.paused)
        self.assertEqual(executor.interaction.key_releases, ["space"])
        self.assertEqual(listener_calls, [1])

        state["focus"] = True
        executor.time.value += 40.0
        self.assertFalse(controller.tick())
        self.assertTrue(executor.current_task.paused)
        self.assertFalse(executor.paused)
        self.assertEqual(executor.pause_calls, [])
        self.assertEqual(executor.start_calls, [])
        self.assertEqual(controller.clock.now(), 100.0)

        executor.current_task.paused = False
        executor.time.value += 3.0
        self.assertFalse(controller.tick())
        self.assertFalse(controller.clock.paused)
        self.assertFalse(controller.auto_paused)
        self.assertEqual(executor.start_calls, [])
        self.assertEqual(controller.clock.now(), 100.0)
        executor.time.value += 3.0
        self.assertEqual(controller.clock.now(), 103.0)

    def test_explicit_resume_while_unfocused_is_respected_until_focus_returns(self):
        executor, controller, state = self.make_controller(focus=False)
        self.assertTrue(controller.tick())
        self.assertTrue(controller.auto_paused)
        self.assertEqual(executor.start_calls, [])

        # The user resumes the run from the GUI while the game is still away.
        executor.start()
        executor.time.value += 10.0
        self.assertFalse(controller.tick())
        self.assertFalse(controller.auto_paused)
        self.assertFalse(controller.clock.paused)
        self.assertFalse(executor.paused)
        self.assertEqual(executor.start_calls, [True])
        self.assertEqual(controller.clock.now(), 100.0)

        # Later timer ticks must not immediately fight that manual resume.
        for _ in range(3):
            executor.time.value += 2.0
            self.assertFalse(controller.tick())
            self.assertFalse(executor.paused)
        self.assertEqual(executor.start_calls, [True])

        # Returning to the game clears the override, and a future loss pauses.
        state["focus"] = True
        self.assertFalse(controller.tick())
        self.assertFalse(executor.paused)
        state["focus"] = False
        self.assertTrue(controller.tick())
        self.assertTrue(executor.paused)
        self.assertTrue(controller.auto_paused)

    def test_manual_task_pause_after_focus_pause_is_not_auto_resumed(self):
        executor, controller, state = self.make_controller(focus=False)
        self.assertTrue(controller.tick())
        self.assertTrue(controller.auto_paused)
        task = executor.current_task

        # The user presses the task's own pause button while focus is away.
        task.paused = True
        state["focus"] = True
        self.assertFalse(controller.tick())
        self.assertFalse(controller.auto_paused)
        self.assertTrue(executor.paused)
        self.assertTrue(controller.clock.paused)
        for _ in range(3):
            executor.time.value += 10.0
            self.assertFalse(controller.tick())
        self.assertTrue(task.paused)
        self.assertEqual(executor.start_calls, [])
        self.assertEqual(controller.clock.now(), 100.0)

        # A later manual resume works normally; focus return never re-paused it.
        task.paused = False
        executor.paused = False
        self.assertFalse(controller.tick())
        self.assertFalse(controller.clock.paused)
        self.assertFalse(executor.paused)
        self.assertEqual(executor.start_calls, [])

    def test_stopped_task_is_never_restarted_when_focus_returns(self):
        executor, controller, state = self.make_controller(focus=False)
        self.assertTrue(controller.tick())
        task = executor.current_task
        # Task.disable() clears the executor's current task and task.unpause()
        # unpauses the executor; the old worker may still be unwinding.
        task.enabled = False
        executor.current_task = None
        executor.paused = False
        state["focus"] = True
        self.assertFalse(controller.tick())
        self.assertFalse(controller.auto_paused)
        self.assertEqual(executor.start_calls, [])
        for _ in range(3):
            self.assertFalse(controller.tick())
        self.assertEqual(executor.start_calls, [])
        self.assertEqual(executor.pause_calls, [True])

    def test_no_pause_when_starting_exclusive_debug_stopping_idle_or_unknown(self):
        cases = (
            ("starting", lambda ex, ctl: setattr(ctl.start_controller, "starting", True)),
            ("exclusive", lambda ex, ctl: setattr(ex, "exclusive_owner", "mcp")),
            ("debug", lambda ex, ctl: setattr(ex, "debug_mode", True)),
            ("exit", lambda ex, ctl: ex.exit_event.set()),
            ("idle", lambda ex, ctl: setattr(ex.current_task, "enabled", False)),
        )
        for label, prepare in cases:
            with self.subTest(label=label):
                controller_holder = SimpleNamespace(starting=False)
                executor, controller, state = self.make_controller(
                    focus=False, start_controller=controller_holder
                )
                prepare(executor, controller)
                mark_held(executor.current_task, "key", "space")
                self.assertFalse(controller.tick())
                self.assertFalse(executor.paused)
                self.assertFalse(controller.auto_paused)
                self.assertFalse(controller.clock.paused)
                self.assertEqual(held_controls(executor), frozenset({("key", "space")}))
                self.assertEqual(executor.pause_calls, [])

        with self.subTest(label="unknown_focus"):
            executor, controller, _state = self.make_controller(
                window_getter=lambda _executor: None
            )
            self.assertFalse(controller.tick())
            self.assertFalse(executor.paused)
            self.assertFalse(controller.clock.paused)

        with self.subTest(label="probe_error"):
            def broken(_executor):
                raise RuntimeError("window unavailable")

            executor, controller, _state = self.make_controller(window_getter=broken)
            self.assertFalse(controller.tick())
            self.assertFalse(executor.paused)
            self.assertFalse(controller.clock.paused)

    def test_failed_automatic_resume_rolls_back_ownership_and_keeps_clock_frozen(self):
        executor, controller, state = self.make_controller(focus=False)
        self.assertTrue(controller.tick())
        self.assertTrue(controller.auto_paused)

        def fail_start():
            raise RuntimeError("focus lost during start")

        executor.start = fail_start
        state["focus"] = True
        self.assertFalse(controller.tick())
        # It was not resumed: do not claim ownership for a later auto-resume,
        # and keep active deadlines frozen while executor.paused stays true.
        self.assertFalse(controller.auto_paused)
        self.assertTrue(controller.clock.paused)
        self.assertTrue(executor.paused)
        executor.time.value += 20.0
        self.assertEqual(controller.clock.now(), 100.0)

    def test_wrapper_timing_does_not_charge_expired_framework_sleep_to_pause(self):
        executor, controller, state = self.make_controller(focus=True)
        state["focus"] = False
        self.assertTrue(controller.tick())
        self.assertTrue(controller.auto_paused)
        self.assertTrue(controller.clock.paused)
        before = controller.clock.now()
        self.assertEqual(before, 100.0)

        # Framework sleep returns after a 5 s wall pause with an expired
        # deadline.  During that sleep the game returns to focus, so the
        # controller resumes it; the wrapper must retry for the active second.
        state["focus"] = True
        executor.sleep(1.0)
        self.assertEqual(executor.time.value, 106.0)
        self.assertEqual(controller.clock.now(), 101.0)
        self.assertEqual(executor.sleep_calls, [1.0, 1.0])
        self.assertEqual(executor.start_calls, [True])

        # Ordinary active sleep still forwards its timeout unchanged.
        executor.sleep(0.25)
        self.assertEqual(controller.clock.now(), 101.25)


class PauseAwareWaitTests(unittest.TestCase):
    def test_wait_blocks_while_task_or_executor_reports_pause(self):
        class WaitingTask:
            def __init__(self):
                self.executor = SimpleNamespace(
                    paused=True, current_task=SimpleNamespace(paused=False)
                )
                self.ticks = 0

            def sleep(self, poll):
                self.ticks += 1
                if self.ticks == 3:
                    self.executor.paused = False

        task = WaitingTask()
        self.assertTrue(wait_while_paused(task, poll=0.05))
        self.assertEqual(task.ticks, 3)
        self.assertFalse(task.executor.paused)
        # A real exit flag breaks the wait without requiring a resume click.
        task = WaitingTask()
        task.exit = False
        task.exit_is_set = lambda: task.exit
        def stop_soon(poll):
            task.ticks += 1
            task.exit = True
        task.sleep = stop_soon
        self.assertFalse(wait_while_paused(task, poll=0.05))


class HeldInputTests(unittest.TestCase):
    def test_pydirect_raw_release_works_while_window_is_unfocused(self):
        from ok.device.interaction_methods import pydirect as backend
        from ok.device.interaction_methods.keys import MOUSEEVENTF_XUP, XBUTTON1

        interaction = object.__new__(backend.PyDirectInteraction)
        interaction.check_clickable = True
        interaction.hwnd_window = SimpleNamespace(is_foreground=lambda: False)
        self.assertFalse(interaction.clickable())

        with patch.object(backend, "pydirectinput") as direct, patch.object(
            backend, "user32"
        ) as user32:
            self.assertTrue(_raw_release(interaction, "key", "shift_l"))
            direct.keyUp.assert_called_once_with("shiftleft")

            self.assertTrue(_raw_release(interaction, "mouse", "left"))
            direct.mouseUp.assert_called_once_with(button=direct.LEFT)

            # The same primitive as PyDirectInteraction.send_key_up for an
            # extended mouse button, bypassing its clickable() gate.
            direct.keyUp.reset_mock()
            self.assertTrue(_raw_release(interaction, "key", "xbutton1"))
            direct.keyUp.assert_not_called()
            user32.mouse_event.assert_called_once_with(
                MOUSEEVENTF_XUP, 0, 0, XBUTTON1, 0
            )

        # An unrelated interaction must not be mistaken for the PyDirect backend.
        self.assertFalse(_raw_release(object(), "key", "space"))

    def test_child_session_raw_release_sends_agent_up_commands(self):
        class ChildSessionInteraction:
            __module__ = "ok.device.interaction_methods.child_session"

            def __init__(self):
                self.calls = []

            def mouse_up(self, key="left"):
                self.calls.append(("mouse_up", key))

            def send_key_up(self, key):
                self.calls.append(("send_key_up", key))

        executor = FakeExecutor()
        interaction = ChildSessionInteraction()
        executor.interaction = interaction
        mark_held(executor.current_task, "mouse", "Left")
        mark_held(executor.current_task, "key", "SPACE")
        # The agent releases inside the child session; no host focus gate applies.
        self.assertEqual(release_held_inputs(executor), 2)
        self.assertEqual(interaction.calls, [
            ("mouse_up", "left"), ("send_key_up", "space"),
        ])
        self.assertEqual(held_controls(executor), frozenset())

    def test_release_uses_raw_backend_clears_tracking_and_notifies_once(self):
        executor = FakeExecutor()
        listener_calls = []
        unregister = register_pause_listener(
            executor.current_task, lambda: listener_calls.append("released")
        )
        mark_held(executor.current_task, "mouse", "Left")
        mark_held(executor.current_task, "key", "SPACE")
        mark_held(executor.current_task, "key", "space")  # idempotent

        self.assertEqual(
            held_controls(executor), frozenset({("mouse", "left"), ("key", "space")})
        )
        self.assertEqual(release_held_inputs(executor), 2)
        self.assertEqual(executor.interaction.key_releases, ["left", "space"])
        self.assertEqual(listener_calls, ["released"])
        self.assertEqual(held_controls(executor), frozenset())
        self.assertEqual(release_held_inputs(executor), 0)
        self.assertEqual(executor.interaction.key_releases, ["left", "space"])
        self.assertEqual(listener_calls, ["released", "released"])

        # A caller may ask for release without resetting task listeners.
        mark_held(executor.current_task, "key", "space")
        self.assertEqual(release_held_inputs(executor, run_listeners=False), 1)
        self.assertEqual(listener_calls, ["released", "released"])
        unregister()
        unregister()
        mark_held(executor.current_task, "key", "space")
        self.assertEqual(release_held_inputs(executor), 1)
        self.assertEqual(listener_calls, ["released", "released"])

    def test_failing_listener_does_not_skip_other_release_work(self):
        executor = FakeExecutor()
        calls = []
        register_pause_listener(executor.current_task, lambda: 1 / 0)
        register_pause_listener(executor.current_task, lambda: calls.append("second"))
        mark_held(executor.current_task, "mouse", "left")
        self.assertEqual(release_held_inputs(executor), 1)
        self.assertEqual(calls, ["second"])
        self.assertEqual(held_controls(executor), frozenset())


class CoffeeHeldKeyTests(unittest.TestCase):
    def make_session(self):
        executor = FakeExecutor()
        task = executor.current_task
        task.downs = []
        task.ups = []
        task.presses = []
        task.frames = 0
        task._is_foreground = lambda: True
        task.exit_is_set = lambda: executor.exit_event.is_set()
        task.log_info = lambda message: None

        def down(name):
            task.downs.append(name)
            mark_held(task, "key", name)

        def up(name):
            task.ups.append(name)
            mark_released(task, "key", name)

        consumers = {}

        def register(_task, callback):
            consumers["callback"] = callback
            return lambda: consumers.pop("callback", None)

        task.register = register
        task.send_key_down = down
        task.send_key_up = up
        task.send_key = lambda name, **kw: task.presses.append(name)
        from src.coffee import adapter as coffee_adapter

        original = coffee_adapter.register_pause_listener
        coffee_adapter.register_pause_listener = register
        try:
            session = CoffeeSession(task)
        finally:
            coffee_adapter.register_pause_listener = original
        return executor, task, session, consumers

    def test_held_key_is_repressed_only_after_raw_release_and_once(self):
        executor, task, session, consumers = self.make_session()
        try:
            session.key_down("SPACE")
            self.assertEqual(task.downs, ["SPACE"])
            session._ensure_running()
            session._ensure_running()
            self.assertEqual(task.downs, ["SPACE"], "an already-down key must not be re-sent")
            self.assertEqual(session._physical_down, {"space"})

            # Pause-time release: first the raw backend release, then the
            # registered logical-reset listeners (as FocusPauseController does).
            self.assertEqual(release_held_inputs(executor), 1)
            consumers["callback"]()
            self.assertEqual(session._physical_down, set())
            self.assertEqual(session._down_keys, {"space": "SPACE"})

            session._ensure_running()
            self.assertEqual(task.downs, ["SPACE", "SPACE"])
            session._ensure_running()
            self.assertEqual(task.downs, ["SPACE", "SPACE"])

            session.key_up("space")
            self.assertEqual(task.ups, ["space"])
            self.assertEqual(session._down_keys, {})
            self.assertEqual(session._physical_down, set())
            session._ensure_running()
            self.assertEqual(task.downs, ["SPACE", "SPACE"])

            # Closing is idempotent and stops the pause callback.
            session.close()
            session.close()
            self.assertNotIn("callback", consumers)
        finally:
            session.close()


if __name__ == "__main__":
    unittest.main()
