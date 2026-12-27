"""Shop allowlist. Never click an unrecognised offer; seals are bought by ``seals``."""

import re

try:
    from . import advise, english_shop, name_check
    from .strategy import names
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    import english_shop  # type: ignore
    import name_check  # type: ignore
    from strategy import names  # type: ignore


WEIGHTS = {
    '二进之冠': 13, '双射之冠': 16, '同盟': 12, '苦修': 13, '节俭': 14, '加冕': 13, '饱和集': 10, '穷途之冠': 12,
    '辐射': 9, '同谋': 10, '上流阶层': 9, '孪生之冠': 11, '双子之冠': 8, '最后一战': 10,
    '安可': 7, '亲与爱': 9, '顺与从': 8, '跳跃': 7, '偶数至上': 6, '奇数至上': 6, '储君之冠': 8,
    '特权': 9, '首秀': 7, '默契之冠': 8, '血亲之冠': 7, '偶合之冠': 7, '金月之冠': 7, '霜雪之冠': 7, '长风之冠': 7, '血蔷之冠': 7,
}
# Bought on the English client only; the Chinese strategy stays as upstream tuned it.
ENGLISH_WEIGHTS = {
    **WEIGHTS,
    '孤行之冠': 12, '奇巧之冠': 10, '镜中之冠': 9, '弃子之冠': 9, '高等教育': 9, '挑剔': 9,
    '流淌之冠': 8, '同乐之冠': 8, '众者之冠': 8, '三位之冠': 7, '承继之冠': 7, '互斥集': 7,
    '笼络': 11, '稳定结构': 10, '节律之冠': 6, '公信之冠': 6,
}
LAGER = {
    '孤独拉格': ('散证', 10, 2), '完美拉格': ('族中秘闻', 40, 5), '四彩拉格': ('四家族', 40, 4),
    '琥珀拉格': ('成对', 15, 2), '双料拉格': ('双发', 20, 2), '同心拉格': ('同族', 15, 3),
    '五月拉格': ('连环', 30, 3), '三花拉格': ('三方', 20, 2), '烟熏拉格': ('三二互证', 25, 3),
}
KNOWN = set(WEIGHTS) | set(LAGER)
OFFER_BUTTONS = ((857, 476), (1397, 476), (857, 698), (1397, 698))


def offers(st, ls, slots=None):
    """Wanted offers, best first. ``slots`` replaces the number of free slots."""
    held = names(st)
    # Count every held card: unknown ones share one name, so ``held`` is too short.
    if slots is None:
        slots = st.get('slots', 6) - len(st['knowers'])
    rnd = int((st.get('cur_round') or '1/1').split('/')[0])
    rows = []
    english = english_shop.is_shop(ls)
    for x, y in OFFER_BUTTONS:
        if english:
            title, text = english_shop.offer(ls, x, y)
            n, edition = english_shop.card(title, text, LAGER)
            if n in LAGER:
                desc = '提升' + LAGER[n][0]  # The effect text was checked already.
            else:
                desc = {'fear': '恐惧:', 'cunning': '狡猾:', 'delight': '愉悦:', 'joy': '愉悦:', 'fated': '宿命:'}.get(edition, '')
                if english_shop.is_fated(text) and '宿命' not in desc:
                    desc += '宿命:'
            row = _rated(st, n, desc, x, y, held, slots, rnd, ENGLISH_WEIGHTS)
            if row:
                rows.append(row)
            continue
        title = [re.sub('[^一-鿿]', '', l['t']) for l in ls if abs(l['cx'] - (x - 211)) <= 55 and abs(l['cy'] - (y - 167)) <= 12]
        if len(title) != 1:
            continue
        desc = ''.join(l['t'].replace(' ', '') for l in ls if x - 294 < l['cx'] < x + 80 and y - 150 < l['cy'] < y - 42)
        # The name line alone is not trusted: the description read from the
        # same offer must confirm the card among confusable names.
        n, _why = name_check.shop_name(title[0], desc, KNOWN)
        row = _rated(st, n, desc, x, y, held, slots, rnd)
        if row:
            rows.append(row)
    return sorted(rows, key=lambda item: -item[0])


def _rated(st, n, desc, x, y, held, slots, rnd, weights=WEIGHTS):
    """Return the shop row of a recognised card, or ``None`` if it is not wanted."""
    if n in LAGER:
        hand, blue, red = LAGER[n]
        if '提升' not in desc or hand not in desc:
            return None
        # A permanent upgrade consumes no knower slot. Prioritize actual usage.
        uses = st.get('played', {}).get(hand, 0)
        w = 8 if hand in ('散证', '成对', '双发') else 6
        w += min(5, 2 * uses)
        if hand == '散证' and held & {'加冕', '上流阶层', '首秀'}:
            w += 2
        if hand == '成对' and '二进之冠' in held:
            w += 4
        if hand in ('成对', '双发') and held & {'双射之冠', '孪生之冠', '双子之冠', '默契之冠'}:
            w += 4
        if hand == '同族' and held & {'同盟', '亲与爱', '血亲之冠'}:
            w += 6
        if hand == '连环' and held & {'跳跃', '顺与从'}:
            w += 5
        rec = None
    elif n in weights and n not in held and slots > 0 and not (st.get('no_face') and n in ('加冕', '上流阶层', '首秀', '安可')):  # these need J/Q/K in the deck
        if n == '二进之冠' and '辐射' in held:
            return None
        if n in ('孤行之冠', '弃子之冠', '稳定结构') and '辐射' in held:
            return None  # Every card scores already.
        w = weights[n]
        rec = dict(id={'穷途之冠': 'qiongtu', '同盟': 'alliance', '辐射': 'radiate', '苦修': 'kuxiu'}.get(n, 'named'), name=n)
        if re.search('恐惧[：:]', desc):
            rec['blue'] = 50
            w += 5
        if re.search('狡猾[：:]', desc):
            rec['red'] = 10
            w += 3
        if re.search('[愉怵]悦[：:]', desc):
            rec['joy'] = 1.5
            w += 6
        if n == '孤行之冠':
            rec['red'] = rec.get('red', 0) + 5  # It starts with this much.
        if n == '笼络':
            rec['blue'] = rec.get('blue', 0) + 50  # It starts with this much.
        if n == '公信之冠':
            w += min(6, 2 * sum(advise.level_ups(hand, st.get('levels', {})) for hand in advise.BASE))
        if n in ('流淌之冠', '承继之冠', '节律之冠') and held & {'跳跃', '顺与从'}:
            w += 4
        if n == '同乐之冠' and held & {'同盟', '亲与爱', '血亲之冠'}:
            w += 4
        if '加冕' in held and n == '安可':
            w += 9
        if n == '苦修' and rnd > 8:
            w -= 6
        if n == '安可' and '上流阶层' in held:
            w += 5
        if n == '亲与爱' and '同盟' in held:
            w += 5
        if n in ('特权', '跳跃', '首秀', '同盟', '金月之冠', '长风之冠', '血蔷之冠', '霜雪之冠', '偶合之冠') and '双射之冠' in held:
            w -= 3
        if slots <= 2 and w < 11:
            w -= 4
        if '宿命' in desc:
            rec['fate'] = True  # It can never be sold again.
            if w < 10:
                w -= 3
    else:
        return None
    if w >= 8:
        return w, n, x, y, rec
    return None


def next_goal(st):
    """Use only previously verified targets for the same campaign length."""
    try:
        index, total = map(int, st["cur_round"].split("/"))
        history = st["targets"]
        goals = history.get(total, history.get(str(total), {}))
        goal = int(goals.get(index+1, goals.get(str(index+1), 0)))
        current = int(goals.get(index, goals.get(str(index), 0)))
        if 0 < index < total and current > 0 and goal > 0:
            return current, goal
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def select_lagers(st, rows):
    """Prefer upgrades to the two most frequently played hand types.

    The two top hand types are the main build; when fewer than two have been
    played at least twice, fall back to the common pair hands (成对 / 双发).
    Lager offers outside that set are dropped from this shop pass.
    """
    played = st.get('played', {})
    top = sorted(played, key=played.get, reverse=True)[:2]
    main = {name for name in top if played[name] >= 2}
    if len(main) < 2:
        main.update(('成对', '双发'))
    selected = [row for row in rows if row[1] not in LAGER or LAGER[row[1]][0] in main]
    goal = next_goal(st)
    if goal and goal[1] > goal[0]:
        # Prioritize permanent upgrades on the player's frequent hands before a harder round.
        pressure = min(8, round(6 * (goal[1] / goal[0] - 1)))
        def priority(row):
            if row[1] in LAGER:
                hand = LAGER[row[1]][0]
                return row[0] + pressure * min(1., played.get(hand, 0) / 2)
            return row[0]
        selected.sort(key=priority, reverse=True)
    return selected
