"""Standard Service on the English client, with scripted OCR instead of game pictures."""
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.coffee import standard
from src.coffee.standard import STAGES, Standard, read_result, read_stage_title, stage_index

FRAME = np.zeros((1440, 2560, 3), np.uint8)
CLAIM = [("Skip and Exit", 940, 1320), ("Try Again", 1280, 1320), ("Claim Rewards", 1606, 1320), ("Cost: 6", 1600, 1240)]
AFTER = [("Exit", 940, 1320), ("Try Again", 1616, 1320)]
LIST = [(name, 250, 310 + 142*i) for i, name in enumerate(STAGES)]


class StandardTest(unittest.TestCase):
    def runner(self, floor=0, stages=7, started=True):
        clock = [100.0]
        s = Mock()
        s.now.side_effect = lambda: clock[0]
        s.sleep.side_effect = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        r = Standard(s, floor, stages)
        r.grab = Mock(return_value=FRAME)
        r.fraction = Mock(return_value=(294, 300))
        if started:
            r.stage, r.cost, r.free, r.in_run = 3, 6, 294, True
        return r

    def menu(self, r, beans, title=((STAGES[3], 980, 343), ("6", 1323, 343)), free=(294, 300)):
        r.words = Mock(side_effect=lambda f, box: {standard.LIST_BOX: LIST, standard.TITLE_BOX: list(title)}.get(box, []))
        r.fraction = Mock(return_value=free)
        with patch.object(standard.vision, "levels", return_value=beans), \
                patch.object(standard, "seen", return_value=(2217, 1245)):
            r.menu(FRAME, r.s.now())

    def test_reading(self):
        self.assertEqual([0, 1, 2, 3, 4, 5, 6], [stage_index(n) for n in STAGES])
        self.assertEqual(6, stage_index("Theory&Practice"))
        self.assertIsNone(stage_index("Highest Revenue"))
        self.assertEqual((3, 6), read_stage_title([("Sweetness in the Bitter", 980, 343), ("6", 1323, 343)]))
        self.assertEqual((None, None), read_stage_title([]))
        self.assertEqual({"exit": (940, 1320), "again": (1280, 1320), "claim": (1606, 1320), "cost": 6},
                         read_result(CLAIM))
        self.assertEqual(6, read_result([("Cost", 1580, 1240), ("6", 1640, 1240)])["cost"])

    def test_starts_the_first_stage_without_beans(self):
        r = self.runner(started=False)
        self.menu(r, [2, 3, 2, 0])
        r.s.click.assert_called_once_with(round(2217*.75), round(1245*.75))
        self.assertEqual((3, 6, 294), (r.stage, r.cost, r.free))

    def test_opened_on_the_peak_tab_it_switches_to_standard_service_first(self):
        r = self.runner(started=False)
        r.words = Mock(return_value=[("Peak Service", 560, 166)])
        with patch.object(standard, "seen", side_effect=lambda f, name, *a: name == "start_peak"), \
                patch("src.coffee.peak.seen", side_effect=lambda f, name, *a: name == "start_peak"):
            self.assertTrue(r.dispatch(FRAME, 200))
        r.s.click.assert_called_once_with(round(standard.STANDARD_TAB[0]*.75), round(standard.STANDARD_TAB[1]*.75))
        self.assertIsNone(r.stage)

    def test_unclear_cost_or_title_starts_nothing(self):
        for title in (((STAGES[3], 980, 343),), ((STAGES[0], 980, 343), ("6", 1323, 343))):
            r = self.runner(started=False)
            with self.assertRaises(RuntimeError):
                self.menu(r, [2, 3, 2, 0], title)
            for call in r.s.click.call_args_list:  # at most the card itself, never Start
                self.assertLess(call.args[0], 400)

    def test_number_next_to_the_name_gets_its_own_picture(self):
        r = self.runner(started=False)
        r.words = Mock(side_effect=lambda f, box: [(STAGES[3], 985, 341)] if box == standard.TITLE_BOX
                       else [("6", 1323, 343)] if box[0] < 1323 < box[2] else [])
        self.assertEqual((3, 6), r.opened(FRAME))

    def test_reserve_and_nothing_left(self):
        r = self.runner(290, started=False)
        self.menu(r, [2, 3, 2, 0])
        self.assertEqual(0, r.runs)
        self.assertIn("reserve", r.message)
        r = self.runner(started=False)
        self.menu(r, [2, 3, 2, 1])
        self.assertIn("cleared", r.message)
        r.s.click.assert_not_called()

    def test_claims_once_then_leaves(self):
        r = self.runner()
        r.words = Mock(return_value=CLAIM)
        self.assertTrue(r.result(FRAME))
        r.s.click.assert_called_once_with(round(1606*.75), 990)
        self.assertTrue(r.result(FRAME))   # a slow page is waited for, not clicked again
        self.assertEqual(1, r.s.click.call_count)
        r.words.return_value, r.fraction = AFTER, Mock(return_value=(288, 300))
        self.assertTrue(r.result(FRAME))
        self.assertEqual((705, 990), r.s.click.call_args.args)
        self.assertEqual(2, r.s.click.call_count)
        self.menu(r, [2, 3, 2, 3])
        self.assertEqual([3], r.cleared)
        self.assertIn(STAGES[3], r.message)

    def test_reward_button_under_service_complete_is_clicked(self):
        """The title stays on the reward page; the middle of the screen was clicked instead (19:04)."""
        r = self.runner()
        r.words = Mock(return_value=CLAIM)
        with patch.object(standard, "seen", side_effect=lambda f, name, *a: name == "complete"):
            self.assertTrue(r.dispatch(FRAME, 200))
        r.s.click.assert_called_once_with(round(1606*.75), 990)

    def test_service_complete_without_buttons_is_dismissed(self):
        r = self.runner()
        r.words = Mock(return_value=[])
        with patch.object(standard, "seen", side_effect=lambda f, name, *a: name == "complete"):
            self.assertTrue(r.dispatch(FRAME, 200))
        r.s.click.assert_called_once_with(960, 825)

    def test_reward_claimed_by_the_player_is_not_a_failure(self):
        r = self.runner()
        r.words, r.fraction = Mock(return_value=AFTER), Mock(return_value=(288, 300))
        self.assertTrue(r.result(FRAME))
        r.s.click.assert_called_once_with(705, 990)
        self.assertTrue(r.claimed)

    def test_regained_free_time_is_no_wrong_amount(self):
        """One point came back during the stage and the finished claim was reported as wrong (19:19)."""
        r = self.runner()
        r.claimed = True
        r.words, r.fraction = Mock(return_value=AFTER), Mock(return_value=(289, 300))
        self.assertTrue(r.result(FRAME))
        r.s.click.assert_called_once_with(705, 990)
        r = self.runner()
        r.claimed = True
        r.words, r.fraction = Mock(return_value=AFTER), Mock(return_value=(270, 300))
        with self.assertRaisesRegex(RuntimeError, "another amount"):
            r.result(FRAME)

    def test_unread_free_time_never_replays(self):
        r = self.runner()
        r.words, r.fraction = Mock(return_value=AFTER), Mock(return_value=None)
        with self.assertRaisesRegex(RuntimeError, "unclear whether"):
            r.result(FRAME)
        r.s.click.assert_not_called()

    def test_other_cost_is_not_claimed(self):
        for cost in ("Cost: 16", "Cost"):
            r = self.runner()
            r.words = Mock(return_value=CLAIM[:3] + [(cost, 1600, 1240)])
            with self.assertRaisesRegex(RuntimeError, "Nothing was claimed"):
                r.result(FRAME)
            r.s.click.assert_not_called()

    def test_failed_stage_leaves_with_exit_and_starts_again_twice(self):
        r = self.runner()
        with patch.object(standard, "seen", return_value=None):
            for _ in range(2):
                r.words = Mock(return_value=AFTER)
                self.assertTrue(r.result(FRAME))
                self.assertEqual((705, 990), r.s.click.call_args.args)
                self.menu(r, [2, 3, 2, 0])
                self.assertEqual((3, False), (r.stage, r.failed))
            r.words = Mock(return_value=AFTER)
            with self.assertRaisesRegex(RuntimeError, "failed 3 times"):
                r.result(FRAME)
        self.assertEqual([], r.cleared)

    def test_won_page_without_a_read_claim_button_is_left_open(self):
        r = self.runner()
        r.words = Mock(return_value=AFTER)
        with patch.object(standard, "seen", side_effect=lambda f, name, *a: name == "complete"), \
                self.assertRaisesRegex(RuntimeError, "unclear whether"):
            r.result(FRAME)
        r.s.click.assert_not_called()

    def test_next_open_stage_follows_a_cleared_one(self):
        r = self.runner()
        r.claimed = True
        self.menu(r, [2, 3, 2, 3, 0], ((STAGES[4], 980, 343), ("15", 1323, 343)), (288, 300))
        self.assertEqual((4, 15, 288, [3], False), (r.stage, r.cost, r.free, r.cleared, r.claimed))

    def test_same_stage_is_not_paid_twice(self):
        r = self.runner()
        r.claimed = True
        with self.assertRaisesRegex(RuntimeError, "still shows no"):
            self.menu(r, [2, 3, 2, 0])
        r.s.click.assert_not_called()

    def test_player_claimed_and_left(self):
        r = self.runner()
        self.menu(r, [2, 3, 2, 3])
        self.assertEqual([3], r.cleared)
        r = self.runner()
        with self.assertRaisesRegex(RuntimeError, "without a reward"):
            self.menu(r, [2, 3, 2, 0])
        r.s.click.assert_not_called()

    def test_results_are_read_after_the_complete_screen(self):
        r = self.runner()
        r.in_run = False   # Peak clears it on "Service Complete"
        r.words = Mock(return_value=CLAIM)
        self.assertTrue(r.read_screen(FRAME, 200))
        self.assertTrue(r.claimed)


if __name__ == "__main__":
    unittest.main()
