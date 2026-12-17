"""Robust, opt-in fallback for screenshot template matching.

The original OpenCV match is always tried first.  Only when it cannot reach
the caller's threshold do we pay for the slower lighting/scale tolerant pass:

* the ordinary correlation is retried over a small scale pyramid;
* a grayscale, light Gaussian high-pass (difference of Gaussians) correlation
  is evaluated at the same location;
* the two responses are combined with ``min`` pixel by pixel, so a bright or
  darkened frame can recover its score while a different button with merely
  the same outline cannot pass on edges alone.

All coordinates returned by this module are top-left corners in the input
image (the same convention as ``cv2.matchTemplate``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import cv2
import numpy as np


ROBUST_SCALES: tuple[float, ...] = (0.9, 0.95, 1.0, 1.05, 1.1)


@dataclass(frozen=True)
class RobustMatch:
    score: float
    x: int
    y: int
    width: int
    height: int
    scale: float = 1.0
    mode: str = "raw"


# id(template) -> (strong reference, {(scale, sigma): (scaled template, DoG template)})
_TEMPLATE_CACHE: dict[int, tuple[np.ndarray, dict[tuple[float, float], tuple[np.ndarray, np.ndarray]]]] = {}
_MAX_CACHED_TEMPLATES = 512


def _trim_channels(image: np.ndarray) -> np.ndarray:
    array = np.asarray(image)
    if array.ndim == 3:
        if array.shape[2] == 4:
            array = array[:, :, :3]
        elif array.shape[2] == 1:
            array = array[:, :, 0]
        elif array.shape[2] >= 3:
            array = array[:, :, :3]
    return np.ascontiguousarray(array)


def _gray_float(image: np.ndarray) -> np.ndarray:
    array = _trim_channels(image)
    if array.dtype != np.uint8:
        array = np.clip(array, 0, 255).astype(np.uint8)
    if array.ndim == 3:
        array = cv2.cvtColor(array, cv2.COLOR_BGR2GRAY)
    return array.astype(np.float32)


def _high_pass(gray: np.ndarray, sigma: float) -> np.ndarray:
    base = cv2.GaussianBlur(gray, (0, 0), 1.0)
    return base - cv2.GaussianBlur(base, (0, 0), sigma)


def _template_views(template: np.ndarray, scale: float, sigma: float) -> tuple[np.ndarray, np.ndarray]:
    key = (float(scale), float(sigma))
    cached = _TEMPLATE_CACHE.get(id(template))
    if cached is None or cached[0] is not template:
        if len(_TEMPLATE_CACHE) >= _MAX_CACHED_TEMPLATES:
            _TEMPLATE_CACHE.clear()
        views: dict[tuple[float, float], tuple[np.ndarray, np.ndarray]] = {}
        _TEMPLATE_CACHE[id(template)] = (template, views)
    else:
        views = cached[1]
    view = views.get(key)
    if view is not None:
        return view
    raw = _trim_channels(template)
    if raw.dtype != np.uint8:
        raw = np.clip(raw, 0, 255).astype(np.uint8)
    if scale != 1.0:
        interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
        raw = cv2.resize(raw, None, fx=scale, fy=scale, interpolation=interpolation)
        raw = np.ascontiguousarray(raw)
    dog = _high_pass(_gray_float(raw), sigma)
    view = (raw, dog)
    views[key] = view
    return view


def _response(image: np.ndarray, template: np.ndarray, *, fallback: float) -> np.ndarray:
    result = cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED)
    np.nan_to_num(result, copy=False, nan=fallback, posinf=fallback, neginf=fallback)
    return result


def _location_max(result: np.ndarray) -> tuple[float, tuple[int, int]]:
    _, score, _, location = cv2.minMaxLoc(result)
    return float(score), (int(location[0]), int(location[1]))


def _too_large(image: np.ndarray, template: np.ndarray) -> bool:
    return template.shape[0] > image.shape[0] or template.shape[1] > image.shape[1]


def best_template_match(
    image: np.ndarray,
    template: np.ndarray,
    *,
    threshold: float = 0.8,
    scales: Sequence[float] = ROBUST_SCALES,
) -> RobustMatch | None:
    """Return the best raw-or-robust match, preserving the raw result first.

    The robust pass only runs when the ordinary response is below
    ``threshold``.  A robust result never has a lower score than the raw one
    at the same scale.  ``None`` means the arrays are unusable (empty or the
    template is larger than the image).
    """

    if not isinstance(image, np.ndarray) or not isinstance(template, np.ndarray):
        return None
    if image.size == 0 or template.size == 0 or image.ndim not in (2, 3) or template.ndim not in (2, 3):
        return None
    raw_image = _trim_channels(image)
    raw_template = _trim_channels(template)
    if min(raw_template.shape[:2]) < 2 or _too_large(raw_image, raw_template):
        return None
    raw_response = _response(raw_image, raw_template, fallback=0.0)
    raw_score, raw_location = _location_max(raw_response)
    raw_height, raw_width = raw_template.shape[:2]
    best = RobustMatch(
        raw_score, raw_location[0], raw_location[1], raw_width, raw_height, 1.0, "raw",
    )
    if not np.isfinite(raw_score) or raw_score >= float(threshold):
        return best

    sigma = max(1.5, min(4.0, min(raw_height, raw_width) / 8.0))
    gray_image = _gray_float(image)
    dog_image = _high_pass(gray_image, sigma)
    for scale in scales:
        try:
            scaled_raw, scaled_dog = _template_views(template, float(scale), sigma)
        except cv2.error:
            continue
        if min(scaled_raw.shape[:2]) < 2 or _too_large(raw_image, scaled_raw) or _too_large(dog_image, scaled_dog):
            continue
        if scale == 1.0:
            raw_at_scale = raw_response
        else:
            raw_at_scale = _response(raw_image, scaled_raw, fallback=0.0)
        dog_response = _response(dog_image, scaled_dog, fallback=-1.0)
        combined = np.minimum(raw_at_scale, dog_response)
        score, location = _location_max(combined)
        if score > best.score:
            best = RobustMatch(
                score,
                location[0],
                location[1],
                int(raw_width * float(scale)),
                int(raw_height * float(scale)),
                float(scale),
                "robust",
            )
    return best


def _response_peaks(
    response: np.ndarray,
    threshold: float,
    *,
    width: int,
    height: int,
    scale: float,
    mode: str,
    limit: int = 32,
) -> list[RobustMatch]:
    work = response.copy()
    radius_x = max(2, width // 2)
    radius_y = max(2, height // 2)
    found: list[RobustMatch] = []
    while len(found) < limit:
        score, (x, y) = _location_max(work)
        if not np.isfinite(score) or score < threshold:
            break
        found.append(RobustMatch(float(score), x, y, width, height, scale, mode))
        x0, x1 = max(0, x - radius_x), min(work.shape[1], x + radius_x + 1)
        y0, y1 = max(0, y - radius_y), min(work.shape[0], y + radius_y + 1)
        work[y0:y1, x0:x1] = -1.0
    return found


def find_template_matches(
    image: np.ndarray,
    template: np.ndarray,
    *,
    threshold: float = 0.8,
    scales: Sequence[float] = ROBUST_SCALES,
    limit: int = 0,
) -> list[RobustMatch]:
    """Return defensive matches for callers that need all occurrences.

    Raw matches at scale 1 are returned unchanged when any exist.  Otherwise
    robust candidates from all scales are merged and de-duplicated.  Results
    are ordered by descending confidence.
    """

    if not isinstance(image, np.ndarray) or not isinstance(template, np.ndarray):
        return []
    if image.size == 0 or template.size == 0 or image.ndim not in (2, 3) or template.ndim not in (2, 3):
        return []
    raw_image = _trim_channels(image)
    raw_template = _trim_channels(template)
    if min(raw_template.shape[:2]) < 2 or _too_large(raw_image, raw_template):
        return []
    raw_height, raw_width = raw_template.shape[:2]
    raw_response = _response(raw_image, raw_template, fallback=0.0)
    raw_matches = _response_peaks(
        raw_response, float(threshold), width=raw_width, height=raw_height, scale=1.0, mode="raw",
    )
    if raw_matches:
        return raw_matches[:limit] if limit > 0 else raw_matches

    sigma = max(1.5, min(4.0, min(raw_height, raw_width) / 8.0))
    dog_image = _high_pass(_gray_float(image), sigma)
    candidates: list[RobustMatch] = []
    for scale in scales:
        try:
            scaled_raw, scaled_dog = _template_views(template, float(scale), sigma)
        except cv2.error:
            continue
        if min(scaled_raw.shape[:2]) < 2 or _too_large(raw_image, scaled_raw):
            continue
        raw_at_scale = raw_response if scale == 1.0 else _response(raw_image, scaled_raw, fallback=0.0)
        dog_response = _response(dog_image, scaled_dog, fallback=-1.0)
        if raw_at_scale.shape != dog_response.shape:
            continue
        combined = np.minimum(raw_at_scale, dog_response)
        candidates.extend(_response_peaks(
            combined,
            float(threshold),
            width=int(raw_width * float(scale)),
            height=int(raw_height * float(scale)),
            scale=float(scale),
            mode="robust",
        ))

    # Merge the same physical occurrence found at neighbouring scales.
    min_side = min(raw_width, raw_height)
    selected: list[RobustMatch] = []
    for candidate in sorted(candidates, key=lambda item: -item.score):
        cx, cy = candidate.x + candidate.width / 2.0, candidate.y + candidate.height / 2.0
        duplicate = False
        for kept in selected:
            kx, ky = kept.x + kept.width / 2.0, kept.y + kept.height / 2.0
            if abs(cx - kx) <= max(2.0, min_side * 0.25) and abs(cy - ky) <= max(2.0, min_side * 0.25):
                duplicate = True
                break
        if not duplicate:
            selected.append(candidate)
            if limit > 0 and len(selected) >= limit:
                break
    return selected
