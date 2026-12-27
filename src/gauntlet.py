"""English gauntlet OCR, 1280x720. Unknown states never authorize input."""
import re

import cv2
import numpy as np


def budget(progress, target, balance):
    remaining = max(0, min(150, target) - progress)
    if balance is not None:
        remaining = min(remaining, max(0, balance))
    return remaining // 30 * 30


def text(reader, img, rect, scale=3):
    words = reader.words(img, *rect, .75, scale)
    return "".join(s for s, x, y in sorted(words, key=lambda w: w[1])).casefold().replace("×", "x")


def wallet(reader, img, rect):
    match = re.fullmatch(r"(\d{1,4})/(\d{1,4})\+?", text(reader, img, rect))
    if match and 0 < int(match[2]) and int(match[1]) <= int(match[2]):
        return int(match[1])


def entry(reader, img, target):
    # OCR can turn the Vitality icon before the number into a dot or "4.".
    if reader.gauntlet_menu(img, target) and re.fullmatch(
            r"cost:\W*(?:\d\.)?30", text(reader, img, (1030,594,1210,637))):
        return wallet(reader, img, (1040,15,1180,64))


def reward_prompt(reader, img):
    if text(reader, img, (685,350,859,405)) == "claimrewards":
        return True if text(reader, img, (608,351,662,397)) == "f" else None


def reward_marker(reader, raw):
    """(offset, metres) of the visible reward crest, or None.

    The offset is in pixels of a 1920 px wide screen; metres is None when the
    distance cannot be read. The wide side crest without a distance means the
    reward is behind the character, so it never gives a direction. The narrow
    crests score .89/.98 in front of the character and .36/.46 behind it.
    """
    from src.activity_nav import load_templates
    from src.training_flow import _reward_distance_visible, normalize_frame
    frame = normalize_frame(raw)
    left, top = 50, 100
    region = frame[top:700, left:1870]
    templates = load_templates()
    peaks = []
    for key in ("training_reward_side", "training_mark_close", "training_mark"):
        template = templates[key][:, :, :3]
        height, width = template.shape[:2]
        scores = np.nan_to_num(cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED))
        scores[:260-top, :340-left] = 0  # Minimap.
        for _ in range(3):
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            if score < .5:
                break
            peaks.append((score, left + x + width // 2, top + y + height // 2,
                          key != "training_reward_side" and score >= .80))
            scores[max(0, y-height):y+height, max(0, x-width):x+width] = 0
    checked = []
    for score, x, y, _ in sorted(peaks, reverse=True):
        if any(abs(x-a) < 30 and abs(y-b) < 30 for a, b in checked):
            continue
        checked.append((x, y))
        ahead = any(front and abs(x-a) < 30 and abs(y-b) < 30 for _, a, b, front in peaks)
        label = frame[y+14:y+52, max(0, x-60):x+60]
        words = reader.words(label, 0, 0, label.shape[1], label.shape[0], .6, 3)
        metres = re.fullmatch(r"(\d{1,3})m",
                              "".join(w[0] for w in sorted(words, key=lambda w: w[1])).casefold())
        if metres:
            return x - 960, int(metres[1])
        if ahead or score >= .70 and _reward_distance_visible(frame, x, y):
            return x - 960, None
    return None


def dialog(reader, img):
    if not text(reader, img, (305,164,730,277)).startswith("claimrewards"):
        return None
    buttons = reader.words(img, 407,475,887,540,.83,3)
    if not any(s.casefold()=="claimrewards" and abs(x-754)<25 and abs(y-509)<12
               for s,x,y in buttons):
        return None
    balance = wallet(reader, img, (1145,15,1230,65))
    if balance is None:
        return None
    selected = []
    for mult,y in ((1,318),(2,408)):
        line = text(reader, img, (389,y-28,757,y+28))
        # The "x1" badge, the arrow and the Vitality icon around the words can
        # be missing or read as stray characters ("x1 D Spend"). The price may not.
        if not re.search(r"spend\D{0,3}30toobtain" if mult==1 else r"spend\D{0,3}60for2", line):
            return None
        # The chosen radio has a bright centre dot (about 160); an empty one is
        # about 18. Anything in between is unknown and never authorizes a claim.
        dot = float(np.mean(img[y-2:y+3,873:879]))
        if dot >= 100:
            selected.append(mult)
        elif dot > 60:
            return None
    return (balance, selected[0]) if len(selected)==1 else None


def weekly_dialog(reader, img):
    """(balance, claim point) of the Weekly Boss dialog with its single 60 Vitality claim."""
    if not text(reader, img, (305,164,730,277)).startswith("claimrewards"):
        return None
    buttons = {s.casefold(): (x, y) for s, x, y in reader.words(img, 407,475,887,540,.83,3)}
    x, y = buttons.get("claimrewards", (0, 0))
    if "forfeitrewards" not in buttons or abs(x-752) >= 25 or abs(y-505) >= 16:
        return None
    if not re.search(r"spend\D{0,3}60toobtain", text(reader, img, (389,290,757,342))):
        return None
    if text(reader, img, (389,380,757,436)):  # A second choice is another dialog.
        return None
    balance = wallet(reader, img, (1145,15,1230,65))
    return None if balance is None else (balance, (x, y))


def weekly_receipt(reader, img):
    """The Confirm button below the obtained Weekly Boss rewards."""
    heading = {s.casefold() for s, _, _ in reader.words(img,510,130,770,220,.78,3)}
    if not {"gauntletcomplete","obtained"} <= heading:
        return None
    found = [(x, y) for s, x, y in reader.words(img,540,625,740,680,.78,3) if s.casefold()=="confirm"]
    return found[0] if len(found) == 1 else None


def receipt(reader, img):
    heading = reader.words(img,510,130,770,220,.78,3)
    if not {"gauntletcomplete","obtained"} <= {s.casefold() for s,_,_ in heading}:
        return None
    labels = reader.words(img,340,594,940,690,.78,3)
    def at(s, x, y):
        return any(word.casefold()==s and abs(cx-x)<25 and abs(cy-y)<14 for word,cx,cy in labels)
    if at("exitgauntlet",472,659):
        return "repeat" if at("tryagain",809,662) and at("cost:30",809,624) else "exit"
