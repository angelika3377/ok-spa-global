"""Scoring rules checked against SilverCityGambler v1.0.7 and v1.1.0 (AGPL-3.0)."""
import unittest
from unittest import mock

from collections import Counter

from src.cardgame import advise, english_shop, market, planner, rollout, strategy


def knower(name, **extra):
    return dict(id='alliance' if name == '同盟' else 'named', name=name, **extra)


def result(cards, *knowers, levels=None, **state):
    st = dict(knowers=list(knowers), levels=levels or {}, enhanced=True, **state)
    return advise.evaluate(advise.parse(cards), st)


def values(*args, **kwargs):
    r = result(*args, **kwargs)
    return r['传闻'], r['可信度']


class RoundingTests(unittest.TestCase):
    def test_a_whole_score_is_not_one_point_short(self):
        # (60 + 20) x 6 x 1.9 is 912, but the float product is 911.99...
        r = result('KM KR', knower('苦修', mult=1.9), levels={'成对': [60, 6]})
        self.assertEqual(r['分数'], 912)

    def test_a_fraction_is_still_dropped(self):
        # 57 x 1 x 1.5 = 85.5
        self.assertEqual(result('7M', knower('x', blue=40, joy=1.5))['分数'], 85)


class PairInsideFlushTests(unittest.TestCase):
    # With 同盟 Moon and Rose are one suit, so a Flush can hold a pair.
    FLUSH = 'KM KR 9M 7R 2M'
    TWO_PAIRS = 'KM KR 9M 9R 2M'

    def test_pair_cards_count(self):
        ally = knower('同盟')
        self.assertEqual(result(self.FLUSH, ally)['牌型'], '同族')
        self.assertEqual(values(self.FLUSH, ally, knower('双子之冠'))[1], 6 + 8)
        self.assertEqual(values(self.FLUSH, ally, knower('双射之冠', red=16))[1], 6 + 24)
        self.assertEqual(values(self.FLUSH, ally, knower('孪生之冠'))[0], 88 + 50)
        self.assertEqual(values(self.FLUSH, ally, knower('镜中之冠'))[1], 6)

    def test_two_pair_cards_count(self):
        ally = knower('同盟')
        self.assertEqual(values(self.TWO_PAIRS, ally, knower('镜中之冠'))[1], 6 + 10)
        self.assertEqual(values(self.TWO_PAIRS, ally, knower('默契之冠'))[0], 90 + 60)

    def test_flush_without_a_pair_gets_nothing(self):
        self.assertEqual(values('KM QM 9M 7M 2M', knower('双子之冠'))[1], 6)

    def test_simulated_growth_counts_the_pair(self):
        held = [knower('同盟'), knower('双射之冠'), knower('饱和集')]
        self.assertEqual(advise.gains(held, result(self.FLUSH, *held), 5), (0, 8, 4))
        self.assertEqual(advise.gains(held[1:], result('KM QM 9M 7M 2M'), 5), (0, 4))


class NewCardTests(unittest.TestCase):
    def test_canvassing(self):
        card = knower('笼络', blue=50)
        self.assertEqual(values('9M 8M 7M 6R 5S', card)[0], 40 + 35 + 100)
        self.assertEqual(values('9M 8M 7R 6R 5S', card)[0], 40 + 35 + 50)
        self.assertEqual(values('9M 8M 7R 6R 5S', knower('同盟'), card)[0], 40 + 35 + 100)
        self.assertEqual(values('9M 9R', card)[0], 30 + 18 + 50)

    def test_rhythm_crown(self):
        self.assertEqual(values('9M 8M 7R 6R 5S', knower('节律之冠', blue=30))[0], 40 + 35 + 45)
        self.assertEqual(values('9M 9R', knower('节律之冠', blue=30))[0], 30 + 18 + 30)

    def test_crown_of_credibility_counts_the_level_of_every_hand(self):
        # Nine hands at level 1, as SilverCityGambler counts since v1.1.0.
        self.assertEqual(values('9M 9R', knower('公信之冠'))[1], 2 + 2 * 9)
        levels = {'成对': [60, 6], '同族': [65, 9]}  # two upgrades and one
        self.assertEqual(values('9M 9R', knower('公信之冠'), levels=levels)[1], 6 + 2 * (9 + 3))

    def test_high_stability_needs_exactly_two_unscored_cards(self):
        self.assertEqual(values('9M 9R 4S 2F', knower('稳定结构'))[1], 2 + 10)
        self.assertEqual(values('9M 9R 4S', knower('稳定结构'))[1], 2)

    def test_growth_that_stays_on_the_card(self):
        def grown(name, cards, *others):
            held = [*others, knower(name)]
            k = advise.with_growth(held, advise.gains(held, result(cards, *others), len(cards.split())))[-1]
            return k.get('blue', 0), k.get('red', 0)
        straight, mixed = '9M 8M 7M 6R 5S', '9M 8M 7R 6R 5S'
        self.assertEqual(grown('笼络', straight), (50, 0))
        self.assertEqual(grown('笼络', mixed), (0, 0))
        self.assertEqual(grown('笼络', mixed, knower('同盟')), (50, 0))
        self.assertEqual(grown('节律之冠', mixed), (15, 0))
        self.assertEqual(grown('双射之冠', PairInsideFlushTests.FLUSH, knower('同盟')), (0, 8))
        self.assertEqual(grown('双射之冠', '9M 9R'), (0, 8))
        self.assertEqual(grown('饱和集', mixed), (0, 4))
        self.assertEqual(grown('孤行之冠', '9M 9R 4S 2F'), (0, 8))
        self.assertEqual(grown('稳定结构', '9M 9R 4S 2F'), (0, 0))

    def test_the_next_play_is_planned_with_the_growth_of_this_one(self):
        cards = advise.parse('KM KR 9M 8M 7M 6R 5S')
        st = dict(knowers=[knower('笼络', blue=50)], levels={}, plays=2, disc=0, seen=[], enhanced=True)
        choices = advise.solve(cards, st, discards=0)
        # The Straight scores 700, then the pair of Kings (30 + 20 + 100) x 2 = 300.
        first = strategy.two_play_finish(choices, st, 1000, choices[0])
        self.assertEqual((first['牌型'], first['分数']), ('连环', 700))
        self.assertIsNone(strategy.two_play_finish(choices, st, 1001, choices[0]))

    def test_the_simulations_use_the_growth(self):
        cards = advise.parse('KM KR 9M 8M 7M 6R 5S 2F')
        for name in ('笼络', '节律之冠', '孤行之冠'):
            st = dict(knowers=[knower(name)], levels={}, plays=3, disc=2, seen=[], enhanced=True,
                      cur_round='2/8', money=9)
            for search in (rollout.plan, planner.plan):
                with mock.patch.object(advise, 'with_growth', side_effect=advise.with_growth) as spy:
                    search(cards, st, 5000, Counter())
                    grown = [any(call.args[1]) for call in spy.call_args_list]
                self.assertTrue(any(grown), (name, search.__module__))

    def test_english_texts(self):
        texts = {
            '笼络': ('Canvassing', 'Starts at +50 Chips; gains +50 Chips whenever played hand contains a Straight and at least 3 cards of the same suit',
                   'This Informant gains +50 Chips if the cards played include a Straight and 3 cards of the same suit. Current Chips +50'),
            '节律之冠': ('Rhythm Crown', 'Gains +15 Chips whenever played hand contains a Straight',
                     'This Informant gains +15 Chips if the cards played include a Straight. Current Chips +0'),
            '公信之冠': ('Crown of Credibility', 'Adds (total level upgrades across hand types x 2) to Integrity',
                     'Adds (sum of all hand levels x 2) to Integrity',
                     'Adds the level sum of the current cards × 2 to Integrity. Current Integrity +0'),
            '稳定结构': ('High Stability', '+10 Integrity if exactly 2 played cards do not score',
                     'This Informant gains +10 Integrity during scoring if exactly 2 cards are unscored. Current Integrity +0'),
        }
        for name, (title, *effects) in texts.items():
            for text in effects:
                with self.subTest(text=text):
                    self.assertEqual(english_shop.card(title, text, market.LAGER)[0], name)

    def test_ratings(self):
        def rated(name, held=(), weights=market.ENGLISH_WEIGHTS, levels=None):
            st = dict(knowers=[], slots=5, levels=levels or {})
            return market._rated(st, name, '', 857, 476, set(held), 5, 1, weights)
        self.assertEqual(rated('笼络')[4], {'id': 'named', 'name': '笼络', 'blue': 50})
        self.assertIsNone(rated('节律之冠'))
        self.assertIsNotNone(rated('节律之冠', {'跳跃'}))
        self.assertIsNone(rated('公信之冠'))
        self.assertIsNotNone(rated('公信之冠', levels={'成对': [60, 6]}))
        self.assertIsNotNone(rated('稳定结构'))
        self.assertIsNone(rated('稳定结构', {'辐射'}))
        for name in ('笼络', '节律之冠', '公信之冠', '稳定结构'):
            self.assertIsNone(rated(name, {'跳跃'}, market.WEIGHTS, {'成对': [60, 6]}), name)


if __name__ == '__main__':
    unittest.main()
