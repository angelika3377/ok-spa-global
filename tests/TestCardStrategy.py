import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.cardgame import advise, market, score, strategy


class ScoreTests(unittest.TestCase):
    def test_recorded_hands(self):
        levels = {'双发': (60, 4)}
        cases = [
            ('AM KM QM JM 9M', (), 600),
            ('AR KR QR JR 10R', (), 1510),
            ('AM AR KM KR', ('pair', 'moon'), 4050),
            ('AM AR KM KR', ('moon', 'pair'), 4860),
            ('10M 3M JR KS 8S', ('moon', 'pair'), 330),
            ('JF 10F 9F 8R 7M', ('moon', 'pair'), 2142),
        ]
        for hand, order, expected in cases:
            with self.subTest(hand=hand, order=order):
                result = score.evaluate(score.parse(hand), order, levels)
                self.assertEqual(result['分数'], expected)

    def test_best_hand_search(self):
        best = score.solve('AM KM QM JM 10M 9M 8M 7M')[0]
        self.assertEqual(best['分数'], 1510)
        self.assertEqual(score.solve('AM KM QM JM 10M 9M 8M 7M', reorder=False)[0]['从上到下'], [])

    def test_parse_normalizes_and_rejects_invalid_hands(self):
        self.assertEqual(score.parse('10m ar KM'), ['TM', 'AR', 'KM'])
        for hand in ('', 'AM XX', 'AM KM 2M 3M 4M 5M 6M 7M 8M 9M TM JM QM'):
            with self.subTest(hand=hand), self.assertRaises(ValueError):
                score.parse(hand)


class AdviseStateTests(unittest.TestCase):
    def test_defaults_are_pure_and_independent(self):
        with mock.patch('builtins.open', side_effect=AssertionError('unexpected state read')):
            first = advise.load_state()
        self.assertEqual(first, advise.DEFAULT_STATE)
        first['levels']['双发'] = [60, 4]
        first['knowers'].append({'id': 'x', 'name': 'x'})
        self.assertEqual(advise.load_state(), advise.DEFAULT_STATE)
        self.assertEqual(advise.DEFAULT_STATE['slots'], 6)
        self.assertEqual(advise.DEFAULT_STATE['max_plays'], 3)

    def test_explicit_load_merges_defaults_and_save_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'config' / 'state.json'
            path.parent.mkdir()
            path.write_text(json.dumps({
                'levels': {'双发': [60, 4]},
                'knowers': [{'id': 'named', 'name': '加冕'}],
                'slots': 4,
            }, ensure_ascii=False), encoding='utf-8-sig')
            loaded = advise.load_state(path)
            self.assertEqual(loaded['levels'], {'双发': [60, 4]})
            self.assertEqual(loaded['knowers'], [{'id': 'named', 'name': '加冕'}])
            self.assertEqual(loaded['slots'], 4)
            self.assertEqual(loaded['max_disc'], 3)
            self.assertEqual(loaded['targets'], {})
            loaded['played'] = {'散证': 10}
            loaded['no_face'] = True
            advise.save_state(loaded, path)
            self.assertEqual(advise.load_state(str(path)), loaded)
            self.assertEqual(advise.load_state(Path(tmp) / 'missing.json'), advise.DEFAULT_STATE)
        with self.assertRaises(ValueError):
            advise.save_state({}, None)


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(knowers=[dict(id='double', name='双射之冠', red=16)],
                          levels={}, plays=2, disc=0, seen=[])

    def test_take_guaranteed_win(self):
        cards = 'AS 9M 8M AM JM 7M 3R 9R'.split()
        action, _, choice = strategy.plan(cards, self.state, 2090)
        self.assertEqual(action, 'play')
        self.assertEqual(choice['分数'], 2090)

    def test_stage_four(self):
        self.state.update(cur_round="3/14", knowers=[], disc=2, plays=4)
        desc = "若打出的传闻只有2张参与计分+15可信度"
        offers = [dict(t=name, cx=x, cy=y) for name, x, y in [
            ("二进之冠", 1186, 309), ("溢流", 646, 531), ("升格", 1186, 531)]]
        # The offer's description must confirm the name line before it is buyable.
        offers.append(dict(t=desc, cx=1200, cy=350))
        rows = market.offers(self.state, offers)
        self.assertEqual([r[1] for r in rows], ["二进之冠"])
        cards = "AR AF KM KR QM 6S 5R 5F".split()
        self.assertEqual(strategy.plan(cards, self.state, 1100)[0], "discard")
        self.state["knowers"].append(rows[0][-1])
        self.assertEqual(strategy.plan(cards, self.state, 1100)[2]["分数"], 884)

    def test_offer_is_bought_as_the_name_confirmed_by_its_description(self):
        self.state.update(cur_round="3/14", knowers=[], disc=2, plays=4)
        title = dict(t="双射之冠", cx=1186, cy=309)
        confirmed = market.offers(self.state, [
            title,
            dict(t="打出的传闻包含成对类型+8可信度", cx=1200, cy=350),
        ])
        self.assertEqual([r[1] for r in confirmed], ["双子之冠"])
        self.assertEqual(confirmed[0][-1]["name"], "双子之冠")
        for description in ([], [dict(t="秘密线索数量加倍，最高20", cx=1200, cy=350)]):
            with self.subTest(description=description):
                self.assertEqual(market.offers(self.state, [title, *description]), [])

    def test_round_seven_modifier_order(self):
        self.state['knowers'] = [dict(id='named', name=n) for n in ('上流阶层', '加冕', '饱和集', '首秀')]
        self.state['knowers'][2]['red'] = 4
        self.state['knowers'][3]['joy'] = 1.5
        self.assertEqual(advise.evaluate(['QS'], self.state)['分数'], 900)

    def test_lager_at_full_capacity(self):
        self.state.update(cur_round='7/14', slots=1, played={'散证': 10})
        rows = market.offers(self.state, [dict(t='孤独拉格', cx=646, cy=309),
                                          dict(t='提升散证等级', cx=646, cy=365)])
        self.assertEqual(rows[0][1], '孤独拉格')
        self.assertIsNone(rows[0][-1])

    def test_last_discard(self):
        self.state.update(plays=1, disc=1)
        cards = 'AS AM AR 9M 9R 7M 3R 2F'.split()
        action, drop, _ = strategy.plan(cards, self.state, 50000)
        self.assertEqual(action, 'discard')
        self.assertTrue(1 <= len(drop) <= 5)
        self.assertTrue(set(drop) <= set(range(1, 9)))

    def test_draw_is_deterministic_and_ignores_global_random_state(self):
        import random
        state = dict(knowers=[], levels={}, plays=2, disc=2, seen=[])
        cards = 'AS AM AR 9M 9R 7M 3R 2F'.split()
        expected = strategy.draw(cards, state, 1000, 400)
        random.seed(1)
        self.assertEqual(strategy.draw(cards, state, 1000, 400), expected)
        random.seed(2)
        self.assertEqual(strategy.draw(cards, state, 1000, 400), expected)
        self.assertEqual(expected, strategy.draw(list(cards), dict(state), 1000, 400))


if __name__ == '__main__':
    unittest.main()
