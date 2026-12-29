"""SilverPalace recording-based hand solver.

Ported from silverpalace-auto (MIT).  The solver is pure Python and uses no
screen-capture or desktop input APIs.
"""

from collections import Counter
from itertools import combinations, permutations


# Level 1. Two pair is inferred from lv2 minus upgrade. Names follow the recording.
BASE = dict(zip(
    "族中秘闻 四家族 三二互证 同族 连环 三方 双发 成对 散证".split(),
    [(100, 10), (80, 8), (60, 6), (50, 6), (40, 4), (40, 3), (40, 2), (30, 2), (10, 1)],
))
RANKS = "23456789TJQKA"


def parse(hand):
    cards = hand.upper().replace('10', 'T').split()
    if not 1 <= len(cards) <= 12 or any(len(c) != 2 or c[0] not in RANKS or c[1] not in 'MRSF' for c in cards):
        raise ValueError("例 AM AR KM KR 10M 9R 8M 7R，M月 R玫瑰 S雪 F绿")
    return cards


def classify(cards):
    counts = Counter(c[0] for c in cards)
    v = [RANKS.index(c[0]) for c in cards]
    flush = len(cards) == 5 and len({c[1] for c in cards}) == 1
    straight = len(cards) == 5 and len(counts) == 5 and (
        max(v) - min(v) == 4 or set(v) == {0, 1, 2, 3, 12})  # A also goes before 2, still worth 11
    kind = sorted(counts.values(), reverse=True)
    if straight and flush:
        return '族中秘闻'
    if kind[0] == 4:
        return '四家族'
    if kind == [3, 2]:
        return '三二互证'
    if flush:
        return '同族'
    if straight:
        return '连环'
    if kind[0] == 3:
        return '三方'
    if kind[:2] == [2, 2]:
        return '双发'
    if kind[0] == 2:
        return '成对'
    if kind[0] == 5:
        raise ValueError('五张相同点数未验证')
    return '散证'


def evaluate(cards, crowns=(), base=None):
    name = classify(cards)
    blue, red = (base or {}).get(name, BASE[name])
    ranks = Counter(c[0] for c in cards)
    if name == '散证':
        used = [max(cards, key=lambda c: RANKS.index(c[0]))]
    elif name in ('四家族', '三方', '双发', '成对'):
        used = [c for c in cards if ranks[c[0]] > 1]
    else:
        used = cards
    blue += sum(min(10, RANKS.index(c[0]) + 2) if c[0] != 'A' else 11 for c in used)
    if 'moon' in crowns:
        red += 3 * sum(c[1] == 'M' for c in used)
    for crown in crowns:
        if crown == 'moon':
            red += 10
        elif crown == 'pair':
            if name == '双发':
                blue += 60
            red *= 1.5
        else:
            raise ValueError(crown)
    return dict(牌型=name, 计分牌=list(used), 传闻=blue, 可信度=red, 分数=blue * red)


def solve(hand, crowns=(), base=None, reorder=True):
    cards = parse(hand)
    opts = list(permutations(crowns)) if reorder else [crowns]
    out = []
    for size in range(1, min(5, len(cards)) + 1):
        for ix in combinations(range(len(cards)), size):
            play = [cards[i] for i in ix]
            for order in opts:
                result = evaluate(play, order, base)
                out.append(dict(位置=[i + 1 for i in ix], 出牌=play, 从上到下=list(order), **result))
    return sorted(out, key=lambda r: (-r['分数'], len(r['位置'])))


def test():
    lv = {'双发': (60, 4)}
    for hand, order, expected in [
        ('AM KM QM JM 9M', (), 600),
        ('AR KR QR JR 10R', (), 1510),
        ('AM AR KM KR', ('pair', 'moon'), 4050),
        ('AM AR KM KR', ('moon', 'pair'), 4860),
        ('10M 3M JR KS 8S', ('moon', 'pair'), 330),
        ('JF 10F 9F 8R 7M', ('moon', 'pair'), 2142),
    ]:
        result = evaluate(parse(hand), order, lv)
        assert result['分数'] == expected, (hand, result)
    best = solve('AM KM QM JM 10M 9M 8M 7M')[0]
    assert best['分数'] == 1510
    print('OK: 6 recorded hands + best-hand search')
