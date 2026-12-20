from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from ok.core.translation import get_translations
from ok.task.exceptions import TaskDisabledException
from src import config as app_config
from src.daily import (
    REPORT_RETENTION, ModuleResult, aggregate_status, build_report, report_filename,
    write_report,
)
from src.estate import EstateRun, EstateView
from src.tasks.AutoDailyTask import AutoDailyTask


class TestDailyReport(unittest.TestCase):
    def test_only_fully_completed_modules_succeed(self):
        good = ModuleResult("city_estate", "completed", True, returned_home=True)
        self.assertEqual(aggregate_status([good]), "completed")
        self.assertEqual(aggregate_status([]), "failed")
        for status in ("blocked", "failed", "partial"):
            bad = ModuleResult("city_estate", status, False, returned_home=False)
            self.assertEqual(aggregate_status([good, bad]), status)
        inconsistent = ModuleResult("city_estate", "completed", False)
        self.assertEqual(aggregate_status([inconsistent]), "failed")
        self.assertEqual(aggregate_status([good], cancelled=True), "stopped")
        self.assertEqual(aggregate_status([], cancelled=True), "stopped")
        cancelled = build_report(
            run_id="0123abcd", started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc), duration_seconds=0,
            results=[good], cancelled=True,
        )
        self.assertEqual(cancelled["status"], "stopped")
        self.assertFalse(cancelled["success"])

    def test_report_is_json_safe_and_filename_is_sortable(self):
        started = datetime(2026, 12, 17, 1, 2, 3, tzinfo=timezone(timedelta(hours=8)))
        result = ModuleResult("city_estate", "completed", True, returned_home=True)
        report = build_report(
            run_id="0123abcd", started_at=started, finished_at=started,
            duration_seconds=1.23456, results=[result], message="daily ok",
        )
        self.assertEqual(report["status"], "completed")
        self.assertTrue(report["success"])
        self.assertEqual(report["started_at"], "2026-12-17T01:02:03+08:00")
        self.assertEqual(report["duration_seconds"], 1.235)
        self.assertEqual(report["modules"][0]["returned_home"], True)
        self.assertEqual(report_filename(started, "0123abcd"), "20261217-010203-0123abcd.json")
        self.assertEqual(json.loads(json.dumps(report))["run_id"], "0123abcd")
        with self.assertRaises(ValueError):
            report_filename(started, "../bad")

    def test_atomic_write_prunes_only_own_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            keep = directory / "notes.json"
            keep.write_text("{}", encoding="utf-8")
            report = {"run_id": "0123abcd", "started_at": "2026-12-17T01:02:03+08:00"}
            for index in range(REPORT_RETENTION + 2):
                name = f"20261217-0102{index:02d}-0123abcd.json"
                target = write_report(report, directory, filename=name)
            reports = sorted(directory.glob("2026*.json"))
            self.assertEqual(len(reports), REPORT_RETENTION)
            self.assertFalse((directory / "20261217-010200-0123abcd.json").exists())
            self.assertTrue((directory / "20261217-010231-0123abcd.json").exists())
            self.assertTrue(keep.exists())
            self.assertEqual(list(directory.glob(".*.tmp")), [])
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), report)


class TestAutoDailyTask(unittest.TestCase):
    def make_task(self):
        task = AutoDailyTask(Mock(), None)
        task._enabled = True  # executor enables a task before run()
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
        return task

    def saved_report(self):
        files = list(self.report_dir.glob("*.json"))
        self.assertEqual(len(files), 1)
        return json.loads(files[0].read_text(encoding="utf-8"))

    def fake_estate(self, task, *, outcome="verified", home=True, confirmed=True,
                    estate_ok=None):
        run = EstateRun(0)
        run.outcome = outcome
        run.home = home
        run.confirmed = confirmed
        run.notes = ["ordinary income cleared"]
        task._report(run)
        return run.succeeded if estate_ok is None else estate_ok

    def test_registered_and_translated(self):
        entries = [entry[1] for entry in app_config.config["onetime_tasks"]]
        self.assertIn("AutoDailyTask", entries)
        task = self.make_task()
        tr = get_translations("zh_CN").gettext
        self.assertEqual(tr(task.name), "一键日常")
        self.assertNotEqual(tr(task.description), task.description)
        for key in ("Read Only (No Claim)", "OCR Threshold"):
            self.assertIn(key, task.config_description)
            self.assertNotEqual(tr(key), key)

    def test_completed_returns_true_and_writes_report(self):
        task = self.make_task()
        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=lambda: self.fake_estate(task)), \
                patch("src.tasks.AutoDailyTask.record_event") as event, \
                patch("src.tasks.AutoDailyTask.record_diagnostic") as diagnostic:
            self.assertTrue(task.run())
        report = self.saved_report()
        self.assertEqual(report["status"], "completed")
        self.assertTrue(report["success"])
        self.assertEqual(report["modules"][0]["status"], "completed")
        self.assertTrue(report["modules"][0]["returned_home"])
        self.assertTrue(report["modules"][0]["claim_confirmed"])
        self.assertEqual(report["report_file"], str(self.report_dir / report_filename(
            datetime.fromisoformat(report["started_at"]), report["run_id"],
        )))
        task.log_info.assert_called_once()
        task.log_warning.assert_not_called()
        event.assert_called_once_with("AutoDailyTask", "daily_completed")
        diagnostic.assert_called_once()

    def test_unconfirmed_return_is_partial_and_false(self):
        task = self.make_task()
        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=lambda: self.fake_estate(task, home=False)), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            self.assertFalse(task.run())
        report = self.saved_report()
        self.assertEqual(report["status"], "partial")
        self.assertFalse(report["success"])
        self.assertFalse(report["modules"][0]["returned_home"])
        self.assertIn("not confirmed", report["message"])
        task.log_warning.assert_called_once()

    def test_failed_claim_is_not_completed(self):
        task = self.make_task()
        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=lambda: self.fake_estate(
                              task, outcome="unconfirmed", home=False, confirmed=False)), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            self.assertFalse(task.run())
        report = self.saved_report()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["modules"][0]["outcome"], "unconfirmed")
        self.assertFalse(report["modules"][0]["claim_confirmed"])

    def test_missing_estate_result_is_failed_not_blocked(self):
        task = self.make_task()
        for key in ("Claim Roam Rewards", "Claim Pass Rewards", "Claim Stage Plan Rewards"):
            task.config[key] = False
        with patch.object(AutoDailyTask.__mro__[1], "run", return_value=False), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            self.assertFalse(task.run())
        report = self.saved_report()
        self.assertEqual(report["status"], "failed")
        module = report["modules"][0]
        self.assertEqual(module["status"], "failed")
        self.assertEqual(module["outcome"], "error")
        self.assertIsNone(module["returned_home"])
        self.assertIn("City Estate ended without a result", module["report"])

    def test_report_write_failure_does_not_retry_or_change_game_result(self):
        task = self.make_task()
        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=lambda: self.fake_estate(task)), \
                patch("src.tasks.AutoDailyTask.write_report", side_effect=OSError("disk full")), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            self.assertTrue(task.run())
        task.log_info.assert_called_once()
        self.assertEqual(task.log_warning.call_count, 1)
        self.assertIn("not saved", task.log_warning.call_args.args[0])

    def test_stop_before_first_group_writes_stopped_report_without_notification(self):
        task = self.make_task()
        task._enabled = False
        with patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            with self.assertRaises(TaskDisabledException):
                task.run()
        report = self.saved_report()
        self.assertEqual(report["status"], "stopped")
        self.assertFalse(report["success"])
        self.assertEqual(report["modules"], [])
        self.assertTrue(report["message"].startswith("Daily Automation · stopped\n"))
        task.log_info.assert_called_once()
        self.assertFalse(task.log_info.call_args.kwargs["notify"])
        task.log_warning.assert_not_called()

    def test_stop_as_last_group_returns_cannot_turn_completed_into_success(self):
        task = self.make_task()

        def finish_while_stopping():
            result = self.fake_estate(task)
            task._enabled = False
            return result

        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=finish_while_stopping), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            with self.assertRaises(TaskDisabledException):
                task.run()
        report = self.saved_report()
        self.assertEqual(report["status"], "stopped")
        self.assertFalse(report["success"])
        self.assertEqual(report["modules"][0]["status"], "stopped")
        self.assertFalse(report["modules"][0]["success"])
        self.assertIn("stopped because the task was stopped", report["modules"][0]["report"])
        self.assertTrue(report["message"].startswith("Daily Automation · stopped\n"))
        self.assertFalse(task.log_info.call_args.kwargs["notify"])
        task.log_warning.assert_not_called()

    def test_cancel_exception_during_group_is_recorded_as_stopped(self):
        task = self.make_task()
        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=TaskDisabledException()), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            with self.assertRaises(TaskDisabledException):
                task.run()
        report = self.saved_report()
        self.assertEqual(report["status"], "stopped")
        self.assertFalse(report["success"])
        self.assertEqual(report["modules"][0]["status"], "stopped")
        self.assertFalse(report["modules"][0]["success"])
        self.assertEqual(report["modules"][0]["outcome"], "stopped")
        self.assertIn("stopped because the task was stopped", report["modules"][0]["report"])
        self.assertFalse(task.log_info.call_args.kwargs["notify"])
        task.log_warning.assert_not_called()

    def test_stop_while_assembling_the_final_report_suppresses_success(self):
        task = self.make_task()

        def stop_during_report_assembly(**kwargs):
            report = build_report(**kwargs)
            task._enabled = False
            return report

        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=lambda: self.fake_estate(task)), \
                patch("src.tasks.AutoDailyTask.build_report",
                      side_effect=stop_during_report_assembly), \
                patch("src.tasks.AutoDailyTask.record_event") as event, \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            with self.assertRaises(TaskDisabledException):
                task.run()
        report = self.saved_report()
        self.assertEqual(report["status"], "stopped")
        self.assertFalse(report["success"])
        self.assertTrue(report["message"].startswith("Daily Automation · stopped\n"))
        self.assertEqual(task.info_set.call_args_list[-1].args,
                         ("Task Result", report["message"]))
        task.log_info.assert_called_once()
        self.assertFalse(task.log_info.call_args.kwargs["notify"])
        task.log_warning.assert_not_called()
        event.assert_called_once_with("AutoDailyTask", "daily_stopped")


if __name__ == "__main__":
    unittest.main()
