import copy
import unittest
from collections import Counter

from src.cardgame import advise, market, planner, rollout, strategy


class PlannerRuleTests(unittest.TestCase):
    def test_coin_value_steps_and_cap(self):
        self.assertGreater(planner.coin_value(24, 5), planner.coin_value(23, 5))
        self.assertEqual(planner.coin_value(25, 5), 0.0)
        self.assertEqual(planner.coin_value(4, 0), 0.0)

    def test_select_lagers_keeps_other_upgrades_and_unstarted_archetypes(self):
        rows = [(1, '双射之冠'), (1, '琥珀拉格'), (1, '同心拉格'), (1, '三花拉格')]
        self.assertEqual(market.select_lagers({}, rows), rows[:2])
        self.assertEqual(market.select_lagers({'played': {'同族': 4, '三方': 2, '成对': 1}}, rows),
                         [rows[0], *rows[2:]])

    def test_crowns_of_the_english_shop_count_in_play_and_offline(self):
        cards = 'AM KM QM JM 9M'.split()
        state = dict(knowers=[dict(id='named', name='同乐之冠')], levels={}, plays=2, disc=0, seen=[])
        self.assertEqual(advise.evaluate(cards, state, discards=0)['分数'], 1600)
        self.assertEqual(advise.evaluate(cards, dict(state, offline_eval=True), discards=0)['分数'], 1600)
        state = dict(knowers=[dict(id='named', name='镜中之冠')], levels={}, plays=2, disc=0, seen=[])
        cards = 'AM AR KM KR'.split()
        self.assertEqual(advise.evaluate(cards, state, discards=0)['分数'], 984)
        self.assertEqual(advise.evaluate(cards, dict(state, offline_eval=True), discards=0)['分数'], 984)

    def test_two_play_finish_prefers_a_winning_split(self):
        cards = ['8M', 'TS', '3S', 'JM', '5F', '2M', '5R', '8S']
        state = dict(knowers=[], levels={}, plays=2, disc=0, seen=[], cur_round='8/14')
        # The old greedy plan kept 132 points and missed the 169 target; the
        # planner must instead play the pair that leaves another pair behind.
        self.assertEqual(strategy.plan(cards, state, 169)[1], [1, 2, 5, 7, 8])
        action, indices, first = planner.choose(cards, state, 169)
        self.assertEqual(action, 'play')
        self.assertEqual(indices, [1, 8])
        self.assertEqual(first['分数'], 92)
        rest = [c for i, c in enumerate(cards, 1) if i not in indices]
        follow = advise.solve(rest, dict(state, plays=1, last_play=True), discards=0)[0]
        self.assertGreaterEqual(first['分数'] + follow['分数'], 169)
        self.assertTrue(set(indices).isdisjoint(follow['位置']))

    def test_choose_is_deterministic_and_does_not_mutate_state(self):
        cards = 'AM KR KF TS 7R 6M 3R 3S'.split()
        state = dict(plays=3, disc=3, seen=[], levels={}, knowers=[], cur_round='4/14', money=9)
        before = copy.deepcopy(state)
        first = planner.choose(cards, state, 1500)
        second = planner.choose(list(cards), copy.deepcopy(state), 1500)
        self.assertEqual(state, before)
        self.assertEqual((first[0], first[1], first[2]['牌型'], first[2]['分数']),
                         (second[0], second[1], second[2]['牌型'], second[2]['分数']))
        self.assertIn(first[0], ('play', 'discard'))
        self.assertEqual(len(first[1]), len(set(first[1])))
        self.assertTrue(set(first[1]) <= set(range(1, len(cards) + 1)))

    def test_last_play_without_discards_always_plays(self):
        cards = 'AM KR KF TS 7R 6M 3R 3S'.split()
        state = dict(plays=1, disc=0, seen=[], levels={}, knowers=[], cur_round='14/14')
        self.assertEqual(planner.choose(cards, state, 1500)[0], 'play')

    def test_rollout_plan_is_deterministic_and_reports_stats(self):
        cards = ['8M', 'TS', '3S', 'JM', '5F', '2M', '5R', '8S']
        state = dict(plays=3, disc=2, seen=[], levels={}, knowers=[{'id': 'named', 'name': '双射之冠'}],
                     cur_round='5/14', money=22)
        first_stats, second_stats = Counter(), Counter()
        first = rollout.plan(cards, state, 3000, first_stats)
        second = rollout.plan(list(cards), copy.deepcopy(state), 3000, second_stats)
        self.assertEqual(first[0], second[0])
        self.assertEqual(first[1], second[1])
        self.assertEqual(first_stats, second_stats)
        self.assertGreater(first_stats.get('searches', 0), 0)
        self.assertGreaterEqual(first_stats.get('samples', 0), first_stats['searches'])
        self.assertIn('switches', first_stats)


if __name__ == '__main__':
    unittest.main()
