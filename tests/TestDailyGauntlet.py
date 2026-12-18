import unittest
from unittest.mock import Mock, patch

import numpy as np

from src import gauntlet
from src.daily_rewards import DailyRewardsRunner, RewardsError


class TestDailyGauntlet(unittest.TestCase):
    def test_budget(self):
        for progress, goal, balance, expected in [
                (0,150,240,150), (60,150,180,90), (75,150,240,60),
                (150,150,240,0), (0,90,240,90), (30,150,29,0),
                (30,150,45,30), (0,300,240,150)]:
            self.assertEqual(gauntlet.budget(progress,goal,balance), expected)

    def test_dialog_reads_selection_and_garbled_multiplication_sign(self):
        def reader(second):
            lines = {290: "x1 Spend x30 to obtain rewards", 380: second, 164: "Claim Rewards",
                     15: "240/240"}
            fake = Mock()
            fake.words.side_effect = lambda img, x, y, r, b, *a: (
                [("ClaimRewards", 754, 509)] if y == 475
                else [(lines[y].replace(" ", ""), x, y)])
            return fake
        def frame(one, two):
            img = np.zeros((720, 1280, 3), np.uint8)
            img[316:321, 873:879] = one
            img[406:411, 873:879] = two
            return img
        arrow = reader("x2> Spend x60 for 2x rewards.")
        self.assertEqual(gauntlet.dialog(arrow, frame(18, 163)), (240, 2))
        good = reader("x2 Spend x60 for 2\ufffd rewards.")
        self.assertEqual(gauntlet.dialog(good, frame(163, 18)), (240, 1))
        self.assertEqual(gauntlet.dialog(good, frame(18, 163)), (240, 2))
        for one, two in ((18, 18), (163, 163), (163, 80)):
            self.assertIsNone(gauntlet.dialog(good, frame(one, two)))
        self.assertIsNone(gauntlet.dialog(reader("x2 Spend x90 for 2x rewards."), frame(163, 18)))

    def test_entry_accepts_the_vitality_icon_but_only_a_cost_of_30(self):
        for cost, expected in (("Cost:30", 163), ("Cost:.30", 163), ("Cost:4.30", 163),
                               ("Cost:60", None), ("Cost:130", None), ("Cost:.60", None),
                               ("30", None), ("", None)):
            fake = Mock()
            fake.gauntlet_menu.return_value = True
            fake.words.side_effect = lambda img, x, y, *a, cost=cost: (
                [("163/240", 1110, 40)] if y < 100 else [(cost, 1113, 618)])
            self.assertEqual(gauntlet.entry(fake, None, "Combat Training"), expected, cost)

    def runner(self, remaining=90):
        session = Mock()
        session.stopped.return_value = False
        session.input_ready.return_value = (True, "", "")
        d = DailyRewardsRunner(session, reader=Mock(), gateway=Mock())
        d.remaining = remaining
        d.vitality_mode = "Auto"
        d._capture = Mock(return_value=object())
        d._fight = Mock()
        d._is_world = Mock(return_value=True)
        d._open_roam = Mock()
        d._collect_roam_rows = Mock()
        d._collect_tiers = Mock()
        d._leave_map_open = True
        return d

    def test_select_and_repeat(self):
        for mode, amounts in [("Auto", [60,30]), ("x1", [30,30,30])]:
            d = self.runner()
            d.vitality_mode = mode
            frames = []
            wallet = 180
            for amount in amounts:
                frames.extend([(wallet,1)]*2 + [(wallet,amount//30)]*2)
                wallet -= amount
            with patch.object(gauntlet,"entry",return_value=180), patch.object(gauntlet,"dialog",side_effect=frames), patch.object(gauntlet,"receipt",return_value="repeat"):
                d._train("Combat Training")
            self.assertEqual(d._fight.call_count,len(amounts))
            self.assertEqual(d.gateway.confirm.call_count,len(amounts))
            self.assertEqual([x.args[1] for x in d.gateway.arm.call_args_list],
                             [f"Combat Training x{n//30} ({n} Vitality)" for n in amounts])
            self.assertEqual(d.session.click.call_args.args,(472,659))
            self.assertFalse(d._leave_map_open)
            d._collect_tiers.assert_called_once()

    def test_low_balance_stops_before_entry(self):
        d = self.runner()
        with patch.object(gauntlet,"entry",return_value=29), self.assertRaises(RewardsError):
            d._train("Combat Training")
        d.session.click.assert_not_called()

    def test_uncertain_receipt_no_second_click(self):
        d = self.runner(30)
        d._stable = Mock(side_effect=[180,(180,1),180,RewardsError("unknown")])
        with self.assertRaises(RewardsError):
            d._train("Combat Training")
        d.gateway.arm.assert_called_once()
        d.gateway.confirm.assert_not_called()
        self.assertEqual(d.session.click.call_args.args,(754,509))
        self.assertTrue(d._leave_map_open)

    def test_fight_releases_attack_before_interaction(self):
        d = self.runner()
        battle = Mock()
        with patch.object(gauntlet,"reward_prompt",side_effect=[None,True,True]), patch("src.daily_rewards.time.monotonic",side_effect=range(100)):
            DailyRewardsRunner._fight(d,[battle])
        battle.run.assert_called_once()
        battle._release_inputs.assert_called_with("gauntlet_end")
