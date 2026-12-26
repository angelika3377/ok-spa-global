"""The hotel's free rewards: Weekly Earnings and Points Exchange (English client).

The way through the pages, the reward columns, the level bar and the green tick
come from ok-sp (https://github.com/Xicheng-Z/ok-sp, AGPL-3.0,
``hotel_free.py``), which reads the Chinese client.  Both rewards are free.

A page is only acted on when it reads the same twice in a row.  Every reward is
clicked once; without the game's "Obtained" and the tick the run stops.
"""
from __future__ import annotations

import re

import cv2
import numpy as np

from src.hotel.session import HotelExit

WIDTH, HEIGHT = 1920, 1080
NAMES = {"weekly": "Weekly Earnings", "points": "Points Exchange"}
ENTRIES = {"weekly": (130, 315), "points": (110, 420)}  # In the lobby's left column.
CORNER, BLANK = (1845, 61), (960, 991)
# Where each text is read, as fractions of the picture.
HEADER = (.03, .02, .30, .10)
SIDEBAR = (.02, .26, .16, .33)
LEVEL_LIST = (.45, .60, 1, .97)
WEEKLY_TITLE = (.27, .28, .52, .36)
MERIT = (.80, .705, .97, .77)
POINTS_LEVEL = (.10, .52, .26, .60)
OBTAINED = (.40, .16, .60, .27)

MILESTONES = tuple(zip(range(500, 3001, 500), (588, 737, 888, 1036, 1186, 1334)))
WEEKLY_Y, POINTS_Y = 503, 834
LEVEL_BAR, LEVEL_STEP = (903, 925), 144
BAR_LOW, BAR_HIGH = (70, 130, 155), (173, 223, 242)
TICK_LOW, TICK_HIGH, TICK_PIXELS = (30, 70, 120), (48, 255, 255), 200

PAGE_WAIT = 20.0       # Opening and closing a page.
READY_WAIT = 6.0       # The reward tiles fade in.
CLAIM_WAIT = 8.0
POPUPS = 5


def _letters(boxes):
    return re.sub("[^a-z]", "", "".join(b.text for b in boxes).lower())


def page_kind(frame, vision):
    """'obtained', 'weekly', 'points', 'lobby' or '' when the picture is none of them."""
    def read(box):
        return _letters(vision.ocr_region(frame, *box, max_w=1280))

    if read(OBTAINED) == "obtained":
        return "obtained"
    if "eeklyearnings" in read(WEEKLY_TITLE):  # The lobby shows through behind it.
        return "weekly"
    header = read(HEADER)
    if "pointsexchange" in header and "pointslevel" in read(POINTS_LEVEL):
        return "points"
    if "hilbertshotel" in header and "weeklyearnings" in read(SIDEBAR) and "tiersof" in read(LEVEL_LIST):
        return "lobby"
    return ""


def _ticked(frame, x, y):
    tile = cv2.cvtColor(frame[y - 30:y + 30, x - 30:x + 30], cv2.COLOR_BGR2HSV)
    return cv2.countNonZero(cv2.inRange(tile, TICK_LOW, TICK_HIGH)) > TICK_PIXELS


def _merit(frame, vision):
    boxes = sorted(vision.ocr_region(frame, *MERIT, max_w=1280), key=lambda b: b.cx)
    match = re.match(r"\s*(\d+)", boxes[0].text) if boxes else None
    value = int(match.group(1)) if match else None
    return value if value is not None and value <= MILESTONES[-1][0] else None


def _full_levels(frame):
    """Columns whose level bar is full; the row scrolls, so its position is measured."""
    gold = cv2.inRange(frame[LEVEL_BAR[0]:LEVEL_BAR[1], 100:1800], BAR_LOW, BAR_HIGH) > 0
    line = (gold.sum(axis=0) >= 5).astype(np.uint8)[None] * 255
    # Thin digits on the bar leave gaps of one or two columns.
    line = cv2.morphologyEx(cv2.copyMakeBorder(line, 0, 0, 9, 9, cv2.BORDER_CONSTANT),
                            cv2.MORPH_CLOSE, np.ones((1, 7), np.uint8))[0]
    edges = np.flatnonzero(np.diff(np.r_[False, line > 0, False])) + 100 - 9
    bars = [(int(end) - 62, end - start) for start, end in zip(edges[::2], edges[1::2]) if 108 <= end - start <= 130]
    whole = [x for x, width in bars if width >= 118]
    if not whole:
        return []
    half = LEVEL_STEP // 2
    first = whole[0] + round(float(np.median(
        [(x - whole[0] + half) % LEVEL_STEP - half for x in whole])))
    # A level that is not reached is filled in part, so its end is off the grid.
    return [first + LEVEL_STEP * round((x - first) / LEVEL_STEP) for x, _ in bars
            if abs((x - first + half) % LEVEL_STEP - half) <= 4]


def ready_rewards(frame, vision, kind):
    """Reached rewards without a tick, or None when the progress could not be read."""
    if kind == "weekly":
        merit = _merit(frame, vision)
        if merit is None:
            return None
        reached = [(x, WEEKLY_Y) for needed, x in MILESTONES if needed <= merit]
    else:
        reached = [(x, POINTS_Y) for x in _full_levels(frame)]
    return [point for point in reached if not _ticked(frame, *point)]


class FreeRewards:
    """Claim both free rewards, starting and ending in the hotel lobby."""

    def __init__(self, session, vision):
        self.session, self.vision = session, vision
        self._frame = None

    def _stop(self, message):
        self.session.save(self._frame, "rewards")
        raise HotelExit(message)

    def _click(self, label, point):
        self.session.log(f"Hotel rewards: {label}")
        self.session.status(label)
        self.session.click(point[0] / WIDTH, point[1] / HEIGHT, delay=.6)

    def _steady(self, read, seconds):
        """The first value but None that is read twice in a row; None after ``seconds``."""
        until, last = self.session.now() + seconds, None
        while self.session.now() < until:
            self._frame = self.session.screen()
            value = read(self._frame)
            if value is not None and value == last:
                return value
            last = value
            self.session.sleep(.2)
        return None

    def _page(self, *kinds, seconds=PAGE_WAIT):
        def read(frame):
            kind = page_kind(frame, self.vision)
            return kind if kind in kinds else None

        return self._steady(read, seconds)

    def _ready(self, kind):
        def read(frame):
            return ready_rewards(frame, self.vision, kind) if page_kind(frame, self.vision) == kind else None

        # An empty page may still be fading in: only a page that stays empty has nothing.
        until, found = self.session.now() + READY_WAIT, None
        while not found and self.session.now() < until:
            seen = self._steady(read, until - self.session.now())
            found = found if seen is None else seen
        return found

    def _claim(self, kind):
        name = NAMES[kind]
        self._click(name, ENTRIES[kind])
        if not self._page(kind):
            self._stop(f"{name} did not open.")
        ready = self._ready(kind)
        if ready is None:
            self._stop(f"{name} could not be read.")
        if not ready:
            return f"{name}: nothing to claim."
        point = ready[0]  # One click claims every reward that is ready.
        self._click(f"Claiming {name}", point)
        obtained = self._page("obtained", seconds=CLAIM_WAIT)
        for _ in range(POPUPS if obtained else 0):
            self._click("Closing the reward", BLANK)
            if self._page("obtained", kind) != "obtained":
                break
        left = self._ready(kind) if obtained else None
        if left is None or point in left:
            self._stop(f"{name}: the claim was not confirmed.")
        return f"{name} claimed."

    def run(self):
        if not self._page("lobby"):
            self._stop("The hotel lobby was not recognised, so no free reward was claimed.")
        results = []
        for kind in NAMES:
            results.append(self._claim(kind))
            self._click(f"Closing {NAMES[kind]}", CORNER)
            if not self._page("lobby"):
                self._stop(" ".join(results) + " The way back to the lobby was not recognised.")
        return " ".join(results)
