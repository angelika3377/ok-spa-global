"""Vestigia, achievements and the Weekly Boss claim (texts as OCR read guide screenshots)."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from src import gauntlet
from src.activity_nav import MultipleMatchesError
from src.daily_menu_rewards import MenuRewardsReader, MenuRewardsRunner
from src.daily_rewards import RewardsError
from src.global_activities import weekly_chances
from src.training_flow import _has_double_badge


def page(words, lit=()):
    reader = MenuRewardsReader(task=SimpleNamespace(ocr=lambda **kw: []))
    reader.words = lambda img, x, y, r, b, *a: [w for w in words if x <= w[1] < r and y <= w[2] < b]
    image = np.zeros((720, 1280, 3), np.uint8)
    for x, y in lit:
        image[y - 12:y + 13, x - 90:x + 90] = 210
    return reader, image


class ReaderTests(unittest.TestCase):
    def test_vestigia(self):
        title = ("Vestigia", 95, 46)
        reader, image = page([title, ("Claim", 1028, 664)], [(1028, 664)])
        self.assertEqual(reader.vestigia(image), ("ready", (1028, 664), None))
        reader, image = page([title, ("Claim", 1028, 664)])
        self.assertIsNone(reader.vestigia(image))  # Greyed out.
        reader, image = page([title, ("Claimed", 1028, 664)])
        self.assertEqual(reader.vestigia(image), ("claimed", None, None))
        image[488:497, 1213:1222] = (50, 70, 235)
        state, point, level = reader.vestigia(image)
        self.assertEqual((state, point), ("claimed", None))
        self.assertTrue(level[0] == 1198 and 500 <= level[1] <= 520)
        self.assertIsNone(page([("Claim", 1028, 664)], [(1028, 664)])[0].vestigia(image))

    def test_achievements(self):
        title = ("Achievements", 109, 19)
        claim = ("ClaimAll", 1100, 650)
        reader, image = page([title, claim], [(1100, 650)])
        self.assertEqual(reader.achievements(image), ("ready", (1100, 650)))
        self.assertEqual(page([title, claim])[0].achievements(np.zeros_like(image)), ("none", None))
        self.assertIsNone(page([title, claim, ("Purchase", 1100, 600)])[0].achievements(image))
        self.assertIsNone(page([claim])[0].achievements(image))

    def test_weekly_pages(self):
        dialog = [("124/240+", 1193, 39), ("ClaimRewards", 422, 193), ("Spend×60toobtainrewards", 566, 314),
                  ("ForfeitRewards", 524, 501), ("ClaimRewards", 750, 501)]
        reader, image = page(dialog)
        self.assertEqual(gauntlet.weekly_dialog(reader, image), (124, (750, 501)))
        for changed in (("Spend×30toobtainrewards", 566, 314), ("Spend×160toobtainrewards", 566, 314)):
            reader, image = page([*dialog[:2], changed, *dialog[3:]])
            self.assertIsNone(gauntlet.weekly_dialog(reader, image), changed)
        reader, image = page([*dialog, ("Spend×120for2rewards", 566, 408)])
        self.assertIsNone(gauntlet.weekly_dialog(reader, image))
        done = [("GauntletComplete", 639, 159), ("Obtained", 637, 188), ("Confirm", 639, 651)]
        self.assertEqual(gauntlet.weekly_receipt(*page(done)), (639, 651))
        self.assertIsNone(gauntlet.weekly_receipt(*page(done[1:])))
        self.assertEqual(weekly_chances([("WeeklyRewardChancesLeft:2/3", 133, 77)]), 2)
        self.assertIsNone(weekly_chances([("WeeklyRewardChancesLeft:?/3", 133, 77)]))

    def test_double_badge_on_several_cards(self):
        self.assertTrue(_has_double_badge(Mock(side_effect=MultipleMatchesError())))
        self.assertTrue(_has_double_badge(Mock(return_value=(1, 1))))
        self.assertFalse(_has_double_badge(Mock(return_value=None)))


class RunnerTests(unittest.TestCase):
    def runner(self, **pages):
        session = Mock()
        session.stopped.return_value = False
        session.foreground.return_value = True
        session.input_ready.return_value = (True, "", "")
        reader = Mock()
        reader.reputation_entry.return_value = (640, 140)
        reader.second_page_arrow.return_value = (1120, 344)
        reader.achievement_entry.return_value = (978, 303)
        reader.is_menu.return_value = True
        runner = MenuRewardsRunner(session, reader=reader, poll=0)
        runner._capture = Mock(return_value=np.zeros((720, 1280, 3), np.uint8))
        runner._ensure_home = Mock()
        runner._leave_achievements = Mock()
        runner._page = Mock()
        state = {"now": next(iter(pages.values()))[0]}
        for name, views in pages.items():
            queue = list(views[1:])
            getattr(reader, name).side_effect = lambda image: state["now"]

            def advance(x, y, queue=queue):
                # Every claim or level click shows the next page.
                if (x, y) not in ((640, 140), (1120, 344), (978, 303), (640, 661)) and queue:
                    state["now"] = queue.pop(0)
            session.click.side_effect = advance
        return runner

    def clicks(self, runner):
        return [call.args for call in runner.session.click.call_args_list]

    def test_every_level_with_a_dot_is_claimed(self):
        runner = self.runner(vestigia=[
            ("ready", (1028, 664), None), ("claimed", None, (1198, 470)),
            ("ready", (1028, 664), None), ("claimed", None, None)])
        runner._reputation()
        self.assertEqual(self.clicks(runner), [
            (640, 140), (1028, 664), (640, 661), (1198, 470), (1028, 664), (640, 661)])
        self.assertEqual(runner.report.sections["reputation"], "claimed")
        self.assertIsNone(runner._active_claim)

    def test_a_level_that_stays_ready_is_not_clicked_twice(self):
        runner = self.runner(vestigia=[("ready", (1028, 664), None)])
        runner._clock = Mock(side_effect=range(999))
        with self.assertRaises(RewardsError):
            runner._reputation()
        self.assertEqual(self.clicks(runner).count((1028, 664)), 1)

    def test_claim_all_once(self):
        runner = self.runner(achievements=[("ready", (1100, 650)), ("none", None)])
        runner._achievements()
        self.assertEqual(self.clicks(runner), [(1120, 344), (978, 303), (1100, 650), (640, 661)])
        runner = self.runner(achievements=[("none", None)])
        runner._achievements()
        self.assertEqual(self.clicks(runner), [(1120, 344), (978, 303)])
        self.assertEqual(runner.report.sections["achievements"], "nothing_ready")


class WeeklyClaimTests(unittest.TestCase):
    def claim(self, balance, opened=None, home=True):
        from src.tasks.GlobalActivities import WeeklyBossTask
        task = WeeklyBossTask(Mock(), None)
        self.assertFalse(task.default_config["Start with Current Party"])
        self.assertFalse(task.default_config["Claim Weekly Reward for 60 Vitality"])
        r = Mock()
        pages = [] if opened == "receipt" else [(balance, (752, 503))]
        r._stable.side_effect = [*pages, (639, 652), True if home else RewardsError("")]
        return r, lambda: task.claim(r, "Boss", opened)

    def test_one_claim_then_confirm(self):
        r, claim = self.claim(124)
        self.assertEqual(claim(), "Weekly reward claimed.")
        r._press.assert_called_once_with("f")
        r._claim.assert_called_once_with("weekly", "Boss (60 Vitality)", 752, 503)
        r._click.assert_called_once_with(639, 652)

    def test_no_claim_without_vitality_or_after_the_players_own(self):
        r, claim = self.claim(59)
        with self.assertRaises(RewardsError):
            claim()
        r._claim.assert_not_called()
        r, claim = self.claim(124, "receipt", home=False)
        self.assertIn("Leave the gauntlet", claim())
        r._claim.assert_not_called()


if __name__ == "__main__":
    unittest.main()
