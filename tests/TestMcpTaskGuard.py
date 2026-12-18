import importlib
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ok.task.exceptions import ExecutorBusyException

from src.mcp_task_guard import install_mcp_task_guard


class TestMcpTaskGuard(unittest.TestCase):
    def setUp(self):
        self.executor_module = importlib.import_module("ok.task.TaskExecutor")
        self.TaskExecutor = self.executor_module.TaskExecutor
        self.original = self.TaskExecutor.acquire_exclusive
        self.original_prepare = self.TaskExecutor._prepare_task_for_run
        self.communicate = Mock()
        self.communicate_patcher = patch.object(
            self.executor_module, "communicate", self.communicate
        )
        self.communicate_patcher.start()

    def tearDown(self):
        self.TaskExecutor.acquire_exclusive = self.original
        self.TaskExecutor._prepare_task_for_run = self.original_prepare
        self.communicate_patcher.stop()

    def make_executor(self, tasks=(), trigger_tasks=()):
        executor = self.TaskExecutor.__new__(self.TaskExecutor)
        executor.lock = threading.Lock()
        executor._exclusive_owner = None
        executor._job_queue = []
        executor.current_job = None
        executor.onetime_tasks = list(tasks)
        executor.trigger_tasks = list(trigger_tasks)
        executor.device_manager = SimpleNamespace(interaction=None)
        executor.is_executor_thread = lambda: False
        executor._wake_executor = Mock()
        return executor

    def test_rejects_mcp_before_stopping_a_queued_one_time_task(self):
        task = Mock(enabled=True, running=False)
        executor = self.make_executor([task])
        queued = Mock(owner="mcp:earlier")
        queued.future = Mock()
        executor._job_queue = [queued]
        install_mcp_task_guard()

        with self.assertRaises(ExecutorBusyException) as raised:
            executor.acquire_exclusive("mcp:run-1")

        self.assertEqual(
            raised.exception.owner, "an active automatic task; turn it off before using MCP"
        )
        self.assertIsNone(executor._exclusive_owner)
        self.assertEqual(executor._job_queue, [queued])
        task.disable.assert_not_called()
        queued.future.cancel.assert_not_called()
        executor._wake_executor.assert_not_called()
        self.communicate.executor_exclusive.emit.assert_not_called()

    def test_running_task_also_blocks_even_if_its_enabled_flag_is_clear(self):
        for enabled, running in ((False, True), (True, True)):
            with self.subTest(enabled=enabled, running=running):
                task = Mock(enabled=enabled, running=running)
                executor = self.make_executor([task])
                install_mcp_task_guard()
                with self.assertRaises(ExecutorBusyException):
                    executor.acquire_exclusive("mcp:run-1")
                self.assertIsNone(executor._exclusive_owner)
                task.disable.assert_not_called()

    def test_enabled_or_running_trigger_blocks_mcp_before_it_can_pause_it(self):
        for enabled, running in ((True, False), (False, True), (True, True)):
            with self.subTest(enabled=enabled, running=running):
                trigger = Mock(enabled=enabled, running=running)
                executor = self.make_executor(trigger_tasks=[trigger])
                install_mcp_task_guard()

                with self.assertRaises(ExecutorBusyException) as raised:
                    executor.acquire_exclusive("mcp:run-1")

                self.assertEqual(
                    raised.exception.owner, "an active automatic task; turn it off before using MCP"
                )
                self.assertIsNone(executor._exclusive_owner)
                trigger.disable.assert_not_called()
                executor._wake_executor.assert_not_called()
                self.communicate.executor_exclusive.emit.assert_not_called()

    def test_disabled_trigger_does_not_block_mcp(self):
        trigger = Mock(enabled=False, running=False)
        executor = self.make_executor(trigger_tasks=[trigger])
        install_mcp_task_guard()

        self.assertTrue(executor.acquire_exclusive("mcp:run-1"))
        self.assertEqual(executor._exclusive_owner, "mcp:run-1")
        trigger.disable.assert_not_called()

    def test_idle_executor_keeps_normal_mcp_acquisition_and_cleanup(self):
        idle = Mock(enabled=False, running=False)
        executor = self.make_executor([idle])
        owned = Mock(owner="mcp:run-1")
        owned.future = Mock()
        stale = Mock(owner="other")
        stale.future = Mock()
        executor._job_queue = [stale, owned]
        current = Mock(owner="other")
        current._cancel_requested = Mock()
        executor.current_job = current
        install_mcp_task_guard()

        self.assertTrue(executor.acquire_exclusive("mcp:run-1"))

        self.assertEqual(executor._exclusive_owner, "mcp:run-1")
        self.assertEqual(executor._job_queue, [owned])
        stale.future.cancel.assert_called_once_with()
        owned.future.cancel.assert_not_called()
        current._cancel_requested.set.assert_called_once_with()
        executor._wake_executor.assert_called_once_with()
        self.communicate.executor_exclusive.emit.assert_called_once_with("mcp:run-1")
        idle.disable.assert_not_called()

    def test_same_owner_is_idempotent_even_if_a_task_is_waiting(self):
        task = Mock(enabled=True, running=False)
        executor = self.make_executor([task])
        executor._exclusive_owner = "mcp:run-1"
        install_mcp_task_guard()

        self.assertFalse(executor.acquire_exclusive("mcp:run-1"))

        self.assertEqual(executor._exclusive_owner, "mcp:run-1")
        task.disable.assert_not_called()
        executor._wake_executor.assert_not_called()

    def test_other_exclusive_owner_still_reports_framework_busy_error(self):
        executor = self.make_executor()
        executor._exclusive_owner = "manual"
        install_mcp_task_guard()

        with self.assertRaises(ExecutorBusyException) as raised:
            executor.acquire_exclusive("mcp:run-1")

        self.assertEqual(raised.exception.owner, "manual")
        self.assertEqual(executor._exclusive_owner, "manual")

    def test_non_mcp_owner_stays_with_the_framework_implementation(self):
        calls = []

        def delegate(executor, owner):
            calls.append((executor, owner))
            return "framework-result"

        self.TaskExecutor.acquire_exclusive = delegate
        install_mcp_task_guard()
        executor = self.make_executor()

        self.assertEqual(executor.acquire_exclusive("ui"), "framework-result")
        self.assertEqual(calls, [(executor, "ui")])

    def test_installation_is_idempotent(self):
        install_mcp_task_guard()
        first = self.TaskExecutor.acquire_exclusive
        install_mcp_task_guard()
        self.assertIs(self.TaskExecutor.acquire_exclusive, first)

    def test_mcp_jobs_skip_game_focus_during_preparation(self):
        install_mcp_task_guard()
        executor = self.make_executor()
        interaction = Mock()
        executor.device_manager.interaction = interaction
        executor._exclusive_owner = "mcp:run-1"
        executor.current_job = SimpleNamespace(owner="mcp:run-1", name="mcp:run_code")

        executor._prepare_task_for_run(is_trigger_task=False)

        interaction.on_run.assert_not_called()

    def test_idle_mcp_screenshot_also_skips_game_focus(self):
        install_mcp_task_guard()
        executor = self.make_executor()
        interaction = Mock()
        executor.device_manager.interaction = interaction
        executor.current_job = SimpleNamespace(owner=None, name="mcp:screenshot")

        executor._prepare_task_for_run(is_trigger_task=False)

        interaction.on_run.assert_not_called()

    def test_normal_task_still_gets_normal_focus_preparation(self):
        install_mcp_task_guard()
        executor = self.make_executor()
        interaction = Mock()
        executor.device_manager.interaction = interaction
        executor.current_job = SimpleNamespace(owner=None, name="manual task")

        executor._prepare_task_for_run(is_trigger_task=False)

        interaction.on_run.assert_called_once_with()

    def test_trigger_tasks_never_get_one_time_focus_preparation(self):
        install_mcp_task_guard()
        executor = self.make_executor()
        interaction = Mock()
        executor.device_manager.interaction = interaction
        executor.current_job = SimpleNamespace(owner=None, name="manual task")

        executor._prepare_task_for_run(is_trigger_task=True)

        interaction.on_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
