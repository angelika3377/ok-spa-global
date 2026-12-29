"""A-2-3-4-5 is a Straight, as in ok-sp dcb274b and SilverCityGambler 1.2.1."""
import unittest

from src.cardgame import advise, rollout, score, strategy


def state(*names, **extra):
    knowers = [dict(id='named', name=name) for name in names]
    return dict(dict(knowers=knowers, levels={}, plays=4, disc=3, seen=[]), **extra)


class LowAceStraightTests(unittest.TestCase):
    def test_hand_names_and_ace_keeps_eleven_points(self):
        for hand, kind, points in (
                ('AM 2R 3S 4F 5M', '连环', (40 + 25) * 4),
                ('AM 2M 3M 4M 5M', '族中秘闻', (100 + 25) * 10),
                ('TM JR QS KF AM', '连环', (40 + 51) * 4)):
            with self.subTest(hand=hand):
                result = advise.evaluate(hand.split(), state())
                self.assertEqual((result['牌型'], result['分数']), (kind, points))

    def test_no_straight_around_the_ace(self):
        for hand in ('QS KR AS 2F 3M', 'KM AR 2S 3F 4M', 'AM 3R 4S 5F 6M'):
            with self.subTest(hand=hand):
                self.assertEqual(score.classify(hand.split()), '散证')

    def test_leap_allows_gaps_after_a_low_ace(self):
        for hand, kind in (('AM 3R 4S 5F 6M', '连环'), ('AM 3M 5M 7M 9M', '族中秘闻'),
                           ('AM 4R 5S 6F 7M', '散证')):
            with self.subTest(hand=hand):
                self.assertEqual(advise.evaluate(hand.split(), state('跳跃'))['牌型'], kind)


class LowAcePlanningTests(unittest.TestCase):
    def test_simulated_plays_include_it(self):
        for hand, owned, run in (
                ('AM KR QS 8F 5M 4F 3S 2R', set(), 'AM 5M 4F 3S 2R'),
                ('AM KR QS JF 9R 7M 5M 3M', {'跳跃'}, 'AM 9R 7M 5M 3M')):
            with self.subTest(hand=hand):
                self.assertIn(tuple(run.split()), rollout.proposals(tuple(hand.split()), owned))
        self.assertNotIn(tuple('AM 6M 4F 3S 2R'.split()),
                         rollout.proposals(tuple('AM KR QS 8F 6M 4F 3S 2R'.split()), set()))

    def test_discard_keeps_four_cards_of_it(self):
        cards = 'AM KR 9S 8F 7M 4F 3S 2R'.split()
        drop = strategy.draw(cards, state(plays=1, disc=1), 260, 21)
        self.assertEqual({cards[i - 1] for i in drop}, {'KR', '9S', '8F', '7M'})

    def test_tied_kickers_leave_the_draw_in_hand(self):
        cards = 'AM KR KS 9F 6M 4F 3S 2R'.split()
        st = state(plays=2, disc=0)
        choices = advise.solve(cards, st)
        moves = rollout.kicker_moves(cards, st, choices, ('play', [2, 3], choices[0]))
        self.assertIn([2, 3, 4, 5], [move['位置'] for move in moves])


if __name__ == '__main__':
    unittest.main()
