"""Conservative readings for optional daily sign-in and mail pages.

Sign-in keeps its visible-label OCR.  The mailbox has no reliable OCR label on
its Esc-menu envelope shortcut, and its greyed-out "领取全部" is still read by
OCR as actionable.  Mailbox navigation and button state therefore use small
grayscale crops calibrated against real 1920x1080 frames.  A template must be
the unique sufficiently strong match in its expected region; additionally the
claim-all tone has to agree with the matched state and with a bright per-mail
indicator remaining after all-mail claims.  Otherwise the reading is unknown
and no input is authorized.  The runner still captures fresh frames and asks
for stable agreement before clicking.
"""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from src.daily_rewards_reader import HEIGHT, RewardsReader, WIDTH, gray

SIGNIN_TITLE = "开幕签到"
SIGNIN_EVENT_TAB = "十四日推演"
SIGNIN_STATES = ("待领取", "已领取", "待签到")
SIGNIN_ACTIONS = ("领取", "立即领取")

# English City Events pages: title word, its area, the label rows, and the label of
# each day card for every week the page can show.
ENGLISH_SIGNIN = {
    "opening": ("openingsignin", (1000, 105, 1260, 150),
                ((340, 612, 1260, 650),),
                (tuple((411 + round(129.5 * i), 630) for i in range(7)),)),
    "fortnight": ("fortnightofdeduction", (940, 140, 1230, 182),
                  ((655, 370, 1180, 400), (655, 551, 1180, 582)),
                  (((718, 385), (851, 385), (1050, 385),
                    (718, 566), (850, 566), (982, 566), (1114, 566)),
                   ((718, 385), (850, 385), (982, 385), (1114, 385),
                    (717, 567), (850, 567), (1049, 567)))),
}
ENGLISH_ENVELOPE = (943, 218)


def _letters(text):
    return re.sub("[^a-z]", "", text.casefold())

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "assets" / "daily" / "templates"
_MAIL_TEMPLATES = {
    "mail_anchor": "sp_auto_mail_anchor_1920x1080_107_46.png",
    "mail_footer": "sp_auto_mail_footer_1920x1080_114_962.png",
    "all_text": "sp_auto_all_text_1920x1080_333_966.png",
    "all_off": "sp_auto_all_off_1920x1080_333_966.png",
    "all_dim": "sp_auto_all_dim_1920x1080_337_967.png",
    "single_on": "sp_auto_single_on_1920x1080_1658_968.png",
}

# Single envelope shortcut in the top bar of the Esc menu: 1920x1080 crop.
MAIL_ENTRY_TEMPLATE = (
    Path(__file__).resolve().parent.parent
    / "assets" / "daily" / "mail_entry_1920x1080.png"
)
MAIL_ENTRY_THRESHOLD = .86
MAIL_ENTRY_BOX = (.7109, .2639, .7735, .3403)  # x1, y1, x2, y2 as frame fractions


@lru_cache(maxsize=8)
def _mail_entry_template(width, height):
    raw = cv2.imread(str(MAIL_ENTRY_TEMPLATE), cv2.IMREAD_GRAYSCALE)
    if raw is None or raw.size == 0 or width <= 0 or height <= 0:
        return None
    tw = max(1, round(raw.shape[1] * width / 1920))
    th = max(1, round(raw.shape[0] * height / 1080))
    if (tw, th) == (raw.shape[1], raw.shape[0]):
        return np.ascontiguousarray(raw)
    return cv2.resize(raw, (tw, th), interpolation=cv2.INTER_AREA)


@lru_cache(maxsize=64)
def _template(key, width, height):
    raw = cv2.imread(str(_TEMPLATE_DIR / _MAIL_TEMPLATES[key]), cv2.IMREAD_GRAYSCALE)
    if raw is None or raw.size == 0 or min(raw.shape) < 4 or width <= 0 or height <= 0:
        return None
    tw = max(1, round(raw.shape[1] * width / 1920))
    th = max(1, round(raw.shape[0] * height / 1080))
    if (tw, th) == (raw.shape[1], raw.shape[0]):
        return np.ascontiguousarray(raw)
    template = cv2.resize(raw, (tw, th), interpolation=cv2.INTER_AREA)
    return template if min(template.shape) >= 4 else None


def _region(values, width, height):
    """Convert a canonical 1920x1080 region to clipped frame pixels."""
    x1, y1, x2, y2 = values
    return (max(0, round(x1 * width / 1920)), max(0, round(y1 * height / 1080)),
            min(width, round(x2 * width / 1920)), min(height, round(y2 * height / 1080)))


def template_point(image, key, region, threshold):
    """Return a unique template centre inside ``region``, otherwise ``None``.

    A second non-overlapping peak above the same threshold makes the reading
    ambiguous and therefore unusable for either a click or a state decision.
    """
    if image is None or getattr(image, "ndim", 0) not in (2, 3):
        return None
    height, width = image.shape[:2]
    template = _template(key, width, height)
    if template is None:
        return None
    th, tw = template.shape
    x1, y1, x2, y2 = _region(region, width, height)
    roi = gray(image)[y1:y2, x1:x2]
    if roi.shape[0] < th or roi.shape[1] < tw:
        return None
    scores = cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED)
    scores = np.nan_to_num(scores, nan=-1.0, posinf=-1.0, neginf=-1.0)
    covered = np.zeros(scores.shape, dtype=bool)
    peak = None
    for flat in np.argsort(scores.ravel())[::-1]:
        if float(scores.flat[flat]) < threshold:
            break
        y, x = np.unravel_index(int(flat), scores.shape)
        if covered[y, x]:
            continue
        if peak is not None:
            return None
        peak = (x, y)
        covered[
            max(0, y - th // 2):min(scores.shape[0], y + th // 2 + 1),
            max(0, x - tw // 2):min(scores.shape[1], x + tw // 2 + 1),
        ] = True
    if peak is None:
        return None
    x, y = peak
    return (round(x1 + x + tw / 2), round(y1 + y + th / 2))


def _hit(image, key, region, threshold):
    return template_point(image, key, region, threshold) is not None


def mail_entry_point(image):
    """Return the envelope shortcut centre in the Esc menu, or ``None``.

    The template is matched in grayscale over a narrow top-bar region. A
    missing asset, a weak peak, a ROI too small for the template, or a second
    non-overlapping peak above the same threshold all fail closed.
    """
    if image is None or getattr(image, "ndim", 0) not in (2, 3):
        return None
    height, width = image.shape[:2]
    template = _mail_entry_template(width, height)
    if template is None:
        return None
    th, tw = template.shape
    x1 = max(0, round(width * MAIL_ENTRY_BOX[0]))
    y1 = max(0, round(height * MAIL_ENTRY_BOX[1]))
    x2 = min(width, round(width * MAIL_ENTRY_BOX[2]))
    y2 = min(height, round(height * MAIL_ENTRY_BOX[3]))
    roi = gray(image)[y1:y2, x1:x2]
    if roi.shape[0] < th or roi.shape[1] < tw:
        return None
    scores = cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED)
    scores = np.nan_to_num(scores, nan=-1.0, posinf=-1.0, neginf=-1.0)
    covered = np.zeros(scores.shape, dtype=bool)
    peak = None
    for flat in np.argsort(scores.ravel())[::-1]:
        if float(scores.flat[flat]) < MAIL_ENTRY_THRESHOLD:
            break
        y, x = np.unravel_index(int(flat), scores.shape)
        if covered[y, x]:
            continue
        if peak is not None:
            return None
        peak = (x, y)
        covered[
            max(0, y - th // 2):min(scores.shape[0], y + th // 2 + 1),
            max(0, x - tw // 2):min(scores.shape[1], x + tw // 2 + 1),
        ] = True
    if peak is None:
        return None
    x, y = peak
    return (round(x1 + x + tw / 2), round(y1 + y + th / 2))


@dataclass(frozen=True)
class SignInSnapshot:
    """A stable-looking sign-in page reading; ``unknown`` never authorizes input."""

    kind: str
    point: tuple[int, int] | None = None
    ready_x: int | None = None
    states: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class MailSnapshot:
    """Mailbox state.  ``ready`` is the only value that offers a click target."""

    kind: str
    point: tuple[int, int] | None = None
    label: str = ""


class DailyExtrasReader(RewardsReader):
    """Read sign-in by OCR and the mailbox by calibrated visual evidence."""

    #: Which English City Events page ``signin`` and ``signin_tab`` look for.
    signin_page = "opening"

    def english_events(self, image):
        """True on the English City Events hub, whichever event is selected."""
        words = self.words(image, 60, 25, 220, 62, .76, 2)
        return _letters("".join(s for s, _, _ in sorted(words, key=lambda w: w[1]))) == "cityevents"

    def _english_signin(self, image):
        title, area, bands, layouts = ENGLISH_SIGNIN[self.signin_page]
        shown = self.words(image, *area, .7, 2)
        if title not in _letters("".join(s for s, _, _ in sorted(shown, key=lambda w: w[1]))):
            return None
        words = [word for band in bands for word in self.words(image, *band, .7, 2)]

        def read(cards):
            return [_letters("".join(s for s, cx, cy in sorted(words, key=lambda w: w[1])
                                     if abs(cx - x) <= 55 and abs(cy - y) <= 12))
                    for x, y in cards]

        # The two weeks of the fortnight place their seven cards differently.
        readable = [(cards, names) for cards in layouts if all(names := read(cards))]
        if len(readable) != 1:
            return SignInSnapshot("unknown")
        cards, names = readable[0]
        later = ("signin", "tomorrow")
        ready = [i for i, name in enumerate(names) if name != "claimed" and name not in later]
        key = tuple(zip(names, (x for x, _ in cards)))
        if not ready:
            # "Sign In" and "Tomorrow" are the labels of days that have not come yet.
            return SignInSnapshot("waiting" if set(names) & set(later) else "done", states=key)
        day = ready[0]
        # Exactly one claimable card, with only claimed days before it.
        if (len(ready) != 1 or not names[day].startswith("claim")
                or any(name != "claimed" for name in names[:day])):
            return SignInSnapshot("unknown", states=key)
        return SignInSnapshot("ready", point=cards[day], ready_x=cards[day][0], states=key)

    def _english_mail(self, image):
        """Claim All counts only while it is lit and a mail shows its red dot."""
        dots = any(self.tpl.red(image, 365, y, 9) for y in range(80, 600, 9))
        label = self.words(image, 180, 640, 330, 670, .76, 2)
        if "".join(_letters(s) for s, _, _ in label) != "claimall":
            return MailSnapshot("idle")
        lit = float(gray(image)[640:670, 195:310].mean()) > 120
        if dots and lit:
            return MailSnapshot("ready", point=(253, 655), label="Claim All")
        return MailSnapshot("idle")

    def full_rows(self, image):
        return self.words(image, 0, 0, WIDTH, HEIGHT, .76, 1.0)

    def signin(self, image):
        """Return a sign-in snapshot, or ``None`` when this is not that page.

        Seven ordered card states are required.  Exactly one ``待领取`` card
        must have one matching claim button in its own column; otherwise the
        snapshot is ``unknown`` and the runner sends no input.
        """
        if self.english_events(image):
            return self._english_signin(image)
        rows = self.full_rows(image)
        if not any(text == SIGNIN_TITLE for text, _, _ in rows):
            return None
        states = [
            (text, x, y) for text, x, y in rows
            if text in SIGNIN_STATES and 250 <= x <= 1250 and 320 <= y <= 690
        ]
        ordered = sorted(states, key=lambda item: item[1])
        states_key = tuple((text, x) for text, x, _ in ordered)
        if len(ordered) != 7:
            return SignInSnapshot("unknown", states=states_key)
        if any(b[1] - a[1] < 35 for a, b in zip(ordered, ordered[1:])):
            return SignInSnapshot("unknown", states=states_key)
        ready = [item for item in ordered if item[0] == "待领取"]
        if not ready:
            kind = "waiting" if any(text == "待签到" for text, _, _ in ordered) else "done"
            return SignInSnapshot(kind, states=states_key)
        if len(ready) != 1:
            return SignInSnapshot("unknown", states=states_key)
        _, ready_x, ready_y = ready[0]
        actions = [
            (x, y) for text, x, y in rows
            if text in SIGNIN_ACTIONS and abs(x - ready_x) <= 65
            and abs(y - ready_y) <= 170
        ]
        if len(actions) != 1:
            return SignInSnapshot("unknown", ready_x=ready_x, states=states_key)
        return SignInSnapshot("ready", point=actions[0], ready_x=ready_x, states=states_key)

    def mail(self, image):
        """Read the English mailbox by OCR, the Chinese one from calibrated templates."""
        rows = self.full_rows(image) if self.task is not None else []
        if any(_letters(text) == "mail" and 60 <= x <= 110 and 30 <= y <= 56
               for text, x, y in rows) and any(
                   _letters(text) == "deleteread" and y > 630 for text, x, y in rows):
            return self._english_mail(image)
        if not _hit(image, "mail_anchor", (48, 22, 222, 115), .88):
            return None
        if not _hit(image, "mail_footer", (79, 939, 251, 1026), .85):
            return None
        ready = template_point(image, "all_text", (286, 942, 476, 1025), .87)
        dim = template_point(image, "all_off", (286, 942, 476, 1025), .83)
        dim = dim or template_point(image, "all_dim", (291, 941, 461, 1024), .85)
        height, width = image.shape[:2]
        x1, y1, x2, y2 = _region((298, 965, 326, 999), width, height)
        if x2 <= x1 or y2 <= y1:
            return MailSnapshot("unknown")
        luminance = float(image[y1:y2, x1:x2, :3].mean())
        if ready is not None and dim is None and luminance > 160:
            return MailSnapshot("ready", point=ready, label="领取全部")
        if ready is None and dim is not None and luminance < 92:
            # A per-message claim control can remain bright after all-read only.
            if _hit(image, "single_on", (1540, 938, 1840, 1027), .87):
                return MailSnapshot("unknown")
            return MailSnapshot("done")
        return MailSnapshot("unknown")

    def menu_entry(self, image, kind):
        """Locate an unambiguous monthly-events or mailbox entry in the Esc menu."""
        if kind not in ("signin", "mail") or not self.is_menu(gray(image)):
            return None
        rows = self.full_rows(image)
        if self._english_menu(gray(image)):
            if kind == "mail":
                # The envelope has no label; the tiles read above fix its place.
                x, y = ENGLISH_ENVELOPE
                icon = gray(image)[y - 12:y + 12, x - 15:x + 15]
                return (x, y) if int((icon > 140).sum()) >= 60 else None
            found = [(x, y) for text, x, y in rows
                     if _letters(text) == "cityevents" and 260 <= x <= 335 and 305 <= y <= 338]
            return found[0] if len(found) == 1 else None
        if kind == "signin":
            labels = ("活动", "活动中心")
            candidates = [
                (x, y) for text, x, y in rows
                if text in labels and 90 <= x <= 470 and 310 <= y <= 510
            ]
        else:
            return mail_entry_point(image)
        return candidates[0] if len(candidates) == 1 else None

    def signin_tab(self, image):
        """Locate the 开幕签到 tab on the events hub, never from a random HUD word."""
        if self.english_events(image):
            title = ENGLISH_SIGNIN[self.signin_page][0]
            found = [(x, y) for text, x, y in self.words(image, 40, 90, 215, 660, .7, 2)
                     if title in _letters(text)]
            return found[0] if len(found) == 1 else None
        rows = self.full_rows(image)
        if not any(text == SIGNIN_EVENT_TAB for text, _, _ in rows):
            return None
        candidates = [
            (x, y) for text, x, y in rows
            if text == SIGNIN_TITLE and 20 <= x <= 400 and 120 <= y <= 370
        ]
        return candidates[0] if len(candidates) == 1 else None
