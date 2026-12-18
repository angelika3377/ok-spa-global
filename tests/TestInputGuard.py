"""Offline tests for the shared input guard, durable action journal and gateway."""
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.action_gateway import ActionDenied, ActionGateway
from src.action_journal import ActionJournal
from src.estate import ESTATE, INCOME, EstateAction
from src.estate_guard import EstateGuard
from src.combat_input import send_lock_click
from src.input_guard import GuardDecision, InputGuard, held_user_controls, is_background_interaction
from src.tasks.foreground import ForegroundGuard


def _new_temp(testcase, name="journal.json"):
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name) / "configs" / name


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


class TestAutoEstateUserBusy(unittest.TestCase):
    def make_task(self):
        from tests.TestAutoEstateTask import READY
        from src.tasks.AutoEstateTask import AutoEstateTask
        task = AutoEstateTask(Mock(), None)
        task.config = dict(task.default_config)
        task.sleep = Mock()
        task.send_key = Mock()
        task.click_relative = Mock()
        task._is_foreground = lambda: True
        task.exit_is_set = Mock(return_value=False)
        task._guard = EstateGuard(_new_temp(self, "estate-guard.json"))
        return task, READY

    def test_user_holding_keys_aborts_before_arming_or_clicking(self):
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
        self.assertIsNone(task._guard.pending())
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
            self.assertIsNone(task._guard.pending())
            task.click_relative.assert_not_called()


class TestActionJournal(unittest.TestCase):
    def test_round_trip_kind_before_detail_and_verified_record(self):
        path = _new_temp(self)
        journal = ActionJournal(path)
        self.assertEqual(journal.load(), {"version": 1, "pending": None, "last_verified": None})
        journal.arm("plan", {"page": "plan"}, label="stage reward")
        pending = journal.load()["pending"]
        self.assertEqual(pending["kind"], "plan")
        self.assertEqual(pending["before"], {"page": "plan"})
        self.assertEqual(pending["label"], "stage reward")
        self.assertIn("armed_at", pending)
        with self.assertRaises(RuntimeError):
            journal.arm("plan")
        self.assertEqual(journal.load()["pending"]["kind"], "plan")  # still the first arm

        journal.confirm("plan", before={"page": "plan"}, after={"evidence": "receipt_overlay"},
                        note="receipt", label="stage reward")
        data = journal.load()
        self.assertIsNone(data["pending"])
        self.assertEqual(data["last_verified"]["kind"], "plan")
        self.assertEqual(data["last_verified"]["before"], {"page": "plan"})
        self.assertEqual(data["last_verified"]["after"], {"evidence": "receipt_overlay"})
        self.assertEqual(data["last_verified"]["note"], "receipt")
        self.assertEqual(data["last_verified"]["label"], "stage reward")
        written = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(written["version"], 1)

    def test_annotate_keeps_gate_closed_with_reason(self):
        journal = ActionJournal(_new_temp(self))
        journal.arm("roam", label="task 击败敌人")
        journal.annotate("button state unclear")
        pending = journal.pending()
        self.assertEqual(pending["uncertain"], "button state unclear")
        self.assertIn("checked_at", pending)
        self.assertEqual(pending["label"], "task 击败敌人")

    def test_missing_or_malformed_file_is_closed_and_never_crashes(self):
        path = _new_temp(self)
        journal = ActionJournal(path)
        self.assertIsNone(journal.pending())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json", encoding="utf-8")
        self.assertEqual(journal.pending(), {"invalid": True})
        path.write_text('{"pending": "oops"}', encoding="utf-8")
        self.assertEqual(journal.pending(), {"invalid": True})
        with self.assertRaises(RuntimeError):
            journal.arm("plan")
        path.write_text("[]", encoding="utf-8")
        self.assertEqual(journal.pending(), {"invalid": True})

    def test_unwritable_state_raises_before_any_click(self):
        path = _new_temp(self)
        path.parent.write_text("a file where the config directory should be", encoding="utf-8")
        journal = ActionJournal(path)
        with self.assertRaises(OSError):
            journal.arm("plan")

    def test_estate_guard_keeps_legacy_kind_and_error(self):
        path = _new_temp(self, "estate-guard.json")
        guard = EstateGuard(path)
        from dataclasses import dataclass

        @dataclass
        class Before:
            amount: tuple = (33, 0)
        guard.arm(Before())
        pending = guard.pending()
        self.assertEqual(pending["kind"], "ordinary_income")
        self.assertEqual(pending["before"], {"amount": [33, 0]})
        with self.assertRaises(RuntimeError) as caught:
            guard.arm(Before())
        self.assertIn("A pending estate submission already exists.", str(caught.exception))
        guard.confirm(Before(), {"after": 1}, "verified")
        data = guard.load()
        self.assertIsNone(data["pending"])
        self.assertEqual(data["last_verified"]["kind"], "ordinary_income")
        self.assertEqual(data["last_verified"]["after"], {"after": 1})
        self.assertEqual(data["last_verified"]["note"], "verified")


class TestActionGateway(unittest.TestCase):
    def gateway(self, controls=()):
        journal = ActionJournal(_new_temp(self))
        calls = []

        def runtime():
            calls.append(1)
            if controls:
                return GuardDecision.deny("user_busy", "holding " + ", ".join(controls))
            return GuardDecision.allow()
        return ActionGateway(journal, runtime_check=runtime), journal, calls

    def test_arm_closes_gate_and_confirm_opens_it_with_evidence(self):
        gateway, journal, calls = self.gateway()
        self.assertIsNone(gateway.pending())
        gateway.arm("roam", "task A")
        self.assertEqual(calls, [1])  # runtime check ran before arming
        self.assertEqual(journal.pending()["kind"], "roam")
        self.assertEqual(journal.pending()["label"], "task A")
        self.assertNotIn("active", json.loads(Path(journal.path).read_text(encoding="utf-8")))
        with self.assertRaises(ActionDenied) as caught:
            gateway.arm("plan", "stage reward")  # pending already -> refuse, no second input
        self.assertEqual(caught.exception.code, "guard")
        self.assertIn(str(journal.path), str(caught.exception))
        self.assertIsNone(gateway.active)  # a refused arm must not confirm the earlier claim
        self.assertEqual(journal.pending()["label"], "task A")

    def test_confirm_requires_active_claim_and_preserves_before(self):
        gateway, journal, _ = self.gateway()
        self.assertFalse(gateway.confirm("got_overlay"))
        journal.arm("plan", {"stage": 3}, label="stage reward")
        gateway.active = {"section": "plan", "label": "stage reward"}
        self.assertTrue(gateway.confirm("receipt_overlay", "已获得 shown"))
        data = journal.load()
        self.assertIsNone(data["pending"])
        self.assertEqual(data["last_verified"]["kind"], "plan")
        self.assertEqual(data["last_verified"]["before"], {"stage": 3})
        self.assertEqual(data["last_verified"]["after"]["evidence"], "receipt_overlay")
        self.assertEqual(data["last_verified"]["note"], "已获得 shown")

    def test_runtime_denial_or_store_failure_refuses_and_sends_nothing(self):
        gateway, journal, _ = self.gateway(controls=("Shift",))
        with self.assertRaises(ActionDenied) as caught:
            gateway.arm("plan", "stage reward")
        self.assertEqual(caught.exception.code, "user_busy")
        self.assertIsNone(journal.pending())

        path = _new_temp(self, "dir-guard.json")
        path.parent.write_text("a file where the config directory should be", encoding="utf-8")
        gateway = ActionGateway(ActionJournal(path))
        with self.assertRaises(ActionDenied) as caught:
            gateway.arm("plan", "stage reward")
        self.assertEqual(caught.exception.code, "guard_failed")
        self.assertIsNone(gateway.active)

    def test_uncertain_keeps_gate_closed_with_note(self):
        gateway, journal, _ = self.gateway()
        gateway.arm("plan", "stage reward")
        gateway.uncertain("receipt overlay never appeared")
        pending = journal.pending()
        self.assertEqual(pending["kind"], "plan")
        self.assertEqual(pending["uncertain"], "receipt overlay never appeared")
        self.assertIsNone(gateway.active)


if __name__ == "__main__":
    unittest.main()
