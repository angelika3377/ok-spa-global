import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from ok.core.events import communicate

from src import child_session_launch as csl
from src.compat.ok_script import child_start
from src import quick_launch as ql


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _FakeClient:
    def __init__(self, agent=None):
        self.reachable = True
        self.agent = agent or {'pid': 111, 'port': 5000, 'session': 4, 'elevated': True}
        self.window = {'exists': False}
        self.launched = []
        self.on_launch = None
        self.wait_result = True

    def agent_info(self):
        return self.agent

    def try_call(self, cmd, **kwargs):
        if cmd == 'ping':
            return {'ok': True, 'version': '1', 'session': 4} if self.reachable else None
        if cmd == 'window_info':
            if not self.reachable:
                return None
            return dict(self.window)
        raise AssertionError(cmd)

    def call(self, cmd, **kwargs):
        if cmd == 'launch':
            self.launched.append(kwargs)
            if self.on_launch:
                self.on_launch(kwargs)
            return {'ok': True}
        raise AssertionError(cmd)

    def wait_until_reachable(self, timeout, exit_event=None, cancelled=None):
        if self.wait_result and not self.reachable:
            self.reachable = True
        return self.wait_result


class _FakeManager:
    def __init__(self, client):
        self.child_session_config = {'resolution': (1920, 1080)}
        self.client = client
        self.capture_selected = True
        self.hwnd_window = Mock(is_child_session=True, exists=True)
        self.do_refresh = Mock()
        self.device = {'device': 'windows'}

    def uses_child_session(self):
        return self.capture_selected

    def child_session_client(self):
        return self.client

    def get_preferred_device(self):
        return self.device


class _FakeController:
    def __init__(self):
        self.start_timeout = 5
        self.exit_event = threading.Event()
        self.cancel = False
        self._cancel_requested = threading.Event()
        self._wait_until_device_ready = Mock(return_value=True)

    def _cancelled(self):
        return self.cancel

    def tr(self, message):
        return message


class _CoordinatorTestCase(unittest.TestCase):
    def setUp(self):
        self.project = tempfile.mkdtemp(prefix='ok-spa-child-launch-')
        self.addCleanup(shutil.rmtree, self.project, True)
        os.makedirs(os.path.join(self.project, 'logs'), exist_ok=True)
        self.launcher = r'C:\Program Files\Silver Palace\Launcher.exe'
        self.resolver = Mock(return_value=self.launcher)

    def _coordinator(self, clock=None, client=None):
        clock = clock or _Clock()
        client = client or _FakeClient()
        self.client = client
        self.manager = _FakeManager(client)
        self.clock = clock
        self.coordinator = csl.ChildSessionGameLauncher(
            manager_provider=lambda: self.manager,
            launcher_resolver=self.resolver,
            project_dir_provider=lambda: self.project,
            clock=clock,
            sleep=clock.sleep,
        )
        self.status_file = os.path.join(self.project, 'logs', csl.STATUS_FILE_NAME)
        return self.coordinator, client, clock

    def _write_status(self, **data):
        data.setdefault('updated', self.clock.now)
        csl._atomic_write_json(self.status_file, data)


class TestChildSessionGameLauncher(_CoordinatorTestCase):
    def test_tick_runs_helper_in_child_session_once_and_clears_stale_cancel(self):
        coordinator, client, _clock = self._coordinator()
        cancel_file = os.path.join(self.project, 'logs', csl.CANCEL_FILE_NAME)
        with open(cancel_file, 'w', encoding='utf-8'):
            pass

        with patch.object(ql, 'child_session_game_window_size', return_value=None):
            self.assertEqual(coordinator.tick(), 'launching')

        self.assertEqual(len(client.launched), 1)
        kwargs = client.launched[0]
        self.assertEqual(kwargs['cwd'], self.project)
        self.assertIn(os.path.basename(kwargs['path']).lower(), ('python.exe', 'pythonw.exe'))
        arguments = kwargs['args']
        self.assertTrue(arguments.startswith('-m src.child_session_launch '))
        self.assertIn(f'--launcher-exe "{self.launcher}"', arguments)
        self.assertIn(self.status_file, arguments)
        self.assertIn(os.path.join(self.project, 'logs', csl.LOG_FILE_NAME), arguments)
        self.assertNotIn('--window-size', arguments)
        self.assertFalse(os.path.exists(cancel_file))
        self.resolver.assert_called_once_with({'device': 'windows'})

        self.assertEqual(coordinator.tick(), 'launching')
        self.assertEqual(len(client.launched), 1)

    def test_tick_passes_the_configured_game_resolution_to_helper(self):
        coordinator, client, _clock = self._coordinator()
        with patch.object(ql, 'child_session_game_window_size', return_value=(1920, 1080)):
            self.assertEqual(coordinator.tick(), 'launching')
        self.assertEqual(len(client.launched), 1)
        self.assertIn('--window-size 1920x1080', client.launched[0]['args'])

    def test_tick_leaves_helper_default_when_resolution_is_kept(self):
        coordinator, client, _clock = self._coordinator()
        with patch.object(ql, 'child_session_game_window_size', return_value=None):
            self.assertEqual(coordinator.tick(), 'launching')
        self.assertEqual(len(client.launched), 1)
        self.assertNotIn('--window-size', client.launched[0]['args'])

    def test_resolver_failure_is_reported_and_not_retried_every_tick(self):
        coordinator, client, _clock = self._coordinator()
        self.resolver.side_effect = ql.QuickLaunchError('没有找到官方启动器')

        self.assertEqual(coordinator.tick(), 'failed')
        self.assertEqual(coordinator.tick(), 'failed')
        self.assertEqual(client.launched, [])
        self.assertEqual(coordinator._failure_message(), '没有找到官方启动器')

    def test_helper_progress_failure_and_single_flight(self):
        coordinator, client, clock = self._coordinator()
        self.assertEqual(coordinator.tick(), 'launching')
        self._write_status(state='launching', message='正在通过官方启动器启动游戏')
        self.assertEqual(coordinator.tick(), 'launching')
        self.assertEqual(coordinator.tick(), 'launching')
        self.assertEqual(len(client.launched), 1)

        clock.now += 10
        self._write_status(state='failed', message='官方启动器已启动，但没有找到启动器窗口。请手动打开官方启动器后重试。')
        self.assertEqual(coordinator.tick(), 'failed')
        self.assertEqual(coordinator._failure_message(),
                         '官方启动器已启动，但没有找到启动器窗口。请手动打开官方启动器后重试。')
        self.assertEqual(coordinator.tick(), 'failed')
        self.assertEqual(len(client.launched), 1)

    def test_window_present_skips_launch_until_agent_reconnects(self):
        coordinator, client, _clock = self._coordinator()
        client.window = {'exists': True, 'title': '白银之城'}

        self.assertEqual(coordinator.tick(), 'ready')
        self.assertEqual(client.launched, [])

        client.window = {'exists': False}
        self.assertEqual(coordinator.tick(), 'closed')
        self.assertEqual(client.launched, [])

        client.reachable = False
        self.assertEqual(coordinator.tick(), 'offline')
        client.agent = {'pid': 222, 'port': 5001, 'session': 4}
        client.reachable = True
        self.assertEqual(coordinator.tick(), 'launching')
        self.assertEqual(len(client.launched), 1)

    def test_offline_agent_and_unselected_capture_are_idle(self):
        coordinator, client, _clock = self._coordinator()
        client.reachable = False
        self.assertEqual(coordinator.tick(), 'offline')
        client.reachable = True
        self.manager.capture_selected = False
        self.assertEqual(coordinator.tick(), 'idle')
        self.manager.capture_selected = True
        self.assertEqual(coordinator.tick(), 'launching')
        self.assertEqual(len(client.launched), 1)

    def test_stale_helper_heartbeat_is_reported(self):
        coordinator, _client, clock = self._coordinator()
        self.assertEqual(coordinator.tick(), 'launching')
        clock.now += csl.HELPER_STALE_SECONDS + 1
        self.assertEqual(coordinator.tick(), 'failed')
        self.assertIn('没有响应', coordinator._failure_message())

    def test_attaches_to_a_running_helper_from_an_earlier_app_run(self):
        coordinator, client, _clock = self._coordinator()
        self._write_status(state='launching', message='正在通过官方启动器启动游戏', launcher_exe=self.launcher)

        self.assertEqual(coordinator.tick(), 'launching')
        self.assertEqual(client.launched, [])

        client.window = {'exists': True, 'title': '白银之城'}
        self.assertEqual(coordinator.tick(), 'ready')

    def test_started_helper_without_window_fails_after_grace(self):
        coordinator, _client, clock = self._coordinator()
        self._write_status(state='started', message='游戏已通过官方启动器启动')
        self.assertEqual(coordinator.tick(), 'launching')
        clock.now += csl.STARTED_WINDOW_GRACE_SECONDS + 1
        self.assertEqual(coordinator.tick(), 'failed')
        self.assertIn('没有找到游戏窗口', coordinator._failure_message())

    def test_stop_asks_a_running_helper_to_stop(self):
        coordinator, _client, _clock = self._coordinator()
        self.assertEqual(coordinator.tick(), 'launching')
        coordinator.stop()
        cancel_file = os.path.join(self.project, 'logs', csl.CANCEL_FILE_NAME)
        self.assertTrue(os.path.exists(cancel_file))

    def test_helper_process_exit_is_reported_immediately(self):
        coordinator, client, _clock = self._coordinator()
        self.assertEqual(coordinator.tick(), 'launching')
        self._write_status(state='launching', message='正在通过官方启动器启动游戏', pid=4242)
        with patch.object(csl, '_process_alive', return_value=False):
            self.assertEqual(coordinator.tick(), 'failed')
        self.assertIn('已退出', coordinator._failure_message())
        self.assertIn('child_session_launch.log', coordinator._failure_message())
        self.assertEqual(len(client.launched), 1)

    def test_status_file_of_a_dead_helper_is_not_attached(self):
        coordinator, client, _clock = self._coordinator()
        self._write_status(state='launching', message='正在等待官方启动器窗口出现', pid=4242)
        with patch.object(csl, '_process_alive', return_value=False) as alive:
            self.assertEqual(coordinator.tick(), 'launching')
        alive.assert_called_with(4242)
        self.assertEqual(len(client.launched), 1)

    def _stuck_helper(self, launcher_owned):
        coordinator, client, clock = self._coordinator()
        self.assertEqual(coordinator.tick(), 'launching')
        self._write_status(state='launching', message='正在等待官方启动器窗口出现', pid=4242,
                           launcher_pid=5555, launcher_owned=launcher_owned)
        with patch.object(csl, '_process_alive', return_value=True):
            self.assertEqual(coordinator.tick(), 'launching')
        clock.now += csl.HELPER_STALE_SECONDS + 1
        return coordinator

    def test_stuck_helper_and_its_launcher_are_ended(self):
        coordinator = self._stuck_helper(launcher_owned=True)
        killed = []
        described = {
            4242: ('pythonw.exe', '-m src.child_session_launch --launcher-exe x', r'c:\venv\pythonw.exe'),
            5555: ('launcher.exe', r'"d:\silverpalacelaunchercn\launcher.exe"',
                   r'd:\silverpalacelaunchercn\launcher.exe'),
        }
        with patch.object(csl, '_process_alive', return_value=True), \
                patch.object(csl, '_describe_process', side_effect=lambda pid: described.get(pid)), \
                patch.object(csl, '_kill_process', side_effect=lambda pid: killed.append(pid) or True):
            self.assertEqual(coordinator.tick(), 'failed')
        self.assertEqual(killed, [4242, 5555])
        self.assertIn('已结束', coordinator._failure_message())

    def test_reused_launcher_is_not_ended_with_a_stuck_helper(self):
        coordinator = self._stuck_helper(launcher_owned=False)
        killed = []
        described = {
            4242: ('pythonw.exe', '-m src.child_session_launch --launcher-exe x', r'c:\venv\pythonw.exe'),
            5555: ('launcher.exe', r'"d:\silverpalacelaunchercn\launcher.exe"',
                   r'd:\silverpalacelaunchercn\launcher.exe'),
        }
        with patch.object(csl, '_process_alive', return_value=True), \
                patch.object(csl, '_describe_process', side_effect=lambda pid: described.get(pid)), \
                patch.object(csl, '_kill_process', side_effect=lambda pid: killed.append(pid) or True):
            self.assertEqual(coordinator.tick(), 'failed')
        self.assertEqual(killed, [4242])
        self.assertIn('已结束', coordinator._failure_message())

    def test_unrelated_processes_are_never_ended(self):
        coordinator = self._stuck_helper(launcher_owned=True)
        killed = []
        described = {
            4242: ('notepad.exe', 'notepad.exe', r'c:\windows\notepad.exe'),
            5555: ('other.exe', 'other.exe', r'c:\other.exe'),
        }
        with patch.object(csl, '_process_alive', return_value=True), \
                patch.object(csl, '_describe_process', side_effect=lambda pid: described.get(pid)), \
                patch.object(csl, '_kill_process', side_effect=lambda pid: killed.append(pid) or True):
            self.assertEqual(coordinator.tick(), 'failed')
        self.assertEqual(killed, [])
        self.assertNotIn('已结束', coordinator._failure_message())


class TestEnsureGameStarted(_CoordinatorTestCase):
    def test_waits_for_window_and_reports_progress(self):
        coordinator, client, clock = self._coordinator()
        controller = _FakeController()

        def on_sleep(seconds):
            clock.now += seconds
            if clock.now >= 1002.0:
                client.window = {'exists': True, 'title': '白银之城'}

        coordinator._sleep = on_sleep
        with patch.object(communicate.starting_emulator, 'emit') as emit:
            self.assertTrue(coordinator.ensure_game_started(controller=controller))

        self.assertEqual(len(client.launched), 1)
        self.assertTrue(any(call.args[:2] == (False, None) for call in emit.call_args_list))
        self.assertFalse(any(call.args[0] is True for call in emit.call_args_list))

    def test_reports_helper_failure(self):
        coordinator, client, clock = self._coordinator()

        def on_sleep(seconds):
            clock.now += seconds
            self._write_status(state='failed', message='bad launcher')

        coordinator._sleep = on_sleep
        with patch.object(communicate.starting_emulator, 'emit') as emit:
            self.assertFalse(coordinator.ensure_game_started(controller=_FakeController()))

        emit.assert_called_with(True, 'bad launcher', 0)
        self.assertEqual(len(client.launched), 1)

    def test_cancel_stops_waiting_without_error_message(self):
        coordinator, _client, clock = self._coordinator()
        controller = _FakeController()

        def on_sleep(seconds):
            clock.now += seconds
            controller.cancel = True

        coordinator._sleep = on_sleep
        with patch.object(communicate.starting_emulator, 'emit') as emit:
            self.assertFalse(coordinator.ensure_game_started(controller=controller))

        self.assertFalse(any(call.args and call.args[0] is True for call in emit.call_args_list))

    def test_cancel_asks_the_launch_helper_to_stop(self):
        coordinator, client, clock = self._coordinator()
        controller = _FakeController()

        def on_sleep(seconds):
            clock.now += seconds
            controller.cancel = True

        coordinator._sleep = on_sleep
        cancel_file = os.path.join(self.project, 'logs', csl.CANCEL_FILE_NAME)
        with patch.object(communicate.starting_emulator, 'emit') as emit:
            self.assertFalse(coordinator.ensure_game_started(controller=controller))

        self.assertEqual(len(client.launched), 1)
        self.assertTrue(os.path.exists(cancel_file))
        self.assertFalse(any(call.args and call.args[0] is True for call in emit.call_args_list))
        self._write_status(state='cancelled', message='已取消启动游戏')
        self.assertEqual(coordinator.tick(), 'failed')
        self.assertEqual(coordinator._failure_message(), '已取消启动游戏')

    def test_failed_launch_is_retried_by_the_next_start(self):
        coordinator, client, clock = self._coordinator()

        def fail(seconds):
            clock.now += seconds
            self._write_status(state='failed', message='bad launcher')

        coordinator._sleep = fail
        with patch.object(communicate.starting_emulator, 'emit'):
            self.assertFalse(coordinator.ensure_game_started(controller=_FakeController()))
        self.assertEqual(len(client.launched), 1)
        self.assertEqual(coordinator.tick(), 'failed')

        def succeed(seconds):
            clock.now += seconds
            client.window = {'exists': True, 'title': '白银之城'}

        coordinator._sleep = succeed
        with patch.object(communicate.starting_emulator, 'emit'):
            self.assertTrue(coordinator.ensure_game_started(controller=_FakeController()))
        self.assertEqual(len(client.launched), 2)

    def test_closed_game_window_is_relaunched_by_the_next_start(self):
        coordinator, client, clock = self._coordinator()
        client.window = {'exists': True, 'title': '白银之城'}
        self.assertEqual(coordinator.tick(), 'ready')
        self._write_status(state='started', message='游戏已通过官方启动器启动')
        client.window = {'exists': False}
        self.assertEqual(coordinator.tick(), 'closed')
        self.assertEqual(client.launched, [])

        def succeed(seconds):
            clock.now += seconds
            client.window = {'exists': True, 'title': '白银之城'}

        coordinator._sleep = succeed
        with patch.object(communicate.starting_emulator, 'emit'):
            self.assertTrue(coordinator.ensure_game_started(controller=_FakeController()))
        self.assertEqual(len(client.launched), 1)
        self.assertFalse(os.path.exists(self.status_file))

    def test_times_out_when_window_never_appears(self):
        coordinator, _client, clock = self._coordinator()
        coordinator._sleep = lambda seconds: setattr(clock, 'now', clock.now + seconds)
        with patch.object(communicate.starting_emulator, 'emit') as emit:
            self.assertFalse(coordinator.ensure_game_started(controller=_FakeController(), timeout=3.0))

        last = emit.call_args_list[-1]
        self.assertIs(last.args[0], True)
        self.assertIn('超时', last.args[1])

    def test_run_bar_shows_the_helper_stage_and_remaining_time(self):
        coordinator, client, clock = self._coordinator()
        emitted = []
        phases = []

        def on_sleep(seconds):
            clock.now += seconds
            if not client.window.get('exists'):
                self._write_status(state='launching', message='官方启动器正在更新：下载中',
                                   phase='updating', remaining=42.0, pid=os.getpid())
            if any(call[:3] == (False, None, 42) for call in emitted):
                client.window = {'exists': True, 'title': '白银之城'}

        coordinator._sleep = on_sleep
        with patch.object(communicate.starting_emulator, 'emit',
                          side_effect=lambda *a: emitted.append(a)), \
                patch('src.run_bar_phase.set_starting_phase', side_effect=phases.append):
            self.assertTrue(coordinator.ensure_game_started(controller=_FakeController()))

        self.assertIn((False, None, 42), emitted)
        self.assertIn('正在准备启动游戏', phases)
        self.assertIn('官方启动器正在更新：下载中', phases)
        self.assertEqual(phases[-1], '')


class TestStartChildSessionWrapper(_CoordinatorTestCase):
    def setUp(self):
        super().setUp()
        from ok import og
        self.enterContext(patch.object(og, 'executor', Mock(exclusive_owner=None)))
        self.enterContext(patch.object(child_start, 'tr', side_effect=lambda zh, en: zh))

    def test_contract_failure_does_not_patch_or_start_watcher(self):
        from ok.core.start_controller import StartController

        class Controller(StartController):
            pass

        coordinator = Mock()
        with patch('src.ui_patch_guard.installed_ok_script_version', return_value='3.0.32'):
            self.assertIsNone(csl.install_child_session_game_launch(
                controller_class=Controller, coordinator=coordinator))
        self.assertIs(Controller.start, StartController.start)
        self.assertIs(Controller._start_child_session, StartController._start_child_session)

        class Changed(Controller):
            def _wait_until_device_ready(self):
                return True

        self.assertIsNone(csl.install_child_session_game_launch(
            controller_class=Changed, coordinator=coordinator))
        self.assertIs(Changed.start, StartController.start)
        self.assertIs(Changed._start_child_session, StartController._start_child_session)
        coordinator.start.assert_not_called()

    def test_missing_runtime_task_marker_cannot_downgrade_to_connect_only(self):
        coordinator, client, _ = self._coordinator()
        controller = _FakeController()
        controller.starting = True
        client.window.update(exists=True)
        original = Mock()
        with patch.object(communicate.starting_emulator, 'emit') as emit:
            self.assertFalse(child_start._start_child_session_with_launcher(
                coordinator, original, controller, self.manager.device))
        original.assert_not_called()
        self.assertIn('框架版本', emit.call_args.args[1])

    def test_non_child_starts_are_not_blocked(self):
        from ok.core.start_controller import StartController

        class Controller(StartController):
            pass

        coordinator, _, _ = self._coordinator()
        self.manager.capture_selected = False
        self.assertTrue(child_start.install(Controller, coordinator))
        with patch('ok.core.start_controller.Handler'):
            controller = Controller({}, threading.Event())
        controller._active_task = object()
        controller.start()
        controller.handler.post.assert_called_once()

    def test_real_controller_keeps_cancel_until_confirmation_and_rejects_reentry(self):
        from ok import og
        from ok.core.start_controller import StartController
        from ok.ui.qt.shell.run_bar import RunBar, compute_run_state

        for outcome in ('cancel', 'timeout', 'success'):
            with self.subTest(outcome=outcome):
                coordinator, client, _ = self._coordinator()
                client.window.update(exists=True)

                class Controller(StartController):
                    pass

                with patch.object(coordinator, 'start'), patch.object(csl, '_coordinator', None):
                    csl.install_child_session_game_launch(controller_class=Controller, coordinator=coordinator)
                with patch('ok.core.start_controller.Handler'):
                    controller = Controller({}, threading.Event())
                controller.check_device_error = Mock(return_value=None)
                controller.check_auto_hdr = Mock()
                controller._start_gpu_driver_post_processing_check = Mock()
                executor = Mock(current_task=None, exclusive_owner=None, paused=True)
                task = Mock(enabled=False, _enabled=False, executor=executor)
                trigger = Mock(enabled=False, _enabled=False, executor=executor, enable_after_start=True)
                executor.get_all_tasks.return_value = [trigger]
                events = []
                bar = Mock(_starting=False)

                def update(done, error, seconds):
                    events.append((done, error))
                    RunBar._on_starting(bar, done, error, seconds)
                    bar._state = compute_run_state(executor, self.manager, bar._starting)

                def confirm(*args, **kwargs):
                    events.append(('confirm', bar._state.button))
                    controller.start()
                    controller.start(task)
                    if outcome == 'cancel':
                        RunBar.toggle_executor(bar)
                    return 'login timeout' if outcome == 'timeout' else None

                with (patch.object(og, 'executor', executor), patch.object(og, 'device_manager', self.manager),
                      patch.object(og, 'app', Mock(start_controller=controller)),
                      patch.object(communicate.task, 'emit'),
                      patch.object(communicate.starting_emulator, 'emit', side_effect=update),
                      patch('src.child_login.confirm_login', side_effect=confirm)):
                    controller.start(task)
                    result = controller.handler.post.call_args.args[0]()
                self.assertIn(('confirm', 'cancel'), events)
                controller.handler.post.assert_called_once()
                self.assertEqual(controller._cancel_requested.is_set(), outcome == 'cancel')
                self.assertIsNone(controller._active_task)
                self.assertFalse(controller.is_task_pending(task))
                self.assertFalse(bar._starting)
                terminal = [error for done, error in events if done is True]
                self.assertEqual(len(terminal), 1, events)
                self.assertEqual(result, outcome == 'success')
                if outcome == 'success':
                    self.assertIsNone(terminal[0])
                    executor.start.assert_called_once()
                    self.assertTrue(task._enabled and trigger._enabled)
                else:
                    self.assertTrue(terminal[0])
                    executor.start.assert_not_called()
                    executor.enqueue_onetime_task.assert_not_called()
                    self.assertFalse(task._enabled or trigger._enabled)

    def test_fresh_task_waits_for_login_and_propagates_timeout(self):
        coordinator, client, _ = self._coordinator()
        controller = _FakeController()
        controller._active_task = object()
        client.on_launch = lambda _: client.window.update(exists=True)
        original = Mock(return_value=True)
        with (patch('src.child_login.confirm_login', return_value='login timeout') as confirm,
              patch.object(communicate.starting_emulator, 'emit') as emit):
            result = child_start._start_child_session_with_launcher(
                coordinator, original, controller, self.manager.device)

        self.assertFalse(result)
        original.assert_not_called()
        controller._wait_until_device_ready.assert_called_once_with(refresh_first=False)
        confirm.assert_called_once()
        self.assertTrue(confirm.call_args.kwargs['fresh'])
        emit.assert_called_with(True, 'login timeout', 0)

    def test_changed_window_or_focus_failure_stops_before_confirmation(self):
        coordinator, client, _ = self._coordinator()
        controller = _FakeController()
        controller._active_task = object()
        client.window.update(exists=True, hwnd=71)
        window = self.manager.hwnd_window
        with (patch('src.child_login.confirm_login') as confirm,
              patch.object(communicate.starting_emulator, 'emit') as emit):
            for hwnd in (72, 71):
                window.capture_target_signature = (hwnd, 1920, 1080)
                window.bring_to_front.return_value = False
                self.assertFalse(child_start._start_child_session_with_launcher(
                    coordinator, Mock(), controller, self.manager.device))
                self.assertTrue(emit.call_args.args[1])
        window.bring_to_front.assert_called_once()
        confirm.assert_not_called()

    def test_already_running_window_is_not_a_fresh_launch(self):
        coordinator, client, _ = self._coordinator()
        controller = _FakeController()
        controller._active_task = object()
        client.window.update(exists=True)
        with patch('src.child_login.confirm_login', return_value=None) as confirm:
            self.assertTrue(child_start._start_child_session_with_launcher(
                coordinator, Mock(return_value=True), controller, self.manager.device))
        self.assertFalse(confirm.call_args.kwargs['fresh'])
        self.assertEqual(client.launched, [])

    def test_connect_only_and_failed_start_never_attempt_login(self):
        coordinator, client, _ = self._coordinator()
        controller = _FakeController()
        client.window.update(exists=True)
        with patch('src.child_login.confirm_login') as confirm:
            self.assertTrue(child_start._start_child_session_with_launcher(
                coordinator, Mock(return_value=True), controller, self.manager.device))
            controller._active_task = object()
            controller._wait_until_device_ready.return_value = False
            self.assertFalse(child_start._start_child_session_with_launcher(
                coordinator, Mock(return_value=False), controller, self.manager.device))
        confirm.assert_not_called()

    def test_connects_agent_waits_for_official_launch_and_delegates(self):
        coordinator, client, _clock = self._coordinator()
        client.reachable = False
        controller = _FakeController()
        client.wait_until_reachable = Mock(side_effect=lambda *a: setattr(client, 'reachable', True) or True)

        def on_launch(_kwargs):
            client.window = {'exists': True, 'title': '白银之城'}

        client.on_launch = on_launch
        seen = {}

        def original(ctrl, device, initial_refresh_done=False):
            seen['controller'] = ctrl
            seen['window_exists'] = client.window.get('exists')
            seen['initial_refresh_done'] = initial_refresh_done
            return 'started'

        device = {'device': 'windows'}
        with patch.object(communicate.starting_emulator, 'emit') as emit, \
                patch.object(communicate.child_session_connect, 'emit') as connect:
            result = child_start._start_child_session_with_launcher(coordinator, original, controller, device, True)

        self.assertEqual(result, 'started')
        connect.assert_called_once_with()
        emit.assert_any_call(False, None, 5)
        client.wait_until_reachable.assert_called_once_with(5, controller.exit_event, controller._cancelled)
        self.assertIs(seen['controller'], controller)
        self.assertTrue(seen['window_exists'])
        self.assertTrue(seen['initial_refresh_done'])
        self.assertEqual(len(client.launched), 1)

    def test_agent_never_reachable_shows_upstream_error(self):
        coordinator, client, _clock = self._coordinator()
        client.reachable = False
        client.wait_until_reachable = Mock(return_value=False)
        original = Mock(return_value='started')
        device = {'device': 'windows'}
        with patch.object(communicate.starting_emulator, 'emit') as emit, \
                patch.object(communicate.child_session_connect, 'emit') as connect:
            self.assertFalse(child_start._start_child_session_with_launcher(
                coordinator, original, _FakeController(), device))

        connect.assert_called_once_with()
        self.assertEqual(emit.call_args_list[-1].args,
                         (True, 'Child session is not ready. Open the Child Session tab and connect.', 0))
        original.assert_not_called()
        self.assertEqual(client.launched, [])

    def test_mcp_execution_keeps_upstream_behaviour(self):
        coordinator, client, _clock = self._coordinator()
        original = Mock(return_value='started')
        controller = _FakeController()
        device = {'device': 'windows'}
        with patch('src.mcp_context.is_mcp_execution', return_value=True):
            result = child_start._start_child_session_with_launcher(coordinator, original, controller, device)
        self.assertEqual(result, 'started')
        original.assert_called_once_with(controller, device, False)
        self.assertEqual(client.launched, [])

    def test_installer_wraps_start_controller_once(self):
        coordinator, client, _clock = self._coordinator()
        client.window = {'exists': True, 'title': '白银之城'}
        other = Mock()

        from ok.core.start_controller import StartController

        class _FakeStartController(StartController):
            def _start_child_session(self, device, initial_refresh_done=False):
                return ('original', device, initial_refresh_done)

        try:
            first = csl.install_child_session_game_launch(
                object(), controller_class=_FakeStartController, coordinator=coordinator)
            second = csl.install_child_session_game_launch(
                object(), controller_class=_FakeStartController, coordinator=other)
            self.assertIs(first, coordinator)
            self.assertIs(second, coordinator)
            self.assertTrue(_FakeStartController._ok_spa_child_session_launch_installed)
            other.start.assert_not_called()

            device = {'device': 'windows'}
            with patch.object(communicate.starting_emulator, 'emit'), patch('ok.core.start_controller.Handler'):
                result = _FakeStartController({}, threading.Event())._start_child_session(device)
            self.assertEqual(result, ('original', device, False))
            self.assertEqual(client.launched, [])
        finally:
            coordinator.stop()
            if hasattr(_FakeStartController, '_ok_spa_child_session_launch_installed'):
                del _FakeStartController._ok_spa_child_session_launch_installed


class TestChildSessionLaunchHelper(_CoordinatorTestCase):
    def _run_helper(self, cancel_file='', window_size=''):
        status_file = os.path.join(self.project, 'logs', csl.STATUS_FILE_NAME)
        log_file = os.path.join(self.project, 'logs', csl.LOG_FILE_NAME)
        argv = ['--launcher-exe', self.launcher, '--status-file', status_file, '--log-file', log_file]
        if cancel_file:
            argv += ['--cancel-file', cancel_file]
        if window_size:
            argv += ['--window-size', window_size]
        saved = sys.stdout, sys.stderr
        try:
            code = csl.helper_main(argv)
        finally:
            sys.stdout, sys.stderr = saved
        return code, csl.read_status_file(status_file), log_file

    def test_helper_reports_started_game(self):
        with patch.object(ql, 'enable_dpi_awareness') as dpi, \
                patch.object(ql, 'launch_via_official_launcher', return_value=4321) as launch, \
                patch.object(ql, 'ensure_game_window_resolution') as resize:
            code, status, log_file = self._run_helper()
        self.assertEqual(code, 0)
        dpi.assert_called_once_with()
        launch.assert_called_once_with(launcher_exe=self.launcher)
        resize.assert_not_called()
        self.assertEqual(status['state'], 'started')
        self.assertEqual(status['hwnd'], 4321)
        self.assertEqual(status['launcher_exe'], self.launcher)
        self.assertIsNone(status['window_size'])
        with open(log_file, 'r', encoding='utf-8') as handle:
            log_text = handle.read()
        self.assertIn('child session launch helper started', log_text)
        self.assertIn('game window keeps the resolution chosen by the game', log_text)
        self.assertIsNone(ql._cancel_check.get())

    def test_helper_resizes_the_game_window_when_a_resolution_is_chosen(self):
        with patch.object(ql, 'enable_dpi_awareness'), \
                patch.object(ql, 'launch_via_official_launcher', return_value=4321), \
                patch.object(ql, 'ensure_game_window_resolution', return_value=True) as resize:
            code, status, log_file = self._run_helper(window_size='1920x1080')
        self.assertEqual(code, 0)
        resize.assert_called_once_with(1920, 1080)
        self.assertEqual(status['state'], 'started')
        self.assertEqual(status['hwnd'], 4321)
        self.assertEqual(status['window_size'], [1920, 1080])
        with open(log_file, 'r', encoding='utf-8') as handle:
            self.assertIn('game window client area is 1920x1080', handle.read())
        self.assertIsNone(ql._cancel_check.get())

    def test_helper_reports_launcher_error(self):
        error = ql.QuickLaunchError('官方启动器已启动，但没有找到启动器窗口。请手动打开官方启动器后重试。')
        with patch.object(ql, 'enable_dpi_awareness'), \
                patch.object(ql, 'launch_via_official_launcher', side_effect=error), \
                patch.object(ql, 'ensure_game_window_resolution') as resize:
            code, status, _log_file = self._run_helper()
        self.assertEqual(code, 1)
        self.assertEqual(status['state'], 'failed')
        self.assertEqual(status['message'], str(error))
        resize.assert_not_called()

    def test_helper_keeps_started_game_when_resize_fails(self):
        with patch.object(ql, 'enable_dpi_awareness'), \
                patch.object(ql, 'launch_via_official_launcher', return_value=4321), \
                patch.object(ql, 'ensure_game_window_resolution', return_value=False):
            code, status, log_file = self._run_helper(window_size='1920x1080')
        self.assertEqual(code, 0)
        self.assertEqual(status['state'], 'started')
        self.assertIsNone(status['window_size'])
        with open(log_file, 'r', encoding='utf-8') as handle:
            self.assertIn('game window resize was not applied; the game keeps its own window size', handle.read())

    def test_helper_keeps_started_game_when_resize_raises(self):
        with patch.object(ql, 'enable_dpi_awareness'), \
                patch.object(ql, 'launch_via_official_launcher', return_value=4321), \
                patch.object(ql, 'ensure_game_window_resolution', side_effect=RuntimeError('boom')):
            code, status, _log_file = self._run_helper(window_size='1920x1080')
        self.assertEqual(code, 0)
        self.assertEqual(status['state'], 'started')
        self.assertEqual(status['hwnd'], 4321)
        self.assertIsNone(status['window_size'])

    def test_helper_ignores_an_unusable_window_size(self):
        with patch.object(ql, 'enable_dpi_awareness'), \
                patch.object(ql, 'launch_via_official_launcher', return_value=4321), \
                patch.object(ql, 'ensure_game_window_resolution') as resize:
            code, status, _log_file = self._run_helper(window_size='best')
        self.assertEqual(code, 0)
        resize.assert_not_called()
        self.assertIsNone(status['window_size'])

    def test_helper_honours_cancel_file(self):
        cancel_file = os.path.join(self.project, 'logs', csl.CANCEL_FILE_NAME)
        with open(cancel_file, 'w', encoding='utf-8'):
            pass

        def fake_launch(launcher_exe=None):
            ql._raise_if_cancelled()
            return 1

        with patch.object(ql, 'enable_dpi_awareness'), \
                patch.object(ql, 'launch_via_official_launcher', side_effect=fake_launch), \
                patch.object(ql, 'ensure_game_window_resolution') as resize:
            code, status, _log_file = self._run_helper(cancel_file=cancel_file)
        self.assertEqual(code, 1)
        self.assertEqual(status['state'], 'cancelled')
        resize.assert_not_called()
        self.assertIsNone(ql._cancel_check.get())

    def test_helper_publishes_launch_stage_and_resets_reporter(self):
        status_file = os.path.join(self.project, 'logs', csl.STATUS_FILE_NAME)
        seen = {}

        def fake_launch(launcher_exe=None):
            ql._report_launch_progress('updating', '官方启动器正在更新：下载中', 321.0)
            seen.update(csl.read_status_file(status_file))
            return 4321

        with patch.object(ql, 'enable_dpi_awareness'), \
                patch.object(ql, 'launch_via_official_launcher', side_effect=fake_launch), \
                patch.object(ql, 'ensure_game_window_resolution', return_value=True):
            code, status, _log_file = self._run_helper()
        self.assertEqual(code, 0)
        self.assertEqual(seen['state'], 'launching')
        self.assertEqual(seen['phase'], 'updating')
        self.assertEqual(seen['message'], '官方启动器正在更新：下载中')
        self.assertEqual(seen['remaining'], 321.0)
        self.assertEqual(seen['pid'], os.getpid())
        self.assertEqual(status['state'], 'started')
        self.assertIsNone(ql._launch_reporter.get())


class TestOfficialLauncherExplicitPath(unittest.TestCase):
    @patch.object(ql, '_wait_for_game_process', return_value=True)
    @patch.object(ql, 'click_start_button', return_value=True)
    @patch.object(ql, '_wait_for_start_button', return_value=(1234, object()))
    @patch.object(ql, '_game_process_ids', return_value=set())
    @patch.object(ql, 'find_launcher_window', return_value=1234)
    @patch.object(ql, 'normalize_launcher_exe', side_effect=lambda raw: raw)
    @patch.object(ql, 'resolve_launcher_exe')
    def test_explicit_launcher_exe_is_used_without_resolving(self, resolve, normalize, find_window,
                                                              pids, wait_button, click, confirm):
        launcher = r'D:\Silver Palace\Launcher.exe'
        self.assertEqual(ql.launch_via_official_launcher(launcher_exe=launcher), 1234)
        resolve.assert_not_called()
        normalize.assert_called_once_with(launcher)
        wait_button.assert_called_once_with(launcher_exe=launcher)
        click.assert_called_once_with(1234)
        confirm.assert_called_once_with()

    @patch.object(ql, 'resolve_launcher_exe')
    @patch.object(ql, 'normalize_launcher_exe', return_value=None)
    def test_invalid_explicit_launcher_exe_is_rejected(self, normalize, resolve):
        with self.assertRaises(ql.QuickLaunchError) as caught:
            ql.launch_via_official_launcher(launcher_exe='Z:\\missing\\Launcher.exe')
        self.assertIn('Z:\\missing\\Launcher.exe', str(caught.exception))
        resolve.assert_not_called()


if __name__ == '__main__':
    unittest.main()
