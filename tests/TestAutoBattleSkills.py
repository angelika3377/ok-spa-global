"""Auto Battle's E / Q presses.  No real input is ever sent."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, PropertyMock, patch

import cv2
import numpy as np

from src.battle_skills import SkillState, read_skills
from src.combat_input import CombatInputCoordinator, combat_input
from src.tasks import AutoBattleTask as module
from src.tasks.AutoBattleTask import AutoBattleTask
from src.tasks.AutoSkillDialTask import AutoSkillDialTask
from tests.TestSkillDial import draw_dial

IMAGES = Path(__file__).parent / "images"


class SkillReaderTests(unittest.TestCase):
    def read(self, name):
        return read_skills(cv2.imread(str(IMAGES / name)))

    def test_lit_icons_in_real_fights(self):
        for name in ("combat_16x9_dodge_a.png", "combat_16x9_locked_a.png",
                     "combat_16x9_locked_b.png", "combat_16x9_resolve_a.png"):
            with self.subTest(name=name):
                self.assertEqual(self.read(name), SkillState(skill=True, ultimate=True))

    def test_ultimate_on_cooldown_is_dark(self):
        self.assertEqual(self.read("combat_16x9_primary_legend_status_core.png"),
                         SkillState(skill=True, ultimate=False))

    def test_shifted_skill_bar_is_followed(self):
        self.assertEqual(self.read("combat_16x9_shifted_hud.png"),
                         SkillState(skill=False, ultimate=True))

    def test_other_frame_sizes(self):
        frame = cv2.imread(str(IMAGES / "combat_16x9_dodge_a.png"))
        for size in ((1280, 720), (2560, 1440)):
            with self.subTest(size=size):
                self.assertEqual(read_skills(cv2.resize(frame, size)),
                                 SkillState(skill=True, ultimate=True))

    def test_screens_without_the_skill_bar_are_unknown(self):
        unknown = SkillState()
        for name in ("exploration_hud_16x9.png", "login_screen.png",
                     "combat_16x9_walk_false_positive_a.jpg", "activity_hub_16x9.png"):
            with self.subTest(name=name):
                self.assertEqual(self.read(name), unknown)
        self.assertEqual(read_skills(None), unknown)
        self.assertEqual(read_skills(np.full((1080, 1920, 3), 255, np.uint8)), unknown)


class AutoBattleSkillTests(unittest.TestCase):
    def setUp(self):
        self.task = task = AutoBattleTask(Mock(), None)
        task.config = dict(task.default_config)
        task.config["Auto Lock"] = False
        task._executor = SimpleNamespace(interaction=None)
        task._enabled = True
        task._is_foreground = Mock(return_value=True)
        self.events = []
        task.mouse_down = Mock(side_effect=lambda **kw: self.events.append("hold"))
        task.mouse_up = Mock(side_effect=lambda **kw: self.events.append("release"))
        task.send_key = Mock(side_effect=lambda key, **kw: self.events.append(key))
        task.info_set = Mock()
        task.log_info = Mock()
        self.now = 100.0
        self.state = SkillState(skill=False, ultimate=False)
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.hud = SimpleNamespace(confidence=0.93)
        self.prompt = None
        for patcher in (
                patch.object(module, "record_diagnostic"),
                patch.object(module, "find_combat_hud", side_effect=lambda *a, **k: self.hud),
                patch.object(module, "find_dodge_prompt", side_effect=lambda *a, **k: self.prompt),
                patch.object(module, "find_resolve_prompt", return_value=None),
                patch.object(module, "read_skills", side_effect=lambda frame: self.state),
                patch("time.monotonic", side_effect=lambda: self.now),
                patch.object(AutoBattleTask, "frame", new_callable=PropertyMock,
                             side_effect=lambda: self.frame)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.reset_coordinator()
        self.addCleanup(self.reset_coordinator)
        combat_input.bind_attacker(task)
        self.addCleanup(combat_input.unbind_attacker, task)

    @staticmethod
    def reset_coordinator():
        combat_input._response_depth = 0
        combat_input._suspended_attacker = None
        combat_input._last_dial_at = None

    def tick(self, count=1, step=0.12):
        for _ in range(count):
            self.now += step
            self.task.run()

    def keys(self):
        return [event for event in self.events if event not in ("hold", "release")]

    def test_second_lit_frame_presses_e_and_chains_the_attack(self):
        self.state = SkillState(skill=True, ultimate=False)
        self.tick()
        self.assertEqual(self.events, ["hold"])
        self.tick()
        self.assertEqual(self.events, ["hold", "release", "e", "hold"])

    def test_ultimate_goes_first(self):
        self.state = SkillState(skill=True, ultimate=True)
        self.tick(3)
        self.assertEqual(self.keys(), ["q", "e"])

    def test_pressed_skill_waits_for_the_icon_to_go_dark(self):
        self.state = SkillState(skill=True, ultimate=False)
        self.tick(12)
        self.assertEqual(self.keys(), ["e"])
        self.state = SkillState(skill=False, ultimate=False)
        self.tick(3)
        self.state = SkillState(skill=True, ultimate=False)
        self.tick(2)
        self.assertEqual(self.keys(), ["e", "e"])

    def test_press_the_game_ignored_is_repeated_later(self):
        self.state = SkillState(skill=True, ultimate=False)
        self.tick(2)
        self.tick(20)
        self.assertEqual(self.keys(), ["e"])
        self.tick(6)
        self.assertEqual(self.keys(), ["e", "e"])

    def test_hud_flicker_does_not_repeat_a_press(self):
        self.state = SkillState(skill=True, ultimate=False)
        self.tick(2)
        hud, self.hud = self.hud, None
        self.tick()
        self.hud = hud
        self.tick(6)
        self.assertEqual(self.keys(), ["e"])

    def test_unknown_or_no_hud_never_presses(self):
        self.state = SkillState()
        self.tick(4)
        self.hud = None
        self.state = SkillState(skill=True, ultimate=True)
        self.tick(4)
        self.assertEqual(self.keys(), [])

    def test_visible_dodge_prompt_goes_first(self):
        self.state = SkillState(skill=True, ultimate=True)
        self.prompt = object()
        self.tick(4)
        self.assertEqual(self.keys(), [])
        self.prompt = None
        self.tick()
        self.assertEqual(self.keys(), ["q"])

    def test_switches_and_keys(self):
        self.state = SkillState(skill=True, ultimate=True)
        self.task.config.update({"Auto Skill": False, "Ultimate Key": "r"})
        self.tick(8)
        self.assertEqual(self.keys(), ["r"])
        self.task.config["Auto Ultimate"] = False
        self.tick(40)
        self.assertEqual(self.keys(), ["r"])

    def test_focus_lost_during_recognition_sends_nothing(self):
        self.state = SkillState(skill=True, ultimate=False)
        self.tick()
        self.task._is_foreground.side_effect = [True, False]
        self.tick()
        self.assertEqual(self.keys(), [])

    def test_failed_key_still_resumes_the_attack(self):
        self.state = SkillState(skill=True, ultimate=False)
        self.task.send_key.side_effect = RuntimeError("input failed")
        with patch.object(module.logger, "exception"):
            self.tick(2)
        self.assertEqual(self.events, ["hold", "release", "hold"])

    # ---- Cynthia II's dial belongs to Auto Skill Dial ----

    def test_no_skill_key_while_the_dial_is_shown_or_between_bounces(self):
        self.state = SkillState(skill=True, ultimate=True)
        empty = self.frame
        self.frame = draw_dial(120)
        self.tick(20)
        self.frame = empty
        self.tick(12)  # 1.44 s: the next bounce shows the dial again
        self.assertEqual(self.keys(), [])
        self.tick(8)
        self.assertEqual(self.keys()[0], "q")

    def test_dial_seen_only_by_auto_skill_dial_also_blocks(self):
        dial = AutoSkillDialTask(Mock(), None)
        dial.config = dict(dial.default_config)
        dial._is_foreground = Mock(return_value=True)
        self.state = SkillState(skill=True, ultimate=False)
        self.tick()
        with patch.object(AutoSkillDialTask, "frame", new_callable=PropertyMock,
                          return_value=draw_dial(120)):
            dial.run()
        self.tick(3)
        self.assertEqual(self.keys(), [])

    def test_settings_are_validated(self):
        check = self.task.validate_config
        for key in ("Auto Skill", "Auto Ultimate"):
            self.assertIs(self.task.default_config[key], True)
            self.assertIsNone(check(key, False))
            self.assertIsNotNone(check(key, 1))
        for key, default in (("Skill Key", "e"), ("Ultimate Key", "q")):
            self.assertEqual(self.task.default_config[key], default)
            self.assertIsNone(check(key, "f1"))
            self.assertIsNotNone(check(key, " "))
            self.assertIsNotNone(check(key, "nokey"))


class DialMarkTests(unittest.TestCase):
    def test_mark_expires(self):
        coordinator = CombatInputCoordinator()
        self.assertFalse(coordinator.dial_active())
        with patch("time.monotonic", return_value=10.0):
            coordinator.mark_dial()
            self.assertTrue(coordinator.dial_active())
        with patch("time.monotonic", return_value=12.5):
            self.assertFalse(coordinator.dial_active())


if __name__ == "__main__":
    unittest.main()
