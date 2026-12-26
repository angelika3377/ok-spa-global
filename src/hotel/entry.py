"""From the world to the first room of Hilbert's Hotel on the English client.

The route, the page layout and the brightness checks of the difficulty tabs and
the Check In button come from ok-spa (https://github.com/yiboTvT/ok-spa,
AGPL-3.0), which reads the Chinese client.  Texts are matched in English here
and clicks go to the text that was read wherever there is one.

Only pages that are positively recognised, twice in a row, get an input.  An
unfinished stay, a missing team or a locked difficulty stops the task.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from src.hotel.session import HotelExit
from src.hotel.vision import PROGRESS_RE, is_inworld_hud

MANUAL = "Check In Myself"
LOBBY_ONLY = ""        # As the level: only go to the hotel lobby.
LEVELS = ("Tiers of Glory", "Tiers of Hardship", "Tiers of Modernity")
TIERS = ("I", "II", "III", "IV", "V")
DIFFICULTIES = ("Current", "Lowest", "Highest Unlocked", *TIERS)

# Reference pixels on 1920x1080, as measured by ok-spa.
WIDTH, HEIGHT = 1920, 1080
TAB_CENTERS, TAB_Y = (165, 450, 735, 1020, 1305), 981
CAPTION_PIXELS = 400
DIFFICULTY_RE = re.compile(r"difficulty(iii|ii|iv|i|v)(?![a-z])")
CHECK_IN_WINGS = ((1510, 970, 1575, 1006), (1700, 970, 1765, 1006))
BACK_POINT = (1847 / WIDTH, 65 / HEIGHT)
# Where each text is read, as fractions of the picture.
HEADER = (.03, .02, .30, .10)
HUD = (0, .08, .32, .40)
MENU = (.14, .40, .27, .58)
EVENT_LIST = (.03, .12, .17, .93)
EVENT_TITLE = (.50, .09, 1, .32)
GO_BUTTON = (.70, .85, 1, .97)
LEVEL_TITLE = (.68, .07, 1, .17)
LEVEL_LIST = (.45, .60, 1, .97)
BUTTONS = (.70, .84, 1, .97)
PROMPT = (.47, .48, .72, .57)

HOTEL = "hilbertshotel"
LIST_POINT, LIST_NOTCHES = (.10, .60), 5
SCROLLS = 6
REPEATS = 3            # The same input at most this often.
WORLD_STEADY = 2.5     # The world must stay this long before Esc opens the menu.
HAND_OVER = 8.0        # Nothing known at the start: the room runner decides.
PAGE_LIMIT = 60.0      # Loading screens and the ride to the hotel are long.
RETRY = 3.0


@dataclass(frozen=True)
class EntryOptions:
    level: str
    difficulty: str = "Lowest"


@dataclass(frozen=True)
class Step:
    kind: str    # 'click' | 'press' | 'scroll' | 'wait' | 'stop' | 'inside'
    label: str
    point: tuple[float, float] | None = None
    key: str = ""


def _letters(text):
    return re.sub("[^a-z]", "", text.lower())


def _available(frame):
    """Unlocked difficulties: a lit caption has 600 bright pixels or more, a padlock at most 255."""
    lit = [int((frame[940:1015, x - 90:x + 90].min(axis=2) > 160).sum()) >= CAPTION_PIXELS for x in TAB_CENTERS]
    count = lit.index(False) if False in lit else len(lit)
    return TIERS[:count] if not any(lit[count:]) else ()


def _selected(frame, title):
    """The chosen difficulty: its tab glows and the page title names it. None unless clear."""
    glow = sorted(((float(frame[1005:1019, x - 12:x + 18].mean()), tier)
                   for tier, x in zip(TIERS, TAB_CENTERS)), reverse=True)
    glowing = glow[0][1] if glow[0][0] - glow[1][0] >= 8 else None
    named = DIFFICULTY_RE.search(title)
    named = named.group(1).upper() if named else None
    return None if glowing and named and glowing != named else glowing or named


def _button_lit(frame):
    for x0, y0, x1, y1 in CHECK_IN_WINGS:
        patch = frame[y0:y1, x0:x1]
        if (patch.min(axis=2) > 116).mean() < .70 or patch[:, :, 1].mean() < 160:
            return False
    return True


UNFINISHED = Step("stop", "There is an unfinished stay. Choose Extend Stay or Finish & Check Out yourself, "
                          "then start again.")


def _unfinished(words):
    return any(cue in _letters(b.text) for b in words for cue in ("extendstay", "finishcheckout"))


def _registration(frame, read, level, title, options):
    if level != options.level:
        return Step("click", "Back to the lobby", BACK_POINT)
    if _unfinished(read(BUTTONS)):
        return UNFINISHED
    if options.difficulty != "Current":
        available, selected = _available(frame), _selected(frame, title)
        if not available or selected is None:
            return Step("wait", "Reading the difficulty")
        wanted = {"Lowest": available[0], "Highest Unlocked": available[-1]}.get(
            options.difficulty, options.difficulty)
        if wanted not in available:
            return Step("stop", f"Difficulty {wanted} is locked or could not be read. Nothing was started.")
        if wanted != selected:
            return Step("click", f"Difficulty {wanted}", (TAB_CENTERS[TIERS.index(wanted)] / WIDTH, TAB_Y / HEIGHT))
    buttons = {_letters(b.text): (b.cx, b.cy) for b in read(BUTTONS)}
    if "checkin" in buttons:
        if _button_lit(frame):
            return Step("click", "Check In", buttons["checkin"])
        return Step("wait", "Check In is not lit")
    if "editteam" in buttons:
        return Step("stop", "The hotel has no team yet. Choose your team with Edit Team, then start again.")
    return Step("wait", "Looking for Check In")


def _lobby(read, options):
    if options.level == LOBBY_ONLY:
        return Step("inside", "Hotel lobby")
    if _unfinished(read((0, 0, 1, 1))):
        return UNFINISHED
    wanted = _letters(options.level)
    for b in read(LEVEL_LIST):
        if _letters(b.text) == wanted:
            return Step("click", options.level, (b.cx, b.cy))
    return Step("wait", f"Looking for {options.level}")


def _events(read):
    if any(_letters(b.text) == HOTEL for b in read(EVENT_TITLE)):
        for b in read(GO_BUTTON):
            if _letters(b.text) == "go":
                return Step("click", "Go", (b.cx, b.cy))
        return Step("wait", "Looking for Go")
    for b in read(EVENT_LIST):
        if _letters(b.text) == HOTEL:
            return Step("click", "Hilbert's Hotel", (b.cx, b.cy))
    return Step("scroll", "Looking for Hilbert's Hotel in City Events", LIST_POINT)


def read_entry(frame, vision, options):
    """The next step on this picture, or None when it is no page of the route."""
    def read(box):
        return vision.ocr_region(frame, *box, max_w=1280)

    hud = read(HUD)
    if PROGRESS_RE.search("".join("".join(b.text.lower().split()) for b in hud)) or is_inworld_hud(hud):
        return Step("inside", "Inside a room")
    header = _letters("".join(b.text for b in read(HEADER)))
    if "cityevents" in header:
        return _events(read)
    title = " ".join(_letters(b.text) for b in read(LEVEL_TITLE))
    level = next((level for level in LEVELS if _letters(level) in title), "")
    if level and (HOTEL in header or "difficulty" in title):
        return _registration(frame, read, level, title, options)
    if HOTEL in header:
        return _lobby(read, options)
    menu = {_letters(b.text): (b.cx, b.cy) for b in read(MENU)}
    if "cityevents" in menu and "cityaffairs" in menu:
        return Step("click", "City Events", menu["cityevents"])
    if any(_letters(b.text) in (HOTEL, "f" + HOTEL) for b in read(PROMPT)):
        return Step("press", "Enter the hotel", key="f")
    return None


def _same(step, other):
    """The same step twice; OCR boxes move by a few pixels between pictures."""
    if step is None or other is None or (step.kind, step.label) != (other.kind, other.label):
        return False
    return step.point is None or all(abs(a - b) < .015 for a, b in zip(step.point, other.point))


class HotelEntry:
    """Walk through the menus until the stay has started; the room runner takes over.

    ``hand_over``: an unknown start may be a room, so leave it to the room runner.
    """

    def __init__(self, session, vision, options, in_world, hand_over=True):
        self.session, self.vision, self.options, self.in_world = session, vision, options, in_world
        self.hand_over = hand_over
        self._frame = None
        self._sent = {}

    def _stop(self, message):
        self.session.save(self._frame, "entry")
        raise HotelExit(message)

    def _send(self, step):
        count = self._sent[step.label] = self._sent.get(step.label, 0) + 1
        if count > (SCROLLS if step.kind == "scroll" else REPEATS):
            self._stop(f"No progress on the way into the hotel: {step.label}.")
        self.session.log(f"Hotel entry: {step.label}")
        self.session.status(step.label)
        if step.kind == "click":
            self.session.click(*step.point)
        elif step.kind == "press":
            self.session.press(step.key)
        else:
            self.session.scroll(*step.point, -LIST_NOTCHES)
        self.session.sleep(RETRY if step.label == "Check In" else 1.5)

    def run(self):
        """Return once a stay is running or the start was not recognised."""
        since = self.session.now()       # Last progress.
        world_since = previous = None
        gone = 0
        while True:
            self._frame = self.session.screen()
            step = read_entry(self._frame, self.vision, self.options)
            confirmed = _same(step, previous)
            previous = step
            now = self.session.now()
            if step is None:
                if "Check In" in self._sent:
                    gone += 1
                    if gone >= 2:
                        return
                # After "Go" the hotel is near, so the menu stays closed.
                elif "Go" not in self._sent and self.in_world(self._frame):
                    world_since = now if world_since is None else world_since
                    if now - world_since >= WORLD_STEADY:
                        self._send(Step("press", "Open the menu", key="esc"))
                        world_since = None
                        since = self.session.now()
                    else:
                        self.session.sleep(.3)
                    continue
                elif self.hand_over and not self._sent and now - since >= HAND_OVER:
                    return
            else:
                gone = 0
            world_since = None
            if confirmed and step.kind == "inside":
                return
            if confirmed and step.kind == "stop":
                self._stop(step.label)
            if confirmed and step.kind in ("click", "press", "scroll"):
                self._send(step)
                since, previous = self.session.now(), None
                continue
            if now - since > PAGE_LIMIT:
                self._stop("The way into the hotel is not clear"
                           + (f" ({step.label})." if step else ". Walk to the green carriage and start again."))
            self.session.sleep(.3)
