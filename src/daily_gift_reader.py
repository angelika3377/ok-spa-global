"""Observations in the daily runner's normalized 1280 × 720 client."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re

import cv2
import numpy as np

from src.daily_rewards_reader import RewardsReader
from src.gift_plan import BLUE, ITEMS_EN, PARTNERS_EN, Counts


# "1/3(+1)": the bonus chance is already part of the first number, so one shown
# here means no ordinary gift is left. OCR may use full-width brackets.
_QUOTA = r"([0-3]/3\s*(?:[(（]\+[0-9][)）])?)"


def gifts_left(row):
    """Ordinary gifts left in a quota row, without the temporary bonus."""
    match = row and re.fullmatch(r"([0-3])/3\s*(?:[(（]\+([0-9])[)）])?", row)
    if not match:
        return None
    left = int(match[1]) - int(match[2] or 0)
    return left if left >= 0 else None


@dataclass(frozen=True)
class Slot:
    x: int
    tier: str
    heart: bool


def slots(frame):
    """Use the bright rarity underline, not the item's artwork or dimmed tiles."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    result = []
    for i in range(18):
        x = round((110 + 95 * i) / 1.5)
        stripe = hsv[618:620, x-20:x+20]
        hue, sat, light = cv2.split(stripe)
        if np.median(light) < 155:
            break
        tiers = [(low <= hue) & (hue <= high) & (sat >= 25) & (light >= 185)
                 for low, high in ((95, 119), (125, 155), (16, 28))]
        matches = [name for name, mask in zip((BLUE, "purple", "gold"), tiers)
                   if mask.mean(axis=1).max() >= .78]
        if not matches:
            return None
        h, s, v = cv2.split(hsv[575:587, x-16:x-3])
        heart = ((h <= 4) | (h >= 176)) & (s >= 105) & (s <= 180) & (v >= 225)
        result.append(Slot(x, matches[0], bool(heart.mean() > .4)))
    return tuple(result)


@dataclass(frozen=True)
class Page:
    kind: str
    name: str = ""
    level: int = 0
    counts: Counts | None = None
    tiles: tuple = ()
    button: tuple = ()
    item: str = ""
    leave: tuple = ()
    selected_x: int = 0
    #: The world prompt F would trigger now; empty where the prompt is clicked.
    selected: str = ""


def letters(text):
    return re.sub("[^a-z]", "", text.casefold())


_PARTNER_BY_LETTERS = {letters(english): name for name, english in PARTNERS_EN.items()}
_ITEM_BY_LETTERS = {letters(english): item for item, english in ITEMS_EN.items()}


def partner(text):
    """The saved id of a partner written on the English client."""
    return _PARTNER_BY_LETTERS.get(letters(text))


def gift(text):
    """The saved id of a gift; a name cut off by its box may match one gift only."""
    text = letters(text)
    if text in _ITEM_BY_LETTERS:
        return _ITEM_BY_LETTERS[text]
    return _one([item for name, item in _ITEM_BY_LETTERS.items()
                 if len(text) >= 8 and name.startswith(text)])


def _one(values):
    return values[0] if len(values) == 1 else None


class Words:
    def __init__(self, words):
        self.words = words

    def point(self, label, x=640, y=360, dx=640, dy=360):
        return _one([(cx, cy) for text, cx, cy in self.words if text == label
                     and abs(cx - x) <= dx and abs(cy - y) <= dy])

    def match(self, pattern, x=640, y=360, dx=640, dy=360):
        return _one([m.group(1) for text, cx, cy in self.words
                     if abs(cx - x) <= dx and abs(cy - y) <= dy
                     and (m := re.fullmatch(pattern, text))])

    def text(self, x, y, dx, dy):
        """Everything written in one area, top to bottom."""
        found = [(round(cy / 8), cx, text) for text, cx, cy in self.words
                 if abs(cx - x) <= dx and abs(cy - y) <= dy]
        return "".join(text for _, _, text in sorted(found))

    def english(self, label, x, y, dx, dy, ratio=1.0):
        """One English label, compared by its letters. OCR drops thin ones, so
        a few captions that only identify the page accept a lower ratio."""
        return _one([(cx, cy) for text, cx, cy in self.words
                     if abs(cx - x) <= dx and abs(cy - y) <= dy
                     and SequenceMatcher(None, letters(text), label).ratio() >= ratio])


class GiftReader(RewardsReader):
    def read(self, frame):
        words = Words(self.words(frame, 0, 0, 1280, 720, threshold=.86))
        at = words.point
        page = self._english(frame, words)
        if page is not None:
            return page
        if at("提示", 640, 276, 65, 22):
            name = words.match(r"是否返回事务所,向(.+)赠送礼物\?", 640, 352, 75, 24)
            confirm = at("确认", 754, 426, 70, 22)
            if name and confirm and at("取消", 525, 426, 70, 22):
                return Page("office", name, button=confirm)
            return None
        if at("同谋", 757, 400, 30, 23) and at("银河商港", 979, 399, 42, 23):
            return Page("menu")
        if at("侧写", 85, 32, 50, 16) and at("默契等级", 454, 182, 45, 15):
            name = words.match(r"([\u4e00-\u9fff·]{1,12})", 125, 52, 80, 12)
            if name and at(name, 270, 216, 90, 19):
                level = self._level(frame, (410, 194, 501, 278))
                if level is not None and (level >= 10 or at("赠礼", 562, 162, 36, 18)):
                    return Page("profile", name, level)
            return None
        if at("互动", 720, 350, 50, 18) and at("对话", 720, 401, 50, 20):
            return Page("talk", button=(720, 401))
        if at("默契等级", 1190, 110, 42, 15):
            name = words.match(r"([\u4e00-\u9fff·]{1,12})", 1060, 153, 85, 16)
            level = self._level(frame, (1140, 119, 1250, 185))
            if not name or level is None:
                return None
            if (at("赠送礼物", 995, 375, 55, 20) and at("更换访客", 980, 423, 60, 20)
                    and at("离开", 970, 475, 50, 20)):
                return Page("visitor", name, level, button=(995, 375), leave=(970, 475))
            if at("赠送礼物", 106, 43, 52, 22) and at(name + "今日可接受", 1185, 481, 65, 14):
                return self._bag(frame, words, name, level)
            return None
        return None

    def _english(self, frame, words):
        """The same pages on the English client. Partner and gift ids stay shared."""
        at = words.english
        if at("hint", 640, 276, 65, 22):
            text = letters(words.text(640, 351, 320, 26))
            name = _one([name for key, name in _PARTNER_BY_LETTERS.items()
                         if text.endswith("giveagiftto" + key)
                         and (text.startswith(key) or not text.startswith(tuple(_PARTNER_BY_LETTERS)))])
            confirm = at("confirm", 754, 426, 70, 22)
            if name and confirm and at("cancel", 525, 426, 70, 22):
                return Page("office", name, button=confirm)
            return None
        if at("acquaintances", 757, 400, 40, 23) and at("argentport", 979, 400, 42, 23):
            return Page("menu")
        if at("profile", 88, 34, 50, 16) and self._trust(frame, 455, 183):
            title, card = words.text(145, 52, 105, 9), words.text(290, 216, 110, 14)
            # A partner missing from the catalogue is still a page to step over.
            name = partner(title) or title
            if letters(title) and letters(title) == letters(card):
                level = self._level(frame, (410, 194, 501, 278))
                # Not checked: "Gift". A flower turns behind that label and OCR loses it.
                if level is not None:
                    return Page("profile", name, level)
            return None
        # "Interact" is selected first. Talk is one step of the wheel lower.
        if at("interact", 727, 350, 45, 18) and at("talk", 719, 400, 40, 18):
            keys = [y for text, _, y in self.words(frame, 605, 330, 655, 420, scale=3)
                    if text.upper() == "F"]
            if len(keys) == 1:
                return Page("talk", button=(719, 400),
                            selected="talk" if abs(keys[0] - 400) < 15 else "interact")
            return None
        if self._trust(frame, 1190, 109):
            name = partner(words.text(1070, 154, 95, 13))
            level = self._level(frame, (1140, 119, 1250, 185))
            if not name or level is None:
                return None
            if at("givegift", 102, 44, 60, 18):
                return self._english_bag(frame, words, name, level)
            give, leave = at("givegift", 992, 400, 45, 60), at("leave", 975, 450, 45, 60)
            if give and leave and give[1] < leave[1]:
                return Page("visitor", name, level, button=give, leave=leave)
        return None

    def _english_bag(self, frame, words, name, level):
        accepts = re.fullmatch(r"today(.+)canaccept", letters(words.text(1180, 480, 110, 12)))
        if not accepts or partner(accepts[1]) != name:
            return None
        left = gifts_left(words.match(_QUOTA, 1200, 506, 60, 13))
        shared = _one([m[1] for text, x, y in words.words if abs(x - 1165) <= 80 and abs(y - 536) <= 13
                       and (m := re.search(r"(?i)cangive([0-9]|1[0-2])gifts?today", text))])
        send = words.english("gift", 1168, 658, 62, 18)
        clear = words.english("clearselection", 991, 657, 70, 18)
        title = words.text(260, 446, 140, 14)
        return self._open_bag(frame, name, level, left, shared, not clear, send, clear,
                              gift(title) or (title if len(letters(title)) >= 4 else ""))

    def _trust(self, frame, x, y):
        """The small "Trust Level" caption. The full-page pass is too coarse for it."""
        text = "".join(t for t, _, _ in self.words(frame, x-55, y-13, x+55, y+13, scale=3, threshold=.6))
        return SequenceMatcher(None, letters(text), "trustlevel").ratio() >= .75

    def _level(self, frame, region):
        digit = _one(self.words(frame, *region, scale=3, threshold=.88))
        match = digit and re.fullmatch(r"\W?([1-9]|10)\W?", digit[0])
        return int(match[1]) if match else None

    def _bag(self, frame, words, name, level):
        left = gifts_left(words.match(_QUOTA, 1200, 507, 60, 13))
        send = words.point("赠送", 1168, 659, 62, 18)
        shared = words.match(r"今日可赠送:([0-9]|1[0-2])", 1190, 537, 65, 13)
        return self._open_bag(frame, name, level, left, shared,
                              bool(words.point("请选择要赠送的礼物", 1178, 664, 74, 25)) and not send, send,
                              words.point("清空选择", 991, 658, 64, 18),
                              words.match(r"《?([\u4e00-\u9fff()·]{2,16})》?", 220, 446, 100, 13))

    def _open_bag(self, frame, name, level, left, shared, empty, send, clear, item):
        """The gift page is laid out the same in both languages."""
        if left is None or shared is None:
            return None
        counts = Counts(left, int(shared))
        # Check all four arms of the gold X. The animation also has an X but
        # does not have either quota; never classify it as a closable bag.
        icon = cv2.cvtColor(frame[25:57, 1215:1247], cv2.COLOR_BGR2HSV)
        gold = cv2.inRange(icon, (14, 25, 143), (33, 180, 255))
        if not all(.08 <= quadrant.mean() / 255 <= .32
                   for half in np.vsplit(gold, 2) for quadrant in np.hsplit(half, 2)):
            return None
        tiles = slots(frame)
        if not counts.left or not counts.shared:
            return Page("bag", name, level, counts)
        if tiles is None:
            return None
        # A selected stack shows a round white minus badge in the top right.
        marked = [tile.x for tile in tiles
                  if (frame[567:588, tile.x+10:tile.x+29].min(axis=2) > 230).mean() > .55]
        if empty:
            if not marked and not clear:
                return Page("bag", name, level, counts, tiles)
            return None
        x = _one(marked)
        if not send or not clear or not x:
            return None
        # Read white pixels only: bright artwork behind the count looks like digits.
        white = np.where(frame.min(axis=2) >= 192, 0, 255).astype(np.uint8)
        amount = _one(self.words(cv2.cvtColor(white, cv2.COLOR_GRAY2BGR), x-24, 596, x+26, 616,
                                 threshold=.8, scale=4))
        if not amount or not re.fullmatch(r"1/[1-9][0-9]*", amount[0]):
            return None
        if item:
            return Page("selected", name, level, counts, tiles, send, item, selected_x=x)
        return None
