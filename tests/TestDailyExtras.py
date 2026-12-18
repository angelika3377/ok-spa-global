"""Offline fail-closed tests for optional OCR daily sign-in/mail modules."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.action_gateway import ActionGateway
from src.action_journal import ActionJournal
from src.daily_extras import DailyExtrasRunner
from src.daily_extras_reader import DailyExtrasReader
from src.daily_rewards import RewardsReport
from src.tasks.AutoDailyTask import AutoDailyTask
from tests.TestDailyRewards import (FakeOcrTask, FakeSession, blank, got_large,
                                    menu, ocr_box, world)


def full_box(text, cx, cy, width=60, height=20):
    """OCR coordinates for a whole-frame ROI (scale 1, origin 0, 0)."""
    return ocr_box(text, cx, cy, width, height, x0=0, y0=0, scale=1)


def signin_boxes(states=None, actions=None):
    states = states or ["已领取", "待领取", "已领取", "已领取", "待签到", "已领取", "已领取"]
    actions = [(430, 560)] if actions is None else actions
    boxes = [full_box("开幕签到", 220, 120)]
    boxes += [full_box(text, 300 + i * 100, 600) for i, text in enumerate(states)]
    boxes += [full_box("领取", x, y) for x, y in actions]
    return boxes


def mail_boxes(actions=(), labels=()):
    boxes = [full_box("邮件", 620, 80)]
    boxes += [full_box(text, 1000, 120) for text in actions]
    boxes += [full_box(text, 900, 150) for text in labels]
    return boxes


class TestDailyExtrasReader(unittest.TestCase):
    def test_signin_needs_seven_states_and_one_claim_per_ready_card(self):
        reader = DailyExtrasReader(task=FakeOcrTask(signin_boxes()))
        snap = reader.signin(blank())
        self.assertEqual(snap.kind, "ready")
        self.assertEqual(snap.point, (430, 560))  # action sits above the footer state
        self.assertEqual(snap.ready_x, 400)
        self.assertEqual(len(snap.states), 7)
        self.assertEqual(reader.signin_tab(blank()), None)

        for states, actions, kind in [
            (["已领取"] * 7, [None], "done"),
            (["已领取"] * 6 + ["待签到"], [None], "waiting"),
            (["待领取"] * 2 + ["已领取"] * 5, [(430, 560)], "unknown"),
            (["已领取", "待领取"] + ["已领取"] * 5, [None], "unknown"),
            (["已领取"] * 6, [None], "unknown"),
        ]:
            if actions == [None]:
                actual = signin_boxes(states, actions=[])
                # Remove the default ready card so non-ready fixtures do not gain one.
                actual = [box for box in actual
                          if not (box.name == "待领取" and box.name not in states)]
            else:
                actual = signin_boxes(states, actions)
            value = DailyExtrasReader(task=FakeOcrTask(actual)).signin(blank())
            self.assertEqual(value.kind, kind)
            if kind == "ready":
                self.assertIsNotNone(value.point)
            else:
                self.assertIsNone(value.point)

    def test_signin_ambiguous_or_misaligned_action_never_offers_a_click(self):
        for actions in ([], [(500, 560)], [(430, 560), (400, 640)], [(430, 300)]):
            reader = DailyExtrasReader(task=FakeOcrTask(signin_boxes(actions=actions)))
            value = reader.signin(blank())
            self.assertEqual(value.kind, "unknown")
            self.assertIsNone(value.point)
        below = signin_boxes(actions=[(400, 650)])
        self.assertEqual(DailyExtrasReader(task=FakeOcrTask(below)).signin(blank()).point,
                         (400, 650))
        self.assertIsNone(DailyExtrasReader(task=FakeOcrTask([full_box("领取", 100, 100)]))
                          .signin(blank()))

    def test_mail_only_offers_an_explicit_unique_claim_all_action(self):
        reader = DailyExtrasReader(task=FakeOcrTask(mail_boxes(["领取全部"])))
        value = reader.mail(blank())
        self.assertEqual((value.kind, value.point, value.label), ("ready", (1000, 120), "领取全部"))
        multiple = DailyExtrasReader(task=FakeOcrTask(mail_boxes(["领取全部", "一键领取"])))
        self.assertEqual(multiple.mail(blank()).kind, "unknown")
        self.assertIsNone(multiple.mail(blank()).point)
        self.assertEqual(DailyExtrasReader(task=FakeOcrTask(mail_boxes(labels=["已领取"])))
                         .mail(blank()).kind, "done")
        self.assertEqual(DailyExtrasReader(task=FakeOcrTask(mail_boxes(labels=["未读"])))
                         .mail(blank()).kind, "idle")
        self.assertIsNone(DailyExtrasReader(task=FakeOcrTask(mail_boxes(["领取全部"])[1:]))
                          .mail(blank()))
        stray = DailyExtrasReader(task=FakeOcrTask([full_box("领取全部", 900, 600)]))
        self.assertIsNone(stray.mail(blank()))

    def test_menu_and_event_tab_require_a_unique_label_on_the_expected_screen(self):
        boxes = [full_box("活动", 200, 400), full_box("邮件", 700, 300)]
        reader = DailyExtrasReader(task=FakeOcrTask(boxes))
        frame = menu()
        self.assertEqual(reader.menu_entry(frame, "signin"), (200, 400))
        self.assertEqual(reader.menu_entry(frame, "mail"), (700, 300))
        self.assertIsNone(reader.menu_entry(world(), "signin"))
        duplicate = DailyExtrasReader(task=FakeOcrTask(boxes + [full_box("活动", 300, 430)]))
        self.assertIsNone(duplicate.menu_entry(frame, "signin"))
        self.assertEqual(duplicate.menu_entry(frame, "mail"), (700, 300))
        self.assertIsNone(reader.menu_entry(frame, "unknown"))

        tabs = DailyExtrasReader(task=FakeOcrTask([
            full_box("十四日推演", 150, 280), full_box("开幕签到", 250, 230),
        ]))
        self.assertEqual(tabs.signin_tab(blank()), (250, 230))
        no_parent_tab = DailyExtrasReader(task=FakeOcrTask([full_box("开幕签到", 250, 230)]))
        self.assertIsNone(no_parent_tab.signin_tab(blank()))
        doubled = DailyExtrasReader(task=FakeOcrTask([
            full_box("十四日推演", 150, 280), full_box("开幕签到", 250, 230),
            full_box("开幕签到", 350, 230),
        ]))
        self.assertIsNone(doubled.signin_tab(blank()))


class StateOcr:
    def __init__(self, state):
        self.state = state

    def ocr(self, frame=None, threshold=None):
        return list(self.state["boxes"])


class TestDailyExtrasRunner(unittest.TestCase):
    def make_gateway(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.journal = ActionJournal(Path(temp.name) / "configs" / "daily-guard.json")
        return ActionGateway(self.journal)

    def full_harness(self, gateway):
        st = {"screen": "world", "boxes": [], "return_after_got": None}
        ocr = StateOcr(st)
        pages = blank()
        receipt = got_large()
        # Build callbacks before the session exists; they receive it as ``s``.
        def show(s, screen):
            st["screen"] = screen
            if screen == "world":
                st["boxes"] = []
                s.frame = world()
            elif screen == "menu":
                st["boxes"] = [full_box("活动", 200, 400), full_box("邮件", 700, 300)]
                s.frame = menu()
            elif screen == "got":
                st["boxes"] = []
                s.frame = receipt
            elif screen == "signin_ready":
                st["boxes"] = signin_boxes()
                s.frame = pages
            elif screen == "signin_done":
                st["boxes"] = signin_boxes(["已领取"] * 7, actions=[])
                s.frame = pages
            elif screen == "mail_ready":
                st["boxes"] = mail_boxes(["领取全部"])
                s.frame = pages
            elif screen == "mail_done":
                st["boxes"] = mail_boxes(labels=["已领取全部"])
                s.frame = pages

        def on_press(s, key):
            if key != "esc":
                return
            if st["screen"] == "world":
                show(s, "menu")
            else:
                show(s, "world")

        def on_click(s, x, y):
            if st["screen"] == "menu" and (x, y) == (200, 400):
                show(s, "signin_ready")
            elif st["screen"] == "menu" and (x, y) == (700, 300):
                show(s, "mail_ready")
            elif st["screen"] == "signin_ready" and (x, y) == (430, 560):
                self.assertEqual(gateway.pending()["kind"], "signin")
                st["return_after_got"] = "signin_done"
                show(s, "got")
            elif st["screen"] == "mail_ready" and (x, y) == (1000, 120):
                self.assertEqual(gateway.pending()["kind"], "mail")
                st["return_after_got"] = "mail_done"
                show(s, "got")
            elif st["screen"] == "got" and (x, y) == (640, 661):
                # The receipt was already read and recorded before dismissal.
                self.assertIsNone(gateway.pending())
                show(s, st["return_after_got"])

        session = FakeSession(world(), on_click, on_press)
        show(session, "world")
        return session, ocr, st

    def test_full_signin_and_mail_flow_closes_guard_only_after_proof(self):
        gateway = self.make_gateway()
        session, ocr, _ = self.full_harness(gateway)
        report = DailyExtrasRunner(session, reader=DailyExtrasReader(task=ocr),
                                   stability_timeout=.05, poll=.001, gateway=gateway).run()
        self.assertEqual(report.outcome, "completed", report.reason)
        self.assertTrue(report.claim_confirmed)
        self.assertFalse(report.guard_pending)
        self.assertTrue(report.returned_home)
        self.assertEqual(report.sections, {"signin": "claimed", "mail": "claimed"})
        self.assertEqual(session.clicks,
                         [(200, 400), (430, 560), (640, 661),
                          (700, 300), (1000, 120), (640, 661)])
        # Leave the hub after sign-in, open the menu for mail, then leave the
        # mailbox after its receipt; the initial Escape opens the menu.
        self.assertEqual(session.keys, ["esc", "esc", "esc", "esc"])
        self.assertIsNone(self.journal.pending())
        self.assertEqual(self.journal.load()["last_verified"]["kind"], "mail")

    def test_pending_guard_blocks_both_modules_without_input(self):
        gateway = self.make_gateway()
        self.journal.arm("mail", None, label="previous mail")
        session = FakeSession(world())
        report = DailyExtrasRunner(session, stability_timeout=.05, poll=.001,
                                   gateway=gateway).run()
        self.assertEqual(report.outcome, "blocked")
        self.assertTrue(report.guard_pending)
        self.assertEqual(report.sections, {"signin": "blocked", "mail": "blocked"})
        self.assertEqual((session.clicks, session.keys), ([], []))

    def test_ambiguous_signin_menu_entry_stops_without_a_claim(self):
        gateway = self.make_gateway()
        state = {
            "screen": "world",
            "boxes": [full_box("活动", 200, 400), full_box("活动", 300, 430)],
        }
        session = FakeSession(world())

        def on_press(s, key):
            if key == "esc":
                state["screen"] = "menu" if state["screen"] == "world" else "world"
                s.frame = menu() if state["screen"] == "menu" else world()

        session.on_press = on_press
        report = DailyExtrasRunner(session, reader=DailyExtrasReader(task=StateOcr(state)),
                                   stability_timeout=.05, poll=.001, sections=["signin"],
                                   gateway=gateway).run()
        self.assertEqual(report.outcome, "failed")
        self.assertFalse(report.claim_confirmed)
        self.assertIn("not unambiguous", report.reason)
        self.assertEqual(session.clicks, [])
        self.assertIsNone(self.journal.pending())

    def test_interrupted_claim_leaves_durable_guard_and_reports_it_pending(self):
        gateway = self.make_gateway()
        session, ocr, st = self.full_harness(gateway)
        original_click = session.click

        def stop_after_claim(x, y):
            original_click(x, y)
            if x == 430 and y == 560:
                session.stopped_flag = True

        session.click = stop_after_claim
        report = DailyExtrasRunner(session, reader=DailyExtrasReader(task=ocr),
                                   stability_timeout=.05, poll=.001, sections=["signin"],
                                   gateway=gateway).run()
        self.assertEqual(report.outcome, "stopped")
        self.assertTrue(report.guard_pending)
        self.assertFalse(report.claim_confirmed)
        self.assertIsNone(report.sections.get("signin"))
        self.assertIn("signin", self.journal.pending()["kind"])
        self.assertEqual(session.clicks.count((430, 560)), 1)


class TestDailyExtrasAggregation(unittest.TestCase):
    def make_task(self):
        task = AutoDailyTask(Mock(), None)
        task.config = dict(task.default_config)
        task.info_set = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.sleep = Mock()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        task._reports_dir = lambda: self.temp / "reports" / "daily"
        from src.estate_guard import EstateGuard
        task._guard = EstateGuard(self.temp / "configs" / "estate-guard.json")
        return task

    def saved_report(self):
        files = list((self.temp / "reports" / "daily").glob("*.json"))
        self.assertEqual(len(files), 1)
        import json
        return json.loads(files[0].read_text(encoding="utf-8"))

    def test_opt_in_defaults_false_validate_bool_and_independent_switches(self):
        task = self.make_task()
        for key in ("Claim Sign-in Rewards", "Claim Mail Rewards"):
            self.assertIs(task.default_config[key], False)
            self.assertIn(key, task.config_description)
            self.assertIsNone(task.validate_config(key, True))
            self.assertIsNotNone(task.validate_config(key, "yes"))
        task.config.update({"Claim Sign-in Rewards": True, "Claim Mail Rewards": True})
        self.assertEqual(task._extra_sections(), ["signin", "mail"])
        # The legacy master was migrated once.  After migration it is inert:
        # the individually visible switches alone decide what runs.
        task.config["Claim Daily Rewards"] = False
        self.assertEqual(task._extra_sections(), ["signin", "mail"])
        task.config["Claim Mail Rewards"] = False
        self.assertEqual(task._extra_sections(), ["signin"])
        task.config["Claim Daily Rewards"] = True
        task.config["Read Only (No Claim)"] = True
        self.assertIn("Read Only", task._rewards_skip_reason(Mock()))

    def test_extras_run_after_rewards_and_aggregate_completion(self):
        task = self.make_task()
        task.config["Read Only (No Claim)"] = False
        task.config["Claim Mail Rewards"] = True
        from src.tasks.AutoDailyTask import ModuleResult

        def fake_estate():
            run = Mock()
            run.succeeded = True
            run.home = True
            run.confirmed = True
            run.notes = []
            run.outcome = "verified"
            run.report.return_value = "estate ok"
            task._report(run)
            return True

        rewards = RewardsReport(outcome="completed", returned_home=True, claim_confirmed=True,
                                sections={"roam": "nothing_ready", "pass": "nothing_ready",
                                          "plan": "nothing_ready"})
        extras = RewardsReport(outcome="completed", returned_home=True, claim_confirmed=True,
                               sections={"mail": "claimed"})
        with patch.object(AutoDailyTask.__mro__[1], "run", side_effect=lambda: fake_estate()), \
                patch("src.tasks.AutoDailyTask.DailyRewardsRunner") as rewards_runner, \
                patch("src.tasks.AutoDailyTask.DailyExtrasRunner") as extras_runner, \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            rewards_runner.return_value.run.return_value = rewards
            extras_runner.return_value.run.return_value = extras
            self.assertTrue(task.run())
        self.assertEqual(rewards_runner.call_args.kwargs["sections"], ["roam", "pass", "plan"])
        self.assertEqual(extras_runner.call_args.kwargs["sections"], ["mail"])
        report = self.saved_report()
        self.assertEqual(report["status"], "completed")
        self.assertEqual([m["module"] for m in report["modules"]],
                         ["city_estate", "daily_rewards", "daily_extras"])
        self.assertEqual(report["modules"][2]["outcome"], "mail=claimed")

    def test_failed_rewards_skip_extras(self):
        task = self.make_task()
        task.config["Read Only (No Claim)"] = False
        task.config["Claim Sign-in Rewards"] = True
        from src.estate import EstateRun

        def fake_estate():
            run = EstateRun(0)
            run.outcome = "verified"
            run.home = True
            run.confirmed = True
            run.notes = []
            task._report(run)
            return run.succeeded

        failed = RewardsReport(outcome="partial", returned_home=True, claim_confirmed=True,
                               sections={"roam": "claimed"})
        with patch.object(AutoDailyTask.__mro__[1], "run", side_effect=lambda: fake_estate()), \
                patch("src.tasks.AutoDailyTask.DailyRewardsRunner") as rewards_runner, \
                patch("src.tasks.AutoDailyTask.DailyExtrasRunner") as extras_runner, \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            rewards_runner.return_value.run.return_value = failed
            self.assertFalse(task.run())
        extras_runner.assert_not_called()
        self.assertIn(
            "Skipped remaining daily steps after Daily rewards ended as partial: signin.",
            self.saved_report()["message"],
        )


if __name__ == "__main__":
    unittest.main()
