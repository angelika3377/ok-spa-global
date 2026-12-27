import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src import quick_launch as ql


class _FakeRect:
    def __init__(self, left, top, right, bottom):
        self.left = left
        self.top = top
        self.right = right
        self.bottom = bottom


class _FakeElement:
    def __init__(self, name='', class_name='', rect=(0, 0, 0, 0)):
        self.CurrentName = name
        self.CurrentClassName = class_name
        self.CurrentBoundingRectangle = _FakeRect(*rect)


class _FakeArray:
    def __init__(self, elements):
        self._elements = elements
        self.Length = len(elements)

    def GetElement(self, index):
        return self._elements[index]


class _FakeRoot:
    def __init__(self, elements):
        self._elements = elements

    def FindAll(self, _scope, _condition):
        return _FakeArray(self._elements)


class _FakeWalker:
    def __init__(self, parents):
        self._parents = parents

    def GetParentElement(self, element):
        return self._parents.get(id(element))


class _FakeUia:
    def __init__(self, elements, parents):
        self.ControlViewWalker = _FakeWalker(parents)

    def CreateTrueCondition(self):
        return object()


class _FakeUiaModule:
    TreeScope_Descendants = 4


class TestQuickLaunch(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.install = os.path.join(self.temp.name, 'SilverPalaceLauncherCN')
        self.version_dir = os.path.join(self.install, '1.2.8.2416')
        os.makedirs(self.version_dir)
        self.launcher = os.path.join(self.install, ql.LAUNCHER_EXE_NAME)
        with open(self.launcher, 'wb') as f:
            f.write(b'MZ')
        self.ui_exe = os.path.join(self.version_dir, ql.LAUNCHER_UI_EXE_NAME)
        with open(self.ui_exe, 'wb') as f:
            f.write(b'MZ')
        self.game_root = os.path.join(self.install, 'Silver Palace')
        self.win64 = os.path.join(self.game_root, 'SilverPalace', 'Binaries', 'Win64')
        os.makedirs(self.win64)
        self.game_exe = os.path.join(self.win64, ql.SHIPPING_EXE_NAME)
        with open(self.game_exe, 'wb') as f:
            f.write(b'MZ')

    def tearDown(self):
        self.temp.cleanup()

    def test_normalize_launcher_paths(self):
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(self.launcher)),
                         os.path.normcase(self.launcher))
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(self.install)),
                         os.path.normcase(self.launcher))
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(f'"{self.install}"')),
                         os.path.normcase(self.launcher))
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(self.ui_exe)),
                         os.path.normcase(self.launcher))
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(self.version_dir)),
                         os.path.normcase(self.launcher))
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(self.game_exe)),
                         os.path.normcase(self.launcher))
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(self.game_root)),
                         os.path.normcase(self.launcher))
        self.assertIsNone(ql.normalize_launcher_exe(os.path.join(self.temp.name, 'missing.exe')))
        empty = os.path.join(self.temp.name, 'empty')
        os.makedirs(empty)
        self.assertIsNone(ql.normalize_launcher_exe(empty))
        self.assertIsNone(ql.normalize_launcher_exe(None))

    def test_normalize_uses_versioned_ui_exe_when_bootstrap_is_absent(self):
        other = os.path.join(self.temp.name, 'LauncherOnly')
        version = os.path.join(other, '9.9.9')
        os.makedirs(version)
        ui_exe = os.path.join(version, ql.LAUNCHER_UI_EXE_NAME)
        with open(ui_exe, 'wb') as f:
            f.write(b'MZ')
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(other)),
                         os.path.normcase(ui_exe))

    @patch.object(ql, '_registry_install_roots', return_value=[])
    @patch.object(ql, '_default_install_roots', return_value=[])
    @patch.object(ql, 'running_launcher_exe', return_value=None)
    @patch.object(ql, 'running_game_exe', return_value=None)
    def test_discover_launcher_uses_env_and_device_hint(self, running_game, running_launcher, defaults, registry):
        with patch.dict(os.environ, {'SILVER_PALACE_LAUNCHER_PATH': self.install}, clear=False):
            self.assertEqual(os.path.normcase(ql.discover_launcher_exe()),
                             os.path.normcase(self.launcher))
        with patch.dict(os.environ, {'SILVER_PALACE_LAUNCHER_PATH': ''}, clear=False):
            self.assertIsNone(ql.discover_launcher_exe())
            self.assertEqual(os.path.normcase(ql.discover_launcher_exe(device_exe=self.game_exe)),
                             os.path.normcase(self.launcher))

    @patch.object(ql, '_registry_install_roots', return_value=[])
    @patch.object(ql, '_default_install_roots', return_value=[])
    @patch.object(ql, 'running_game_exe', return_value=None)
    @patch.object(ql, 'running_launcher_exe', return_value=None)
    def test_discover_launcher_uses_registry_and_running_launcher(self, running_launcher, running_game, defaults, registry):
        registry.return_value = [self.install]
        self.assertEqual(os.path.normcase(ql.discover_launcher_exe()),
                         os.path.normcase(self.launcher))
        registry.return_value = []
        running_launcher.return_value = self.ui_exe
        self.assertEqual(os.path.normcase(ql.discover_launcher_exe()),
                         os.path.normcase(self.launcher))

    @patch.object(ql, 'discover_launcher_exe', return_value=None)
    def test_configured_bad_path_does_not_fall_back(self, discover):
        with patch.object(ql, '_configured_game_path', return_value='Z:/missing'):
            with self.assertRaises(ql.QuickLaunchError):
                ql.resolve_launcher_exe()
        discover.assert_not_called()

    @patch.object(ql, 'discover_launcher_exe', return_value='X:/Launcher.exe')
    def test_resolve_launcher_uses_configured_or_discovered_path(self, discover):
        with patch.object(ql, '_configured_game_path', return_value=self.install):
            self.assertEqual(os.path.normcase(ql.resolve_launcher_exe()),
                             os.path.normcase(self.launcher))
        discover.assert_not_called()
        with patch.object(ql, '_configured_game_path', return_value=''):
            self.assertEqual(ql.resolve_launcher_exe(), 'X:/Launcher.exe')
        discover.assert_called_once()

    def test_find_status_button_prefers_start_text_and_uses_parent_rect(self):
        walker_parent = _FakeElement(class_name='GameStatusButton', rect=(1498, 888, 1740, 948))
        running = _FakeElement('游戏运行中', 'qctrl_components::QctrlLabel')
        start = _FakeElement('开始游戏', 'qctrl_components::QctrlLabel')
        other = _FakeElement('公告', 'qctrl_components::QctrlLabel')
        elements = [other, running, start]
        uia = _FakeUia(elements, {id(running): walker_parent, id(start): walker_parent})
        button = ql._find_status_button(uia, _FakeUiaModule, _FakeRoot(elements))
        self.assertIsNotNone(button)
        self.assertEqual(button.text, '开始游戏')
        self.assertEqual((button.left, button.top, button.right, button.bottom),
                         (1498, 888, 1740, 948))
        self.assertEqual(button.center, (1619, 918))

    def test_english_global_launcher_is_recognized(self):
        root = os.path.join(self.temp.name, 'SilverPalaceLauncherGlobal')
        version = os.path.join(root, '1.2.8.2345')
        os.makedirs(version)
        ui_exe = os.path.join(version, 'SilverPalaceLauncherGlobal.exe')
        with open(ui_exe, 'wb') as f:
            f.write(b'MZ')
        self.assertEqual(os.path.normcase(ql.normalize_launcher_exe(root)), os.path.normcase(ui_exe))

        expected = {
            'Start Game': 'start', 'Game is running': 'running', 'Update Game': 'update_action',
            'Update Now': 'update_action', 'Resume Download': 'update_action', 'Downloading': 'updating',
            'Paused': 'updating', 'Verifying': 'updating', 'Failed to update game!': 'failed',
            'Download Game': 'unknown', 'Pre-download': 'unknown', 'Log In': 'unknown',
        }
        parent = _FakeElement(class_name='GameStatusButton', rect=(1498, 888, 1740, 948))
        for label, kind in expected.items():
            with self.subTest(label=label):
                element = _FakeElement(label, 'qctrl_components::QctrlLabel')
                button = ql._find_status_button(
                    _FakeUia([element], {id(element): parent}), _FakeUiaModule, _FakeRoot([element]))
                self.assertEqual(ql._classify_launcher_status(button.text), kind)

    def test_find_status_button_reports_running_state(self):
        parent = _FakeElement(class_name='GameStatusButton', rect=(1498, 888, 1740, 948))
        running = _FakeElement('游戏运行中', 'qctrl_components::QctrlLabel')
        elements = [running]
        uia = _FakeUia(elements, {id(running): parent})
        button = ql._find_status_button(uia, _FakeUiaModule, _FakeRoot(elements))
        self.assertEqual(button.text, '游戏运行中')

    def test_find_status_button_falls_back_to_named_button(self):
        button_element = _FakeElement('开始游戏', 'GameStatusButton', (10, 20, 110, 60))
        elements = [button_element]
        uia = _FakeUia(elements, {})
        button = ql._find_status_button(uia, _FakeUiaModule, _FakeRoot(elements))
        self.assertEqual(button.text, '开始游戏')
        self.assertEqual(button.center, (60, 40))

    @patch.object(ql, '_activate_window', return_value=True)
    @patch.object(ql, 'launcher_status')
    @patch.object(ql.time, 'sleep')
    def test_click_start_button_clicks_center_of_status_button(self, sleep, status, activate):
        status.return_value = ql.LauncherButton('开始游戏', 1498, 888, 1740, 948)
        calls = []
        fake_api = SimpleNamespace(
            SetCursorPos=lambda pos: calls.append(('SetCursorPos', pos)),
            mouse_event=lambda *args: calls.append(('mouse_event', args[0])),
        )
        fake_con = SimpleNamespace(MOUSEEVENTF_LEFTDOWN=2, MOUSEEVENTF_LEFTUP=4)
        with patch.dict(sys.modules, {'win32api': fake_api, 'win32con': fake_con}):
            self.assertTrue(ql.click_start_button(123))
        self.assertEqual(calls[0], ('SetCursorPos', (1619, 918)))
        self.assertEqual([c[1] for c in calls[1:]], [2, 4])

    @patch.object(ql, '_activate_window', return_value=True)
    @patch.object(ql, 'launcher_status')
    def test_click_start_button_skips_when_launcher_reports_running(self, status, activate):
        status.return_value = ql.LauncherButton('游戏运行中', 1498, 888, 1740, 948)
        fake_api = SimpleNamespace(SetCursorPos=Mock(), mouse_event=Mock())
        with patch.dict(sys.modules, {'win32api': fake_api, 'win32con': SimpleNamespace()}):
            self.assertFalse(ql.click_start_button(123))
        fake_api.SetCursorPos.assert_not_called()
        fake_api.mouse_event.assert_not_called()

    @patch.object(ql, '_activate_window', return_value=False)
    def test_click_start_button_requires_foreground(self, activate):
        with self.assertRaises(ql.QuickLaunchError):
            ql.click_start_button(123)

    @patch.object(ql, '_activate_window', return_value=True)
    @patch.object(ql, 'launcher_status', return_value=None)
    def test_click_start_button_requires_readable_status(self, status, activate):
        with self.assertRaises(ql.QuickLaunchError):
            ql.click_start_button(123)

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status')
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_polls_until_start_appears(self, sleep, status, visible, find):
        status.side_effect = [
            None,
            ql.LauncherButton('游戏运行中', 1, 1, 2, 2),
            ql.LauncherButton('开始游戏', 10, 20, 110, 60),
        ]
        hwnd, button = ql._wait_for_start_button(timeout=10)
        self.assertEqual(hwnd, 123)
        self.assertEqual(button.text, '开始游戏')
        self.assertEqual(sleep.call_count, 2)

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status', return_value=ql.LauncherButton('游戏运行中', 1, 1, 2, 2))
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_reports_stale_running_state(self, sleep, status, visible, find):
        with self.assertRaises(ql.QuickLaunchError) as ctx:
            ql._wait_for_start_button(timeout=0)
        self.assertIn('游戏运行中', str(ctx.exception))

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status', return_value=None)
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_reports_missing_button(self, sleep, status, visible, find):
        with self.assertRaises(ql.QuickLaunchError) as ctx:
            ql._wait_for_start_button(timeout=0)
        self.assertIn('开始游戏', str(ctx.exception))

    def test_classify_launcher_status(self):
        cases = {
            '开始游戏': 'start',
            ' 开始游戏\n': 'start',
            '游戏运行中': 'running',
            '更新': 'update_action',
            '更新游戏': 'update_action',
            '立即更新': 'update_action',
            '下载更新': 'update_action',
            '安装更新': 'update_action',
            '更新并重启': 'update_action',
            '检查更新': 'update_action',
            '继续': 'update_action',
            '继续下载': 'update_action',
            '更新补丁': 'update_action',
            '重启': 'update_action',
            '重试': 'update_action',
            '重启启动器': 'update_action',
            '更新中': 'updating',
            '正在更新': 'updating',
            '下载中 45%': 'updating',
            '正在校验文件': 'updating',
            '校验资源': 'updating',
            '解压中': 'updating',
            '安装中': 'updating',
            '正在验证文件': 'updating',
            '准备更新': 'updating',
            '等待下载': 'updating',
            '已暂停': 'updating',
            '更新完成': 'updating',
            '暂停': 'updating',
            '暂停更新': 'updating',
            '停止更新': 'updating',
            '取消更新': 'updating',
            '暂停下载': 'updating',
            '正在重启启动器': 'updating',
            '更新失败': 'failed',
            '下载失败，请重试': 'failed',
            '网络异常': 'failed',
            '公告': 'unknown',
            '下载游戏': 'unknown',
            '重新安装': 'unknown',
            '稍后更新': 'unknown',
            '暂不更新': 'unknown',
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(ql._classify_launcher_status(text), expected)

    @patch.object(ql, '_activate_window', return_value=True)
    @patch.object(ql, 'launcher_status')
    @patch.object(ql.time, 'sleep')
    def test_click_update_button_clicks_center_of_update_button(self, sleep, status, activate):
        status.return_value = ql.LauncherButton('更新游戏', 1498, 888, 1740, 948)
        calls = []
        fake_api = SimpleNamespace(
            SetCursorPos=lambda pos: calls.append(('SetCursorPos', pos)),
            mouse_event=lambda *args: calls.append(('mouse_event', args[0])),
        )
        fake_con = SimpleNamespace(MOUSEEVENTF_LEFTDOWN=2, MOUSEEVENTF_LEFTUP=4)
        with patch.dict(sys.modules, {'win32api': fake_api, 'win32con': fake_con}):
            ql._click_update_button(123)
        self.assertEqual(calls[0], ('SetCursorPos', (1619, 918)))
        self.assertEqual([c[1] for c in calls[1:]], [2, 4])

    @patch.object(ql, '_activate_window', return_value=True)
    @patch.object(ql, 'launcher_status', return_value=ql.LauncherButton('更新中', 1, 1, 2, 2))
    def test_click_update_button_skips_when_state_already_changed(self, status, activate):
        fake_api = SimpleNamespace(SetCursorPos=Mock(), mouse_event=Mock())
        with patch.dict(sys.modules, {'win32api': fake_api, 'win32con': SimpleNamespace()}):
            ql._click_update_button(123)
        fake_api.SetCursorPos.assert_not_called()
        fake_api.mouse_event.assert_not_called()

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status')
    @patch.object(ql, '_emit_update_progress')
    @patch.object(ql, '_click_update_button')
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_clicks_update_then_waits_for_start(
            self, sleep, click_update, emit, status, visible, find):
        status.side_effect = [
            ql.LauncherButton('更新游戏', 1, 1, 2, 2),
            ql.LauncherButton('更新中 10%', 1, 1, 2, 2),
            ql.LauncherButton('更新中 90%', 1, 1, 2, 2),
            ql.LauncherButton('开始游戏', 10, 20, 110, 60),
        ]
        with patch.object(ql, 'LAUNCHER_UPDATE_PROGRESS_INTERVAL', 0):
            hwnd, button = ql._wait_for_start_button(
                timeout=10, update_timeout=100, launcher_exe='X:/Launcher.exe')
        self.assertEqual(hwnd, 123)
        self.assertEqual(button.text, '开始游戏')
        click_update.assert_called_once_with(123)
        self.assertEqual(emit.call_count, 2)
        self.assertEqual(sleep.call_count, 3)

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status')
    @patch.object(ql, '_emit_update_progress')
    @patch.object(ql, '_click_update_button')
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_waits_for_automatic_update(
            self, sleep, click_update, emit, status, visible, find):
        status.side_effect = [
            ql.LauncherButton('正在更新', 1, 1, 2, 2),
            ql.LauncherButton('解压中', 1, 1, 2, 2),
            ql.LauncherButton('开始游戏', 10, 20, 110, 60),
        ]
        with patch.object(ql, 'LAUNCHER_UPDATE_PROGRESS_INTERVAL', 0):
            hwnd, button = ql._wait_for_start_button(timeout=10, update_timeout=100)
        self.assertEqual(hwnd, 123)
        self.assertEqual(button.text, '开始游戏')
        click_update.assert_not_called()
        self.assertEqual(emit.call_count, 2)

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status')
    @patch.object(ql, '_emit_update_progress')
    @patch.object(ql, '_click_update_button')
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_clicks_update_again_after_progress_phase(
            self, sleep, click_update, emit, status, visible, find):
        status.side_effect = [
            ql.LauncherButton('更新', 1, 1, 2, 2),
            ql.LauncherButton('更新中', 1, 1, 2, 2),
            ql.LauncherButton('更新', 1, 1, 2, 2),
            ql.LauncherButton('开始游戏', 10, 20, 110, 60),
        ]
        hwnd, button = ql._wait_for_start_button(timeout=10, update_timeout=100)
        self.assertEqual(button.text, '开始游戏')
        self.assertEqual(click_update.call_count, 2)

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status')
    @patch.object(ql, '_emit_update_progress')
    @patch.object(ql, '_click_update_button')
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_resumes_paused_update(
            self, sleep, click_update, emit, status, visible, find):
        status.side_effect = [
            ql.LauncherButton('已暂停', 1, 1, 2, 2),
            ql.LauncherButton('继续下载', 1, 1, 2, 2),
            ql.LauncherButton('更新中', 1, 1, 2, 2),
            ql.LauncherButton('开始游戏', 10, 20, 110, 60),
        ]
        hwnd, button = ql._wait_for_start_button(timeout=10, update_timeout=100)
        self.assertEqual(button.text, '开始游戏')
        click_update.assert_called_once_with(123)

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status')
    @patch.object(ql, '_emit_update_progress')
    @patch.object(ql, '_click_update_button')
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_reports_update_failure(
            self, sleep, click_update, emit, status, visible, find):
        status.side_effect = [
            ql.LauncherButton('更新中', 1, 1, 2, 2),
            ql.LauncherButton('更新失败，请重试', 1, 1, 2, 2),
        ]
        with self.assertRaises(ql.QuickLaunchError) as ctx:
            ql._wait_for_start_button(timeout=10, update_timeout=100)
        self.assertIn('更新失败', str(ctx.exception))
        click_update.assert_not_called()

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status', return_value=ql.LauncherButton('更新中 45%', 1, 1, 2, 2))
    @patch.object(ql, '_emit_update_progress')
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_times_out_while_updating(
            self, sleep, emit, status, visible, find):
        with self.assertRaises(ql.QuickLaunchError) as ctx:
            ql._wait_for_start_button(timeout=10, update_timeout=0)
        self.assertIn('仍在更新', str(ctx.exception))
        self.assertIn('更新中 45%', str(ctx.exception))

    @patch.object(ql, '_click_update_button')
    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status', return_value=ql.LauncherButton('更新', 1, 1, 2, 2))
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_stops_after_repeated_update_clicks_fail(
            self, sleep, status, visible, find, click_update):
        with patch.object(ql, 'LAUNCHER_UPDATE_CLICK_RETRY', 0), \
             patch.object(ql, 'LAUNCHER_UPDATE_MAX_CLICKS', 2):
            with self.assertRaises(ql.QuickLaunchError) as ctx:
                ql._wait_for_start_button(timeout=10, update_timeout=100)
        self.assertIn('更新操作未生效', str(ctx.exception))
        self.assertEqual(click_update.call_count, 2)

    @patch.object(ql, 'launch_launcher')
    @patch.object(ql, '_launcher_process_ids', return_value=set())
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status', side_effect=[
        ql.LauncherButton('更新中 10%', 1, 1, 2, 2),
        ql.LauncherButton('开始游戏', 10, 20, 110, 60),
    ])
    @patch.object(ql, '_emit_update_progress')
    @patch.object(ql, 'find_launcher_window', side_effect=[123, 0, 0, 123])
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_restarts_launcher_exited_during_update(
            self, sleep, find, emit, status, visible, process_ids, launch):
        with patch.object(ql, 'LAUNCHER_RESTART_GRACE', 0):
            hwnd, button = ql._wait_for_start_button(
                timeout=10, update_timeout=100, launcher_exe='X:/Launcher.exe')
        self.assertEqual(hwnd, 123)
        self.assertEqual(button.text, '开始游戏')
        launch.assert_called_once_with('X:/Launcher.exe')

    @patch.object(ql, '_activate_window', return_value=True)
    @patch.object(ql, 'launcher_status', return_value=ql.LauncherButton('更新中', 1, 1, 2, 2))
    def test_click_start_button_rejects_update_state(self, status, activate):
        fake_api = SimpleNamespace(SetCursorPos=Mock(), mouse_event=Mock())
        with patch.dict(sys.modules, {'win32api': fake_api, 'win32con': SimpleNamespace()}):
            with self.assertRaises(ql.QuickLaunchError) as ctx:
                ql.click_start_button(123)
        self.assertIn('更新', str(ctx.exception))
        fake_api.SetCursorPos.assert_not_called()
        fake_api.mouse_event.assert_not_called()

    @patch.object(ql, 'find_launcher_window', side_effect=[0, 0, 123])
    @patch.object(ql.time, 'sleep')
    def test_wait_for_launcher_window_polls(self, sleep, find):
        self.assertEqual(ql._wait_for_launcher_window(timeout=10), 123)
        self.assertEqual(sleep.call_count, 2)

    @patch.object(ql, 'find_launcher_window', return_value=0)
    @patch.object(ql.time, 'sleep')
    def test_wait_for_launcher_window_times_out(self, sleep, find):
        self.assertEqual(ql._wait_for_launcher_window(timeout=0), 0)
        sleep.assert_not_called()

    @patch.object(ql, 'is_game_running', side_effect=[False, False, True])
    @patch.object(ql.time, 'sleep')
    def test_wait_for_game_process_polls(self, sleep, running):
        self.assertTrue(ql._wait_for_game_process(timeout=10))
        self.assertEqual(sleep.call_count, 2)

    @patch.object(ql, 'is_game_running', return_value=False)
    def test_wait_for_game_process_times_out(self, running):
        self.assertFalse(ql._wait_for_game_process(timeout=0))

    @patch.object(ql, 'find_game_window', return_value=0)
    @patch.object(ql, '_game_process_ids', side_effect=[{42, 43}, {42, 43}, {42, 43, 44}])
    @patch.object(ql.time, 'sleep')
    def test_wait_for_game_process_ignores_existing_stale_pids(self, sleep, ids, find):
        self.assertTrue(ql._wait_for_game_process(timeout=10, existing_pids={42, 43}))
        self.assertEqual(sleep.call_count, 2)

    @patch.object(ql, 'find_game_window', side_effect=[0, 0, 123])
    @patch.object(ql.time, 'sleep')
    def test_wait_for_game_process_require_window_waits_for_real_window(self, sleep, find):
        self.assertTrue(ql._wait_for_game_process(timeout=10, require_window=True))
        self.assertEqual(sleep.call_count, 2)

    @patch.object(ql.time, 'sleep')
    @patch.object(ql, 'find_launcher_window')
    def test_wait_for_launcher_window_stops_when_cancelled(self, find, sleep):
        token = ql._cancel_check.set(lambda: True)
        try:
            with self.assertRaises(ql._LaunchCancelled):
                ql._wait_for_launcher_window(timeout=10)
        finally:
            ql._cancel_check.reset(token)
        find.assert_not_called()
        sleep.assert_not_called()

    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_ensure_window_visible')
    @patch.object(ql, 'launcher_status',
                  return_value=ql.LauncherButton('更新中 10%', 1, 1, 2, 2))
    @patch.object(ql, '_emit_update_progress')
    @patch.object(ql.time, 'sleep')
    def test_wait_for_start_button_stops_while_updating_when_cancelled(
            self, sleep, emit, status, visible, find):
        token = ql._cancel_check.set(lambda: True)
        try:
            with self.assertRaises(ql._LaunchCancelled):
                ql._wait_for_start_button(timeout=100, update_timeout=100)
        finally:
            ql._cancel_check.reset(token)
        emit.assert_not_called()
        sleep.assert_not_called()

    @patch.object(ql.time, 'sleep')
    @patch.object(ql, 'is_game_running')
    def test_wait_for_game_process_stops_when_cancelled(self, running, sleep):
        token = ql._cancel_check.set(lambda: True)
        try:
            with self.assertRaises(ql._LaunchCancelled):
                ql._wait_for_game_process(timeout=100)
        finally:
            ql._cancel_check.reset(token)
        running.assert_not_called()
        sleep.assert_not_called()

    @patch.object(ql.time, 'sleep')
    @patch.object(ql, 'restore_game_window', return_value=0)
    @patch.object(ql, 'is_game_running', return_value=True)
    def test_restore_running_game_stops_when_cancelled(self, running, restore, sleep):
        token = ql._cancel_check.set(lambda: True)
        try:
            with self.assertRaises(ql._LaunchCancelled):
                ql._restore_running_game(grace=20)
        finally:
            ql._cancel_check.reset(token)
        restore.assert_not_called()
        sleep.assert_not_called()

    @patch.object(ql, 'click_start_button')
    @patch.object(ql, '_wait_for_start_button',
                  return_value=(123, ql.LauncherButton('开始游戏', 1, 1, 2, 2)))
    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, 'resolve_launcher_exe', return_value='X:/Launcher.exe')
    def test_launch_via_official_launcher_stops_before_click_when_cancelled(
            self, resolve, find, wait_button, click):
        token = ql._cancel_check.set(lambda: True)
        try:
            with self.assertRaises(ql._LaunchCancelled):
                ql.launch_via_official_launcher()
        finally:
            ql._cancel_check.reset(token)
        wait_button.assert_not_called()
        click.assert_not_called()

    @patch.object(ql, 'subprocess')
    def test_launch_launcher_starts_bootstrap(self, subprocess):
        process = SimpleNamespace(pid=456)
        subprocess.Popen.return_value = process
        self.assertIs(ql.launch_launcher(self.launcher), process)
        subprocess.Popen.assert_called_once_with(
            [self.launcher], cwd=os.path.dirname(self.launcher), close_fds=True)

    def test_launch_launcher_rejects_missing_exe(self):
        with self.assertRaises(ql.QuickLaunchError):
            ql.launch_launcher(os.path.join(self.temp.name, 'missing.exe'))

    @patch.object(ql, 'subprocess')
    def test_launch_launcher_wraps_popen_error(self, subprocess):
        subprocess.Popen.side_effect = OSError('denied')
        with self.assertRaises(ql.QuickLaunchError):
            ql.launch_launcher(self.launcher)

    @patch.object(ql, 'launch_launcher')
    @patch.object(ql, 'resolve_launcher_exe', return_value='X:/Launcher.exe')
    @patch.object(ql, 'find_launcher_window', return_value=0)
    @patch.object(ql, '_wait_for_launcher_window', return_value=123)
    @patch.object(ql, '_wait_for_start_button', return_value=(123, ql.LauncherButton('开始游戏', 1, 1, 2, 2)))
    @patch.object(ql, 'click_start_button')
    @patch.object(ql, '_wait_for_game_process', return_value=True)
    @patch.object(ql, '_game_process_ids', return_value=set())
    def test_launch_via_official_launcher_starts_and_clicks(
            self, process_ids, confirm, click, wait_button, wait_window, find, resolve, launch):
        self.assertEqual(ql.launch_via_official_launcher({'device': 'windows'}), 123)
        launch.assert_called_once_with('X:/Launcher.exe')
        wait_button.assert_called_once_with(launcher_exe='X:/Launcher.exe')
        click.assert_called_once_with(123)
        confirm.assert_called_once_with()

    @patch.object(ql, 'launch_launcher')
    @patch.object(ql, 'resolve_launcher_exe', return_value='X:/Launcher.exe')
    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_wait_for_start_button', return_value=(123, ql.LauncherButton('开始游戏', 1, 1, 2, 2)))
    @patch.object(ql, 'click_start_button')
    @patch.object(ql, '_wait_for_game_process', return_value=True)
    @patch.object(ql, '_game_process_ids', return_value=set())
    def test_launch_via_official_launcher_reuses_running_launcher(
            self, process_ids, confirm, click, wait_button, find, resolve, launch):
        self.assertEqual(ql.launch_via_official_launcher(), 123)
        launch.assert_not_called()
        click.assert_called_once_with(123)

    @patch.object(ql, 'launch_launcher')
    @patch.object(ql, 'resolve_launcher_exe', return_value='X:/Launcher.exe')
    @patch.object(ql, 'find_launcher_window', return_value=0)
    @patch.object(ql, '_wait_for_launcher_window', return_value=0)
    @patch.object(ql, 'click_start_button')
    @patch.object(ql, '_game_process_ids', return_value=set())
    def test_launch_via_official_launcher_requires_window(
            self, process_ids, click, wait_window, find, resolve, launch):
        with self.assertRaises(ql.QuickLaunchError):
            ql.launch_via_official_launcher()
        click.assert_not_called()

    @patch.object(ql, 'launch_launcher')
    @patch.object(ql, 'resolve_launcher_exe', return_value='X:/Launcher.exe')
    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_wait_for_start_button', return_value=(123, ql.LauncherButton('开始游戏', 1, 1, 2, 2)))
    @patch.object(ql, 'click_start_button')
    @patch.object(ql, '_wait_for_game_process', return_value=False)
    @patch.object(ql, '_game_process_ids', return_value=set())
    def test_launch_via_official_launcher_requires_game_process(
            self, process_ids, confirm, click, wait_button, find, resolve, launch):
        with self.assertRaises(ql.QuickLaunchError):
            ql.launch_via_official_launcher()

    @patch.object(ql, 'launch_launcher')
    @patch.object(ql, 'resolve_launcher_exe', return_value='X:/Launcher.exe')
    @patch.object(ql, 'find_launcher_window', return_value=0)
    @patch.object(ql, '_wait_for_launcher_window', return_value=123)
    @patch.object(ql, '_wait_for_start_button', return_value=(123, ql.LauncherButton('开始游戏', 1, 1, 2, 2)))
    @patch.object(ql, 'click_start_button', return_value=True)
    @patch.object(ql, '_wait_for_game_process', return_value=True)
    @patch.object(ql, '_game_process_ids', return_value={42})
    def test_launch_via_official_launcher_does_not_count_stale_process_as_success(
            self, process_ids, confirm, click, wait_button, wait_window, find, resolve, launch):
        self.assertEqual(ql.launch_via_official_launcher(), 123)
        confirm.assert_called_once_with(existing_pids={42})

    @patch.object(ql, 'launch_launcher')
    @patch.object(ql, 'resolve_launcher_exe', return_value='X:/Launcher.exe')
    @patch.object(ql, 'find_launcher_window', return_value=123)
    @patch.object(ql, '_wait_for_start_button', return_value=(123, ql.LauncherButton('游戏运行中', 1, 1, 2, 2)))
    @patch.object(ql, 'click_start_button', return_value=False)
    @patch.object(ql, '_wait_for_game_process', return_value=False)
    @patch.object(ql, '_game_process_ids', return_value={42})
    def test_launch_via_official_launcher_reports_stale_running_without_window(
            self, process_ids, confirm, click, wait_button, find, resolve, launch):
        with self.assertRaises(ql.QuickLaunchError) as ctx:
            ql.launch_via_official_launcher()
        self.assertIn('游戏运行中', str(ctx.exception))
        confirm.assert_called_once_with(require_window=True)

    def _controller(self):
        return SimpleNamespace(
            start_device=Mock(return_value='original'),
            _wait_until_started_window_stable=Mock(return_value=True),
            _wait_until_device_ready=Mock(return_value=True),
            _launch_arguments=Mock(return_value=None),
            resize_to_requested_size=Mock(),
        )

    def _manager(self, device):
        return SimpleNamespace(
            get_preferred_device=lambda: device,
            uses_child_session=lambda: False,
        )

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'is_game_running', return_value=False)
    def test_start_button_uses_official_launcher(self, running, launch, communicate):
        controller = self._controller()
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertTrue(controller.start_device(initial_refresh_done=True))
        launch.assert_called_once_with(device)
        controller._wait_until_started_window_stable.assert_called_once_with()
        controller._wait_until_device_ready.assert_called_once_with()
        controller.resize_to_requested_size.assert_called_once_with()
        communicate.starting_emulator.emit.assert_called_with(True, None, 0)

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'is_game_running', return_value=False)
    def test_launcher_error_is_shown(self, running, launch, communicate):
        controller = self._controller()
        device = {'device': 'windows', 'connected': False}
        launch.side_effect = ql.QuickLaunchError('bad path')
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertFalse(controller.start_device())
        communicate.starting_emulator.emit.assert_called_once_with(True, 'bad path', 0)
        controller._wait_until_started_window_stable.assert_not_called()

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'is_game_running', return_value=False)
    def test_cancelled_start_does_not_launch_or_show_error(self, running, launch, communicate):
        controller = self._controller()
        controller._cancelled = Mock(return_value=True)
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertFalse(controller.start_device(initial_refresh_done=True))
        launch.assert_not_called()
        controller._cancelled.assert_called_once_with()
        communicate.starting_emulator.emit.assert_not_called()
        controller._wait_until_started_window_stable.assert_not_called()
        self.assertIsNone(ql._cancel_check.get())

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher', side_effect=ql._LaunchCancelled)
    @patch.object(ql, 'is_game_running', return_value=False)
    def test_cancel_during_launcher_wait_returns_quietly(self, running, launch, communicate):
        controller = self._controller()
        controller._cancelled = Mock(return_value=False)
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertFalse(controller.start_device(initial_refresh_done=True))
        launch.assert_called_once_with(device)
        communicate.starting_emulator.emit.assert_not_called()
        controller._wait_until_started_window_stable.assert_not_called()
        controller._wait_until_device_ready.assert_not_called()
        self.assertIsNone(ql._cancel_check.get())

    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'is_game_running', return_value=False)
    def test_connected_or_child_session_delegates(self, running, launch):
        controller = self._controller()
        ql.install_game_launch(controller)
        for device in (
                {'device': 'windows', 'connected': True},
                {'device': 'adb', 'connected': False}):
            with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
                self.assertEqual(controller.start_device(initial_refresh_done=True), 'original')
        with patch.object(__import__('ok').og, 'device_manager', SimpleNamespace(
                    get_preferred_device=lambda: {'device': 'windows', 'connected': False},
                    uses_child_session=lambda: True)):
            self.assertEqual(controller.start_device(), 'original')
        launch.assert_not_called()

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'restore_game_window', return_value=12345)
    @patch.object(ql, 'is_game_running', return_value=True)
    def test_running_game_is_restored_instead_of_relaunched(self, running, restore, launch, communicate):
        controller = self._controller()
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertTrue(controller.start_device(initial_refresh_done=True))
        restore.assert_called_once_with()
        launch.assert_not_called()
        controller._wait_until_started_window_stable.assert_called_once_with()
        controller._wait_until_device_ready.assert_called_once_with()
        communicate.starting_emulator.emit.assert_called_with(True, None, 0)

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'restore_game_window', return_value=0)
    @patch.object(ql, 'is_game_running', side_effect=[True, True, False])
    @patch.object(ql.time, 'sleep')
    def test_exiting_game_is_relaunched_after_old_process_exits(
            self, sleep, running, restore, launch, communicate):
        controller = self._controller()
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertTrue(controller.start_device(initial_refresh_done=True))
        launch.assert_called_once_with(device)
        self.assertEqual(restore.call_count, 2)
        sleep.assert_called_once()
        controller._wait_until_started_window_stable.assert_called_once_with()
        controller._wait_until_device_ready.assert_called_once_with()
        communicate.starting_emulator.emit.assert_called_with(True, None, 0)

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'restore_game_window', side_effect=[0, 0, 12345])
    @patch.object(ql, 'is_game_running', return_value=True)
    @patch.object(ql.time, 'sleep')
    def test_window_appearing_while_old_process_is_closing_is_restored(
            self, sleep, running, restore, launch, communicate):
        controller = self._controller()
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertTrue(controller.start_device(initial_refresh_done=True))
        self.assertEqual(restore.call_count, 3)
        sleep.assert_called_once()
        launch.assert_not_called()
        controller._wait_until_started_window_stable.assert_called_once_with()
        controller._wait_until_device_ready.assert_called_once_with()
        communicate.starting_emulator.emit.assert_called_with(True, None, 0)

    @patch.object(ql.time, 'sleep')
    @patch.object(ql, '_RUNNING_GAME_RESTORE_GRACE', 0)
    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'restore_game_window', return_value=0)
    @patch.object(ql, 'is_game_running', return_value=True)
    def test_running_game_without_window_after_grace_falls_back_to_official_launcher(
            self, running, restore, launch, communicate, sleep):
        controller = self._controller()
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertTrue(controller.start_device(initial_refresh_done=True))
        self.assertEqual(restore.call_count, 2)
        sleep.assert_not_called()
        launch.assert_called_once_with(device)
        controller._wait_until_started_window_stable.assert_called_once_with()
        controller._wait_until_device_ready.assert_called_once_with()
        communicate.starting_emulator.emit.assert_called_with(True, None, 0)

    @patch.object(ql, 'restore_game_window', return_value=0)
    @patch.object(ql, 'is_game_running', return_value=True)
    def test_connected_running_game_restores_before_delegating(self, running, restore):
        controller = self._controller()
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(
                {'device': 'windows', 'connected': True})):
            self.assertEqual(controller.start_device(initial_refresh_done=True), 'original')
        restore.assert_called_once_with()

    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'restore_game_window')
    @patch.object(ql, 'is_game_running')
    def test_mcp_probe_never_launches_or_restores_connected_game(self, running, restore, launch):
        controller = self._controller()
        original_start = controller.start_device
        ql.install_game_launch(controller)
        executor = SimpleNamespace(
            exclusive_owner=None,
            current_job=SimpleNamespace(owner=None, name='mcp:screenshot'),
        )
        with patch.object(__import__('ok').og, 'executor', executor, create=True), \
             patch.object(__import__('ok').og, 'device_manager', self._manager(
                    {'device': 'windows', 'connected': True})):
            self.assertEqual(controller.start_device(initial_refresh_done=True), 'original')
        original_start.assert_called_once_with(initial_refresh_done=True)
        restore.assert_not_called()
        launch.assert_not_called()
        running.assert_not_called()

    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'restore_game_window')
    @patch.object(ql, 'is_game_running')
    def test_mcp_probe_with_disconnected_game_does_not_start_or_restore(self, running, restore, launch):
        controller = self._controller()
        original_start = controller.start_device
        ql.install_game_launch(controller)
        for executor in (
                SimpleNamespace(exclusive_owner='mcp:run-1', current_job=None),
                SimpleNamespace(
                    exclusive_owner=None,
                    current_job=SimpleNamespace(owner='mcp:run-2', name='mcp:run_code'),
                )):
            with self.subTest(executor=executor):
                with patch.object(__import__('ok').og, 'executor', executor, create=True), \
                     patch.object(__import__('ok').og, 'device_manager', self._manager(
                            {'device': 'windows', 'connected': False})):
                    self.assertFalse(controller.start_device(initial_refresh_done=True))
        original_start.assert_not_called()
        restore.assert_not_called()
        launch.assert_not_called()
        running.assert_not_called()

    @patch.object(ql, 'restore_game_window', return_value=12345)
    @patch.object(ql, 'is_game_running', return_value=True)
    def test_taskless_connected_start_does_not_restore_or_focus(self, running, restore):
        controller = self._controller()
        controller.starting = True
        controller._active_task = None
        original = controller.start_device
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(
                {'device': 'windows', 'connected': True})):
            self.assertEqual(controller.start_device(initial_refresh_done=True), 'original')
        restore.assert_not_called()
        running.assert_not_called()
        original.assert_called_once_with(initial_refresh_done=True)

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'is_game_running', return_value=False)
    def test_taskless_run_switch_launches_missing_game(self, running, launch, communicate):
        controller = self._controller()
        controller.starting = True
        controller._active_task = None
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertTrue(controller.start_device(initial_refresh_done=True))
        running.assert_called_once()
        launch.assert_called_once_with(device)
        controller._wait_until_started_window_stable.assert_called_once()
        controller._wait_until_device_ready.assert_called_once()

    @patch.object(ql, 'communicate')
    @patch.object(ql, 'launch_via_official_launcher')
    @patch.object(ql, 'is_game_running', return_value=False)
    def test_explicit_task_disconnected_start_keeps_official_launcher(self, running, launch, communicate):
        controller = self._controller()
        controller.starting = True
        controller._active_task = object()
        device = {'device': 'windows', 'connected': False}
        ql.install_game_launch(controller)
        with patch.object(__import__('ok').og, 'device_manager', self._manager(device)):
            self.assertTrue(controller.start_device(initial_refresh_done=True))
        launch.assert_called_once_with(device)

    @unittest.skipUnless(os.name == 'nt', 'Windows window APIs')
    def test_find_game_window_matches_process_even_when_minimized(self):
        windows = {101: 42, 202: 42, 303: 99, 404: 42}
        classes = {101: 'UnrealWindow', 202: 'ConsoleWindowClass', 303: 'UnrealWindow',
                   404: 'UnityWndClass'}
        fake_gui = SimpleNamespace(
            EnumWindows=lambda callback, _: [callback(hwnd, None) for hwnd in windows],
            GetClassName=lambda hwnd: classes[hwnd],
        )
        fake_process = SimpleNamespace(GetWindowThreadProcessId=lambda hwnd: (0, windows[hwnd]))
        with patch.object(ql, '_game_process_ids', return_value={42}), \
             patch.dict(sys.modules, {'win32gui': fake_gui, 'win32process': fake_process}):
            self.assertEqual(ql.find_game_window(), 101)

    @unittest.skipUnless(os.name == 'nt', 'Windows window APIs')
    def test_find_game_window_ignores_hidden_helper_windows_of_game_process(self):
        windows = {101: 42, 202: 42, 303: 42, 404: 42}
        classes = {101: 'Base_PowerMessageWindow', 202: 'ClassRGH36APC',
                   303: 'IME', 404: 'MSCTFIME UI'}
        fake_gui = SimpleNamespace(
            EnumWindows=lambda callback, _: [callback(hwnd, None) for hwnd in windows],
            GetClassName=lambda hwnd: classes[hwnd],
        )
        fake_process = SimpleNamespace(GetWindowThreadProcessId=lambda hwnd: (0, windows[hwnd]))
        with patch.object(ql, '_game_process_ids', return_value={42}), \
             patch.dict(sys.modules, {'win32gui': fake_gui, 'win32process': fake_process}):
            self.assertEqual(ql.find_game_window(), 0)

    @unittest.skipUnless(os.name == 'nt', 'Windows window APIs')
    def test_find_launcher_window_prefers_visible_titled_qwindow(self):
        windows = {101: 42, 202: 42, 303: 42, 404: 99}
        titles = {101: '白银之城', 202: '白银之城', 303: 'Other', 404: '白银之城'}
        classes = {101: 'Qt693QWindowOwnDCIcon', 202: 'Qt693QWindowOwnDCIcon',
                   303: 'Qt693QWindowOwnDCIcon', 404: 'Qt693QWindowOwnDCIcon'}
        rects = {101: (-32000, -32000, -31840, -31972), 202: (0, 0, 200, 100),
                 303: (0, 0, 2000, 1000), 404: (0, 0, 2000, 1000)}
        visible = {101: True, 202: False, 303: True, 404: True}
        fake_gui = SimpleNamespace(
            EnumWindows=lambda callback, _: [callback(hwnd, None) for hwnd in windows],
            GetClassName=lambda hwnd: classes[hwnd],
            GetWindowText=lambda hwnd: titles[hwnd],
            GetWindowRect=lambda hwnd: rects[hwnd],
            IsWindowVisible=lambda hwnd: visible[hwnd],
        )
        fake_process = SimpleNamespace(GetWindowThreadProcessId=lambda hwnd: (0, windows[hwnd]))
        with patch.object(ql, '_launcher_process_ids', return_value={42}), \
            patch.dict(sys.modules, {'win32gui': fake_gui, 'win32process': fake_process}):
            self.assertEqual(ql.find_launcher_window(), 101)

    @unittest.skipUnless(os.name == 'nt', 'Windows window APIs')
    def test_find_launcher_window_ignores_tray_helper_and_tiny_placeholders(self):
        windows = {101: 42, 202: 42, 303: 42, 404: 42, 505: 99}
        titles = {101: 'QTrayIconMessageWindow', 202: 'SilverPlaceLauncher',
                  303: '白银之城', 404: 'QTrayIconMessageWindow',
                  505: 'QTrayIconMessageWindow'}
        classes = {101: 'Qt693TrayIconMessageWindowClass', 202: 'Qt693QWindowOwnDCIcon',
                   303: 'Qt693QWindowOwnDCIcon', 404: 'Qt693TrayIconMessageWindowClass',
                   505: 'Qt693TrayIconMessageWindowClass'}
        rects = {101: (325, 196, 2053, 1219), 202: (0, 0, 1, 1),
                 303: (504, 328, 1800, 1064), 404: (0, 0, 100, 100),
                 505: (0, 0, 100, 100)}
        visible = {101: True, 202: False, 303: False, 404: False, 505: True}
        hidden = []

        def show_window(hwnd, cmd):
            hidden.append((hwnd, cmd))
            visible[hwnd] = False

        fake_gui = SimpleNamespace(
            EnumWindows=lambda callback, _: [callback(hwnd, None) for hwnd in windows],
            GetClassName=lambda hwnd: classes[hwnd],
            GetWindowText=lambda hwnd: titles[hwnd],
            GetWindowRect=lambda hwnd: rects[hwnd],
            IsWindowVisible=lambda hwnd: visible[hwnd],
            ShowWindow=show_window,
        )
        fake_process = SimpleNamespace(GetWindowThreadProcessId=lambda hwnd: (0, windows[hwnd]))
        with patch.object(ql, '_launcher_process_ids', return_value={42}), \
             patch.dict(sys.modules, {'win32gui': fake_gui, 'win32process': fake_process}):
            self.assertEqual(ql.find_launcher_window(), 303)
        self.assertEqual(hidden, [(101, 0)])

    @unittest.skipUnless(os.name == 'nt', 'Windows window APIs')
    def test_restore_game_window_restores_minimized_window(self):
        calls = []
        foreground = {'hwnd': 0}
        fake_gui = SimpleNamespace(
            IsIconic=lambda hwnd: True,
            ShowWindow=lambda hwnd, cmd: calls.append(('ShowWindow', hwnd, cmd)),
            BringWindowToTop=lambda hwnd: calls.append(('BringWindowToTop', hwnd)),
            SetForegroundWindow=lambda hwnd: (calls.append(('SetForegroundWindow', hwnd)),
                                              foreground.__setitem__('hwnd', hwnd)),
            GetForegroundWindow=lambda: foreground['hwnd'],
            SetWindowPos=lambda hwnd, insert, *_: calls.append(('SetWindowPos', hwnd, insert)),
            IsWindowVisible=lambda hwnd: True,
        )
        fake_con = SimpleNamespace(
            SW_RESTORE=9, SW_SHOW=5, SWP_NOMOVE=2, SWP_NOSIZE=1, SWP_SHOWWINDOW=64,
            HWND_TOPMOST=-1, HWND_NOTOPMOST=-2, VK_MENU=18, KEYEVENTF_KEYUP=2,
        )
        fake_api = SimpleNamespace(keybd_event=lambda *_: calls.append(('keybd_event',)))
        with patch.object(ql, 'find_game_window', return_value=123), \
             patch.dict(sys.modules, {'win32gui': fake_gui, 'win32con': fake_con,
                                      'win32api': fake_api}):
            self.assertEqual(ql.restore_game_window(), 123)
        self.assertIn(('ShowWindow', 123, 9), calls)
        self.assertIn(('SetForegroundWindow', 123), calls)

    @unittest.skipUnless(os.name == 'nt', 'Windows window APIs')
    def test_activate_hidden_minimized_window_shows_then_restores(self):
        calls = []
        state = {'visible': False, 'iconic': False, 'foreground': 0}

        def show_window(hwnd, cmd):
            calls.append(('ShowWindow', cmd))
            if cmd == 5:
                state['visible'] = True
                state['iconic'] = True
            elif cmd == 9:
                state['iconic'] = False

        fake_gui = SimpleNamespace(
            IsWindowVisible=lambda hwnd: state['visible'],
            IsIconic=lambda hwnd: state['iconic'],
            ShowWindow=show_window,
            BringWindowToTop=lambda hwnd: None,
            SetForegroundWindow=lambda hwnd: state.__setitem__('foreground', hwnd),
            GetForegroundWindow=lambda: state['foreground'],
            SetWindowPos=lambda *_: None,
        )
        fake_con = SimpleNamespace(
            SW_RESTORE=9, SW_SHOW=5, SWP_NOMOVE=2, SWP_NOSIZE=1, SWP_SHOWWINDOW=64,
            HWND_TOPMOST=-1, HWND_NOTOPMOST=-2, VK_MENU=18, KEYEVENTF_KEYUP=2,
        )
        with patch.dict(sys.modules, {'win32gui': fake_gui, 'win32con': fake_con}):
            self.assertTrue(ql._activate_window(123))
        self.assertEqual(calls[:2], [('ShowWindow', 5), ('ShowWindow', 9)])


@unittest.skipUnless(os.name == 'nt', 'Windows window APIs')
class TestGameWindowResize(unittest.TestCase):
    """The child-session helper can resize the game window's client area to a chosen resolution."""

    FRAME = (16, 39)

    def _fake(self, *, style=None, exstyle=0, client=(1280, 720), visible=True,
              iconic=False, window=True):
        import win32con
        state = {
            'style': (win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE) if style is None else style,
            'exstyle': exstyle,
            'client': client,
            'visible': visible,
            'iconic': iconic,
            'window': window,
            'calls': [],
        }

        def get_window_long(hwnd, index):
            return state['style'] if index == win32con.GWL_STYLE else state['exstyle']

        def set_window_long(hwnd, index, value):
            state['calls'].append(('SetWindowLong', index, value))
            if index == win32con.GWL_STYLE:
                state['style'] = value
            else:
                state['exstyle'] = value

        def show_window(hwnd, cmd):
            state['calls'].append(('ShowWindow', cmd))
            if cmd == win32con.SW_RESTORE:
                state['iconic'] = False
                state['style'] &= ~win32con.WS_MAXIMIZE

        def set_window_pos(hwnd, insert, x, y, width, height, flags):
            state['calls'].append(('SetWindowPos', hwnd, insert, x, y, width, height, flags))
            state['client'] = (width - self.FRAME[0], height - self.FRAME[1])

        gui = SimpleNamespace(
            IsWindow=lambda hwnd: state['window'] and hwnd == 555,
            IsWindowVisible=lambda hwnd: state['visible'],
            IsIconic=lambda hwnd: state['iconic'],
            GetWindowLong=get_window_long,
            SetWindowLong=set_window_long,
            ShowWindow=show_window,
            SetWindowPos=set_window_pos,
            GetClientRect=lambda hwnd: (0, 0, state['client'][0], state['client'][1]),
            BringWindowToTop=lambda hwnd: None,
            SetForegroundWindow=lambda hwnd: state.__setitem__('foreground', hwnd),
            GetForegroundWindow=lambda: state.get('foreground', 0),
        )
        modules = {'win32gui': gui, 'win32con': win32con}
        return state, modules

    def test_make_window_client_size_resizes_client_area_without_changing_style(self):
        import win32con
        state, modules = self._fake()
        style_before = state['style']
        with patch.dict(sys.modules, modules), \
                patch.object(ql, '_window_outer_size', return_value=(1296, 759)) as outer:
            self.assertTrue(ql.make_window_client_size(555, 1280, 720))
        outer.assert_called_once_with(555, 1280, 720)
        self.assertEqual(state['style'], style_before)
        self.assertEqual(state['client'], (1280, 720))
        self.assertFalse([call for call in state['calls'] if call[0] == 'SetWindowLong'])
        positions = [call for call in state['calls'] if call[0] == 'SetWindowPos']
        self.assertEqual(positions, [('SetWindowPos', 555, win32con.HWND_TOP, 0, 0, 1296, 759,
                                      win32con.SWP_FRAMECHANGED | win32con.SWP_SHOWWINDOW)])

    def test_is_window_client_size_requires_exact_visible_client_area(self):
        state, modules = self._fake()
        with patch.dict(sys.modules, modules):
            self.assertTrue(ql.is_window_client_size(555, 1280, 720))
            self.assertFalse(ql.is_window_client_size(555, 1280, 721))
            state['iconic'] = True
            self.assertFalse(ql.is_window_client_size(555, 1280, 720))
            state['iconic'] = False
            state['visible'] = False
            self.assertFalse(ql.is_window_client_size(555, 1280, 720))
            state['visible'] = True
            self.assertFalse(ql.is_window_client_size(444, 1280, 720))

    def test_make_window_client_size_restores_maximized_window_first(self):
        import win32con
        state, modules = self._fake(style=win32con.WS_OVERLAPPEDWINDOW | win32con.WS_MAXIMIZE
                                          | win32con.WS_VISIBLE)
        with patch.dict(sys.modules, modules), \
                patch.object(ql, '_window_outer_size', return_value=(1296, 759)):
            self.assertTrue(ql.make_window_client_size(555, 1280, 720))
        self.assertIn(('ShowWindow', win32con.SW_RESTORE), state['calls'])
        self.assertEqual(state['client'], (1280, 720))

    def test_make_window_client_size_rejects_missing_window(self):
        state, modules = self._fake(window=False)
        with patch.dict(sys.modules, modules):
            self.assertFalse(ql.make_window_client_size(555, 1280, 720))
        self.assertFalse([call for call in state['calls'] if call[0] == 'SetWindowPos'])

    def test_make_window_client_size_fails_without_a_usable_frame_size(self):
        state, modules = self._fake()
        with patch.dict(sys.modules, modules), \
                patch.object(ql, '_window_outer_size', return_value=(0, 0)):
            self.assertFalse(ql.make_window_client_size(555, 1280, 720))
        self.assertFalse([call for call in state['calls'] if call[0] == 'SetWindowPos'])

    def test_outer_size_for_client_includes_frame_for_a_framed_window(self):
        import win32con
        width, height = ql._outer_size_for_client(1280, 720, win32con.WS_OVERLAPPEDWINDOW,
                                                  win32con.WS_EX_WINDOWEDGE, False)
        self.assertGreater(width, 1280)
        self.assertGreater(height, 720)
        self.assertLess(width, 1300)
        self.assertLess(height, 760)

    def test_outer_size_for_client_matches_client_area_for_a_borderless_window(self):
        import win32con
        self.assertEqual(ql._outer_size_for_client(1280, 720, win32con.WS_POPUP, 0, False),
                         (1280, 720))

    def test_ensure_game_window_resolution_waits_and_verifies(self):
        with patch.object(ql, 'find_game_window', side_effect=[0, 0, 555]) as find, \
                patch.object(ql, 'make_window_client_size', return_value=True) as make, \
                patch.object(ql, 'is_window_client_size', return_value=True) as check, \
                patch.object(ql.time, 'sleep') as sleep:
            self.assertTrue(ql.ensure_game_window_resolution(1280, 720, timeout=10))
        self.assertEqual(find.call_count, 3)
        make.assert_called_once_with(555, 1280, 720)
        check.assert_called_once_with(555, 1280, 720)
        self.assertEqual([call.args for call in sleep.call_args_list],
                         [(ql.GAME_WINDOW_RESIZE_POLL_INTERVAL,)] * 2
                         + [(ql.GAME_WINDOW_RESIZE_SETTLE_DELAY,)])

    def test_ensure_game_window_resolution_gives_up_when_window_never_appears(self):
        with patch.object(ql, 'find_game_window', return_value=0) as find, \
                patch.object(ql, 'make_window_client_size') as make, \
                patch.object(ql.time, 'sleep'):
            self.assertFalse(ql.ensure_game_window_resolution(1280, 720, timeout=0))
        self.assertEqual(find.call_count, 1)
        make.assert_not_called()

    def test_ensure_game_window_resolution_retries_until_size_sticks(self):
        with patch.object(ql, 'make_window_client_size', side_effect=[True, True]) as make, \
                patch.object(ql, 'is_window_client_size', side_effect=[False, True]) as check, \
                patch.object(ql.time, 'sleep'):
            self.assertTrue(ql.ensure_game_window_resolution(1280, 720, hwnd=555))
        self.assertEqual(make.call_count, 2)
        self.assertEqual(check.call_count, 2)

    def test_ensure_game_window_resolution_reports_failure_when_size_never_sticks(self):
        with patch.object(ql, 'make_window_client_size', return_value=True) as make, \
                patch.object(ql, 'is_window_client_size', return_value=False), \
                patch.object(ql.time, 'sleep'):
            self.assertFalse(ql.ensure_game_window_resolution(1280, 720, hwnd=555))
        self.assertEqual(make.call_count, ql.GAME_WINDOW_RESIZE_APPLY_ATTEMPTS)

    def test_ensure_game_window_resolution_with_known_hwnd_skips_window_lookup(self):
        with patch.object(ql, 'find_game_window') as find, \
                patch.object(ql, 'make_window_client_size', return_value=True) as make, \
                patch.object(ql, 'is_window_client_size', return_value=True), \
                patch.object(ql.time, 'sleep'):
            self.assertTrue(ql.ensure_game_window_resolution(1280, 720, hwnd=555))
        find.assert_not_called()
        make.assert_called_once_with(555, 1280, 720)

    def test_ensure_game_window_resolution_rejects_invalid_size(self):
        with patch.object(ql, 'find_game_window') as find:
            self.assertFalse(ql.ensure_game_window_resolution(0, 720))
        find.assert_not_called()


class TestGameWindowResolutionSetting(unittest.TestCase):
    """Game Launch > Child Session Game Resolution: keep the game's choice unless asked."""

    def test_resolution_option_defaults_to_keeping_the_game_resolution(self):
        option = ql.game_launch_option
        self.assertEqual(option.default_config[ql.GAME_WINDOW_RESOLUTION_KEY],
                         ql.KEEP_GAME_WINDOW_RESOLUTION)
        self.assertEqual(option.default_config[ql.GAME_PATH_KEY], '')
        config_type = option.config_type[ql.GAME_WINDOW_RESOLUTION_KEY]
        self.assertEqual(config_type['type'], 'drop_down')
        options = list(config_type['options'])
        self.assertEqual(options[0], ql.KEEP_GAME_WINDOW_RESOLUTION)
        self.assertIn('1920x1080', options)
        self.assertIn(ql.GAME_WINDOW_RESOLUTION_KEY, option.config_description)
        self.assertTrue(option.config_description[ql.GAME_WINDOW_RESOLUTION_KEY])

    def test_parse_window_resolution_accepts_resolution_pairs_only(self):
        self.assertEqual(ql.parse_window_resolution('1920x1080'), (1920, 1080))
        self.assertEqual(ql.parse_window_resolution('1600X900'), (1600, 900))
        self.assertEqual(ql.parse_window_resolution(' 1920 × 1080 '), (1920, 1080))
        self.assertEqual(ql.parse_window_resolution([1280, 720]), (1280, 720))
        self.assertIsNone(ql.parse_window_resolution(ql.KEEP_GAME_WINDOW_RESOLUTION))
        self.assertIsNone(ql.parse_window_resolution(''))
        self.assertIsNone(ql.parse_window_resolution(None))
        self.assertIsNone(ql.parse_window_resolution('best'))
        self.assertIsNone(ql.parse_window_resolution('1920'))
        self.assertIsNone(ql.parse_window_resolution('0x720'))
        self.assertIsNone(ql.parse_window_resolution([1280]))

    def test_child_session_game_window_size_reads_the_configured_option(self):
        class _Config:
            def __init__(self, value):
                self.value = value

            def get(self, key):
                return self.value

        fake_og = SimpleNamespace(global_config=SimpleNamespace(get_config=lambda option: _Config('1920x1080')))
        with patch('ok.og', fake_og):
            self.assertEqual(ql.child_session_game_window_size(), (1920, 1080))
        fake_og = SimpleNamespace(global_config=SimpleNamespace(
            get_config=lambda option: _Config(ql.KEEP_GAME_WINDOW_RESOLUTION)))
        with patch('ok.og', fake_og):
            self.assertIsNone(ql.child_session_game_window_size())
        with patch('ok.og', SimpleNamespace()):
            self.assertIsNone(ql.child_session_game_window_size())
