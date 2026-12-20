import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from src.daily_rewards import DailyRewardsRunner, RewardsError
from src.daily_rewards_reader import RewardsReader

FRAME = np.zeros((720, 1280, 3), np.uint8)


class TestEnglishWorld(unittest.TestCase):
    def test_world_needs_three_controls_from_the_list(self):
        for names, expected in (
                (["Grab", "Inspect", "Jump", "Dash", "Shift"], True),
                (["Grab", "Inspect"], False), (["30", "Track"], False), ([], False)):
            task = SimpleNamespace(ocr=lambda names=names, **kw: [
                SimpleNamespace(name=n, x=0, y=0, width=9, height=9) for n in names])
            self.assertEqual(RewardsReader(task=task).world(FRAME[:, :, 0]), expected, names)
        self.assertFalse(RewardsReader().world(FRAME[:, :, 0]))

    def runner(self, pages):
        """pages: current page after each Esc; the last one stays."""
        state = {"i": 0}
        page = lambda: pages[min(state["i"], len(pages) - 1)]
        session = Mock()
        session.stopped.return_value = False
        session.input_ready.return_value = (True, "", "")
        session.capture.return_value = FRAME
        session.world_hint.return_value = False
        session.press.side_effect = lambda key: state.__setitem__("i", state["i"] + 1)
        reader = Mock()
        reader.world.side_effect = lambda g: page() == "world"
        reader.is_menu.side_effect = lambda g: page() == "menu"
        reader.scene.side_effect = lambda img: "todo" if page() == "todo" else ""
        reader.tpl.visible.return_value = False
        return DailyRewardsRunner(session, reader=reader, sections=["roam"]), session

    def test_closing_the_main_menu_ends_in_the_world_even_if_the_hud_is_unreadable(self):
        runner, session = self.runner(["todo", "unknown", "menu", "unknown", "menu"])
        self.assertTrue(runner._home())
        self.assertEqual(session.press.call_count, 3)

    def test_unrecognized_world_gets_few_escapes_and_is_saved(self):
        runner, session = self.runner(["unknown"])
        runner._roam = runner._ensure_home
        report = runner.run()
        self.assertFalse(report.returned_home)
        # One blind Esc per attempt to return; more would keep toggling the menu.
        self.assertEqual(session.press.call_count, 3)
        self.assertEqual(session.save_frame.call_args_list[0].args, ("world-not-recognized",))

    def test_next_section_runs_after_a_failure_unless_a_gauntlet_is_open(self):
        for inside in (False, True):
            runner, session = self.runner(["todo", "world"])
            runner.enabled_sections = ["roam", "plan"]
            runner._plan = Mock()

            def roam():
                runner._leave_map_open = True
                runner.in_gauntlet = inside
                raise RewardsError("unknown page")
            runner._roam = roam
            report = runner.run()
            self.assertEqual(runner._plan.called, not inside)
            self.assertEqual(runner._leave_map_open, inside)
            self.assertEqual(session.press.called, not inside)
            self.assertEqual(report.sections["roam"], "failed")


if __name__ == "__main__":
    unittest.main()
