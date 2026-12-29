"""Regression tests for duplicate physical copies in card rollouts.

Kurati decks can contain two copies of the same rank+suit card.  Removing a
picked or kept card must therefore operate on copies, never on card values or
membership in a tuple.  The spies below only observe the hands that the real
rollout engine feeds to its own proposal policy; production behaviour is not
mocked.
"""
import copy
import hashlib
import unittest
from collections import Counter
from unittest import mock

from src.cardgame import advise, planner, rollout, strategy


def trace_digest(hands):
    """Short stable fingerprint of the complete observed hand trace."""
    payload = repr(tuple(tuple(hand) for hand in hands)).encode('ascii')
    return hashlib.sha256(payload).hexdigest()[:16]


class _CardEntryCase(unittest.TestCase):
    def _search(self, cards, state, need, actions=None):
        """Call the real rollout.search entry and record proposal hands."""
        stats = Counter()
        base = strategy.plan(list(cards), copy.deepcopy(state), need)
        choices = advise.solve(list(cards), copy.deepcopy(state), discards=state['disc'])
        if actions is None:
            actions = rollout.candidates(list(cards), copy.deepcopy(state), base, choices)
        else:
            # An explicit action is a normal (kind, indices, evaluation) move.
            actions = [(kind, list(indices), choices[0]) for kind, indices in actions]
        hands = []
        original = rollout.proposals

        def spy(hand, owned):
            hands.append(tuple(hand))
            yield from original(hand, owned)

        with mock.patch.object(rollout, 'proposals', spy):
            result = rollout.search(list(cards), copy.deepcopy(state), need, base,
                                    actions, stats)
        return result, hands, dict(stats)

    def _plan(self, cards, state, need):
        """Call the real planner.plan entry and record proposal hands."""
        stats = Counter()
        hands = []
        original = rollout.proposals

        def spy(hand, owned):
            hands.append(tuple(hand))
            yield from original(hand, owned)

        with mock.patch.object(rollout, 'proposals', spy):
            result = planner.plan(list(cards), copy.deepcopy(state), need, stats)
        return result, hands, dict(stats)


class RolloutCopyTests(_CardEntryCase):
    # Two physical 8M copies are in this hand; both copies are in the pool's
    # removed set, so redraws can never create another 8M.
    CARDS = ['8M', '3M', '5M', '3F', '8M', 'JF', '2F', 'KF']
    STATE = dict(knowers=[], levels={}, plays=3, disc=2, seen=[],
                 cur_round='6/14', money=20, moon_feather=True)
    NEED = 3000

    def test_one_copy_discarded_keeps_the_other_copy(self):
        # Index 1 is one of the two 8M copies.  The old membership filter
        # removed both copies (7 cards left after drawing one replacement).
        result, hands, stats = self._search(self.CARDS, self.STATE, self.NEED,
                                            [('discard', [1])])
        self.assertEqual(len(hands[0]), 8)
        self.assertEqual(hands[0].count('8M'), 1)
        self.assertEqual(stats['samples'], 64)

    def test_both_copies_discarded_removes_both_copies(self):
        result, hands, stats = self._search(self.CARDS, self.STATE, self.NEED,
                                            [('discard', [5, 1])])
        self.assertEqual(len(hands[0]), 8)
        self.assertEqual(hands[0].count('8M'), 0)

    def test_both_copies_kept_when_other_cards_are_discarded(self):
        result, hands, stats = self._search(self.CARDS, self.STATE, self.NEED,
                                            [('discard', [3, 2])])
        self.assertEqual(len(hands[0]), 8)
        self.assertEqual(hands[0].count('8M'), 2)

    def test_real_search_observes_each_duplicate_outcome_with_full_hand(self):
        result, hands, stats = self._search(self.CARDS, self.STATE, self.NEED)
        self.assertTrue(all(len(hand) == 8 for hand in hands))
        self.assertEqual({hand.count('8M') for hand in hands}, {0, 1, 2})
        self.assertEqual(result[0:2], ('discard', [7, 4, 6, 8]))
        self.assertEqual(result[2]['分数'], 124)
        self.assertEqual(stats, {'searches': 1, 'samples': 64})

    # Here the follow-up discard keeps one 2F copy as a scoring card while a
    # second physical 2F copy sits in the same hand.
    KEEP_CARDS = ['5F', '9M', '2F', 'JM', '9F', '2F', '6F', 'QF']
    KEEP_STATE = dict(knowers=[], levels={}, plays=2, disc=2, seen=[],
                      cur_round='6/14', money=20, moon_feather=True)
    KEEP_NEED = 1500

    def test_keep_filter_discards_only_the_unprotected_duplicate_copy(self):
        result, hands, stats = self._search(self.KEEP_CARDS, self.KEEP_STATE,
                                            self.KEEP_NEED)
        # After the first turnover both copies are still present.  The next
        # turnover keeps only one copy; the spare copy is discardable and the
        # redraw restores the hand to eight cards.  Filtering by value kept
        # both copies and discarded a different card instead.
        self.assertEqual(hands[0].count('2F'), 2)
        self.assertEqual(len(hands[1]), 8)
        self.assertEqual(hands[1].count('2F'), 1)

    # Pure four-suit deck, eight distinct cards: every card in the draw pool
    # is also distinct, so no duplicate can appear during the search.  This
    # must behave exactly as the pre-fix baseline did.
    UNIQUE_CARDS = ['4F', 'QM', 'KM', '3F', '8F', '6F', 'TM', 'AF']
    UNIQUE_STATE = dict(knowers=[], levels={}, plays=2, disc=2, seen=[],
                        cur_round='6/14', money=20, moon_feather=False)
    UNIQUE_NEED = 1500

    # Trace recorded again when A-2-3-4-5 became a Straight.
    def test_unique_card_deck_trace_and_choice_match_pre_fix_golden(self):
        result, hands, stats = self._search(self.UNIQUE_CARDS, self.UNIQUE_STATE,
                                            self.UNIQUE_NEED)
        self.assertEqual(trace_digest(hands), 'c68c47dcee67e32f')
        self.assertEqual(result[0:2], ('discard', [2, 3, 7]))
        self.assertEqual(result[2]['分数'], 492)
        self.assertEqual(stats, {'searches': 1, 'samples': 256})
        self.assertTrue(all(len(set(hand)) == 8 for hand in hands))


class PlannerCopyTests(_CardEntryCase):
    CARDS = RolloutCopyTests.CARDS
    STATE = RolloutCopyTests.STATE
    NEED = RolloutCopyTests.NEED

    def test_plan_rollouts_respect_each_copy_of_a_double(self):
        result, hands, stats = self._plan(self.CARDS, self.STATE, self.NEED)
        # Both copies kept, exactly one removed, and both removed all occur.
        # The old membership filter jumped from two copies straight to zero
        # and also shrank the hand below eight cards.
        self.assertTrue(all(len(hand) == 8 for hand in hands))
        self.assertEqual({hand.count('8M') for hand in hands}, {0, 1, 2})
        # 3000 points are out of reach here (under 0.3% in 4000 samples), so the
        # choice is close to a tie; low-Ace Straights turned it.
        self.assertEqual(result[0:2], ('discard', [7, 4, 6, 8]))
        self.assertEqual(result[2]['分数'], 124)
        self.assertEqual(stats, {'searches': 1, 'samples': 64, 'thrift_searches': 1})

    # Pairs TF/TF, 9F/9F and 6F/6F are all present in this opening hand.
    KEEP_CARDS = ['6F', '9M', '2F', 'TF', 'TF', '6F', '9F', '9F']
    KEEP_STATE = dict(knowers=[], levels={}, plays=2, disc=2, seen=[],
                      cur_round='6/14', money=20, moon_feather=True)
    KEEP_NEED = 1500

    def test_plan_keep_filter_discards_only_the_unprotected_duplicate(self):
        result, hands, stats = self._plan(self.KEEP_CARDS, self.KEEP_STATE,
                                          self.KEEP_NEED)
        # Two 6F copies enter the turnover.  One is protected by the scoring
        # keep set, the other is correctly spent; the old value filter
        # protected both copies and kept eight cards only by discarding fewer
        # cards from the same hand.
        self.assertEqual(len(hands[1]), 8)
        self.assertEqual(hands[1].count('6F'), 2)
        self.assertEqual(len(hands[2]), 8)
        self.assertEqual(hands[2].count('6F'), 1)
        self.assertEqual(result[0:2], ('discard', [6, 3, 1]))
        self.assertEqual(result[2]['分数'], 642)
        self.assertEqual(stats, {'thrift_searches': 1, 'thrift_switches': 1})

    UNIQUE_CARDS = RolloutCopyTests.UNIQUE_CARDS
    UNIQUE_STATE = RolloutCopyTests.UNIQUE_STATE
    UNIQUE_NEED = RolloutCopyTests.UNIQUE_NEED

    # Trace recorded again when A-2-3-4-5 became a Straight.
    def test_plan_unique_card_deck_matches_pre_fix_golden(self):
        result, hands, stats = self._plan(self.UNIQUE_CARDS, self.UNIQUE_STATE,
                                          self.UNIQUE_NEED)
        self.assertEqual(trace_digest(hands), '773ca445e638fda7')
        self.assertEqual(result[0:2], ('play', [1, 4, 5, 6, 8]))
        self.assertEqual(result[2]['分数'], 492)
        self.assertEqual(stats, {'searches': 1, 'samples': 256,
                                 'thrift_searches': 1, 'thrift_switches': 1})
        self.assertTrue(all(len(set(hand)) == 8 for hand in hands))


class DeckTests(unittest.TestCase):
    def test_a_repeated_card_shows_the_two_suit_deck(self):
        pool = Counter(strategy.unseen(['8M', '8M', '3F'], {'seen': ['KF']}))
        self.assertEqual({c[1] for c in pool}, {'M', 'F'})
        self.assertEqual(sum(pool.values()), 52 - 4)
        self.assertEqual((pool['8M'], pool['8F'], pool['3F'], pool['KF']), (0, 2, 1, 1))

    def test_other_decks_keep_four_suits_and_single_cards(self):
        pool = strategy.unseen(['8M', '3F'], {'seen': ['KR'], 'no_face': True})
        self.assertEqual(len(pool), len(set(pool)))
        self.assertEqual(len(pool), 40 - 2)
        self.assertEqual({c[1] for c in pool}, set('MRSF'))

    def test_a_copied_card_never_leads_to_five_of_a_rank(self):
        cards = ['8M', '8M', '8R', '3F']
        ranks = Counter(c[0] for c in cards + strategy.unseen(cards, {}))
        self.assertEqual(ranks['8'], 4)


if __name__ == '__main__':
    unittest.main()
