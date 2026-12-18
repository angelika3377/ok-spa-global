import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.daily_rewards import DailyRewardsRunner, RewardsError
from src.daily_rewards_reader import GAUNTLET_CATEGORIES, RewardsReader

ROOT = Path(__file__).resolve().parents[1]
HEADING = ("Detective'sGauntlets", 141, 53)


def reader(rows):
    """Serve OCR rows by position, like cropping one frame."""
    result = RewardsReader(Mock())
    result.words = lambda img, x, y, r, b, *a: [
        row for row in (HEADING, *rows) if x <= row[1] < r and y <= row[2] < b]
    return result


def grid(left, y, *title):
    return [*((text, left + 170, y + 19 * i) for i, text in enumerate(title)),
            ("PotentialBreak", left + 170, y + 18 + 19 * (len(title) - 1)),
            ("30", left + 148, y + 89), ("Go", left + 218, y + 89)]


class TestGauntletCards(unittest.TestCase):
    def test_wrapped_and_single_line_titles(self):
        rows = (grid(369, 218, "ExperimentumIgnis") + grid(622, 218, "Experimentum", "Glaciei")
                + grid(369, 355, "Experimentum", "Gravitatis"))
        r = reader(rows)
        self.assertEqual(r.gauntlet_card(None, "Experimentum Ignis"), (587, 307))
        self.assertEqual(r.gauntlet_card(None, "Experimentum Glaciei"), (840, 307))
        self.assertEqual(r.gauntlet_card(None, "Experimentum Gravitatis"), (587, 444))
        self.assertIsNone(r.gauntlet_card(None, "Experimentum Albi"))
        self.assertIsNone(r.gauntlet_card(None, "Hero's Path"))

    def test_cut_off_card_asks_for_a_scroll_then_reads_go(self):
        target = "Experimentum Ferruginis"
        cut = grid(369, 493, "Experimentum", "Ferruginis")[:3]
        self.assertEqual(reader(cut).gauntlet_card(None, target), "scroll")
        self.assertIsNone(reader(cut).vitality_card(None, target))
        shown = grid(369, 430, "Experimentum", "Ferruginis")
        self.assertEqual(reader(shown).vitality_card(None, target), (587, 519))

    def test_tall_cards(self):
        rows = [("Superintendence", 609, 216), ("30", 713, 216), ("Go", 637, 559)]
        self.assertEqual(reader(rows).vitality_card(None, "Superintendence"), (637, 559))
        self.assertIsNone(reader(rows[:1] + rows[2:]).vitality_card(None, "Superintendence"))

    def test_wrong_cost_ambiguity_or_other_page_is_refused(self):
        rows = grid(369, 218, "Hero'sPath")
        self.assertEqual(reader(rows).vitality_card(None, "Hero's Path"), (587, 307))
        sixty = [("60", x, y) if s == "30" else (s, x, y) for s, x, y in rows]
        self.assertIsNone(reader(sixty).vitality_card(None, "Hero's Path"))
        self.assertIsNone(reader(rows + rows).vitality_card(None, "Hero's Path"))
        other = reader(rows)
        other._gauntlet_list = Mock(return_value=False)
        self.assertIsNone(other.vitality_card(None, "Hero's Path"))
        self.assertIsNone(other.gauntlet_tab(None, "Hero's Path"))

    def test_sidebar_tab(self):
        rows = [("DailyRoutine", 245, 284), ("MethodMastery", 252, 479)]
        self.assertEqual(reader(rows).gauntlet_tab(None, "Hero's Path"), (258, 480))
        self.assertIsNone(reader(rows).gauntlet_tab(None, "Superintendence"))


class TestMapButtons(unittest.TestCase):
    MAP = [("Hero'sPath", 994, 42)]

    def test_go_is_used_only_without_fast_travel_and_never_track(self):
        target = "Hero's Path"
        both = reader(self.MAP + [("Go", 994, 660), ("Track", 1169, 660)])
        self.assertIsNone(both.fast_travel_point(None, target))
        self.assertEqual(both.nearby_travel_point(None, target), (994, 660))
        self.assertIsNone(both.nearby_travel_point(None, "Victim's Decree"))
        fast = reader(self.MAP + [("FastTravel", 1084, 660)])
        self.assertEqual(fast.fast_travel_point(None, target), (1084, 660))
        self.assertIsNone(fast.nearby_travel_point(None, target))
        self.assertIsNone(reader(self.MAP + [("Track", 1169, 660)]).nearby_travel_point(None, target))


class TestGauntletNavigation(unittest.TestCase):
    def test_after_go_waits_for_the_prompt_and_released_keys(self):
        runner, session = self.runner([])
        runner.reader.gauntlet_state.side_effect = [None, "approach"] + ["interact"] * 2
        free, busy = (True, "", ""), (False, "user_busy", "Shift")
        session.input_ready.side_effect = [free] * 2 + [busy] * 2 + [free] * 4
        runner._await_player_at_gauntlet("Hero's Path")
        self.assertEqual(runner.reader.gauntlet_state.call_count, 4)
        session.press.assert_not_called()
        session.step_forward.assert_not_called()

    def runner(self, cards):
        session = Mock()
        session.stopped.return_value = False
        session.input_ready.return_value = (True, "", "")
        fake = Mock()
        fake.gauntlet_tab.return_value = (258, 352)
        fake.gauntlet_card.side_effect = cards
        runner = DailyRewardsRunner(session, reader=fake, stability_timeout=.05, poll=.001)
        runner._capture, runner._click, runner._wait = Mock(), Mock(), Mock()
        return runner, session

    def test_switches_tab_and_scrolls_only_when_needed(self):
        runner, session = self.runner([None, "scroll", "scroll", (587, 519), (587, 519)])
        runner._open_gauntlet_category("Experimentum Ferruginis")
        runner._click.assert_called_once_with(258, 352)
        session.scroll.assert_called_once()
        runner, session = self.runner([(587, 307)] * 2)
        runner._open_gauntlet_category("Experimentum Ignis")
        session.scroll.assert_not_called()

    def test_scrolling_is_bounded(self):
        runner, session = self.runner(["scroll"] * 20)
        with self.assertRaises(RewardsError):
            runner._open_gauntlet_category("Experimentum Ferruginis")
        self.assertEqual(session.scroll.call_count, 3)


class TestVitalityPanel(unittest.TestCase):
    def test_lists_every_gauntlet_and_saves_only_while_editable(self):
        script = r'''
            from PySide6.QtWidgets import QApplication
            app = QApplication([])
            from src.daily_vitality_panel import DailyVitalityOptions
            from src.daily_rewards_reader import VITALITY_TARGETS
            config = {"Vitality Destination": "Hero's Path", "Vitality Mode": "Auto"}
            panel = DailyVitalityOptions(config)
            combo = panel.target_combo
            assert [combo.itemData(i) for i in range(combo.count())] == ["Off", *VITALITY_TARGETS]
            assert combo.currentData() == "Hero's Path" and panel.mode_combo.currentData() == "Auto"
            combo.setCurrentIndex(0)
            assert config["Vitality Destination"] == "Hero's Path"
            panel.set_editing_enabled(True)
            combo.setCurrentIndex(combo.findData("Superintendence"))
            assert config["Vitality Destination"] == "Superintendence"
            assert config["Vitality Mode"] == "Auto"
        '''
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
        result = subprocess.run([sys.executable, "-c", textwrap.dedent(script)], cwd=ROOT, env=env,
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_catalogue_has_twenty_unique_names(self):
        names = [name for group in GAUNTLET_CATEGORIES.values() for name in group]
        self.assertEqual(len(names), 20)
        self.assertEqual(len(set(names)), 20)


if __name__ == "__main__":
    unittest.main()
