import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from ok.child_session import launcher

from src import child_session_launch_guard as guard


class _FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def _proc(pid, name, username, cmdline=None):
    proc = SimpleNamespace(info={'pid': pid, 'name': name, 'cmdline': cmdline or []})
    proc.username = lambda: username
    return proc


class TestChildSessionLaunchGuard(unittest.TestCase):
    def test_shell_ready_returns_after_settle_without_polling(self):
        clock = _FakeClock()
        seen = []

        def shell_pids(session_id):
            seen.append(session_id)
            return [4321]

        self.assertTrue(guard.wait_for_interactive_shell(
            9, timeout=5.0, poll=0.25, settle=0.5,
            sleep=clock.sleep, clock=clock.monotonic, shell_pids=shell_pids))
        self.assertEqual(seen, [9])
        self.assertEqual(clock.sleeps, [0.5])

    def test_shell_ready_polls_until_explorer_appears(self):
        clock = _FakeClock()
        answers = iter([[], [], [42]])

        self.assertTrue(guard.wait_for_interactive_shell(
            3, timeout=5.0, poll=0.25, settle=0.0,
            sleep=clock.sleep, clock=clock.monotonic, shell_pids=lambda session_id: next(answers)))
        self.assertEqual(clock.sleeps, [0.25, 0.25])

    def test_shell_wait_times_out(self):
        clock = _FakeClock()

        self.assertFalse(guard.wait_for_interactive_shell(
            3, timeout=1.0, poll=0.25, settle=0.0,
            sleep=clock.sleep, clock=clock.monotonic, shell_pids=lambda session_id: []))
        self.assertEqual(clock.sleeps, [0.25, 0.25, 0.25, 0.25])

    def test_shell_probe_errors_count_as_not_ready(self):
        clock = _FakeClock()

        def broken(session_id):
            raise OSError('session vanished')

        self.assertFalse(guard.wait_for_interactive_shell(
            3, timeout=0.5, poll=0.25, settle=0.0,
            sleep=clock.sleep, clock=clock.monotonic, shell_pids=broken))
        self.assertEqual(clock.sleeps, [0.25, 0.25])

    def test_agent_command_requires_agent_script_project_and_project_dir(self):
        cmdline = [r'D:\1\ok-spa\.venv\Scripts\pythonw.exe',
                   r'D:\1\ok-spa\.venv\Lib\site-packages\ok\child_session\agent.py',
                   '--project', r'D:\1\ok-spa']
        self.assertTrue(guard._is_agent_command(cmdline, r'D:\1\ok-spa'))
        self.assertTrue(guard._is_agent_command(
            [r'D:/1/ok-spa/.venv/Lib/site-packages/ok/child_session/agent.py',
             '--project', r'D:/1/ok-spa/'], r'd:\1\ok-spa'))
        self.assertFalse(guard._is_agent_command(cmdline, r'D:\1\ok-spa-other'))
        self.assertFalse(guard._is_agent_command([r'python.exe', r'D:\1\ok-spa\agent.py'], r'D:\1\ok-spa'))
        self.assertFalse(guard._is_agent_command([r'python.exe', r'D:\1\ok-spa\main.py',
                                                  '--project', r'D:\1\ok-spa'], r'D:\1\ok-spa'))
        self.assertFalse(guard._is_agent_command(None, r'D:\1\ok-spa'))

    def test_interactive_shell_requires_explorer_of_a_real_user_in_session(self):
        procs = [
            _proc(10, 'explorer.exe', r'DESKTOP\Administrator'),
            _proc(11, 'explorer.exe', 'NT AUTHORITY\\SYSTEM'),
            _proc(12, 'sihost.exe', r'DESKTOP\Administrator'),
            _proc(13, 'explorer.exe', ''),
        ]
        sessions = {10: 9, 11: 9, 12: 9, 13: 9}

        with patch('psutil.process_iter', return_value=procs), \
                patch.object(guard, '_process_session', side_effect=sessions.get):
            self.assertEqual(guard.interactive_shell_pids(9), [10])

        sessions[10] = 1
        with patch('psutil.process_iter', return_value=procs), \
                patch.object(guard, '_process_session', side_effect=sessions.get):
            self.assertEqual(guard.interactive_shell_pids(9), [])

    def test_system_agents_filter_by_command_owner_and_session(self):
        good = [r'pythonw.exe', r'D:\1\ok-spa\ok\child_session\agent.py',
                '--project', r'D:\1\ok-spa']
        procs = [
            _proc(20, 'pythonw.exe', 'NT AUTHORITY\\SYSTEM', good),
            _proc(21, 'pythonw.exe', r'DESKTOP\Administrator', good),
            _proc(22, 'pythonw.exe', 'NT AUTHORITY\\SYSTEM', [r'pythonw.exe', r'D:\1\ok-spa\main.py']),
            _proc(23, 'pythonw.exe', 'NT AUTHORITY\\SYSTEM', [r'pythonw.exe', r'D:\other\ok\child_session\agent.py',
                                                              '--project', r'D:\other']),
        ]
        sessions = {20: 9, 21: 9, 22: 9, 23: 9}

        with patch('psutil.process_iter', return_value=procs), \
                patch.object(guard, '_process_session', side_effect=sessions.get):
            self.assertEqual(guard.system_agent_pids(9, r'D:\1\ok-spa'), [20])

        sessions[20] = 1
        with patch('psutil.process_iter', return_value=procs), \
                patch.object(guard, '_process_session', side_effect=sessions.get):
            self.assertEqual(guard.system_agent_pids(9, r'D:\1\ok-spa'), [])

    def test_terminate_kills_only_the_found_system_agents(self):
        killed = []
        procs = {}

        def make_process(pid):
            proc = MagicMock()
            proc.pid = pid
            proc.kill.side_effect = lambda: killed.append(pid)
            procs[pid] = proc
            return proc

        with patch.object(guard, 'system_agent_pids', return_value=[31, 32]), \
                patch('psutil.Process', side_effect=make_process), \
                patch('psutil.wait_procs') as wait_procs, \
                patch.object(launcher, '_try_enable_privilege') as privilege:
            self.assertEqual(guard.terminate_system_agents(9, r'D:\1\ok-spa'), 2)

        self.assertEqual(killed, [31, 32])
        self.assertEqual(len(wait_procs.call_args.args[0]), 2)
        self.assertEqual(wait_procs.call_args.kwargs['timeout'], 3)
        privilege.assert_called_once_with('SeDebugPrivilege')

    def test_terminate_is_a_no_op_without_system_agents(self):
        with patch.object(guard, 'system_agent_pids', return_value=[]), \
                patch('psutil.Process') as process:
            self.assertEqual(guard.terminate_system_agents(9, r'D:\1\ok-spa'), 0)
        process.assert_not_called()

    def test_launch_waits_clears_stale_agents_and_forwards_elevate(self):
        order = []
        original = MagicMock(return_value='launched')

        with patch.object(guard, 'wait_for_interactive_shell',
                          side_effect=lambda session_id: order.append(('wait', session_id)) or True), \
                patch.object(guard, 'terminate_system_agents',
                             side_effect=lambda session_id, project: order.append(('clean', session_id, project)) or 1):
            result = guard.launch_agent_when_shell_ready(original, 9, r'D:\1\ok-spa', elevate=False)

        self.assertEqual(result, 'launched')
        self.assertEqual(order, [('wait', 9), ('clean', 9, r'D:\1\ok-spa')])
        original.assert_called_once_with(9, r'D:\1\ok-spa', elevate=False)

    def test_install_wraps_upstream_launcher_once(self):
        calls = []

        def original(session_id, project_dir, elevate=True):
            calls.append((session_id, project_dir, elevate))
            return 'ok'

        with patch.object(launcher, 'launch_agent_in_session', original):
            guard.install_child_session_launch_guard()
            wrapper = launcher.launch_agent_in_session
            self.assertIsNot(wrapper, original)
            self.assertTrue(getattr(wrapper, '_ok_spa_shell_ready_patch', False))
            guard.install_child_session_launch_guard()
            self.assertIs(launcher.launch_agent_in_session, wrapper)

            with patch.object(guard, 'wait_for_interactive_shell', return_value=True), \
                    patch.object(guard, 'terminate_system_agents', return_value=0):
                self.assertEqual(wrapper(7, r'D:\1\ok-spa', elevate=False), 'ok')
                self.assertEqual(wrapper(7, r'D:\1\ok-spa'), 'ok')

        self.assertEqual(calls, [(7, r'D:\1\ok-spa', False), (7, r'D:\1\ok-spa', True)])


if __name__ == '__main__':
    unittest.main()
