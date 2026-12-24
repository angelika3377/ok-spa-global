"""Find the two moving F prompts of a fight: the finisher ring and the QTE disc.

* Finisher: when an enemy is broken, an F keycap on a red disc with a white
  countdown ring appears on its body and moves with it.
* QTE: an F keycap in the middle of a large grey disc, anywhere on the screen.
  One kind wants F held until the disc is full, the other wants quick taps and
  flashes yellow at every tap.

An F keycap alone is not enough, because the open world shows it for every
"pick up" and "talk" prompt.  Neither prompt has text, so one reader serves
every client language.

Adapted from Xicheng-Z/ok-sp (AGPL-3.0), ``finisher.py`` (e841c7d) and
``qte.py`` (9e6f17d); the thresholds are the ones measured there.
"""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from src.frame_geometry import CAPTURE_WITH_TITLE_BAR, client_area


_KEYCAP = Path(__file__).resolve().parents[1] / "assets" / "battle" / "f_keycap_1920x1080.png"
_SIZE = (1920, 1080)
_MIN_WIDTH = 1280
_RATIO_RANGE = (1.70, 1.82)

# Half-size matching only picks candidates: half a pixel off costs a lot of score.
_ROUGH = 0.55

_FINISHER_ROWS = slice(80, 940)  # without the boss bar and the skill bar
_FINISHER_TRIES = 6
_FINISHER_KEY, _FINISHER_RED, _FINISHER_RING = 0.85, 0.80, 0.30
_GRID_Y, _GRID_X = np.mgrid[-20:21, -20:21]
_GRID_R = np.hypot(_GRID_X, _GRID_Y)
_RED_AREA = (_GRID_R > 9) & (_GRID_R < 14)
_RAY_ANGLES = np.deg2rad(np.arange(0, 360, 6))
_RAY_RADII = np.arange(12, 19.1, 0.5)
_RAY_Y = np.rint(20 + np.outer(np.sin(_RAY_ANGLES), _RAY_RADII)).astype(int)
_RAY_X = np.rint(20 + np.outer(np.cos(_RAY_ANGLES), _RAY_RADII)).astype(int)

_QTE_TRIES = 4
_QTE_KEY = 0.78
_QTE_EDGE = 12.0  # brightness step at the disc's rim, the same in every direction
_QTE_YELLOW = 40.0
_RIM_ANGLES = np.linspace(0, 2 * np.pi, 96, endpoint=False)
_RIM_RADII = np.arange(58, 90)
_RIM_X = np.outer(_RIM_RADII, np.cos(_RIM_ANGLES))
_RIM_Y = np.outer(_RIM_RADII, np.sin(_RIM_ANGLES))


def client_frame(frame):
    """The game picture without the title bar of a full-window capture."""
    if frame is not None and frame.shape[:2] == CAPTURE_WITH_TITLE_BAR:
        return client_area(frame, inset_sides=True)
    return frame


def reference_frame(frame):
    """The picture at 1920x1080, or None when it is not a usable 16:9 frame."""
    frame = client_frame(frame)
    if frame is None or frame.ndim != 3 or frame.shape[2] < 3:
        return None
    height, width = frame.shape[:2]
    if width < _MIN_WIDTH or not _RATIO_RANGE[0] <= width / height <= _RATIO_RANGE[1]:
        return None
    frame = frame[:, :, :3]
    if (width, height) == _SIZE:
        return frame
    return cv2.resize(frame, _SIZE, interpolation=cv2.INTER_AREA if width > _SIZE[0] else cv2.INTER_CUBIC)


@lru_cache(maxsize=1)
def _keycap():
    data = np.fromfile(_KEYCAP, np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)[4:32, 4:32]


@lru_cache(maxsize=None)
def _keycap_sized(size):
    return cv2.resize(_keycap(), (size, size), interpolation=cv2.INTER_AREA)


def _best(image, sizes):
    """(score, centre x, centre y) of the best keycap in a small full-size window."""
    best = (0.0, 0.0, 0.0)
    for size in sizes:
        if min(image.shape[:2]) < size:
            continue
        _, score, _, (x, y) = cv2.minMaxLoc(
            cv2.matchTemplate(image, _keycap_sized(size), cv2.TM_CCOEFF_NORMED))
        if score > best[0]:
            best = (score, x + size / 2, y + size / 2)
    return best


def _peaks(half_gray, size, tries, clear):
    """Top-left corners of the best rough matches in the half-size picture."""
    scores = cv2.matchTemplate(half_gray, _keycap_sized(size), cv2.TM_CCOEFF_NORMED)
    for _ in range(tries):
        _, top, _, (x, y) = cv2.minMaxLoc(scores)
        if top < _ROUGH:
            return
        yield x, y
        scores[max(0, y - clear):y + clear + 1, max(0, x - clear):x + clear + 1] = -1


def _finisher_surround(half, x, y):
    """(share of red around the key, share of the white ring that is visible)."""
    if not (20 <= x < half.shape[1] - 20 and 20 <= y < half.shape[0] - 20):
        return 0.0, 0.0
    patch = half[y - 20:y + 21, x - 20:x + 21].astype(np.int16)
    red = patch[..., 2] - np.maximum(patch[..., 0], patch[..., 1])
    rays = patch.min(axis=2)[_RAY_Y, _RAY_X]
    ring = rays.max(axis=1) - np.median(rays, axis=1) > 40
    return float(np.mean(red[_RED_AREA] > 25)), float(np.mean(ring))


def find_finisher(frame):
    """Centre of the finisher prompt in a ``reference_frame``, or None."""
    area = frame[_FINISHER_ROWS]
    half = cv2.resize(area, (area.shape[1] // 2, area.shape[0] // 2), interpolation=cv2.INTER_AREA)
    for left, top in _peaks(cv2.cvtColor(half, cv2.COLOR_BGR2GRAY), 13, _FINISHER_TRIES, 5):
        red, ring = _finisher_surround(half, left + 6, top + 6)
        if red < _FINISHER_RED or ring < _FINISHER_RING:
            continue
        x, y = 2 * (left + 6) + 1, 2 * (top + 6) + 1
        window = area[max(0, y - 20):y + 20, max(0, x - 20):x + 20]
        if _best(cv2.cvtColor(window, cv2.COLOR_BGR2GRAY), (25, 26, 27))[0] >= _FINISHER_KEY:
            return x, _FINISHER_ROWS.start + y
    return None


def _rim(image, x, y):
    return cv2.remap(image, (x + _RIM_X).astype(np.float32), (y + _RIM_Y).astype(np.float32),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)


def find_qte(frame):
    """Centre of the QTE disc in a ``reference_frame``, or None."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    half = cv2.resize(gray, (960, 540), interpolation=cv2.INTER_AREA)
    for left, top in _peaks(half, 14, _QTE_TRIES, 8):
        x0, y0 = max(0, 2 * left - 6), max(0, 2 * top - 6)
        score, x, y = _best(gray[y0:y0 + 42, x0:x0 + 42], (26, 28, 30))
        if score < _QTE_KEY:
            continue
        rings = _rim(gray, x0 + x, y0 + y)
        if np.abs(np.median(rings[4:] - rings[:-4], axis=1))[2:24].max() >= _QTE_EDGE:
            return round(x0 + x), round(y0 + y)
    return None


def qte_is_yellow(frame, center):
    """Whether the disc's rim is yellow, i.e. a tap was counted.  Orange fire is not."""
    blue, green, red = np.median(_rim(frame, *center)[2:10].reshape(-1, 3), axis=0)
    return bool(2 * green - blue - red >= _QTE_YELLOW)
