import unittest
from unittest.mock import Mock

from src.run_controls import stop_tasks


class TestRunControls(unittest.TestCase):
    def setUp(self):
        self.run = Mock(exclusive_owner=None)
        self.run.exit_event.is_set.return_value = False
        self.current, self.queued, self.idle = Mock(enabled=True), Mock(enabled=True), Mock(enabled=False)
        self.run.onetime_tasks = [self.current, self.queued, self.idle]
        self.controller = Mock(starting=False)

    def test_stop_pauses_and_cancels_only_enabled_one_time_tasks(self):
        stop_tasks(self.run, self.controller)
        self.controller.cancel_start.assert_not_called()
        # Once before cancelling, and again after task.unpause() calls
        # executor.start(), so the explicit stop leaves the run paused.
        self.assertEqual(self.run.pause.call_count, 2)
        self.assertEqual(self.run.method_calls[-1][0], "pause")
        self.run.stop.assert_not_called()
        self.run.stop_current_task.assert_not_called()
        for task in (self.current, self.queued):
            task.disable.assert_called_once()
            task.unpause.assert_called_once()
        self.idle.disable.assert_not_called()

    def test_cancel_launch(self):
        self.controller.starting = True
        stop_tasks(self.run, self.controller)
        self.controller.cancel_start.assert_called_once()
        self.assertEqual(self.run.pause.call_count, 2)

    def test_leave_exclusive_runs_and_shutdown_alone(self):
        self.controller.starting = True
        self.run.exclusive_owner = 'MCP'
        stop_tasks(self.run, self.controller)
        self.run.exclusive_owner = None
        self.run.exit_event.is_set.return_value = True
        stop_tasks(self.run, self.controller)
        self.run.pause.assert_not_called()
        self.controller.cancel_start.assert_not_called()
        self.current.disable.assert_not_called()
