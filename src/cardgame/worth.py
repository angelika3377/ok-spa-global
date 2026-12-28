"""Is an offered Informant worth selling a held one for?

The comparison follows Silver Palace Bureau by Murasaki
(https://github.com/MurasakiYou/silver-palace-bureau, MIT, see third_party):
the best play of the same sampled hands is scored with either set of cards, and
the gain in log score must pay for the price, the savings and a safety margin.
"""
from __future__ import annotations

import math
import random

try:
    from . import advise, market, rollout, seals, strategy
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    import market  # type: ignore
    import rollout  # type: ignore
    import seals  # type: ignore
    import strategy  # type: ignore

SAMPLES, HAND, EXTRA = 24, 8, 3
SELL_MARGIN = 0.12
# Worth more than one hand shows: they grow with every play or round.
GROWTH = {"双射之冠": .3, "饱和集": .3, "苦修": .3, "孤行之冠": .15, "笼络": .15, "节律之冠": .1}
LAST_PLAY = .35  # x3 on one play of three.
# Cards the score rules calculate. All others are never sold: their worth is not known.
RATED = set(market.ENGLISH_WEIGHTS) - {"挑剔"}


def _hands(st):
    pool = strategy.unseen([], dict(no_face=st.get("no_face")))
    rng = random.Random(f"{st.get('cur_round')}/worth")
    return [rng.sample(pool, min(len(pool), HAND + EXTRA + 1)) for _ in range(SAMPLES)]


def strength(st, knowers, hands):
    """Average log score of the best play with these Informants."""
    live = dict(st, knowers=knowers, enhanced=True, last_play=False)
    held = strategy.names(live)
    size = HAND + EXTRA + ("特权" in held)
    total = 0.0
    for hand in hands:
        cards = tuple(sorted(hand[:size], key=rollout.order))
        total += math.log(max(1, *(advise.evaluate(play, live, discards=2)["分数"]
                                   for play in rollout.proposals(cards, held))))
    return total / len(hands)


def _future(name, left):
    if name == "最后一战":
        return LAST_PLAY
    return GROWTH.get(name, 0) * max(0, min(1, left / 10))


def best_swap(st, offers, money):
    """``(gain, held index, offer)`` of the best replacement, or ``None``.

    ``offers`` holds ``(name, record, price, ...)``.  The price must be payable
    before anything is sold, so a sale never leaves an empty slot for lack of money.
    """
    knowers = st["knowers"]
    try:
        round_no, total = map(int, st["cur_round"].split("/"))
    except (KeyError, ValueError, AttributeError):
        return None
    left = total - round_no
    sellable = [i for i, k in enumerate(knowers) if k.get("name") in RATED and not k.get("fate")]
    offers = [offer for offer in offers if offer[0] in RATED and offer[2] <= money]
    if left < 1 or not sellable or not offers:
        return None
    hands = _hands(st)
    base = strength(st, knowers, hands)
    best = None
    for offer in offers:
        name, rec, cost = offer[:3]
        bar = seals.price_bar(st, cost, money) + SELL_MARGIN
        for i in sellable:
            old = knowers[i]["name"]
            # The new card lies at the end, as the game puts it.
            new = [*knowers[:i], *knowers[i + 1:], rec]
            gain = strength(st, new, hands) - base + _future(name, left) - _future(old, left) - bar
            if gain > 0 and (best is None or gain > best[0]):
                best = gain, i, offer
    return best
