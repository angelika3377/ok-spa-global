import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from threading import Event

from src.compat.ok_script.child_start import _target_check

import cv2
import numpy as np
from ok.feature.FeatureSet import FeatureSet

from src import child_login as child


class TestChildLogin(unittest.TestCase):
    def setUp(self):
        for module in ('src.child_login', 'src.compat.ok_script.child_start'):
            language = patch(module + '.tr', side_effect=lambda zh, en: zh)
            language.start()
            self.addCleanup(language.stop)
        self.executor = Mock(trigger_tasks=[])
        self.manager = Mock()
        self.window = self.manager.hwnd_window
        self.window.capture_target_signature = (17, 1920, 1080)
        # Strict HWND equality is false for a valid game dialog or overlay.
        self.window.is_foreground.return_value = False
        self.controller = Mock(_cancel_requested=Event(), exit_event=Event())
        self.client = self.manager.child_session_client.return_value
        self.probe = dict(window=dict(hwnd=17, width=1920, height=1080,
                                      visible=True, minimized=False, session=2),
                          agent_session=2, foreground_is_game=True, user_controls=[])
        self.client.try_call.return_value = dict(ok=True, probe=self.probe)
        self.executor.method.width, self.executor.method.height = 1920, 1080
        self.click = self.executor.interaction.click
        self.executor.feature_set.find_feature.return_value = []

    @staticmethod
    def scene(*keys, tick=0):
        image = np.zeros((720, 1280, 3), np.uint8)
        bank = child.RewardsReader().tpl.bank
        for key in keys:
            template = bank[key]
            x, y = map(int, bank['xy_' + key])
            h, w = template.shape
            image[y:y+h, x:x+w] = template[:, :, None]
        image[315:345, 530:600] = tick
        return image

    def run_frames(self, frames, fresh=True, change=None):
        clock = [0]

        def frame(**kwargs):
            if change:
                change()
            return frames.pop(0) if frames else None

        self.executor.method.get_frame.side_effect = frame
        active = _target_check(self.executor, self.controller, self.manager, self.window, self.client)
        return child.confirm_login(self.executor, active=active, fresh=fresh, timeout=10,
                                   clock=lambda: clock[0], sleep=lambda _: clock.__setitem__(0, clock[0]+1))

    def test_english_world_is_recognised_by_text(self):
        # The English HUD has no Chinese templates; its control list is read instead.
        rows = [([[0, y], [90, y], [90, y + 20], [0, y + 20]], (text, .95))
                for y, text in ((10, 'Grab'), (60, 'Inspect'), (110, 'Jump'), (160, 'Dash'))]
        self.executor.ocr_lib.return_value.ocr.return_value = [rows]
        frames = [self.scene(tick=61), self.scene(tick=72)]
        self.assertIsNone(self.run_frames(frames))
        self.executor.ocr_lib.return_value.ocr.return_value = [None]
        self.assertIsNotNone(self.run_frames([self.scene(tick=61), self.scene(tick=72)]))

    def test_title_load_world_menu(self):
        root = Path(__file__).resolve().parents[1]
        self.executor.feature_set = FeatureSet(False, None, .002, .002, default_threshold=.8,
                                               template_folder=str(root / 'assets/templates'))
        title = cv2.imread(str(root / 'tests/images/login_screen.png'))
        self.assertEqual(title.shape[:2], (1080, 1920))
        frames = [title, self.scene(tick=61), self.scene(tick=72),
                  self.scene('mini_alt', 'mini_h', 'mini_tab'),
                  self.scene('menu_pass'), self.scene('menu_pass', tick=1)]
        self.assertIsNone(self.run_frames(frames, False))
        self.assertEqual(frames, [])
        self.click.assert_called_once()

    def test_stale_or_nonconsecutive(self):
        world = self.scene('mini_h', 'mini_tab')
        self.assertIn('超时', self.run_frames([world, world.copy(), None, self.scene('mini_h', 'mini_tab', tick=2)]))
        self.assertIsNone(self.run_frames([world, self.scene('mini_h', 'mini_tab', tick=1)]))

    def test_retry_bound(self):
        self.executor.feature_set.find_feature.return_value = [Mock(confidence=.99)]
        self.assertIn('超时', self.run_frames([self.scene(tick=i) for i in range(10)]))
        self.assertEqual(2, self.click.call_count)

    def test_switch_and_missing(self):
        self.assertIn('没有有效画面', self.run_frames([]))
        self.assertIn('切换', self.run_frames([self.scene()], change=lambda: setattr(
            self.manager.uses_child_session, 'return_value', False)))
        self.click.assert_not_called()

    def test_target_lost_during_capture_or_before_input(self):
        for field, value in [('hwnd', 0), ('hwnd', 18), ('width', 1280), ('height', 720),
                             ('minimized', True), ('visible', False), ('session', 3)]:
            with self.subTest(field=field), patch.dict(self.probe['window']):
                self.executor.feature_set.find_feature.return_value = [Mock(confidence=.99)]
                self.assertIn('切换', self.run_frames([self.scene()],
                              change=lambda: self.probe['window'].update({field: value})))

        def lose_focus(*args, **kwargs):
            self.probe['foreground_is_game'] = False
            return [Mock(confidence=.99)]
        self.executor.feature_set.find_feature.side_effect = lose_focus
        self.assertIn('切换', self.run_frames([self.scene()]))
        self.click.assert_not_called()

    def test_probe_missing_user_input_and_cancel_fail_closed(self):
        self.executor.feature_set.find_feature.return_value = [Mock(confidence=.99)]
        with patch.object(self.client, 'try_call', return_value=None):
            self.assertIn('切换', self.run_frames([self.scene()]))
        with patch.dict(self.probe, user_controls=[65]):
            self.assertIn('切换', self.run_frames([self.scene()]))
        self.assertIn('切换', self.run_frames([self.scene()], change=self.controller._cancel_requested.set))
        self.click.assert_not_called()

    def test_existing_game(self):
        self.assertIn('超时', self.run_frames([self.scene(), self.scene(tick=2)], False))
        frames = [self.scene('roam', tick=t) for t in (30, 60)]
        self.assertIn('超时', self.run_frames(frames.copy()))
        self.assertIsNone(self.run_frames(frames, False))
        self.click.assert_not_called()
