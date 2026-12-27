"""English text and layout checks. All game coordinates except login are 1280x720."""
import re


def key(text):
    return re.sub("[^a-z0-9]", "", (text or "").lower())


def monthly_claim(rows):
    labels = [key(s) for s, _, _ in rows]
    if "lunasgrace" not in labels or any(
            re.search("purchase|renew|subscribe|buy|price|topup", s) for s in labels):
        return None
    points = [(x, y) for s, x, y in rows if .3 < x < .7 and y > .6 and
              key(s) in ("clicktoclaim", "taptoclaim", "pressanywheretocontinue",
                         "tapanywheretoclaim", "clickanywheretoclaim", "pressanywheretoclose")]
    return points[0] if len(points) == 1 else None


def missing_target(rows, names):
    if not any(key(s) == "trainingtarget" and y < 180 for s, x, y in rows):
        return None
    for s, x, y in sorted(rows, key=lambda row: row[2]):
        ratio = re.fullmatch(r"(\d+)/(\d+)", s)
        if ratio and int(ratio[1]) < int(ratio[2]) and y > 115:
            hits = [n for n in names if any(key(t) == key(n) and abs(y-v) <= 24
                                            for t, u, v in rows)]
            if len(hits) == 1:
                return hits[0]
    return "scroll"


def button(rows, label, left, top, right, bottom):
    found = [(x, y) for s, x, y in rows if key(s) == key(label)
             and left <= x <= right and top <= y <= bottom]
    return found[0] if len(found) == 1 else None


def weekly_card(rows, boss):
    name = button(rows, boss, 350, 175, 1190, 555)
    if name:
        x, y = name
        go = button(rows, "Go", x-15, y+20, x+145, min(585, y+180))
        if go and button(rows, "60", go[0]-165, go[1]-22, go[0]-10, go[1]+22):
            return go


def weekly_chances(rows):
    """Weekly rewards still to be claimed, read from the boss entry page."""
    found = [re.fullmatch(r"weeklyrewardchancesleft\W*(\d)/(\d)", s.replace(" ", "").lower())
             for s, x, y in rows if x < 330 and y < 110]
    found = [int(m[1]) for m in found if m and int(m[1]) <= int(m[2])]
    return found[0] if len(found) == 1 else None
