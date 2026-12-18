import unittest
from unittest.mock import Mock, patch

import numpy as np

from src import gauntlet
from src.daily_rewards import DailyRewardsRunner, RewardWalk, RewardsError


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
        stray = Mock()
        stray.words.side_effect = lambda img, x, y, r, b, *a: {
            475: [("ClaimRewards", 754, 509)], 164: [("ClaimRewards", 380, 195)],
            15: [("240/240", 1190, 40)],
            290: [("x1", 420, 318), ("D", 452, 320), ("Spend\u00d730toobtainrewards", 574, 316)],
            380: [("Spend\u53f7\u00d760for2\u00d7rewards.", 566, 406)]}[y]
        self.assertEqual(gauntlet.dialog(stray, frame(18, 163)), (240, 2))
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
                frames.extend([(wallet,1)]*2 + ([(wallet,2)]*2 if amount == 60 else []))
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

    def test_x2_only_never_claims_a_single_round(self):
        d = self.runner(90)
        d.vitality_mode = "x2"
        with patch.object(gauntlet,"entry",return_value=180), patch.object(gauntlet,"dialog",side_effect=[(180,1)]*2+[(180,2)]*2), patch.object(gauntlet,"receipt",return_value="repeat"):
            d._train("Combat Training")
        self.assertEqual(d._fight.call_count, 1)
        self.assertEqual(d.gateway.arm.call_args.args[1], "Combat Training x2 (60 Vitality)")

    def test_low_balance_leaves_without_entry(self):
        d = self.runner()
        with patch.object(gauntlet,"entry",return_value=29):
            d._train("Combat Training")
        d.session.click.assert_not_called()
        d._fight.assert_not_called()
        self.assertFalse(d._leave_map_open)
        self.assertEqual(d.report.sections["roam"], "not_enough_vitality")

    def test_uncertain_receipt_no_second_click(self):
        d = self.runner(30)
        d._stable = Mock(side_effect=[180,(180,1),RewardsError("unknown")])
        with self.assertRaises(RewardsError):
            d._train("Combat Training")
        d.gateway.arm.assert_called_once()
        d.gateway.confirm.assert_not_called()
        self.assertEqual(d.session.click.call_args.args,(754,509))
        self.assertTrue(d._leave_map_open)

    def test_fight_waits_while_the_game_is_not_in_front(self):
        d = self.runner()
        d.session.foreground.side_effect = [False, False] + [True] * 9
        battle = Mock()
        with patch.object(gauntlet,"reward_prompt",return_value=True), patch("src.daily_rewards.time.monotonic",side_effect=range(100)):
            DailyRewardsRunner._fight(d,[battle])
        battle.run.assert_not_called()
        self.assertEqual(battle._release_inputs.call_args_list[0].args, ("gauntlet_background",))

    def test_ignored_multiplier_click_is_repeated_once(self):
        d = self.runner(60)
        d._stable = Mock(side_effect=[RewardsError("no"), (180, 1), 180])
        self.assertEqual(d._choose_multiplier(Mock(), 2), 180)
        self.assertEqual([c.args for c in d.session.click.call_args_list], [(875, 408)] * 2)
        d.session.click.reset_mock()
        d._stable = Mock(side_effect=[RewardsError("no"), RewardsError("other page")])
        with self.assertRaises(RewardsError):
            d._choose_multiplier(Mock(), 2)
        d.session.click.assert_called_once()

    def fight(self, hud, markers, prompt_after):
        """Run _fight on a fake clock; hud(t) and markers describe the screen."""
        d = self.runner()
        now = [0.0]
        d._clock = lambda: now[0]
        d._wait = lambda seconds: now.__setitem__(0, now[0] + 1)
        d.session.turn.return_value = True
        battle = Mock()
        battle._detect_combat_hud.side_effect = lambda frame: object() if hud(now[0]) else None
        moves = lambda: d.session.turn.call_count + d.session.step_to_reward.call_count
        seen = iter(markers)
        with patch.object(gauntlet,"reward_prompt",side_effect=lambda *a: prompt_after(now[0], moves())), \
                patch.object(gauntlet,"reward_marker",side_effect=lambda *a: next(seen, None)):
            DailyRewardsRunner._fight(d,[battle])
        return d

    def test_after_the_fight_the_character_turns_and_walks_to_the_reward(self):
        # Crest readings: five while the HUD may still return, then one per move.
        d = self.fight(lambda t: t < 3, [None]*5 + [None, 600, 20, None],
                       lambda t, moves: moves >= 4)
        self.assertEqual([c.args[0] for c in d.session.turn.call_args_list], ["right", "right"])
        self.assertEqual(d.session.step_to_reward.call_count, 2)
        d.session.press.assert_not_called()

    def test_visible_reward_ends_the_fight_early(self):
        d = self.fight(lambda t: t < 3, [10]*9, lambda t, moves: moves >= 1 and t <= 6)
        d.session.turn.assert_not_called()

    def test_pause_between_waves_is_not_the_end_of_the_fight(self):
        d = self.fight(lambda t: t < 3 or 7 <= t < 12, [], lambda t, moves: t >= 12)
        d.session.turn.assert_not_called()
        d.session.step_to_reward.assert_not_called()

    def test_reward_not_found_hands_over_to_the_player_and_waits(self):
        d = self.runner()
        d.session.turn.return_value = False
        walk = RewardWalk(0)
        with patch.object(gauntlet,"reward_marker",return_value=None):
            d._step_to_reward(walk, 1)
            d._step_to_reward(walk, 2)
        d.session.turn.assert_called_once()
        d.session.save_frame.assert_called_once()
        self.assertTrue(walk.stopped)
        self.assertIn("Walk to it", d.report.notes[-1])

    def test_walk_waits_while_the_player_holds_a_key(self):
        d = self.runner()
        d.session.input_ready.return_value = (False, "user_busy", "W is held")
        with patch.object(gauntlet,"reward_marker") as marker:
            d._step_to_reward(RewardWalk(0), 1)
        marker.assert_not_called()
        d.session.step_to_reward.assert_not_called()

    def test_walk_corrections_get_finer_after_crossing_the_reward(self):
        walk = RewardWalk(0)
        self.assertEqual([walk.next(x) for x in (700, -500, 250, -200, 0, None)],
                         ["right", "left_small", "right_fine", "left_fine", "forward", "forward"])

    def test_fight_releases_attack_before_interaction(self):
        d = self.runner()
        battle = Mock()
        with patch.object(gauntlet,"reward_prompt",side_effect=[None,True,True]), patch("src.daily_rewards.time.monotonic",side_effect=range(100)):
            DailyRewardsRunner._fight(d,[battle])
        battle.run.assert_called_once()
        battle._release_inputs.assert_called_with("gauntlet_end")
