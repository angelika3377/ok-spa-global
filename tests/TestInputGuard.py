"""Offline tests for the shared input guard."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.estate import ESTATE, INCOME, EstateAction
from src.combat_input import send_lock_click
from src.input_guard import (
    GuardDecision,
    InputGuard,
    held_user_controls,
    is_background_interaction,
    is_child_session_interaction,
)
from src.tasks.foreground import ForegroundGuard

class TestInputGuard(unittest.TestCase):
    def guard(self, *, stopped=False, foreground=True, controls=()):
        return InputGuard(stopped=lambda: stopped, foreground=lambda: foreground,
                          user_controls=lambda: controls)

    def test_allows_when_running_in_foreground_and_user_idle(self):
        decision = self.guard().check()
        self.assertTrue(decision.ok)
        self.assertEqual((decision.code, decision.detail), ("", ""))

    def test_stopped_task_denies_input(self):
        decision = self.guard(stopped=True).check()
        self.assertFalse(decision.ok)
        self.assertEqual(decision.code, "stopped")
        self.assertIn("no further input", decision.detail)

    def test_background_window_denies_input(self):
        decision = self.guard(foreground=False).check()
        self.assertFalse(decision.ok)
        self.assertEqual(decision.code, "not_foreground")
        self.assertIn("no input", decision.detail)

    def test_held_modifier_or_mouse_button_denies_input(self):
        decision = self.guard(controls=("Shift", "Left mouse button")).check()
        self.assertFalse(decision.ok)
        self.assertEqual(decision.code, "user_busy")
        self.assertIn("Shift", decision.detail)
        self.assertIn("Left mouse button", decision.detail)

    def test_probe_failure_fails_closed(self):
        def boom():
            raise RuntimeError("probe failed")
        guard = InputGuard(stopped=lambda: False, foreground=lambda: True, user_controls=boom)
        decision = guard.check()
        self.assertFalse(decision.ok)
        self.assertEqual(decision.code, "guard_error")
        self.assertIn("no input", decision.detail)

    def test_held_user_controls_returns_names(self):
        self.assertIsInstance(held_user_controls(), tuple)


class TestStationaryClickSupport(unittest.TestCase):
    def test_only_real_foreground_backends_click_at_the_current_cursor(self):
        from src.combat_input import supports_stationary_click

        pynput = type("PynputInteraction", (), {
            "__module__": "ok.device.interaction_methods.pynput",
        })
        pydirect = type("PyDirectInteraction", (), {
            "__module__": "ok.device.interaction_methods.pydirect",
        })

        class DerivedPynput(pynput):
            pass

        self.assertTrue(supports_stationary_click(pynput()))
        self.assertTrue(supports_stationary_click(pydirect()))
        self.assertTrue(supports_stationary_click(DerivedPynput()))
        post_message = type("PostMessageInteraction", (), {
            "__module__": "ok.device.interaction_methods.post_message",
        })
        self.assertFalse(supports_stationary_click(None))
        self.assertFalse(supports_stationary_click(Mock()))
        self.assertFalse(supports_stationary_click(post_message()))


class _Window:
    hwnd = 0x1234

    def __init__(self, foreground=True):
        self._foreground = foreground

    def is_foreground(self):
        return self._foreground


class _Task(ForegroundGuard):
    def __init__(self, window=None, interaction=None):
        self.hwnd = window or _Window()
        self.executor = SimpleNamespace(paused=False, interaction=interaction)
        self.stopped = False

    def exit_is_set(self):
        return self.stopped


class TestForegroundGuardWiring(unittest.TestCase):
    def test_foreground_task_checks_real_window_and_user_controls(self):
        task = _Task()
        with patch("src.input_guard.held_user_controls", return_value=()):
            self.assertTrue(task._input_guard_check().ok)
        with patch("src.input_guard.held_user_controls", return_value=("Alt",)):
            decision = task._input_guard_check()
        self.assertFalse(decision.ok)
        self.assertEqual(decision.code, "user_busy")

    def test_failed_probe_or_missing_window_handling(self):
        task = _Task()
        with patch("src.input_guard.held_user_controls", side_effect=RuntimeError("no win32")):
            decision = task._input_guard_check()
        self.assertFalse(decision.ok)
        self.assertEqual(decision.code, "user_busy")  # ("unknown",) is reported as held

        mock_window = SimpleNamespace(hwnd=Mock(), is_foreground=lambda: True)
        self.assertEqual(_Task(mock_window)._user_controls_probe(), ())

    def test_paused_or_hidden_window_denies(self):
        task = _Task()
        task.executor.paused = True
        self.assertEqual(task._input_guard_check().code, "not_foreground")
        task = _Task(_Window(foreground=False))
        self.assertEqual(task._input_guard_check().code, "not_foreground")
        task = _Task()
        task.stopped = True
        self.assertEqual(task._input_guard_check().code, "stopped")
        task = _Task()
        task.enabled = False
        self.assertEqual(task._input_guard_check().code, "stopped")

    def test_post_message_allows_background_window_but_not_paused_task(self):
        interaction = PostMessageInteraction()
        self.assertTrue(is_background_interaction(interaction))
        self.assertFalse(is_background_interaction(object()))
        task = _Task(_Window(foreground=False), interaction=interaction)
        with patch("src.input_guard.held_user_controls", return_value=("Shift",)):
            # 用户在其他窗口按住键不会影响发给后台游戏的窗口消息。
            self.assertTrue(task._input_guard_check().ok)
        task.executor.paused = True
        self.assertEqual(task._input_guard_check().code, "not_foreground")

    def test_post_message_still_respects_user_input_when_game_is_foreground(self):
        task = _Task(_Window(foreground=True), interaction=PostMessageInteraction())
        with patch("src.input_guard.held_user_controls", return_value=("Alt",)):
            self.assertEqual(task._input_guard_check().code, "user_busy")

    def test_send_lock_click_posts_move_and_middle_button_hold(self):
        interaction = PostMessageInteraction()
        send_lock_click("middle", hold_seconds=0, interaction=interaction)
        self.assertEqual(interaction.events, [
            ("move", 960, 540), ("mouse_down", "middle"), ("mouse_up", "middle"),
        ])

    def test_send_lock_click_reads_real_capture_size(self):
        interaction = PostMessageInteraction()
        del PostMessageInteraction.width
        try:
            interaction.capture = SimpleNamespace(width=2304, height=1296)
            send_lock_click("middle", hold_seconds=0, interaction=interaction)
        finally:
            PostMessageInteraction.width = 1920
        self.assertEqual(interaction.events[0], ("move", 1152, 648))

    def test_background_training_turn_posts_mouse_moves(self):
        from src.training_flow import TrainingFlow
        interaction = PostMessageInteraction()
        interaction.capture = SimpleNamespace(width=1920, height=1080)
        task = SimpleNamespace(executor=SimpleNamespace(interaction=interaction))
        flow = TrainingFlow(task, SimpleNamespace(foreground=Mock(side_effect=AssertionError), sleep=Mock()),
                            "实战锻炼", Mock())
        flow._turn("right_small")
        self.assertEqual(interaction.events, [("move", 960, 540), ("move", 1560, 540)])
        flow._turn("left")
        self.assertEqual(interaction.events[-2:], [("move", 1808, 540), ("move", 8, 540)])


class PostMessageInteraction:
    """Minimal double for ok-script's background backend (no Win32 calls)."""
    __module__ = "ok.device.interaction_methods.post_message"
    width = 1920
    height = 1080

    def __init__(self):
        self.events = []

    def move(self, x, y):
        self.events.append(("move", x, y))

    def mouse_down(self, key="left"):
        self.events.append(("mouse_down", key))

    def mouse_up(self, key="left"):
        self.events.append(("mouse_up", key))


class TestChildSessionSupport(unittest.TestCase):
    """ok-script's ChildSession backend acts inside the child session, not on the host."""

    def test_child_session_interaction_is_matched_by_class_path(self):
        self.assertTrue(is_child_session_interaction(ChildSessionInteraction()))
        self.assertFalse(is_child_session_interaction(PostMessageInteraction()))
        self.assertFalse(is_child_session_interaction(object()))
        self.assertFalse(is_child_session_interaction(None))

    def test_send_lock_click_uses_agent_instead_of_host_pynput(self):
        interaction = ChildSessionInteraction()
        interaction.capture = SimpleNamespace(width=2304, height=1296)
        # Any attempt to import pynput would fail: the host mouse must not be used.
        with patch.dict(sys.modules, {"pynput": None, "pynput.mouse": None}):
            send_lock_click("middle", hold_seconds=0, interaction=interaction)
            send_lock_click("right", hold_seconds=0, interaction=interaction)
        self.assertEqual(interaction.events, [
            ("move", 1152, 648), ("mouse_down", "middle"), ("mouse_up", "middle"),
            ("move", 1152, 648), ("mouse_down", "right"), ("mouse_up", "right"),
        ])

    def test_child_session_training_turn_moves_the_cursor_inside_the_child_session(self):
        from src.training_flow import TrainingFlow

        interaction = ChildSessionInteraction()
        interaction.capture = SimpleNamespace(width=1920, height=1080)
        guard = Mock()
        task = SimpleNamespace(executor=SimpleNamespace(interaction=interaction))
        flow = TrainingFlow(
            task,
            SimpleNamespace(foreground=Mock(side_effect=AssertionError), sleep=Mock()),
            "实战锻炼", guard,
        )
        flow._turn("right_small")
        self.assertEqual(interaction.events, [("move", 960, 540), ("move_relative", 600, 0)])
        flow._turn("left")
        self.assertEqual(interaction.events[-2:], [("move", 1808, 540), ("move_relative", -1800, 0)])
        # Guarded before and after each turn, exactly like the host foreground path.
        self.assertEqual(guard.call_count, 4)

    def test_child_session_training_turn_refuses_a_non_16_9_capture(self):
        from src.training_flow import TrainingFlow

        interaction = ChildSessionInteraction()
        interaction.capture = SimpleNamespace(width=1920, height=1200)
        task = SimpleNamespace(executor=SimpleNamespace(interaction=interaction))
        flow = TrainingFlow(
            task,
            SimpleNamespace(foreground=Mock(side_effect=AssertionError), sleep=Mock()),
            "实战锻炼", Mock(),
        )
        with self.assertRaisesRegex(RuntimeError, "16:9"):
            flow._turn("right")
        self.assertEqual(interaction.events, [])


class ChildSessionInteraction:
    """Minimal double for ok-script's child-session backend (no agent calls)."""
    __module__ = "ok.device.interaction_methods.child_session"

    def __init__(self):
        self.events = []
        self.capture = SimpleNamespace(width=1920, height=1080)

    def move(self, x, y):
        self.events.append(("move", x, y))

    def move_relative(self, dx, dy):
        self.events.append(("move_relative", dx, dy))

    def mouse_down(self, key="left"):
        self.events.append(("mouse_down", key))

    def mouse_up(self, key="left"):
        self.events.append(("mouse_up", key))


class TestAutoEstateUserBusy(unittest.TestCase):
    def make_task(self):
        from tests.TestAutoEstateTask import READY
        from src.tasks.AutoEstateTask import AutoEstateTask
        task = AutoEstateTask(Mock(), None)
        task._enabled = True  # executor enables a task before run()
        task.config = dict(task.default_config)
        task.sleep = Mock()
        task.send_key = Mock()
        task.click_relative = Mock()
        task._is_foreground = lambda: True
        task.exit_is_set = Mock(return_value=False)
        return task, READY

    def test_user_holding_keys_aborts_before_clicking(self):
        from src.estate import EstateRun
        task, ready = self.make_task()
        run = EstateRun(0, step_timeout=10)
        run.before = ready
        run.pending = INCOME
        task._observe = lambda: SimpleNamespace(view=ready, buttons={INCOME: (371, 120)}, reason="")
        task._input_guard_check = lambda: GuardDecision.deny("user_busy", "The user is holding Shift; no synthetic input was sent.")
        clock = [0.0]
        task._now = lambda: clock[0]
        task.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        action = EstateAction("click", INCOME, (370, 116), ESTATE)
        self.assertFalse(task._execute(action, run))
        self.assertEqual(run.outcome, "input_guard")
        self.assertIn("Shift", " ".join(run.notes))
        task.click_relative.assert_not_called()

    def test_released_button_is_followed_by_a_fresh_read_and_the_click(self):
        from tests.TestAutoEstateTask import reading
        from src.estate import EstateRun
        task, ready = self.make_task()
        run = EstateRun(0, step_timeout=10)
        run.before = ready
        run.pending = INCOME
        events = []
        answers = [GuardDecision.deny("user_busy", "held")] * 3
        task._input_guard_check = lambda: (
            events.append("held") or answers.pop() if answers else GuardDecision.allow())
        task._observe = lambda: events.append("read") or reading(ready, {INCOME: (371, 120)})
        action = EstateAction("click", INCOME, (370, 116), ESTATE)
        self.assertTrue(task._execute(action, run))
        self.assertEqual(events, ["held"] * 3 + ["read"])
        task.click_relative.assert_called_once()

    def test_stopped_or_background_maps_to_its_own_outcome(self):
        from tests.TestAutoEstateTask import reading
        from src.estate import EstateRun
        for code in ("stopped", "not_foreground"):
            task, ready = self.make_task()
            run = EstateRun(0, step_timeout=10)
            run.before = ready
            run.pending = INCOME
            task._observe = lambda: reading(ready, {INCOME: (371, 120)})
            task._input_guard_check = lambda code=code: GuardDecision.deny(code, "denied")
            action = EstateAction("click", INCOME, (370, 116), ESTATE)
            self.assertFalse(task._execute(action, run))
            self.assertEqual(run.outcome, code)
            task.click_relative.assert_not_called()


class TestHostButtonProbes(unittest.TestCase):
    """The Win32 state probes AutoBattle uses to notice an interrupted hold."""

    def _with_states(self, states):
        import ctypes
        reads = []

        def get_async_key_state(vk):
            reads.append(vk)
            return states.get(vk, 0)

        user32 = SimpleNamespace(GetAsyncKeyState=get_async_key_state)
        return patch.object(ctypes, "windll", SimpleNamespace(user32=user32), create=True), reads

    def test_left_button_down_uses_the_high_bit(self):
        from src.combat_input import host_left_button_down

        patcher, reads = self._with_states({0x01: 0x8000})
        with patcher:
            self.assertTrue(host_left_button_down())
        self.assertEqual(reads, [0x01])
        patcher, _ = self._with_states({0x01: 0x0001})
        with patcher:
            self.assertFalse(host_left_button_down())
        patcher, _ = self._with_states({0x01: 0xFF80})
        with patcher:
            self.assertTrue(host_left_button_down())

    def test_left_button_down_is_none_without_win32_state(self):
        import ctypes
        from src.combat_input import host_left_button_down

        def boom(vk):
            raise OSError("no desktop")

        with patch.object(ctypes, "windll", SimpleNamespace(
                user32=SimpleNamespace(GetAsyncKeyState=boom)), create=True):
            self.assertIsNone(host_left_button_down())

    def test_drain_reports_only_controls_pressed_since_the_last_read(self):
        from src.combat_input import drain_interrupt_presses

        patcher, reads = self._with_states({0x02: 0x0001, 0x10: 0x0001})
        with patcher:
            self.assertEqual(drain_interrupt_presses(), ("right_button", "shift"))
        self.assertEqual(reads, [0x02, 0x10])
        # The down bit alone (key still held, already read) is not a new press.
        patcher, _ = self._with_states({0x02: 0x8000, 0x10: 0x8001})
        with patcher:
            self.assertEqual(drain_interrupt_presses(), ("shift",))
        patcher, _ = self._with_states({})
        with patcher:
            self.assertEqual(drain_interrupt_presses(), ())

    def test_drain_is_none_when_state_cannot_be_read(self):
        import ctypes
        from src.combat_input import drain_interrupt_presses

        def boom(vk):
            raise OSError("no desktop")

        with patch.object(ctypes, "windll", SimpleNamespace(
                user32=SimpleNamespace(GetAsyncKeyState=boom)), create=True):
            self.assertIsNone(drain_interrupt_presses())

    def test_clear_consumes_pending_presses(self):
        from src.combat_input import clear_interrupt_presses

        patcher, reads = self._with_states({0x02: 0x0001})
        with patcher:
            clear_interrupt_presses()
        self.assertEqual(reads, [0x02, 0x10])


if __name__ == "__main__":
    unittest.main()
