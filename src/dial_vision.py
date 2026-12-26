"""Read the timing dial of Cynthia II's skill (Cakeball's Frolic).

While she bounces, a cat-eared dial with an E keycap is drawn at a fixed place
right of the screen centre.  A white-tipped pointer starts at the top and runs
clockwise; pressing E while it is over the pale yellow arc gives the stronger
bounce, pressing it anywhere else ends the skill.  On the last bounce the whole
circle is yellow and any moment is good.

The dial has no text, so one reader serves every client language.  Angles are
degrees clockwise from the top.
"""

from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from src.frame_geometry import CAPTURE_WITH_TITLE_BAR, client_area


# Dial centre relative to a 16:9 frame; radii are fractions of its width.
_CENTER = (0.6245, 0.476)
_UNIT = 0.13 / 320
_WIDTH_RANGE = (1.70, 1.82)
_MIN_WIDTH = 1280
_MAX_RADIUS = 145
_BODY = slice(112, 121)    # reddish outer ring, outside the yellow track
_TRACK = slice(100, 105)   # the track that carries the yellow arc
_TIP_BASE, _TIP_POINT = 93, 132   # radial extent of the white pointer tip
_HEART = slice(36, 53)            # yellow-green ornament on the tip's side
_HEART_HALF_WIDTH = 16

_MIN_BODY = 0.72
_FULL_TRACK = 0.90
_ARC_RANGE = (70, 150)
_MAX_GAP = 26
_MIN_TIP_SCORE = 110
_TIP_HALF_WIDTH = 10
_MAX_GROOVE_GREEN = 125


@dataclass(frozen=True)
class DialReading:
    pointer: float
    zone_start: float
    zone_length: float
    full: bool = False

    @property
    def zone_center(self):
        return (self.zone_start + self.zone_length / 2) % 360

    @property
    def in_zone(self):
        return self.full or (self.pointer - self.zone_start) % 360 <= self.zone_length

    def degrees_to(self, angle):
        """Clockwise travel left until the pointer reaches ``angle``."""
        return (angle - self.pointer) % 360


def _unwrap(frame):
    height, width = frame.shape[:2]
    unit = width * _UNIT
    cx, cy = width * _CENTER[0], height * _CENTER[1]
    reach = int(np.ceil(_MAX_RADIUS * unit)) + 2
    left, top = int(cx) - reach, int(cy) - reach
    crop = frame[top:top + 2 * reach + 1, left:left + 2 * reach + 1, :3]
    angles = np.deg2rad(np.arange(360, dtype=np.float32))
    radii = np.arange(_MAX_RADIUS, dtype=np.float32) * unit
    map_x = (cx - left + np.outer(np.sin(angles), radii)).astype(np.float32)
    map_y = (cy - top - np.outer(np.cos(angles), radii)).astype(np.float32)
    return cv2.remap(crop, map_x, map_y, cv2.INTER_LINEAR).astype(np.int16)


@lru_cache(maxsize=1)
def _tip_template():
    """Weights of the white arrowhead: wide at the ring, a point outside it.

    The dark sides and the empty space past the point count against a match, so
    a thin white line crossing the dial (an enemy's health bar, a damage
    number) scores far below the real tip.
    """
    radii = np.arange(_TIP_BASE, _MAX_RADIUS)
    offsets = np.arange(-_TIP_HALF_WIDTH, _TIP_HALF_WIDTH + 1)
    half = np.interp(radii, (_TIP_BASE, _TIP_POINT), (5.0, 1.0))
    distance = np.abs(offsets)[:, None]
    inside = (distance <= half) & (radii < _TIP_POINT - 4)
    outside = ((distance >= half + 3) & (radii < _TIP_POINT)) | (
        (radii > _TIP_POINT + 4) & (distance <= 3))
    return inside / inside.sum() - outside / outside.sum()


def _tip_scores(polar):
    """Pointer match for every angle: the white arrowhead plus the ornament.

    The ornament is yellow-green, a colour that neither white overlays nor the
    dial itself have near the centre.
    """
    white = polar[:, _TIP_BASE:].min(axis=2).astype(np.float32)
    scores = np.zeros(360, dtype=np.float32)
    for row, weights in enumerate(_tip_template()):
        scores += np.roll(white, _TIP_HALF_WIDTH - row, axis=0) @ weights.astype(np.float32)
    heart = polar[:, _HEART]
    green = np.clip(heart[:, :, 1] - heart[:, :, 0], 0, 60).mean(axis=1).astype(np.float32)
    width = 2 * _HEART_HALF_WIDTH + 1
    padded = np.concatenate((green[-_HEART_HALF_WIDTH:], green, green[:_HEART_HALF_WIDTH]))
    return scores + 2.0 * np.convolve(padded, np.ones(width) / width, "valid")


def _longest_run(mask):
    """(start, length) of the longest circular run, bridging pointer-wide gaps."""
    hits = np.flatnonzero(mask)
    if hits.size == 0:
        return 0, 0
    steps = np.diff(np.append(hits, hits[0] + 360))
    breaks = np.flatnonzero(steps > _MAX_GAP)
    if breaks.size == 0:
        return 0, 360
    best = (0, 0)
    for index, at in enumerate(breaks):
        start = hits[(at + 1) % hits.size]
        end = hits[breaks[(index + 1) % breaks.size]]
        length = int((end - start) % 360) + 1
        if length > best[1]:
            best = (int(start), length)
    return best


def read_dial(frame):
    """Return the dial's pointer and yellow zone, or None when it is not shown."""
    if frame is None or frame.ndim != 3 or frame.shape[2] < 3:
        return None
    if frame.shape[:2] == CAPTURE_WITH_TITLE_BAR:
        frame = client_area(frame, inset_sides=True)
    height, width = frame.shape[:2]
    if width < _MIN_WIDTH or not _WIDTH_RANGE[0] <= width / height <= _WIDTH_RANGE[1]:
        return None
    polar = _unwrap(frame)

    body = polar[:, _BODY].mean(axis=1)
    blue, green, red = body.T
    reddish = (red > 85) & (red - green > 28) & (red - blue > 18)
    if reddish.mean() < _MIN_BODY:
        return None

    track = polar[:, _TRACK].mean(axis=1)
    blue, green, red = track.T
    yellow = (red > 215) & (green > 185) & (red - blue > 35)

    score = _tip_scores(polar)
    peak = int(score.argmax())
    if score[peak] < _MIN_TIP_SCORE:
        return None
    near = np.arange(-3, 4)
    weights = np.clip(score[(peak + near) % 360] - score[peak] * 0.6, 0, None)
    pointer = float((peak + (near * weights).sum() / weights.sum()) % 360)

    beside_tip = np.arange(peak - _TIP_HALF_WIDTH, peak + _TIP_HALF_WIDTH + 1) % 360
    yellow[beside_tip] = False  # bridged again below when it is inside the arc
    if yellow.sum() >= _FULL_TRACK * (360 - beside_tip.size):
        return DialReading(pointer, 0.0, 360.0, full=True)
    start, length = _longest_run(yellow)
    if not _ARC_RANGE[0] <= length <= _ARC_RANGE[1]:
        return None
    # Outside the arc the track is an empty dark groove.  A flash after a press
    # or orange scenery is bright there as well.
    outside = np.ones(360, dtype=bool)
    outside[(start + np.arange(-8, length + 8)) % 360] = False
    outside[beside_tip] = False
    if yellow[outside].sum() > 6 or (green[outside] < _MAX_GROOVE_GREEN).mean() < 0.80:
        return None
    return DialReading(pointer, float(start), float(length))
