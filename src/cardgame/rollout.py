"""Shared deterministic multi-play search, independent of simulator and GUI.

Ported from silverpalace-auto's ``rollout.py`` (v1.0.14, MIT).  The search
compares the normal route choice with a few representative alternatives on
paired sampled draws from the unseen deck.  Only plays that are allowed right
now are considered: the base plan, the best scoring hand, a different
high-scoring hand, and discard choices that keep a promising core.
"""
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
import random

from . import advise, strategy


def order(card):
    return -advise.RANKS.index(card[0]), card[1]


def without(hand, picked):
    """Remove one copy per picked card; a deck can hold two equal cards."""
    left = list(hand)
    for card in picked:
        left.remove(card)
    return left


def groups(hand, alliance):
    suits = defaultdict(list)
    ranks = defaultdict(list)
    for c in hand:
        ranks[c[0]].append(c)
        key = ('M' if c[1] in 'MR' else 'S') if alliance else c[1]
        suits[key].append(c)
    return ranks, suits


def proposals(hand, owned):
    """Cheap follow-up policy. Score representative hands with the real evaluator."""
    ranks, suits = groups(hand, '同盟' in owned)
    yield hand[:1]
    yield hand[:5]
    pairs = []
    for group in ranks.values():
        if len(group) >= 2:
            pairs.append(group)
            yield tuple(group[:2])
            if len(group) > 2:
                yield tuple(group)
    for a, b in combinations(pairs, 2):
        yield tuple(a[:2] + b[:2])
        if len(a) >= 3:
            yield tuple(a[:3] + b[:2])
        if len(b) >= 3:
            yield tuple(a[:2] + b[:3])
    for group in suits.values():
        if len(group) >= 5:
            yield tuple(group[:5])
    high = [v[0] for v in ranks.values()]
    for start in range(len(high) - 4):
        run = high[start:start + 5]
        if advise.RANKS.index(run[0][0]) - advise.RANKS.index(run[-1][0]) <= (8 if '跳跃' in owned else 4):
            yield tuple(run)
    # The hand runs from high to low, so an A before 2 joins the last four ranks.
    if 'A' in ranks and len(high) >= 5:
        low = [-1] + [advise.RANKS.index(c[0]) for c in reversed(high[-4:])]
        if all(b - a <= (2 if '跳跃' in owned else 1) for a, b in zip(low, low[1:])):
            yield (ranks['A'][0], *high[-4:])


def add_up(grown, boost):
    return tuple(a + b for a, b in zip(grown, boost))


def candidates(cards, st, base, choices):
    """Return legal actions worth simulating, always starting with ``base``."""
    actions = [base]
    keys = {(base[0], tuple(sorted(base[1])))}

    def add(kind, indices, result):
        key = kind, tuple(sorted(indices))
        if indices and key not in keys:
            keys.add(key)
            actions.append((kind, list(indices), result))

    best = choices[0]
    if st['plays'] > 1:
        add('play', best['位置'], best)
        alt = next((x for x in choices if x['计分牌'] != best['计分牌']
                    and x['分数'] >= .75 * best['分数']), None)
        if alt:
            add('play', alt['位置'], alt)
    if st['disc']:
        def keep(group):
            saved, drop = list(group), []
            for i, card in enumerate(cards, 1):
                if card in saved:
                    saved.remove(card)
                else:
                    drop.append(i)
            add('discard', drop[::-1][:5], best)
        keep(best['计分牌'])
        ranks, suits = groups(cards, '同盟' in strategy.names(st))
        keep([c for v in ranks.values() if len(v) >= 2 for c in v])
        for suit in suits.values():
            if len(suit) >= 3:
                keep(suit)
        keep([])
    return actions


def kicker_moves(cards, st, choices, base):
    """Score the proposed discard as a play and consider tied kicker sets."""
    # With two redraws left, spending a play for turnover is rarely urgent.
    if st['plays'] < 2 or st['disc'] > 1 or '辐射' in strategy.names(st):
        return []
    best = choices[0]
    if best['牌型'] not in strategy.PAIR or len(best['计分牌']) >= 5:
        return []
    result = []
    if base[0] == 'discard':
        drop = sorted(base[1])
        same = next((c for c in choices if c['位置'] == drop), None)
        if same and same['分数'] == best['分数'] and same['牌型'] == best['牌型']:
            result.append(same)

    # Compare equal scores separately by draw count. Keep duplicate ranks,
    # four-card runs and long suits rather than always shedding low cards.
    def potential(move):
        left = [c for i, c in enumerate(cards, 1) if i not in move['位置']]
        ranks, suits = groups(left, '同盟' in owned)
        run = max(sum(r in ranks for r in window) for window in strategy.RUNS)
        suit = max(map(len, suits.values()), default=0)
        pairs = sum(len(group) - 1 for group in ranks.values())
        return (int(run >= 4) + int(suit >= 4), pairs, max(run, suit), sum(map(advise.val, left)))

    owned = strategy.names(st)
    by_size = defaultdict(list)
    for c in choices:
        if c['分数'] < best['分数']:
            break
        if c['牌型'] == best['牌型'] and len(c['位置']) > len(c['计分牌']):
            by_size[len(c['位置'])].append(c)
    for group in by_size.values():
        result.append(max(group, key=potential))
    return result


def search(cards, st, need, base, actions, stats):
    owned = strategy.names(st)
    pool = strategy.unseen(cards, st)
    rng = random.Random('|'.join(cards) + f"/{need}/{st['disc']}/{st['plays']}")
    if len(pool) < 5 * (st['plays'] + st['disc'] - 1):
        return base

    @lru_cache(None)
    def state(last, grown):
        return dict(st, knowers=advise.with_growth(st['knowers'], grown), last_play=last)

    @lru_cache(16384)
    def score(combo, last, disc, grown):
        b = advise.evaluate(combo, state(last, grown), discards=disc)
        return b['分数'], tuple(b['计分牌']), advise.gains(st['knowers'], b, len(combo))

    def rollout(action, deck):
        kind, idx, b = action
        hand = tuple(cards)
        picked = tuple(cards[i - 1] for i in idx)
        plays, disc, left = st['plays'], st['disc'], need
        grown, offset = (0,) * len(st['knowers']), 0
        points, boost = b['分数'], advise.gains(st['knowers'], b, len(idx))
        while True:
            if kind == 'play':
                left -= points
                plays -= 1
                grown = add_up(grown, boost)
                if left <= 0 or not plays:
                    return int(left <= 0)
            else:
                disc -= 1
            end = offset + len(picked)
            hand = tuple(sorted(without(hand, picked) + deck[offset:end], key=order))
            offset = end
            (points, used, boost), combo = max(
                ((score(x, plays == 1, disc, grown), x) for x in proposals(hand, owned)),
                key=lambda item: item[0][0])
            if points >= left:
                return 1
            if disc and (plays == 1 or points * plays < left * .85):
                kind = 'discard'
                _, suits = groups(hand, '同盟' in owned)
                suit = max(suits.values(), key=len)
                keep = suit if len(suit) == 4 and len(used) < 4 else used
                picked = tuple(reversed(without(hand, keep)))[:5]
            else:
                kind, picked = 'play', combo  # non-scoring cards leave too

    wins = [0] * len(actions)
    n = 0
    for limit in (64, 128, 256):
        while n < limit:
            deck = rng.sample(pool, len(pool))
            for i, a in enumerate(actions):
                wins[i] += rollout(a, deck)
            n += 1
        top = max(range(len(actions)), key=wins.__getitem__)
        gap = wins[top] - wins[0]
        if not gap or gap >= .20 * n or gap < .04 * n:
            break
    stats['searches'] += 1
    stats['samples'] += n
    if gap >= .10 * n:
        stats['switches'] += 1
        return actions[top]
    return base


def preserves_flush_draw(cards, st, base):
    # The fallback policy values pairs highly and can spend the last
    # discard breaking a four-card flush draw the original policy kept.
    if st['disc'] != 1 or base[0] != 'discard':
        return False
    kept = [c for i, c in enumerate(cards, 1) if i not in base[1]]
    _, suits = groups(kept, '同盟' in strategy.names(st))
    return any(len(group) >= 4 for group in suits.values())


def plan(cards, st, need, stats, *, kickers=False):
    """Return ``strategy.plan``'s choice unless sampled rollouts clearly prefer another."""
    base = strategy.plan(cards, st, need)
    kind, _, b = base
    plays, disc = st['plays'], st['disc']
    if (kind == 'play' and b['分数'] >= need) or (plays == 1 and not disc):
        return base
    # Representative follow-ups omit kicker variants. Their scores are
    # unreliable when every card counts. Protect strong penultimate plays.
    if '辐射' in strategy.names(st) or preserves_flush_draw(cards, st, base):
        return base
    if plays == 2 and kind == 'play' and b['分数'] * plays >= need * .85:
        return base
    if plays > 3 or (plays > 1 and b['分数'] * plays >= need * (.95 if plays == 3 else 1.2)):
        return base
    choices = advise.solve(cards, st, discards=disc)
    if plays == 2 and strategy.two_play_finish(choices, st, need, b):
        return base
    actions = candidates(cards, st, base, choices)
    if kickers:
        keys = {(kind, tuple(sorted(idx))) for kind, idx, _ in actions}
        for move in kicker_moves(cards, st, choices, base):
            key = 'play', tuple(move['位置'])
            if key not in keys:
                actions.append(('play', move['位置'], move))
                keys.add(key)
    if len(actions) < 2:
        return base
    return search(cards, st, need, base, actions, stats)
