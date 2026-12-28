"""Buy and use Wax Seals on the English client.

Which seals are worth their price, when they are used and where the slots, the
Use pill and the confirm button are follow Silver Palace Bureau by Murasaki
(https://github.com/MurasakiYou/silver-palace-bureau, MIT, see third_party).
The effect texts were read from screenshots of the live English client.

Only seals whose result the score rules know are bought.  Nothing is confirmed
unless the seal's name, the chosen cards and the button were all read.
"""
from __future__ import annotations

import re

try:
    from . import advise, english_shop, owned
    from .errors import CardGameExit, _Stop
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    import english_shop  # type: ignore
    import owned  # type: ignore
    from errors import CardGameExit, _Stop  # type: ignore

LEAK = "Data Leak"
# Title: (effect text, cards, what each card gains when it scores, worth).
SEALS = {
    LEAK: (r"^double your insider info to a maximum of 20\b", 0, {}, 0.30),
    "Ascension": (r"\bseize insignia to 2\b.*\+30 chips", 2, {"blue": 30}, 0.12),
    "Empowerment": (r"\bbellow insignia to 2\b.*\+4 integrity", 2, {"red": 4}, 0.12),
    "Offering": (r"\bsacrifice insignia to 1 card\b.*\b2x integrity", 1, {"mult": 2}, 0.14),
    "Deterrence": (r"^apply fear to 1 card\b.*\+50 chips", 1, {"blue": 50}, 0.10),
    "Affectation": (r"^apply cunning to 1 card\b.*\+10 integrity", 1, {"red": 10}, 0.16),
    "Ingratiation": (r"^apply delight to 1 card\b.*\b1\.5x integrity", 1, {"mult": 1.5}, 0.22),
}
MAX_FAILS = 3
SAVE_FROM_ROUND, SAVE_FLOOR = 3, 10
INTEREST_CAP = 25
_LEAK_MIN, _LEAK_RICH = 8, 50
_COUNT = re.compile(r"Wax\s*Seals?\W*(\d)\s*[/／]\s*(\d)", re.I)
_SLOT_UP, _SLOT_STEP, _SLOT_X = 70, 80, 1608
_TOOLTIP_X = (1200, 1850)
CONFIRM = (1210, 989)
_TABLE_EMPTY = (360, 624)
_NEVER = re.compile(r"purchase|replenish|vitality|free time|refill|top.?up", re.I)


def _plain(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


_TITLES = {_plain(name): name for name in SEALS}


def name(title, text):
    """The seal of an offer when both its title and its effect fit, else ``None``."""
    found = _TITLES.get(_plain(title))
    effect = re.sub(r"\s+", " ", english_shop.spaced(text).lower().replace("×", "x"))
    return found if found and re.search(SEALS[found][0], effect) else None


def count(lines):
    """``(held, slots, label y)``, or ``None`` when the counter was not read."""
    for line in lines:
        match = _COUNT.fullmatch(str(line.get("t", "")).strip())
        if match and int(match[1]) <= int(match[2]):
            return int(match[1]), int(match[2]), line["cy"]
    return None


def spots(held, label_y):
    first = _SLOT_X - _SLOT_STEP * (held - 1) / 2
    return [(round(first + _SLOT_STEP * i), round(label_y - _SLOT_UP)) for i in range(held)]


def price_bar(st, cost, money):
    """The worth a purchase needs: its price, and more when it eats the savings."""
    round_no = int((st.get("cur_round") or "1/1").split("/")[0])
    after = money - cost
    per_coin = 0.004 if after >= INTEREST_CAP else 0.012  # Idle money costs little.
    saving = 0.02 * max(0, SAVE_FLOOR - after) if round_no >= SAVE_FROM_ROUND else 0
    return 0.05 + per_coin * cost + saving


def wanted(st, seal, cost, money):
    after = money - cost
    if after < 0:
        return False
    if seal == LEAK:  # It pays back at most 20 and never more than is left.
        return _LEAK_MIN <= after and money < _LEAK_RICH
    return SEALS[seal][3] > price_bar(st, cost, money)


def usable(r):
    return r.use_seals and r._english and r.st.get("seal_fails", 0) < MAX_FAILS


def _cancel(lines):
    return next((line for line in lines if _plain(line.get("t", "")) == "cancel"), None)


def choosing(lines):
    """Is the game asking which cards a seal is for?"""
    return _cancel(lines) is not None and count(lines) is not None


def _use_pill(lines, spot):
    """Centre of the Use pill, below the Sell pill, or ``None``."""
    x, y = spot
    near = [line for line in lines if abs(line["cx"] - x) < 140]
    for line in near:
        if _plain(line["t"]) == "use" and 85 < line["cy"] - y < 170:
            return line["cx"], line["cy"]
    for line in near:  # Use always stands one pill below Sell.
        if re.fullmatch(r"\d*sell", _plain(line["t"])) and 40 < line["cy"] - y < 90:
            return line["cx"], line["cy"] + 55
    return None


def _open(r, spot):
    """Click a held seal; ``(its title or None, OCR lines)``."""
    r._click(*spot, 0.4)
    lines = []
    for _ in range(4):
        lines = r._look()
        titles = {
            _TITLES[_plain(line["t"])] for line in lines
            if _plain(line["t"]) in _TITLES and line.get("x", 0) >= _TOOLTIP_X[0]
            and line["cx"] <= _TOOLTIP_X[1] and abs(line["cy"] - spot[1]) < 220
        }
        if len(titles) == 1:
            return titles.pop(), lines
        r._sleep(0.2)
    return None, lines


def _fewer(r, held, timeout=8.0):
    """Wait until two looks in a row show one seal less and nothing to choose."""
    deadline = r.session.now() + timeout
    seen = 0
    while r.session.now() < deadline:
        r._sleep(0.25)
        lines = r._look()
        now = count(lines)
        seen = seen + 1 if now and now[0] == held - 1 and not _cancel(lines) else 0
        if seen >= 2:
            return True
    return False


def _failed(r, why):
    st = r.st
    st["seal_fails"] = st.get("seal_fails", 0) + 1
    st["seal_skip"] = st.get("cur_round") or "?"
    r._save_state()
    r._log("火漆印章未使用", why)
    r._save_debug(r._last_frame, "wax_seal")


def leave(r):
    """Press Cancel on the card choice; stop if the page does not close."""
    for _ in range(2):
        cancel = _cancel(r._look())
        if not cancel:
            return
        r._click(cancel["cx"], cancel["cy"], 0.5)
        deadline = r.session.now() + 2.5
        while r.session.now() < deadline:
            if not _cancel(r._look()):
                return
            r._sleep(0.25)
    raise CardGameExit("火漆印章选牌界面无法取消")


def use_leak(r):
    """Use a held Data Leak in the shop. ``True`` when the seal is gone."""
    held = count(r._look())
    if not held or not held[0]:
        return False
    for spot in spots(held[0], held[2]):
        title, lines = _open(r, spot)
        pill = _use_pill(lines, spot) if title == LEAK else None
        if not pill:
            r._click(*owned.EMPTY, 0.3)
            continue
        r._click(*pill, 0.5)
        if choosing(r._look()):  # Another seal after all.
            leave(r)
            break
        if _fewer(r, held[0]):
            r.st["leak_held"] = False
            r._save_state()
            r._log("已使用火漆印章", LEAK)
            return True
        break
    r._click(*owned.EMPTY, 0.3)
    _failed(r, LEAK)
    return False


def targets(seal, cards, st):
    """1-based hand positions for a seal: cards of the best play, high ones first."""
    amount = SEALS[seal][1]
    marks = st.get("marks") or {}
    best = advise.solve(cards, dict(st, enhanced=True), discards=st.get("disc", 0))[0]
    scoring = set(best["计分牌"])
    free = [i for i, card in enumerate(cards, 1) if card not in marks and cards.count(card) == 1]
    free.sort(key=lambda i: (cards[i - 1] not in scoring, -advise.RANKS.index(cards[i - 1][0])))
    return sorted(free[:amount]) if len(free) >= amount else []


def _choose(r, seal, idx, cards):
    """Raise the cards on the choice page and confirm. ``None`` or the reason not to."""
    hand = r._hand()[1]
    if [card["card"] for card in hand] != cards or any(card.get("selected") for card in hand):
        return "选牌界面手牌不符"
    try:
        r._select(idx, before=hand)
    except _Stop:
        raise
    except CardGameExit as exc:
        return str(exc)
    lines = r._look()
    if any(_NEVER.search(line["t"]) for line in lines) or not choosing(lines):
        return "选牌界面不符"
    button = next((line for line in lines if _plain(line["t"]) in ("confirm", "use", "apply")
                   and abs(line["cx"] - CONFIRM[0]) < 120 and abs(line["cy"] - CONFIRM[1]) < 45), None)
    if not button:
        return "确认按钮未读到"
    r._click(button["cx"], button["cy"], 0.5)
    return None


def use_on_hand(r, lines, hand):
    """Use one held seal on the hand. ``True`` when the table must be read again."""
    st = r.st
    held = count(lines)
    if not usable(r) or not held or not held[0] or st.get("seal_skip") == (st.get("cur_round") or "?"):
        return False
    cards = [card["card"] for card in hand]
    for spot in spots(held[0], held[2]):
        seal, seen = _open(r, spot)
        idx = targets(seal, cards, st) if seal and SEALS[seal][1] else []
        pill = _use_pill(seen, spot) if idx else None
        if not pill:
            r._click(*_TABLE_EMPTY, 0.3)
            continue
        r._click(*pill, 0.6)
        deadline = r.session.now() + 3.0
        while not choosing(r._look()):
            if r.session.now() >= deadline:
                r._click(*_TABLE_EMPTY, 0.3)
                _failed(r, seal)
                return True
            r._sleep(0.2)
        why = _choose(r, seal, idx, cards)
        if why:
            _failed(r, f"{seal}: {why}")
            leave(r)
            return True
        if not _fewer(r, held[0]):
            _failed(r, f"{seal}: 结果未确认")
            if _cancel(r._look()):
                leave(r)
            return True
        marks = st.setdefault("marks", {})
        for i in idx:
            marks[cards[i - 1]] = dict(SEALS[seal][2])
        r._save_state()
        r._log("已使用火漆印章", seal, [cards[i - 1] for i in idx])
        return True
    st["seal_skip"] = st.get("cur_round") or "?"  # Nothing usable: ask again next round.
    r._save_state()
    return True
