"""Route choice and draw evaluation. No GUI or persistent writes."""

import random
from collections import Counter
from functools import lru_cache
from itertools import combinations

from . import advise


# Every five ranks that make a Straight; A goes before 2 or after K.
RUNS = ('A2345', *(advise.RANKS[i:i + 5] for i in range(9)))
PAIR = {'成对', '双发', '三方', '三二互证', '四家族'}


def names(st):
    return {k['name'] for k in st['knowers']}


def two_play_finish(choices, st, need, preferred):
    """Find a finish with cards already in hand. Ignore all future draws."""
    cache = {}

    def followups(first):
        bonus = advise.gains(st['knowers'], first, len(first['位置']))
        if bonus not in cache:
            if not any(bonus) and '最后一战' not in names(st):
                cache[bonus] = [(x['分数'], set(x['位置'])) for x in choices]
            else:
                final = dict(st, knowers=advise.with_growth(st['knowers'], bonus), plays=1, last_play=True)
                scores = [(advise.evaluate(x['出牌'], final, discards=st['disc'])['分数'],
                           set(x['位置'])) for x in choices]
                cache[bonus] = sorted(scores, key=lambda pair: -pair[0])
        return cache[bonus]

    for first in [preferred, *choices]:
        for score, positions in followups(first):
            if first['分数'] + score < need:
                break
            if positions.isdisjoint(first['位置']):
                return first
    return None


def plan(cards, st, need):
    disc = st['disc']
    plays = st['plays']
    owned = names(st)
    choices = advise.solve(cards, st, discards=disc)
    best = choices[0]
    goal = need / max(plays, 1)
    if '双射之冠' in owned:
        pair = next((b for b in choices if advise.has_pair(b['牌型'], b['计分牌'])), None)
        if pair and (pair['分数'] >= need or
                     (plays > 1 and best['分数'] < need and pair['分数'] >= best['分数'] * .86)):
            best = pair
    direct = ('play', best['位置'], best)
    score = best['分数']
    if score >= need:
        return direct
    # Never waste the scoring hands required to reach the target.
    if disc and (plays == 1 or score < goal * .85 or (disc >= 3 and score < goal and score < 1000)):
        if plays > 1 and best['牌型'] in {'三二互证', '四家族', '族中秘闻'}:
            return direct
        if disc == 2 and '穷途之冠' in owned and plays > 1 and score >= goal * .55:
            return direct
        drop = draw(cards, st, need if plays == 1 else goal, score)
        if drop:
            return ('discard', drop, best)
    if plays > 1:
        # Same score and same scoring cards only. Never convert a strong pair into a weaker hand.
        def potential(b):
            left = [c for i, c in enumerate(cards, 1) if i not in b['位置']]
            pairs = sum(n * (n - 1) // 2 for n in Counter(c[0] for c in left).values())
            high = sum(c[0] in 'KQ' for c in left) if '加冕' in owned else 0
            return 4 * pairs + 3 * high + len(b['位置'])

        best = max((b for b in choices if b['分数'] == score and b['牌型'] == best['牌型'] and b['计分牌'] == best['计分牌']), key=potential)
    if (st.get('enhanced') or st.get('offline_eval')) and plays == 2 and disc == 0:
        # Keep the normal tie-breaker if it already leaves a winning follow-up.
        best = two_play_finish(choices, st, need, best) or best
    return 'play', best['位置'], best


def unseen(cards, st):
    """The cards that can still be drawn.

    One opponent's deck has only Moons and Feathers, with two copies of each
    card.  A repeated card and no other suit among the known cards shows it.
    """
    known = Counter(cards) + Counter(st.get('seen', []))
    two_suits = max(known.values(), default=0) > 1 and not any(c[1] in 'RS' for c in known)
    # A copied card must not lead to five of a rank: that hand has no known score.
    room = {r: 4 - sum(c[0] == r for c in cards) for r in advise.RANKS}
    pool = []
    for r in advise.RANKS:
        if st.get('no_face') and r in 'JQK':
            continue
        fresh = [r + s for s in ('MF' if two_suits else 'MRSF')
                 for _ in range((2 if two_suits else 1) - known[r + s])]
        pool += fresh[:max(0, room[r])]
    return pool


def draw(cards, st, goal, score):
    remaining = unseen(cards, st)
    if len(remaining) < 5:
        return []
    owned = names(st)
    counts = Counter(c[0] for c in cards)
    candidates = set()

    def keep(yes):
        drop = tuple(sorted((i for i, c in enumerate(cards) if not yes(i, c)), key=lambda i: advise.val(cards[i]))[:5])
        if drop:
            candidates.add(drop)

    keep(lambda i, c: counts[c[0]] >= 2 or ('加冕' in owned and c[0] in 'KQ'))
    keep(lambda i, c: False)
    for suit in (['MR', 'SF'] if '同盟' in owned else 'MRSF'):
        if sum(c[1] in suit for c in cards) >= 3:
            keep(lambda i, c: c[1] in suit)
    for runs in RUNS:
        if len(set(c[0] for c in cards) & set(runs)) >= 4:
            keep(lambda i, c: c[0] in runs and c[0] not in [p[0] for p in cards[:i]])
    # Preserve a made scoring core while replacing only the kickers.
    # Especially important for 3 of a kind with another pair already in hand.
    if st['plays'] == 1 and st['disc'] == 1:
        for rank, count in counts.items():
            if count == 3:
                keep(lambda i, c: c[0] == rank)
    rng = random.Random(''.join(cards) + str(st['disc']))
    samples = [rng.sample(remaining, 5) for _ in range(16)]
    # Scope the cache to a decision: the score depends on the exact state
    # and left-to-right order. No approximation of the scores below the cap.
    @lru_cache(maxsize=32768)
    def value(combo):
        return advise.evaluate(combo, st, discards=st['disc'] - 1)['分数']

    def capped(hand):
        maximum = 0
        for size in range(min(5, len(hand)), 0, -1):
            for combo in combinations(hand, size):
                maximum = max(maximum, value(combo))
                if maximum >= goal:
                    return goal
        return maximum

    top = (-1, -1)
    result = []
    for drop in sorted(candidates):
        left = [c for i, c in enumerate(cards) if i not in drop]
        vals = [capped(left + s[:len(drop)]) for s in samples]
        metric = (sum(v >= goal for v in vals), sum(min(goal, v) for v in vals) / len(vals))
        if metric > top:
            top = metric
            result = [i + 1 for i in drop]
    return result if st['plays'] == 1 or top[1] > score * 1.06 else []
