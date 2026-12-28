"""Read the held Informants from their tooltips in the English shop.

Needed when the match was started by hand: the driver then knows only how many
Informants are held.  Every slot must be read twice with the same text, otherwise
the old list stays.  Reading clicks only the portraits and an empty spot.  The
Sell pill beside a portrait is clicked by ``sell`` alone, after the tooltip named
the expected card; that step follows Silver Palace Bureau by Murasaki (MIT).

The slot positions and the tooltip area were taken from SilverCityGambler
(https://github.com/1606835963aa/SilverCityGambler, AGPL-3.0) and the positions
checked against a screenshot of the live English client.
"""
from __future__ import annotations

import re

import numpy as np

try:
    from . import advise, english_shop, market
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    import english_shop  # type: ignore
    import market  # type: ignore

UNKNOWN = "未知知情者"
SLOT_X = 340
EMPTY = (960, 120)
MAX_SLOTS = 8
_LEFT, _RIGHT = 415, 676
_OFFERS_X = 590  # The texts of the offers behind the tooltip start further right.
_RARITY = {"common", "uncommon", "rare", "epic", "legendary", "mythic"}
_FATE = re.compile(r"\bfated?\s*[:：].*?destroyed\.?", re.I)
_CURRENT = re.compile(r"current\s*(chips|integrity)\s*([+x×*])\s*(\d[\d,]*(?:\.\d+)?)(?![\d,.]*\w)", re.I)
# Their whole effect is the printed counter; the score rules do not know them.
_COUNTER_ONLY = {"奸细", "火漆收藏家", "刺客", "混沌之冠"}


def slot_centers(count):
    if not 1 <= count <= MAX_SLOTS:
        return []
    if count <= 5:
        return [(SLOT_X, 278 + 65 * i) for i in range(count)]
    return [(SLOT_X, round(278 + 270 * i / (count - 1))) for i in range(count)]


def due(r):
    st = r.st
    if not r._english or not st.get("knowers") or st.get("owned_fails", 0) >= 2:
        return False
    if st.get("owned_round") == (st.get("cur_round") or "?"):
        return False  # Once per shop visit.
    return bool(st.get("recheck_owned")) or any(
        k.get("name") == UNKNOWN and not k.get("title") for k in st["knowers"])


def tooltip(lines, first_y):
    """``(title, text)`` of OCR lines in frame coordinates, or ``None``."""
    rows = []
    for line in sorted(lines, key=lambda item: item["cy"]):
        text = str(line["t"]).strip()
        plain = re.sub(r"[^a-z0-9]", "", text.lower())
        if line["x"] >= _OFFERS_X or not plain or plain == "sell" or plain.isdigit() or re.fullmatch(r"\d+sell", plain):
            continue
        if plain not in _RARITY:
            rows.append((line["cy"], line["x"], text))
    if len(rows) < 2 or not first_y + 18 <= rows[0][0] <= first_y + 62:
        return None
    body = sorted(rows[1:], key=lambda row: (round(row[0] / 8), row[1]))
    return rows[0][2], " ".join(row[2] for row in body)


def record(title, text):
    """The driver's record of a held card, or ``None`` when it is not certain."""
    text = english_shop.spaced(text)
    fated = english_shop.is_fated(text)
    text = _FATE.sub("", text)
    name, edition = english_shop.card(title, text, market.LAGER)
    if name in market.LAGER:
        return None
    ids = {"穷途之冠": "qiongtu", "同盟": "alliance", "辐射": "radiate", "苦修": "kuxiu"}
    rec = dict(id=ids.get(name, "named"), name=name or UNKNOWN)
    if name is None:
        rec["title"] = title
    counters = {}
    for unit, sign, value in _CURRENT.findall(text):
        field = "mult" if sign != "+" else "blue" if unit.lower() == "chips" else "red"
        if sign != "+" and unit.lower() == "chips":
            return None
        counters[field] = float(value.replace(",", ""))
    if re.search(r"\bcurrent\s*(chips|integrity)", text, re.I) and not counters:
        return None
    # Cards that the score rules calculate themselves must not count twice.
    needed = advise.GROWS.get(name) or ("mult" if name == "苦修" else None)
    if needed:
        if needed not in counters:
            return None
        counters = {needed: counters[needed]}
    elif name is not None and name not in _COUNTER_ONLY:
        counters = {}
    for field, value in counters.items():
        rec[field] = int(value) if value == int(value) else value
    if edition == "fear":
        rec["blue"] = rec.get("blue", 0) + 50
    elif edition == "cunning":
        rec["red"] = rec.get("red", 0) + 10
    elif edition in ("delight", "joy"):
        rec["joy"] = 1.5
    if fated:
        rec["fate"] = True
    return rec


def _bottom(frame, y):
    """The gold lower edge of the tooltip; below it is the shop."""
    start = y + 105
    strip = frame[start - 5:min(1060, start + 230), 417:664:2, ::-1].astype(np.int16)
    if len(strip) > 5:
        red, green, blue = strip.transpose(2, 0, 1)
        gold = (red - blue >= 7) & (red - green >= 3) & (red > 27) & (red < 125)
        edge = gold[5:] & (red[5:] - red[:-5] > 9)
        rows = np.flatnonzero((edge.mean(axis=1) > .73) & (edge[:, :9].mean(axis=1) > .5))
        if rows.size:
            return start + int(rows[0])
    return min(1060, y + 255)


def _read_tooltip(r, y, frame=None):
    frame = r._screen() if frame is None else frame
    top = y + 12
    crop = np.ascontiguousarray(frame[top:_bottom(frame, y), _LEFT:_RIGHT])
    lines = []
    for line in r.session.ocr(crop) or []:
        if isinstance(line, dict) and "t" in line and "cy" in line and "cx" in line:
            lines.append(dict(t=line["t"], x=line.get("x", line["cx"]) + _LEFT, cy=line["cy"] + top))
    return tooltip(lines, y)


def read(r, count):
    """Return the records of all ``count`` slots, or ``None``; the tooltip is closed again."""
    result, before = [], ""
    for x, y in slot_centers(count):
        r._click(x, y, 0.24)
        rec = previous = None
        for _ in range(5):
            seen = _read_tooltip(r, y)
            # The tooltip of the slot above may still be fading.
            if seen and seen == previous and seen[0] not in before:
                rec = record(*seen)
                break
            previous = seen
            r._sleep(0.12)
        if rec is None:
            r._log("持有的知情者未读清", len(result) + 1, "/", count, seen)
            r._save_debug(r._last_frame, "owned_informant")
            break
        if rec["name"] == UNKNOWN:
            r._log("持有的知情者未识别", seen[0], "|", seen[1])
        before = seen[1]
        result.append(rec)
    r._click(*EMPTY, 0.2)
    return result if result and len(result) == count else None


def _sell_pill(lines, y):
    pills = [line for line in lines
             if re.fullmatch(r"\d*sell", re.sub(r"[^a-z0-9]", "", str(line["t"]).lower()))
             and SLOT_X + 60 < line["cx"] < 620 and abs(line["cy"] - y) <= 30]
    return pills[0] if len(pills) == 1 else None


def sell(r, index, count):
    """Sell one held Informant. ``True`` only when the shop shows one less."""
    st = r.st
    expected = st["knowers"][index]
    x, y = slot_centers(count)[index]
    r._click(x, y, 0.4)
    previous = pill = None
    for _ in range(6):
        lines = r._look()
        seen = _read_tooltip(r, y, r._last_frame)
        if seen and seen == previous:
            rec = record(*seen)
            if rec is None or rec["name"] != expected["name"]:
                r._log("要出售的知情者不符", expected["name"], seen[0])
                st["recheck_owned"] = True
                break
            if rec.get("fate"):
                expected["fate"] = True
                break
            pill = _sell_pill(lines, y)
            if pill:
                break
        previous = seen
        r._sleep(0.15)
    if not pill:
        r._click(*EMPTY, 0.2)
        r._save_state()
        r._log("未出售知情者", expected["name"])
        r._save_debug(r._last_frame, "sell_informant")
        return False
    r._click(pill["cx"], pill["cy"], 0.5)
    fewer = 0
    for _ in range(24):
        text = "|".join(str(line["t"]).replace(" ", "") for line in r._look())
        shown = re.search(r"知情者(\d+)/", text)
        fewer = fewer + 1 if shown and int(shown[1]) == count - 1 else 0
        if fewer >= 2:
            st["knowers"].pop(index)
            r._save_state()
            r._log("已出售知情者", expected["name"])
            return True
        r._sleep(0.25)
    st["recheck_owned"] = True
    r._click(*EMPTY, 0.2)
    r._save_state()
    r._log("出售未确认", expected["name"])
    return False


def refresh(r, count):
    """Replace the held cards by what the shop shows; keep them if one is unclear."""
    st = r.st
    st["owned_round"] = st.get("cur_round") or "?"
    found = read(r, count)
    if found is None:
        st["owned_fails"] = st.get("owned_fails", 0) + 1
    else:
        st["owned_fails"] = 0
        st.pop("recheck_owned", None)
        st["knowers"] = found
        r._log("已读取持有的知情者", found)
    r._save_state()
    return found is not None
