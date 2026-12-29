"""Best play for the current hand with the knowers held. Extends score.py.

Knower effect ids (top-to-bottom order in state['knowers']):
  even4   偶合之冠: each scored even card (10,8,6,4,2) +4 可信度 (per-card, applied first)
  moon    金月之冠: each scored 月牙 +3 可信度 (per-card), then +10 可信度
  pair    默契之冠: 双发 +60 传闻, 可信度 x1.5
  kuxiu   苦修: 传闻 +blue (恐惧版 +50), 可信度 x mult
Seal 'joy' (取悦) on a card: that card scoring -> 可信度 x1.5 (applied per-card, after additions).

State I/O is explicit: load_state()/save_state() never use an implicit file.
"""

import copy
import json
import os
from collections import Counter
from itertools import combinations

from .score import BASE, RANKS, classify, parse


DEFAULT_STATE = dict(
    levels={},
    knowers=[],
    seals=[],
    last_discards=3,
    max_disc=3,
    max_plays=3,
    slots=6,
    targets={},
)


def load_state(path=None):
    """Return state defaults, optionally merging an explicitly supplied file.

    No file is consulted when ``path`` is None.  A missing path also starts a
    fresh state.  Files are read as JSON with optional UTF-8 BOM.
    """
    st = {}
    if path is not None:
        path = os.fspath(path)
        if os.path.exists(path):
            with open(path, encoding='utf-8-sig') as f:
                st = json.load(f)
    for k, v in DEFAULT_STATE.items():  # a first run that starts mid-match has no state file yet
        st.setdefault(k, copy.deepcopy(v))
    return st


def save_state(st, path):
    """Persist state to an explicit path using the upstream JSON formatting."""
    if path is None:
        raise ValueError('path is required to save state')
    with open(os.fspath(path), 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def val(c):
    return 11 if c[0] == 'A' else min(10, RANKS.index(c[0]) + 2)


# Chips that one level adds, used to read a hand's level back from its chips.
LEVEL_CHIPS = {'散证': 10, '族中秘闻': 40, '四家族': 40, '成对': 15, '双发': 20,
               '同族': 15, '连环': 30, '三方': 20, '三二互证': 25}
PAIR_HANDS = ('成对', '双发', '三方', '三二互证', '四家族')
suit_bonus = {'金月之冠': 'M', '霜雪之冠': 'S', '血蔷之冠': 'R', '长风之冠': 'F'}


# Rounding, pairs inside a Flush and the cards 笼络, 节律之冠, 公信之冠 and 稳定结构 follow
# SilverCityGambler v1.0.7 (https://github.com/1606835963aa/SilverCityGambler, AGPL-3.0).

def level_ups(name, levels):
    """How many Lagers raised this hand, read back from its chips."""
    return max(0, levels.get(name, BASE[name])[0] - BASE[name][0]) // LEVEL_CHIPS[name]


def level_sum(levels):
    """The levels of all hands together. A hand that was never raised is level 1.

    公信之冠 counts them all since SilverCityGambler v1.1.0, so it starts at +18, not +0.
    """
    return sum(1 + level_ups(hand, levels) for hand in BASE)


def has_pair(name, used):
    """A Flush can hold a pair too: 同盟 joins two suits, one deck has two suits only."""
    return name in PAIR_HANDS or max(Counter(c[0] for c in used).values(), default=0) > 1


GROWS = {'双射之冠': 'red', '饱和集': 'red', '孤行之冠': 'red', '节律之冠': 'blue', '笼络': 'blue'}


def growth(knower, name, used, unscored, alliance):
    """What a card in ``GROWS`` gains, and keeps, with this play."""
    if knower == '双射之冠':
        return 8 if has_pair(name, used) else 0
    if knower == '饱和集':
        return 4 if len(used) == 5 else 0
    if knower == '孤行之冠':
        return 4 * unscored
    if name not in ('连环', '族中秘闻'):
        return 0
    if knower == '节律之冠':
        return 15
    suits = Counter({'R': 'M', 'F': 'S'}.get(c[1], c[1]) if alliance else c[1] for c in used)
    return 50 if max(suits.values(), default=0) >= 3 else 0


def gains(knowers, result, played):
    """The growth of each held card after ``played`` cards were played."""
    used = result.get('计分牌', [])
    alliance = any(k.get('id') == 'alliance' for k in knowers)
    return tuple(growth(k['name'], result['牌型'], used, played - len(used), alliance)
                 if k.get('name') in GROWS else 0 for k in knowers)


def with_growth(knowers, amounts):
    """Copies of the held cards after they gained ``amounts``."""
    out = [dict(k) for k in knowers]
    for k, amount in zip(out, amounts):
        if amount:
            field = GROWS[k['name']]
            k[field] = k.get(field, 0) + amount
    return out


def evaluate(cards, st, joy=(), discards=4):
    # 强化评估（离线模拟 / 多步搜索）时启用模拟器校准过的卡牌与取整规则。
    offline = st.get("enhanced") or st.get("offline_eval", False)
    ks = [k['id'] for k in st['knowers']]
    if 'alliance' in ks:  # 同盟: 月牙=蔷薇, 雪花=羽毛 for suit checks
        name = classify([c[0] + {'R': 'M', 'F': 'S'}.get(c[1], c[1]) for c in cards])
    else:
        name = classify(cards)
    names = [k.get('name') for k in st['knowers']]
    if '跳跃' in names and name in ('三方', '双发', '成对', '散证', '同族') and len(cards) == 5:
        v = sorted(RANKS.index(c[0]) for c in cards)  # 跳跃: straight may skip one rank between cards
        low = sorted(-1 if r == 12 else r for r in v)  # A before 2
        if len(set(v)) == 5 and any(all(b - a <= 2 for a, b in zip(run, run[1:])) for run in (v, low)):
            name = '族中秘闻' if name == '同族' else '连环'
    blue, red = st['levels'].get(name, BASE[name])
    level = 1 + level_ups(name, st['levels'])
    cnt = Counter(c[0] for c in cards)
    if 'radiate' in ks:  # 辐射: every played card scores
        used = list(cards)
    elif name == '散证':
        used = [max(cards, key=lambda c: RANKS.index(c[0]))]
    elif name in ('四家族', '三方', '双发', '成对'):
        used = [c for c in cards if cnt[c[0]] > 1]
    else:
        used = list(cards)
    pair = has_pair(name, used)
    two_pair = sum(n > 1 for n in cnt.values()) > 1
    flush = name in ('同族', '族中秘闻')
    straight = name in ('连环', '族中秘闻')
    marks = st.get('marks') or {}
    for c in used:
        face = c[0] in 'JQK'
        even = c[0] in 'T8642'
        triggers = 1 + int('奇数至上' in names and c[0] in 'A9753') + int('偶数至上' in names and even) + int('安可' in names and face)
        for _ in range(triggers):
            blue += val(c)
            mark = marks.get(c)
            if mark:  # A Wax Seal was used on this card.
                blue += mark.get('blue', 0)
                red += mark.get('red', 0)
                red *= mark.get('mult', 1)
            # Per-card modifiers resolve in slot order. An earlier multiplier
            # must not double a later flat bonus.
            for effect in names:
                if effect == '储君之冠':
                    blue += 3
                    red += 2
                elif effect == '偶合之冠' and even:
                    red += 4
                elif effect == '奇巧之冠' and c[0] in 'A9753':
                    blue += 31
                elif effect == '首秀' and face:
                    red += 6
                elif effect == '上流阶层' and face:
                    blue += 30
                elif effect == '加冕' and c[0] in 'KQ':
                    red *= 2
                elif effect in suit_bonus and suit_bonus[effect] == c[1]:
                    red += 3
            if c in joy:
                red *= 1.5
    for k in st['knowers']:
        n = k.get('name', '')
        if n == '穷途之冠' and discards >= 2:
            red += 15
        if n == '节俭':
            blue += 25 * discards
        if n == '同谋':
            red += 3 * len(names)
        if n == '双子之冠' and pair:
            red += 8
        # 同盟同族也可能含对子（SilverCityGambler 与上游模拟器一致），只加一次。
        if n == '孪生之冠' and pair:
            blue += 50
        if n == '默契之冠' and two_pair:
            blue += 60
        if n == '二进之冠' and len(used) == 2:
            red += 15
        if n == '同乐之冠' and flush:
            red += 10
        if n == '镜中之冠' and two_pair:
            red += 10
        if n == '血亲之冠' and flush:
            blue += 60
        if n == '亲与爱' and flush:
            red *= 2
        if n == '顺与从' and straight:
            red *= 3
        if n == '流淌之冠' and straight:
            red += 12
        if n == '承继之冠' and straight:
            blue += 60
        if n == '最后一战' and st.get('last_play'):
            red *= 3
        if n == '众者之冠' and name in ('三方', '三二互证', '四家族'):
            red += 12
        if n == '三位之冠' and name in ('三方', '三二互证', '四家族'):
            blue += 80
        if n == '高等教育':
            blue += 15 * level
        if n == '公信之冠':
            red += 2 * level_sum(st['levels'])
        if n == '稳定结构' and len(cards) - len(used) == 2:
            red += 10
        if n == '弃子之冠':
            blue += 20 * (len(cards) - len(used))
        if n == '互斥集' and len(used) >= 2 and len(cnt) == len(cards):
            blue += 60
        if n in GROWS:
            amount = growth(n, name, used, len(cards) - len(used), 'alliance' in ks)
            if GROWS[n] == 'blue':
                blue += amount
            else:
                red += amount
        blue += k.get('blue', 0)
        red += k.get('red', 0)
        red *= k.get('mult', 1)
        red *= k.get('joy', 1)
    # Drop the fraction, but not a point lost to float noise (80 x 11.4 = 911.99...).
    score = int(round(blue * red, 8)) if offline else round(blue * red)
    return dict(牌型=name, 计分牌=used, 传闻=blue, 可信度=round(red, 2), 分数=score)


def solve(hand, st=None, joy=(), discards=4):
    st = st or load_state()
    cards = parse(hand) if isinstance(hand, str) else hand
    out = []
    for n in range(1, min(5, len(cards)) + 1):
        for ix in combinations(range(len(cards)), n):
            play = [cards[i] for i in ix]
            out.append(dict(位置=[i + 1 for i in ix], 出牌=play, **evaluate(play, st, joy, discards)))
    return sorted(out, key=lambda r: (-r['分数'], len(r['位置'])))
