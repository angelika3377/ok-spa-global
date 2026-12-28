"""English shop offers, named like the Chinese cards the driver knows.

Only the effect text decides, because the English titles are known for a few
cards only.  Every amount in the text must match, and exactly one card may fit.
A text that is worded differently names no card, so the offer is not bought.

The list of English effects was checked against the bilingual card list of
SilverCityGambler (https://github.com/1606835963aa/SilverCityGambler, AGPL-3.0).
"""
from __future__ import annotations

from functools import lru_cache
import re

# Every word of the effect texts, to split what OCR read without the spaces.
_WORDS = frozenset("""
a above across add added additional adds advances again all an and any apart apply are as at be being bellow below bind by can cannot
capture card cards chance chaos chips choice consecutively considered contains convert count counts crowd crown
cunning current currently deck delight destroy destroyed different discard discarded discarding discards distinct do
does double during each ecstatic effect end even every exactly extra face fate fated fear feather feathers fewer final five flush
flushes for four from full gain gained gains gap gaps give gives grant grants had hand hands has held high house houses
if in include increase info informant informants insider insignia integrity into is it joy k kind king kings last least
less level levels limit lurk made maximum moon moons more morph no non nonscoring not odd of on once one or order own pair pairs
per play played plays point q queen queens random rank ranked ranks remaining remove retrigger retriggered retriggers rose roses round rounds run
sacrifice same score scoreable scored scores scoring seal seals seize selected selection sell short size skip skipped skipping skips snow
snowflake snowflakes sold start starts straight straights suit suits sum than that the this three time times to total transform
two type types unenhanced unscored up upgrade upgrades use used value wax when whenever while with x you your
""".split())

# Hand names in the order they are looked up: "Straight Flush" before "Straight".
_HANDS = (
    ("straight flush", "族中秘闻"), ("four of a kind", "四家族"), ("full house", "三二互证"),
    ("three of a kind", "三方"), ("two pair", "双发"), ("high card", "散证"),
    ("straight", "连环"), ("flush", "同族"), ("one pair", "成对"), ("pair", "成对"),
)
_PAIR = r"(?<!two )\bpairs?\b"
_FLUSH = r"(?<!straight )\bflush"
_STRAIGHT = r"\bstraights?\b(?! flush)"
_AGAIN = r"\b(again|retrigger\w*|additional|extra|once more)\b"
_UNSCORED = r"\b(unscored|non-?scoring)\b|\b(do|does) not score\b"
_OTHER_HANDS = r"two pair|of a kind|full house|high card"
# Chinese name: (amounts, texts that must be there, texts that must not).
_CARDS = {
    "二进之冠": ({"+15 integrity"}, (r"\b(2|two)\b", r"\bscor"), r"discard"),
    "穷途之冠": ({"+15 integrity"}, (r"\bdiscard",), r"\bscor"),
    "双射之冠": ({"+8 integrity"}, (_PAIR, r"this informant"), _OTHER_HANDS),
    "双子之冠": ({"+8 integrity"}, (_PAIR,), r"this informant|" + _OTHER_HANDS),
    "孪生之冠": ({"+50 chips"}, (_PAIR,), r"this informant|" + _OTHER_HANDS),
    "默契之冠": ({"+60 chips"}, (r"two pair",), r"this informant"),
    "血亲之冠": ({"+60 chips"}, (_FLUSH,), r"straight|this informant"),
    "亲与爱": ({"x2 integrity"}, (_FLUSH,), r"straight"),
    "顺与从": ({"x3 integrity"}, (_STRAIGHT,), r"flush|final|last"),
    "最后一战": ({"x3 integrity"}, (r"\b(final|last)\b", r"\bplay"), r"straight|flush"),
    "加冕": ({"x2 integrity"}, (r"\bk(ing)?s?\b", r"\bq(ueen)?s?\b"), r"flush|straight"),
    "同盟": (set(), (r"\bmoon", r"\brose", r"\bsnow", r"\bfeather", r"\bsuit"), r"convert"),
    "苦修": ({"x0.3 integrity"}, (r"\bdiscard", r"\b(3|three)\b", r"\bround"), r"destroy"),
    "节俭": ({"+25 chips"}, (r"\bdiscard",), r"chaos"),
    "饱和集": ({"+4 integrity"}, (r"\b(5|five|all)\b", r"\bscor"), r"\b(even|odd|not|unscored)\b|n't"),
    "同谋": ({"+3 integrity"}, (r"\b(each|every|per) informant",), r"moon|rose|snow|feather"),
    "辐射": (set(), (r"\b(all|every|each)\b", r"\bscor"), r"face|\d|again|retrigger|even|odd|suit"),
    "上流阶层": ({"+30 chips"}, (r"\bface card",), r"destroy|discard"),
    "首秀": ({"+6 integrity"}, (r"\bface card",), r"destroy|discard"),
    "安可": (set(), (r"\bface card", _AGAIN), r"destroy|discard"),
    "偶数至上": (set(), (r"\beven\b", _AGAIN), r"\bodd\b"),
    "奇数至上": (set(), (r"\bodd\b", _AGAIN), r"\beven\b"),
    "偶合之冠": ({"+4 integrity"}, (r"\beven\b",), r"\bodd\b"),
    "储君之冠": ({"+3 chips", "+2 integrity"}, (r"\bscor",), r"level"),
    "特权": (set(), (r"\bhand (size|limit)", r"\+ ?1\b"), r"- ?\d|discard|play"),
    "跳跃": (set(), (_STRAIGHT, r"\b(gaps?|skip\w*|apart)\b"), r"flush"),
    "金月之冠": ({"+3 integrity"}, (r"\bmoon",), r"rose|snow|feather"),
    "血蔷之冠": ({"+3 integrity"}, (r"\brose",), r"moon|snow|feather"),
    "霜雪之冠": ({"+3 integrity"}, (r"\bsnow",), r"moon|rose|feather"),
    "长风之冠": ({"+3 integrity"}, (r"\bfeather",), r"moon|rose|snow"),
    "流淌之冠": ({"+12 integrity"}, (_STRAIGHT,), r"flush|this informant"),
    "承继之冠": ({"+60 chips"}, (_STRAIGHT,), r"flush|this informant"),
    "同乐之冠": ({"+10 integrity"}, (_FLUSH,), r"straight|this informant"),
    "镜中之冠": ({"+10 integrity"}, (r"two pair",), r"this informant"),
    "众者之冠": ({"+12 integrity"}, (r"three of a kind",), r"this informant"),
    "三位之冠": ({"+80 chips"}, (r"three of a kind",), r"this informant"),
    "奇巧之冠": ({"+31 chips"}, (r"\bodd\b",), r"\beven\b"),
    "弃子之冠": ({"+20 chips"}, (_UNSCORED,), r"destroy|discard"),
    "孤行之冠": ({"+4 integrity"}, (_UNSCORED,), r"destroy|discard|\beven\b"),
    "互斥集": ({"+60 chips"}, (r"\bdifferent\b", r"\b(2|two)\b"), r"two pair|straight|flush"),
    "高等教育": ({"+15 chips"}, (r"\b(each|every|per) level\b",), r"straight|flush"),
    "笼络": ({"+50 chips"}, (_STRAIGHT, r"\b(3|three)\b", r"\bsuit"), r"flush|pair"),
    "节律之冠": ({"+15 chips"}, (_STRAIGHT,), r"flush|level"),
    "公信之冠": (set(), (r"\b(total|sum)\b", r"\blevels?\b", r"\bintegrity\b"), r"chance|chips|informant level"),
    "稳定结构": ({"+10 integrity"}, (r"\b(2|two)\b", _UNSCORED), r"pair|destroy|discard"),
    "挑剔": (set(), (r"\bdiscards?\b.*\+ ?1\b",), r"- ?\d|\bhand\b|insignia|play"),
    # Known but not wanted: they need destroyed cards, seals, chaos cards or luck.
    "奸细": ({"x0.3 integrity"}, (r"\bface card", r"destroyed"), r"discard"),
    "火漆收藏家": ({"x0.1 integrity"}, (r"\bwax seal",), r"destroy"),
    "刺客": ({"+10 integrity"}, (r"\bdeck\b", r"\b(short|fewer|less)\b"), r"pair|flush"),
    "混沌之冠": ({"+25 chips"}, (r"\bchaos\b", r"\bdeck\b"), r"discard"),
    "混沌召唤": (set(), (r"\badd 1 chaos\b", r"\bdeck\b"), r"selected"),
    "幸运之冠": (set(), (r"\b25% chance\b", r"\blevel"), r"insignia"),
}
# Seals are no Informants: ``seals`` decides which of them are bought.
_NEVER = re.compile(r"\binsignia\b|\bselected\b|of your choice|\bdestroy\b|\btransform up to\b")
# The game writes "2x Integrity", the card list "x2 Integrity".
_AMOUNT = re.compile(r"(?:([+x])\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*x)\s*(chips|integrity)")
_EDITION = re.compile(r"\b(fear|cunning|delight|joy|fated?|ecstatic)\s*[:：]")


def is_shop(lines):
    return any("Purchase" in str(line.get("t", "")) for line in lines)


def offer(lines, x, y):
    """Title and effect text of the offer whose Purchase button is at ``x, y``."""
    titles = [line for line in lines
              if abs(line.get("x", 1e9) - (x - 253)) <= 20 and abs(line["cy"] - (y - 167)) <= 12]
    body = [line for line in lines
            if x - 294 < line["cx"] < x + 80 and y - 150 < line["cy"] < y - 42]
    body.sort(key=lambda line: (round(line["cy"] / 8), line.get("x", 0)))
    title = str(titles[0]["t"]).strip() if len(titles) == 1 else ""
    return title, " ".join(str(line["t"]).strip() for line in body)


@lru_cache(maxsize=512)
def _split(word):
    """The fewest known words that make up ``word`` exactly, else ``word`` itself."""
    low, best = word.lower(), [()]
    if low in _WORDS:
        return word
    for end in range(1, len(low) + 1):
        ways = [best[start] + (word[start:end],) for start in range(end)
                if best[start] is not None and low[start:end] in _WORDS]
        best.append(min(ways, key=len) if ways else None)
    return " ".join(best[-1]) if best[-1] else word


def spaced(text):
    """Put back the spaces that OCR drops: "gains+25Chipsforeach" -> "gains +25 Chips for each"."""
    text = re.sub(r"[A-Za-z]+", lambda found: _split(found[0]), text)
    # A lone letter O after the plus sign of a counter is a zero.
    text = re.sub(r"(\bcurrent (?:chips|integrity):? ?\+ ?)O(?![\w.])", r"\g<1>0", text, flags=re.I)
    return re.sub(r"(?<=[A-Za-wyz])(?=[+\d])|(?<=\d)(?=[A-NP-WYZa-wyz])|(?<=[.,%×])(?=[A-Za-z])", " ", text)


def _amounts(text):
    return {f"{sign or 'x'}{value or factor} {unit}" for sign, value, factor, unit in _AMOUNT.findall(text)}


def is_fated(text):
    return re.search(r"\bfated?\s*[:：]", spaced(text), re.I) is not None


def is_seal(text):
    return bool(_NEVER.search(spaced(text).lower()))


def card(title, text, lagers):
    """Return ``(Chinese name or None, edition)`` for one offer."""
    text = re.sub(r"\s+", " ", spaced(text).lower().replace("×", "x"))
    parts = _EDITION.split(text, maxsplit=1)
    edition = parts[1] if len(parts) == 3 else ""
    effect = re.split(r"\(?\bcurrent (?:chips|integrity)\b", parts[0])[0]
    amounts = _amounts(effect)
    level = re.search(r"\blevel of (.+?)\W*\bgain\b", effect)
    if "lager" in title.lower():
        if not level:
            return None, ""
        hand = next((zh for en, zh in _HANDS if en in level[1]), None)
        fits = [name for name, (zh, chips, integrity) in lagers.items()
                if zh == hand and amounts == {f"+{chips} chips", f"+{integrity} integrity"}]
        return (fits[0] if len(fits) == 1 else None), ""
    if not title or level or _NEVER.search(effect):
        return None, edition
    fits = [name for name, (wanted, needed, banned) in _CARDS.items()
            if amounts == wanted and all(re.search(p, effect) for p in needed) and not re.search(banned, effect)]
    return (fits[0] if len(fits) == 1 else None), edition
