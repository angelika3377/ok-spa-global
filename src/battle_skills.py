"""Read the E skill and Q ultimate icons of a fight and decide when to press.

The icon readers are ported from ok-spa 9fb3d3e (``src/axis/combat_vision.py``,
AGPL-3.0-or-later).  They use brightness and colour instead of one character's
artwork, and the icons carry no text, so one reader serves every character and
client language.  Positions are those of a 1920x1080 picture.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from src.activity_nav import load_templates
from src.frame_geometry import CAPTURE_WITH_TITLE_BAR, client_area

_SIZE = (1920, 1080)
_MIN_WIDTH = 1280
_WIDTH_RANGE = (1.75, 1.80)

# The E keycap proves that the skill bar is shown and tells its position: some
# fights draw the bar 60 pixels further right.  Measured: 0.68-0.87 in fights,
# at most 0.41 on other screens.
_KEYCAP = (1768, 897)
_KEYCAP_SCORE = 0.60
_KEYCAP_DRIFT = 8
_BAR_OFFSETS = (0, 60)

_Y, _X = np.ogrid[-68:69, -68:69]
_RADIUS = np.hypot(_X, _Y)
_SECTOR = ((np.arctan2(_Y, _X) + np.pi) * 8 / np.pi).astype(int) % 16
_INNER = slice(28, 109)
_EIGHTHS = [(_RADIUS[_INNER, _INNER] < 27) & (_SECTOR[_INNER, _INNER] // 2 == k) for k in range(8)]


@dataclass(frozen=True)
class SkillState:
    """True: lit and ready, False: clearly dark, None: cannot tell."""

    skill: bool | None = None
    ultimate: bool | None = None


def _normalize(frame):
    if frame is None or getattr(frame, "ndim", 0) != 3 or frame.shape[2] < 3:
        return None
    if frame.shape[:2] == CAPTURE_WITH_TITLE_BAR:
        frame = client_area(frame, inset_sides=True)
    height, width = frame.shape[:2]
    if width < _MIN_WIDTH or not _WIDTH_RANGE[0] <= width / height <= _WIDTH_RANGE[1]:
        return None
    frame = frame[:, :, :3]
    if (width, height) == _SIZE:
        return frame
    shrink = width > _SIZE[0]
    return cv2.resize(frame, _SIZE, interpolation=cv2.INTER_AREA if shrink else cv2.INTER_CUBIC)


def _patch(image, x, y, reach):
    """Square around a point; past the picture's edge its last pixels repeat."""
    rows = np.clip(np.arange(y - reach, y + reach + 1), 0, _SIZE[1] - 1)
    columns = np.clip(np.arange(x - reach, x + reach + 1), 0, _SIZE[0] - 1)
    return image[np.ix_(rows, columns)].astype(np.float32)


def _score(image, template, left, top, right, bottom):
    area = image[top:bottom, left:min(right, _SIZE[0])]
    if area.shape[0] < template.shape[0] or area.shape[1] < template.shape[1]:
        return 0.0, (0, 0)
    found = np.nan_to_num(cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED),
                          nan=0.0, posinf=0.0, neginf=0.0)
    _, score, _, at = cv2.minMaxLoc(found)
    return score, (left + at[0] + template.shape[1] // 2, top + at[1] + template.shape[0] // 2)


def _bar_offset(image, keycap):
    """How far the skill bar is moved from its usual place, or None without it."""
    x, y = _KEYCAP
    score, at = _score(image, keycap, x - 28, y - 27, x + 87, y + 31)
    if score < _KEYCAP_SCORE:
        return None
    dx, dy = at[0] - x, at[1] - y
    if abs(dy) > _KEYCAP_DRIFT or min(abs(dx - known) for known in _BAR_OFFSETS) > _KEYCAP_DRIFT:
        return None
    return dx, dy


def _read_ultimate(image, dx, dy, templates):
    def score(name, left, top, right, bottom):
        return _score(image, templates[name], left + dx, top + dy, right + dx, bottom + dy)[0]

    if score("combat_q_alt", 1656, 922, 1738, 1019) >= .76:
        return False  # second artwork, shown after the ultimate was used
    icon = _patch(image, 1694 + dx, 975 + dy, 68)
    high, low = icon.max(2), icon.min(2)
    colour = high - low

    def ring(values, inner, outer):
        part = (_RADIUS >= inner) & (_RADIUS < outer)
        return (np.bincount(_SECTOR[part], values[part], 16)
                / np.bincount(_SECTOR[part], minlength=16))

    # Ready: a bright coloured halo all the way round and a white symbol.
    glow = float(np.percentile(ring(high, 43, 50) - ring(high, 61, 67), 20))
    vivid = float(np.percentile(ring(colour, 43, 50), 20))
    white = np.count_nonzero(low[_RADIUS < 30] > 180)
    if glow >= 15 and vivid >= 40 and white >= 260:
        return True
    if (score("combat_q_lit", 1656, 922, 1738, 1019) >= .84
            and score("combat_q_key", 1639, 951, 1683, 1003) >= .76):
        return True
    return False if glow < 10 and vivid < 60 else None


def _read_skill(image, dx, dy, templates):
    if _score(image, templates["combat_e_lit"], 1775 + dx, 834 + dy, 1844 + dx, 909 + dy)[0] >= .77:
        return True
    # Ready: a white symbol, as bright as the keycap's letter beside it, on a
    # disc whose edge stays dark.
    low = _patch(image, 1805 + dx, 882 + dy, 40).min(2)
    far, soft = _RADIUS[_INNER, _INNER], cv2.blur(low, (3, 3))
    edge = float(np.percentile(low[(far > 30) & (far < 36)], 75))
    light = float(np.sort(soft[far < 27])[-150:].mean())
    key = np.sort(_patch(image, 1768 + dx, 898 + dy, 8).min(2), axis=None)
    letter, cap = float(key[-40:].mean()), float(key[len(key) // 2])
    stroke = sorted(float(np.sort(soft[part])[-19:].mean()) for part in _EIGHTHS)[2]
    lit = light >= 180 or (letter - cap >= 30 and stroke >= 1.15 * letter and stroke - edge >= 50)
    if lit:
        return True if edge < 170 else None
    return False if light <= 175 else None


def read_skills(frame):
    """Return the E and Q icon states; anything unclear is None, never lit."""
    image = _normalize(frame)
    if image is None:
        return SkillState()
    templates = load_templates()
    offset = _bar_offset(image, templates["combat_e_key"])
    if offset is None:
        return SkillState()
    return SkillState(_read_skill(image, *offset, templates),
                      _read_ultimate(image, *offset, templates))


class SkillTracker:
    """Turn icon readings of one skill into single key presses.

    An icon must be lit in two readings in a row.  After a press the key rests
    until the icon was dark for three readings.  An icon that simply stays lit
    is tried again after ``RETRY_SECONDS``: the game ignores a key pressed
    during some animations, and another character may have been switched in.
    """

    COOLDOWN_SECONDS = 0.45
    RETRY_SECONDS = 3.0
    DARK_READINGS = 3

    def __init__(self):
        self._lit_readings = 0
        self._dark_readings = 0
        self._pressed_at = None
        self._rest = 0.0

    def forget_readings(self):
        """Start the two-readings rule again; a recent press is remembered."""
        self._lit_readings = 0
        self._dark_readings = 0

    def update(self, lit):
        self._lit_readings = self._lit_readings + 1 if lit else 0
        self._dark_readings = self._dark_readings + 1 if lit is False else 0
        if self._dark_readings >= self.DARK_READINGS:
            self._rest = self.COOLDOWN_SECONDS

    def mark_pressed(self, now):
        self._pressed_at = now
        self._rest = self.RETRY_SECONDS

    def is_due(self, now):
        if self._lit_readings < 2:
            return False
        return self._pressed_at is None or now - self._pressed_at >= self._rest
