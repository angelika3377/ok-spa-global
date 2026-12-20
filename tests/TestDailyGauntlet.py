import math
import random
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src import gauntlet
from src.daily_rewards import DailyRewardsRunner, RewardWalk, RewardsError, TaskRewardsSession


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
        d = DailyRewardsRunner(session, reader=Mock())
        d._claim = Mock(side_effect=d._claim)
        d._verified = Mock(side_effect=d._verified)
        d.remaining = remaining
        d.vitality_mode = "Auto"
        d._capture = Mock(return_value=object())
        d._fight = Mock(return_value=None)
        d._is_world = Mock(return_value=True)
        d._open_roam = Mock()
        d._collect_roam_rows = Mock()
        d._collect_tiers = Mock()
        d._leave_map_open = True
        return d

    def test_marker_reads_metres_and_tells_a_crest_behind_the_character(self):
        from src.activity_nav import load_templates
        def frame(key):
            img = np.full((1080, 1920, 3), 35, np.uint8)
            crest = load_templates()[key][:, :, :3]
            h, w = crest.shape[:2]
            img[300:300+h, 1200:1200+w] = crest
            return img, 1200 + w // 2 - 960
        reader = Mock()
        for key, words, expected in (("training_mark", [("7m", 1, 1)], 7),
                                     ("training_mark", [], None)):
            img, x = frame(key)
            reader.words.return_value = words
            self.assertEqual(gauntlet.reward_marker(reader, img), (x, expected))
        blank = np.full((1080, 1920, 3), 35, np.uint8)
        self.assertIsNone(gauntlet.reward_marker(reader, blank))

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
            self.assertEqual(d._verified.call_count,len(amounts))
            self.assertEqual([x.args[1] for x in d._claim.call_args_list],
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
        self.assertEqual(d._claim.call_args.args[1], "Combat Training x2 (60 Vitality)")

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
        d._claim.assert_called_once()
        d._verified.assert_not_called()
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
                patch.object(gauntlet,"dialog",return_value=None), \
                patch.object(gauntlet,"receipt",return_value=None), \
                patch.object(gauntlet,"reward_marker",side_effect=lambda *a: next(seen, None)):
            DailyRewardsRunner._fight(d,[battle])
        return d

    def test_after_the_fight_the_character_turns_and_walks_to_the_reward(self):
        # Crest readings: five while the HUD may still return, then one per look.
        d = self.fight(lambda t: t < 3, [None]*5 + [None, None, (600, 9), (20, 9)],
                       lambda t, moves: moves >= 3)
        self.assertEqual([c.args[0] for c in d.session.turn.call_args_list], [3600, 1800])
        self.assertEqual([c.args[0] for c in d.session.step_to_reward.call_args_list], [.8])
        d.session.press.assert_not_called()

    def test_visible_reward_ends_the_fight_early(self):
        d = self.fight(lambda t: t < 3, [(10, 5)]*9, lambda t, moves: moves >= 1 and t <= 6)
        d.session.turn.assert_not_called()

    def test_pause_between_waves_is_not_the_end_of_the_fight(self):
        d = self.fight(lambda t: t < 3 or 7 <= t < 12, [], lambda t, moves: t >= 12)
        d.session.turn.assert_not_called()
        d.session.step_to_reward.assert_not_called()

    def test_reward_not_found_hands_over_to_the_player_and_waits(self):
        d = self.runner()
        walk = RewardWalk(0)
        with patch.object(gauntlet,"reward_marker",return_value=None):
            d._step_to_reward(walk, 91)
            d._step_to_reward(walk, 92)
        d.session.save_frame.assert_called_once()
        self.assertTrue(walk.stopped)
        self.assertIn("Walk to it", d.report.notes[-1])

    def test_blocked_turn_is_tried_again_and_never_followed_by_a_step(self):
        d = self.runner()
        d.session.turn.return_value = False
        walk = RewardWalk(0)
        with patch.object(gauntlet,"reward_marker",return_value=(600, 9)):
            for now in range(11):
                d._step_to_reward(walk, now)
            self.assertFalse(walk.stopped)
            d._step_to_reward(walk, 12)
        self.assertTrue(walk.stopped)
        d.session.step_to_reward.assert_not_called()

    def test_walk_waits_while_the_player_holds_a_key(self):
        d = self.runner()
        d.session.input_ready.return_value = (False, "user_busy", "W is held")
        with patch.object(gauntlet,"reward_marker") as marker:
            d._step_to_reward(RewardWalk(0), 1)
        marker.assert_not_called()
        d.session.step_to_reward.assert_not_called()

    def test_lost_crest_waits_then_searches_towards_its_last_side(self):
        walk = RewardWalk(0)
        self.assertEqual(walk.next((-300, 9), 0), (-1800, 0))
        self.assertEqual([walk.next(None, t) for t in (.3, .8, 1.2)], [(0, 0)] * 3)
        turn, hold = walk.next(None, 1.4)
        self.assertLess(turn, 0)
        self.assertEqual(hold, 0)

    def test_crest_hidden_right_before_the_prompt_gets_one_short_step(self):
        walk = RewardWalk(0)
        self.assertEqual(walk.next((10, 3), 0), (0, .18))
        moves = [walk.next(None, t / 2) for t in range(1, 8)]
        self.assertEqual([m for m in moves if m[1]], [(0, .18)])

    def test_sudden_jump_of_the_crest_is_confirmed_first(self):
        walk = RewardWalk(0)
        walk.next((10, 9), 0)
        self.assertEqual(walk.next((-700, 9), .4), (0, 0))
        self.assertGreater(walk.next((12, 8), .8)[1], 0)
        self.assertEqual(walk.next((-700, 9), 1.2), (0, 0))
        self.assertLess(walk.next((-690, 9), 1.6)[0], 0)

    def arena(self, rng, pixels, reach=1.6):
        """Walk in a simulated arena; return (seconds, steps) or None after 90 s."""
        heading, x, y = rng.uniform(-math.pi, math.pi), 0.0, 0.0
        tx, ty = rng.uniform(5, 16), 0.0
        focal = 960 / math.tan(math.radians(40))
        walk, now, steps = RewardWalk(0), 0.0, 0
        while now < 90:
            away = math.hypot(tx - x, ty - y)
            if away < reach:
                return now, steps
            angle = (math.atan2(ty - y, tx - x) - heading + math.pi) % (2 * math.pi) - math.pi
            marker = None
            if abs(angle) < math.radians(38) and rng.random() > .15:
                marker = (int(focal * math.tan(angle)), round(away) if rng.random() > .2 else None)
            turn, hold = walk.next(marker, now)
            heading += math.atan(turn * pixels / focal)
            x += 5 * hold * math.cos(heading)
            y += 5 * hold * math.sin(heading)
            steps += bool(hold)
            now += .45 + hold + .05 * abs(turn) / 1800
        return None

    def test_walk_reaches_the_reward_from_any_side_with_any_camera_speed(self):
        rng = random.Random(1)
        for pixels in (.04, .083, .16, .3):
            runs = [self.arena(rng, pixels) for _ in range(150)]
            self.assertNotIn(None, runs, pixels)
            times = sorted(r[0] for r in runs)
            self.assertLess(times[len(times) // 2], 20, pixels)

    def test_session_turns_by_counts_or_by_a_named_step(self):
        for value, parts in (("right_fine", [200]), ("left", [-1800]), (4000, [1800, 1800, 400]), (-300, [-300])):
            session = TaskRewardsSession(Mock())
            with patch("src.training_flow.TrainingFlow._turn") as turn, patch.object(session, "sleep"):
                self.assertTrue(session.turn(value))
            self.assertEqual([c.args[0] for c in turn.call_args_list], parts)

    def test_player_opening_the_reward_page_ends_the_walk(self):
        for page, result in ((("dialog", (180, 1)), "dialog"), (("receipt", "repeat"), "receipt")):
            d = self.runner()
            now = [0.0]
            d._clock = lambda: now[0]
            d._wait = lambda seconds: now.__setitem__(0, now[0] + 1)
            battle = Mock()
            battle._detect_combat_hud.side_effect = lambda frame: object() if now[0] < 3 else None
            with patch.object(gauntlet,"reward_prompt",return_value=None), \
                    patch.object(gauntlet,"reward_marker",return_value=None), \
                    patch.object(gauntlet,"dialog",return_value=None), \
                    patch.object(gauntlet,"receipt",return_value=None), \
                    patch.object(gauntlet,page[0],return_value=page[1]):
                self.assertEqual(DailyRewardsRunner._fight(d,[battle]), result)

    def test_dialog_opened_by_the_player_is_claimed_without_f(self):
        d = self.runner(30)
        d._fight.return_value = "dialog"
        with patch.object(gauntlet,"entry",return_value=180), patch.object(gauntlet,"dialog",return_value=(180,1)), \
                patch.object(gauntlet,"receipt",return_value="exit"):
            d._train("Combat Training")
        d.session.press.assert_not_called()
        d._claim.assert_called_once()

    def test_rounds_claimed_by_the_player_count_towards_the_budget(self):
        d = self.runner(90)  # The player spent 60 of 180 before this dialog.
        with patch.object(gauntlet,"entry",return_value=180), patch.object(gauntlet,"dialog",return_value=(120,1)), \
                patch.object(gauntlet,"receipt",return_value="repeat"):
            d._train("Combat Training")
        self.assertEqual([c.args[1] for c in d._claim.call_args_list], ["Combat Training x1 (30 Vitality)"])

        for remaining, balance in ((60, 120), (90, 165)):  # Budget used up; an odd change.
            d = self.runner(remaining)
            with patch.object(gauntlet,"entry",return_value=180), patch.object(gauntlet,"dialog",return_value=(balance,1)), \
                    self.assertRaises(RewardsError):
                d._train("Combat Training")
            d._claim.assert_not_called()

        d = self.runner(60)
        d._fight.return_value = "receipt"
        with patch.object(gauntlet,"entry",return_value=180), patch.object(gauntlet,"receipt",return_value="repeat"):
            d._train("Combat Training")
        d._claim.assert_not_called()
        d._fight.assert_called_once()

    def test_fight_releases_attack_before_interaction(self):
        d = self.runner()
        battle = Mock()
        with patch.object(gauntlet,"reward_prompt",side_effect=[None,True,True]), patch("src.daily_rewards.time.monotonic",side_effect=range(100)):
            DailyRewardsRunner._fight(d,[battle])
        battle.run.assert_called_once()
        battle._release_inputs.assert_called_with("gauntlet_end")
