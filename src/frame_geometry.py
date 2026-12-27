"""Shared capture geometry for the 16:9 reference-frame features.

The game features are calibrated on a 1920x1080 client area, while ok-script
may return the raw 16:9 capture (for example 1280x720 or 2304x1296) or a
full-window capture that includes the Windows title bar.  This module owns the
title-bar shape and aspect-ratio policy once; callers keep their own
interpolation, dtype and error-reporting choices because those are part of the
individual vision pipelines.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

REF_WIDTH = 1920
REF_HEIGHT = 1080
REFERENCE_SIZE = (REF_WIDTH, REF_HEIGHT)

# Observed full-window WGC shape: 52 px title bar + 2 px left/right frame.
CAPTURE_WITH_TITLE_BAR = (1134, 1924)
CLIENT_TOP = 52
CLIENT_BOTTOM = 1132
CLIENT_LEFT = 2
CLIENT_RIGHT = 1922

# The 16:9 tolerance is shared by the calibrated readers and adapters.
ASPECT_RATIO = 16 / 9
ASPECT_TOLERANCE = 0.015


class ClientFrame(np.ndarray):
    """An ndarray view that carries its source client size and content rect."""

    def __array_finalize__(self, obj):
        if obj is None:
            return
        self.client_size = getattr(obj, "client_size", None)
        self.content_rect = getattr(obj, "content_rect", None)


@dataclass(frozen=True)
class FrameGeometry:
    """Where a normalized frame came from inside the full client area.

    ``client_size`` is the full client area ``(width, height)``; ``content_rect``
    is ``(left, top, right, bottom)`` of the 16:9 content inside it.
    """

    client_size: tuple[int, int]
    content_rect: tuple[int, int, int, int]


def attach_geometry(array, geometry):
    """Return ``array`` as a ClientFrame carrying ``geometry`` (or None)."""
    view = array.view(ClientFrame)
    if geometry is None:
        view.client_size = None
        view.content_rect = None
    else:
        view.client_size = geometry.client_size
        view.content_rect = geometry.content_rect
    return view


def geometry_of(frame):
    """Return the FrameGeometry attached to a frame, or None."""
    size = getattr(frame, "client_size", None)
    rect = getattr(frame, "content_rect", None)
    if size is None or rect is None:
        return None
    return FrameGeometry(tuple(size), tuple(rect))


def map_reference_point(x, y, reference_size, geometry):
    """Map a reference-frame point to relative coordinates of the full client.

    Without letterbox cropping this is simply ``x / ref_width, y / ref_height``.
    With a content rect, the point is mapped into the full client area so
    ``click_relative`` still lands on the recognized element.
    """
    ref_width, ref_height = reference_size
    if geometry is None:
        return x / ref_width, y / ref_height
    left, top, right, bottom = geometry.content_rect
    client_width, client_height = geometry.client_size
    content_x = left + (x / ref_width) * (right - left)
    content_y = top + (y / ref_height) * (bottom - top)
    return content_x / client_width, content_y / client_height


_DARK_BAND_MAX_VALUE = 24
_DARK_BAND_MIN_PIXELS = 2
_DARK_BAND_FRACTION = 0.002


def _dark_band_depth(lines, minimum):
    depth = 0
    for line in lines:
        if line.size == 0:
            break
        try:
            if float(np.max(line)) > _DARK_BAND_MAX_VALUE:
                break
        except (TypeError, ValueError):
            break
        depth += 1
    return depth if depth >= minimum else 0


def detect_letterbox(frame):
    """Return ``(left, top, right, bottom)`` content rect after dark bars, or None.

    Only solid dark bands on the outer edges (same threshold as the screenshot
    privacy guard) are removed.  Frames with no bars, or entirely dark frames,
    return None so the caller keeps its normal aspect-ratio rejection.
    """
    rgb = frame[..., :3] if frame.ndim == 3 else frame
    height, width = rgb.shape[:2]
    rows = min(height, max(_DARK_BAND_MIN_PIXELS, round(height * _DARK_BAND_FRACTION)))
    columns = min(width, max(_DARK_BAND_MIN_PIXELS, round(width * _DARK_BAND_FRACTION)))
    top = _dark_band_depth(rgb, rows)
    bottom = _dark_band_depth(rgb[::-1], rows)
    columns_view = rgb.swapaxes(0, 1)
    left = _dark_band_depth(columns_view, columns)
    right = _dark_band_depth(columns_view[::-1], columns)
    if not (top or bottom or left or right):
        return None
    if top + bottom >= height or left + right >= width:
        return None
    return left, top, width - right, height - bottom


class FrameGeometryError(ValueError):
    """The capture cannot be mapped to a 16:9 client area.

    ``reason`` is one of ``missing`` (no frame), ``invalid`` (not an image
    shape) or ``aspect`` (not a usable 16:9 viewport).
    """

    def __init__(self, reason: str, message: str = ""):
        self.reason = reason
        super().__init__(message or reason)


def client_area(frame, *, inset_sides: bool = False):
    """Return the 16:9 client portion of ``frame`` without resizing it.

    ``inset_sides`` also removes the two-pixel window frame.  The daily and
    estate readers were calibrated on that inset image; the card, coffee and
    training readers use the full-width title-bar crop before scaling.
    Raises :class:`FrameGeometryError` when the input is unusable.
    """
    if frame is None:
        raise FrameGeometryError("missing", "未捕获到游戏画面")
    shape = getattr(frame, "shape", None)
    if shape is None or len(shape) < 2:
        raise FrameGeometryError("invalid", "游戏画面格式无效")
    if tuple(shape[:2]) == CAPTURE_WITH_TITLE_BAR:
        rows = slice(CLIENT_TOP, CLIENT_BOTTOM)
        if inset_sides:
            frame = frame[rows, CLIENT_LEFT:CLIENT_RIGHT]
        else:
            frame = frame[rows]
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0:
        raise FrameGeometryError("aspect", "游戏客户区不是 16:9")
    ratio_ok = abs(width / height - ASPECT_RATIO) <= ASPECT_TOLERANCE
    content = (0, 0, width, height)
    if not ratio_ok:
        detected = detect_letterbox(frame)
        if detected is None:
            raise FrameGeometryError("aspect", "游戏客户区不是 16:9")
        left, top, right, bottom = detected
        content_width, content_height = right - left, bottom - top
        if content_width <= 0 or content_height <= 0:
            raise FrameGeometryError("aspect", "游戏客户区不是 16:9")
        if abs(content_width / content_height - ASPECT_RATIO) > ASPECT_TOLERANCE:
            raise FrameGeometryError("aspect", "游戏客户区不是 16:9")
        frame = frame[top:bottom, left:right]
        content = detected
    return attach_geometry(frame, FrameGeometry((width, height), content))


def resize_reference(
    frame,
    size: tuple[int, int] = REFERENCE_SIZE,
    *,
    interpolation: int = cv2.INTER_LINEAR,
    always: bool = False,
):
    """Resize an already validated client frame to ``size``.

    ``size`` is ``(width, height)`` like ``cv2.resize``.  With ``always=False``
    an already calibrated frame is returned unchanged; ``always=True`` keeps
    the historical always-resize behaviour of the estate reader.
    """
    height, width = frame.shape[:2]
    if not always and (width, height) == size:
        return frame
    resized = cv2.resize(frame, size, interpolation=interpolation)
    geometry = geometry_of(frame)
    if geometry is not None:
        return attach_geometry(resized, geometry)
    return resized
