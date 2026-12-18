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

    def test_unrecognized_world_is_tried_only_once_and_saved(self):
        runner, session = self.runner(["unknown"])
        runner._roam = runner._ensure_home
        report = runner.run()
        self.assertFalse(report.returned_home)
        self.assertEqual(session.press.call_count, 10)
        self.assertEqual(session.save_frame.call_args_list[0].args, ("world-not-recognized",))


if __name__ == "__main__":
    unittest.main()
