"""Offline tests: daily reward claims are armed before the click and verified after."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.action_gateway import ActionGateway
from src.action_journal import ActionJournal
from src.daily_rewards import (DailyRewardsRunner, DEFAULT_DAILY_GUARD_PATH,
                               RewardsError, RewardsReport, TaskRewardsSession)
from src.daily_rewards_reader import RewardsReader
from src.input_guard import GuardDecision
from src.tasks.AutoDailyTask import AutoDailyTask
from tests.TestDailyRewards import (FakeOcrTask, FakeSession, finished_roam, got,
                                     menu, ocr_box, pass_frame, plan_frame, roam, tier_frame,
                                     world)


def make_journal(testcase):
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    return ActionJournal(Path(tmp.name) / "configs" / "daily-guard.json")


class TestDailyClaimGuard(unittest.TestCase):
    def test_pending_claim_blocks_run_without_any_input(self):
        journal = make_journal(self)
        journal.arm("plan", None, label="stage reward")
        gateway = ActionGateway(journal)
        session = FakeSession(world())
        report = DailyRewardsRunner(session, stability_timeout=0.05, poll=0.001,
                                    gateway=gateway).run()
        self.assertEqual(report.outcome, "blocked")
        self.assertTrue(report.guard_pending)
        self.assertFalse(report.claim_confirmed)
        self.assertFalse(report.returned_home)
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.keys, [])
        self.assertEqual(report.sections, {"roam": "blocked", "pass": "blocked", "plan": "blocked"})
        self.assertIn(str(journal.path), report.reason)
        self.assertEqual(journal.pending()["kind"], "plan")
        self.assertEqual(journal.pending()["label"], "stage reward")

    def rechecked(self, kind, label, **readings):
        """Run the roam section with an interrupted claim and a scripted page."""
        journal = make_journal(self)
        journal.arm(kind, None, label=label)
        session = Mock()
        session.input_ready.return_value = (True, "", "")
        session.stopped.return_value = False
        reader = Mock(**{f"{name}.return_value": value for name, value in readings.items()})
        runner = DailyRewardsRunner(session, reader=reader, stability_timeout=0.05, poll=0.001,
                                    sections=["roam"], gateway=ActionGateway(journal))
        runner._capture = Mock(return_value=object())
        runner._open_roam = Mock()
        runner._home = Mock(return_value=True)
        runner._roam = Mock(side_effect=lambda: self.assertIsNone(journal.pending()))
        return runner.run(), runner, journal

    def test_interrupted_roam_claim_is_settled_from_the_page(self):
        row = ("Login", 1028, 244)
        for kind, label, readings, note in (
            ("roam", "task Login", {"finished_task": ()}, "already collected"),
            ("roam", "task Login", {"finished_task": ("Other", 1028, 244)}, "already collected"),
            ("roam", "task Login", {"finished_task": row}, "still claimable"),
            ("roam", "activity tier 20", {"activity_step": ()}, "already collected"),
            ("roam", "activity tier 20", {"activity_step": (20, 219, 459)}, "still claimable"),
            ("roam", "activity tier 100", {"activity_step": "complete"}, "already collected"),
            ("vitality", "Combat Training x2", {"vitality_row": (1028, 244, 60)}, "now 60/150"),
            ("vitality", "Combat Training x1", {"vitality_row": ()}, "goal already complete"),
        ):
            with self.subTest(label=label, readings=readings):
                report, runner, journal = self.rechecked(kind, label, **readings)
                self.assertEqual(report.outcome, "completed")
                runner._roam.assert_called_once()
                runner.session.click.assert_not_called()
                self.assertIn(note, journal.load()["last_verified"]["note"])

    def test_unreadable_page_keeps_the_interrupted_claim_closed(self):
        report, runner, journal = self.rechecked("vitality", "Combat Training x2",
                                                 vitality_row=None)
        self.assertTrue(report.guard_pending)
        runner._roam.assert_not_called()
        runner.session.click.assert_not_called()
        self.assertEqual(journal.pending()["label"], "Combat Training x2")

    def test_disabled_sections_stay_disabled_when_blocked(self):
        journal = make_journal(self)
        journal.arm("roam", None, label="task A")
        gateway = ActionGateway(journal)
        session = FakeSession(world())
        report = DailyRewardsRunner(session, stability_timeout=0.05, poll=0.001,
                                    sections=["plan"], gateway=gateway).run()
        self.assertEqual(report.outcome, "blocked")
        self.assertEqual(report.sections, {"roam": "disabled", "pass": "disabled", "plan": "blocked"})
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.keys, [])

    def test_stage_plan_claim_arms_before_click_and_opens_on_receipt(self):
        journal = make_journal(self)
        gateway = ActionGateway(journal)
        frames = {"world": world(), "menu": menu(), "plan_ready": plan_frame(ready=True),
                  "plan0": plan_frame(), "got": got()}
        seen = {}

        def on_press(s, key):
            if key == "esc" and s.frame is frames["world"]:
                s.frame = frames["menu"]
            elif key == "esc":
                s.frame = frames["world"]

        def on_click(s, x, y):
            if (x, y) == (519, 399) and s.frame is frames["menu"]:
                s.frame = frames["plan_ready"]
            elif (x, y) == (157, 562):
                seen["at_claim_click"] = journal.pending()
                s.frame = frames["got"]
            elif (x, y) == (640, 661):
                seen["at_dismiss"] = journal.pending()
                s.frame = frames["plan0"]

        session = FakeSession(frames["world"], on_click, on_press)
        report = DailyRewardsRunner(session, stability_timeout=0.05, poll=0.001,
                                    sections=["plan"], gateway=gateway).run()
        self.assertEqual(report.outcome, "completed")
        self.assertTrue(report.claim_confirmed)
        self.assertEqual(report.sections["plan"], "claimed")
        self.assertEqual(seen["at_claim_click"]["kind"], "plan")
        self.assertEqual(seen["at_claim_click"]["label"], "stage reward")
        # Still closed while the receipt overlay is on screen.
        self.assertEqual(seen["at_dismiss"]["kind"], "plan")
        data = journal.load()
        self.assertIsNone(data["pending"])
        self.assertEqual(data["last_verified"]["kind"], "plan")
        self.assertEqual(data["last_verified"]["after"]["evidence"], "receipt_overlay")
        self.assertEqual(data["last_verified"]["after"]["label"], "stage reward")
        self.assertEqual(session.clicks, [(519, 399), (157, 562), (640, 661)])

    def test_full_flow_each_claim_is_armed_before_its_click(self):
        journal = make_journal(self)
        gateway = ActionGateway(journal)
        frames = {
            "world": world(), "menu": menu(), "roam": finished_roam(), "roam_after": roam(),
            "got": got(),
            "tasks0": pass_frame("pass_tasks"), "track_ready": pass_frame("pass_track", ready=True),
            "track0": pass_frame("pass_track"), "plan_ready": plan_frame(ready=True),
            "plan0": plan_frame(),
        }
        st = {"source": None}
        seen = []

        def on_press(s, key):
            if key == "f2" and s.frame is frames["world"]:
                s.frame = frames["roam"]
            elif key == "esc" and s.frame is frames["world"]:
                s.frame = frames["menu"]
            elif key == "esc":
                s.frame = frames["world"]

        def on_click(s, x, y):
            if (x, y) == (1028, 244):  # finished 城中漫游 row
                s.frame = frames["got"]
                st["source"] = "roam"
            elif (x, y) == (640, 661):  # 已获得 dismiss
                s.frame = {"pass": frames["track0"], "plan": frames["plan0"]}.get(
                    st["source"], frames["roam_after"])
            elif (x, y) == (977, 322):  # menu 侦探行令
                if s.frame is frames["menu"]:
                    s.frame = frames["tasks0"]
            elif (x, y) == (532, 43):  # 行录 tab
                if s.frame is frames["tasks0"]:
                    s.frame = frames["track_ready"]
            elif (x, y) == (936, 659):  # 一键收取
                st["source"] = "pass"
                s.frame = frames["got"]
            elif (x, y) == (519, 399):  # menu 阶段计划
                if s.frame is frames["menu"]:
                    s.frame = frames["plan_ready"]
            elif (x, y) == (157, 562):  # stage reward
                st["source"] = "plan"
                s.frame = frames["got"]

        ocr_task = FakeOcrTask([ocr_box("击败敌人", 420, 223), ocr_box("进度3/3", 420, 268)])
        session = FakeSession(frames["world"], on_click, on_press, task=ocr_task)
        original_click = session.click

        def recording_click(x, y):
            pending = journal.pending()
            seen.append(((x, y), None if pending is None else pending.get("kind")))
            original_click(x, y)

        session.click = recording_click
        report = DailyRewardsRunner(
            session, reader=RewardsReader(task=ocr_task), stability_timeout=0.05, poll=0.001,
            gateway=gateway).run()
        self.assertEqual(report.outcome, "completed", report.reason)
        self.assertTrue(report.claim_confirmed)
        self.assertEqual(report.sections, {"roam": "rows_clicked", "pass": "claimed", "plan": "claimed"})
        claims = [(point, kind) for point, kind in seen
                  if point in ((1028, 244), (936, 659), (157, 562))]
        self.assertEqual(claims, [((1028, 244), "roam"), ((936, 659), "pass"), ((157, 562), "plan")])
        # Navigation clicks (opening menu/page) never arm the guard.
        self.assertEqual([kind for (point, kind) in seen if point == (519, 399)], [None])
        self.assertIsNone(journal.pending())
        self.assertEqual(journal.load()["last_verified"]["kind"], "plan")
        self.assertEqual(journal.load()["last_verified"]["after"]["evidence"], "receipt_overlay")
        self.assertEqual(session.clicks.count((1028, 244)), 1)

    def test_roam_row_receipt_overlay_opens_gate(self):
        journal = make_journal(self)
        gateway = ActionGateway(journal)
        ocr_task = FakeOcrTask([ocr_box("击败敌人", 420, 223), ocr_box("进度3/3", 420, 268)])

        def on_click(s, x, y):
            if (x, y) == (1028, 244):
                s.frame = got()
            elif (x, y) == (640, 661):
                s.frame = roam()

        def on_press(s, key):
            if key == "esc":
                s.frame = world()

        session = FakeSession(finished_roam(), on_click, on_press, task=ocr_task)
        runner = DailyRewardsRunner(session, reader=RewardsReader(task=ocr_task),
                                    stability_timeout=0.05, poll=0.001, gateway=gateway)
        runner._roam()
        self.assertEqual(runner.report.sections["roam"], "rows_clicked")
        self.assertTrue(runner.report.claim_confirmed)
        self.assertIsNone(journal.pending())
        self.assertEqual(journal.load()["last_verified"]["kind"], "roam")
        self.assertEqual(journal.load()["last_verified"]["label"], "task 击败敌人")
        self.assertEqual(journal.load()["last_verified"]["after"]["evidence"], "got_overlay")
        self.assertEqual(session.clicks.count((1028, 244)), 1)

    def test_roam_row_claim_button_disappearing_counts_as_evidence(self):
        journal = make_journal(self)
        gateway = ActionGateway(journal)
        ocr_task = FakeOcrTask([ocr_box("击败敌人", 420, 223), ocr_box("进度3/3", 420, 268)])

        def on_click(s, x, y):
            if (x, y) == (1028, 244):
                s.frame = roam()  # button and badge gone, no receipt overlay

        def on_press(s, key):
            if key == "esc":
                s.frame = world()

        session = FakeSession(finished_roam(), on_click, on_press, task=ocr_task)
        runner = DailyRewardsRunner(session, reader=RewardsReader(task=ocr_task),
                                    stability_timeout=0.05, poll=0.001, gateway=gateway)
        runner._roam()
        self.assertEqual(runner.report.sections["roam"], "rows_clicked")
        self.assertIsNone(journal.pending())
        self.assertEqual(journal.load()["last_verified"]["after"]["evidence"], "claim_button_gone")

    def test_claim_click_error_keeps_guard_pending_and_never_retries(self):
        journal = make_journal(self)
        gateway = ActionGateway(journal)
        frames = {"world": world(), "menu": menu(), "plan_ready": plan_frame(ready=True)}

        def on_press(s, key):
            if key == "esc" and s.frame is frames["world"]:
                s.frame = frames["menu"]
            elif key == "esc":
                s.frame = frames["world"]

        attempts = []

        def on_click(s, x, y):
            if (x, y) == (519, 399) and s.frame is frames["menu"]:
                s.frame = frames["plan_ready"]
            elif (x, y) == (157, 562):
                attempts.append(journal.pending())
                raise RuntimeError("click failed")

        session = FakeSession(frames["world"], on_click, on_press)
        report = DailyRewardsRunner(session, stability_timeout=0.05, poll=0.001,
                                    sections=["plan"], gateway=gateway).run()
        self.assertEqual(len(attempts), 1)  # no retry
        self.assertEqual(attempts[0]["kind"], "plan")
        self.assertIn("claim click raised RuntimeError", report.reason)
        self.assertEqual(report.outcome, "failed")
        pending = journal.pending()
        self.assertEqual(pending["kind"], "plan")
        self.assertIn("RuntimeError", pending["uncertain"])

    def test_unconfirmed_receipt_keeps_guard_pending(self):
        journal = make_journal(self)
        gateway = ActionGateway(journal)
        frames = {"world": world(), "menu": menu(), "plan_ready": plan_frame(ready=True)}

        def on_press(s, key):
            if key == "esc" and s.frame is frames["world"]:
                s.frame = frames["menu"]
            elif key == "esc":
                s.frame = frames["world"]

        def on_click(s, x, y):
            if (x, y) == (519, 399) and s.frame is frames["menu"]:
                s.frame = frames["plan_ready"]

        session = FakeSession(frames["world"], on_click, on_press)

        class NoReceiptRunner(DailyRewardsRunner):
            def _received(self, source):
                raise RewardsError("已获得 receipt was not confirmed; stopped without retrying.",
                                   code="unconfirmed")

        report = NoReceiptRunner(session, stability_timeout=0.05, poll=0.001,
                                 sections=["plan"], gateway=gateway).run()
        self.assertEqual(report.outcome, "failed")
        self.assertIn("receipt", report.reason)
        pending = journal.pending()
        self.assertEqual(pending["kind"], "plan")
        self.assertIn("receipt", pending["uncertain"])
        self.assertEqual(session.clicks.count((157, 562)), 1)

    def test_input_guard_refusal_stops_before_claim(self):
        journal = make_journal(self)
        gateway = ActionGateway(journal, runtime_check=lambda: GuardDecision.deny(
            "user_busy", "The user is holding Shift; no synthetic input was sent."))
        ocr_task = FakeOcrTask([ocr_box("击败敌人", 420, 223), ocr_box("进度3/3", 420, 268)])
        session = FakeSession(finished_roam(), task=ocr_task)
        session.on_press = lambda s, key: setattr(s, "frame", world()) if key == "esc" else None
        report = DailyRewardsRunner(session, reader=RewardsReader(task=ocr_task),
                                    stability_timeout=0.05, poll=0.001,
                                    sections=["roam"], gateway=gateway).run()
        self.assertEqual(report.outcome, "failed")
        self.assertIn("Shift", report.reason)
        self.assertEqual(session.clicks, [])
        self.assertNotIn((1028, 244), session.clicks)
        self.assertIsNone(journal.pending())

    def test_session_input_ready_reads_task_guard(self):
        class Task:
            def _input_guard_check(self):
                return SimpleNamespace(ok=False, code="foreground", detail="not in front")

        session = TaskRewardsSession(Task())
        self.assertEqual(session.input_ready(), (False, "foreground", "not in front"))
        mock_task = Mock()
        self.assertEqual(TaskRewardsSession(mock_task).input_ready(), (True, "", ""))


class TestDailyBlockedAggregation(unittest.TestCase):
    def make_task(self):
        task = AutoDailyTask(Mock(), None)
        task.config = dict(task.default_config)
        task.info_set = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.sleep = Mock()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.report_dir = self.temp / "reports" / "daily"
        task._reports_dir = lambda: self.report_dir
        from src.estate_guard import EstateGuard
        task._guard = EstateGuard(self.temp / "configs" / "estate-guard.json")
        return task

    def test_blocked_rewards_module_sets_daily_status_blocked(self):
        from src.estate import EstateRun
        task = self.make_task()
        task.config["Read Only (No Claim)"] = False
        fake = RewardsReport(outcome="blocked", guard_pending=True, reason="A previous reward claim has not been verified. No input was sent.",
                             sections={"roam": "blocked", "pass": "blocked", "plan": "blocked"})

        def fake_estate():
            run = EstateRun(0)
            run.outcome = "verified"
            run.home = True
            run.confirmed = True
            run.notes = []
            task._report(run)
            return run.succeeded

        with patch.object(AutoDailyTask.__mro__[1], "run", side_effect=fake_estate), \
                patch("src.tasks.AutoDailyTask.DailyRewardsRunner") as runner, \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            runner.return_value.run.return_value = fake
            self.assertFalse(task.run())
        self.assertIn("gateway", runner.call_args.kwargs)
        self.assertEqual(runner.call_args.kwargs["gateway"].journal.path,
                         self.temp / "configs" / "daily-guard.json")
        files = list(self.report_dir.glob("*.json"))
        self.assertEqual(len(files), 1)
        report = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "blocked")
        rewards = report["modules"][1]
        self.assertEqual(rewards["status"], "blocked")
        self.assertEqual(rewards["module"], "daily_rewards")
        self.assertTrue(rewards["guard_pending"])
        self.assertFalse(rewards["success"])

    def test_default_guard_path_is_under_configs(self):
        self.assertEqual(DEFAULT_DAILY_GUARD_PATH, Path("configs/daily-guard.json"))


if __name__ == "__main__":
    unittest.main()
