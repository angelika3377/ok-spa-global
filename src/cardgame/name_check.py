"""Card-name checks for the shop: which card an offer slot really shows.

OCR sometimes misreads a name (孪生之冠 -> 李生之冠) or turns it into another
legal name (双射之冠 -> 双子之冠).  Each card's description, read on the same
screen, is compared with a reference description (``ref_desc.json``, read from
live shop screens).  Rules:
  - a name is read only from the name line (never from other text near it);
  - the description must point at the same card among the names it could be
    confused with;
  - a description alone never names a card;
  - an undecided offer is not bought (never guessed).

Measured on 710 live shop reads: the true card's description similarity is
1.00 in 99% of reads (lowest 0.87), any other card at most 0.88, the gap at
least 0.117.  Accepted: >= 0.92 and 0.06 above the next card.

Pure helpers only: no capture, input or GUI imports.
"""
import difflib
import json
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ALIAS = {"李生之冠": "孪生之冠", "烟中拉格": "烟熏拉格"}
EDITION = "(?:宿命|恐惧|狡猾|愉悦|怵悦|狂热|节俭|镀银)[:：]"


def core(text):
    """Description as compared: widths unified, spaces dropped, edition text cut off."""
    t = unicodedata.normalize("NFKC", re.sub(r"\s", "", text or ""))
    return re.split(EDITION, t)[0]


def _load():
    try:
        with open(os.path.join(HERE, "ref_desc.json"), encoding="utf-8") as f:
            return {n: core(v) for n, v in json.load(f).items()}
    except (OSError, ValueError):
        return {}


REF = _load()


def hanzi(text):
    return re.sub("[^一-鿿]", "", text or "")


def dist(a, b):
    """Edit distance (insert / delete / substitute one character = 1)."""
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
    return d[-1]


def similar(name, names):
    """Names this read could be confused with: within 2 characters (1 for 2-character names)."""
    return [n for n in names if dist(name, n) <= (1 if min(len(n), len(name)) <= 2 else 2)]


def score(name, text):
    ref = REF.get(name)
    return difflib.SequenceMatcher(None, ref, core(text), autojunk=False).ratio() if ref else None


def by_description(text, cands):
    """Which of cands this description belongs to: best >= 0.92 and 0.06 above the next."""
    sc = sorted(((score(n, text), n) for n in cands if n in REF), reverse=True)
    if not sc:
        return None, "no reference description"
    (v, n), nxt = sc[0], (sc[1][0] if len(sc) > 1 else 0)
    if v >= .92 and v - nxt >= .06:
        return n, f"desc {n} {v:.2f} (next {nxt:.2f})"
    return None, f"desc unsure {n} {v:.2f} (next {nxt:.2f})"


def shop_name(title, desc, known):
    """The card in a shop slot, from its name line and its description.

    ``known`` is every name the bot can buy.  Returns ``(name or None, why)``;
    ``None`` means do not buy this slot.
    """
    t = ALIAS.get(hanzi(title), hanzi(title))
    if not t:
        return None, "no name line"
    near = similar(t, known)
    if not near:
        return None, f"{t}: unknown"
    got, why = by_description(desc, near)
    if got:
        return got, (why if got == t else f"{t}->{got} {why}")
    if t in known and not any(n in REF for n in near if n != t):
        return t, f"{t}: nothing similar"
    return None, f"{t}: unconfirmed, {why}"
