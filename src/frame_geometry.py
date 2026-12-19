"""Shared capture geometry for the 16:9 reference-frame features.

The game features are calibrated on a 1920x1080 client area, while ok-script
may return the raw 16:9 capture (for example 1280x720 or 2304x1296) or a
full-window capture that includes the Windows title bar.  This module owns the
title-bar shape and aspect-ratio policy once; callers keep their own
interpolation, dtype and error-reporting choices because those are part of the
individual vision pipelines.
"""
from __future__ import annotations

import cv2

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
    if (
        width <= 0
        or height <= 0
        or abs(width / height - ASPECT_RATIO) > ASPECT_TOLERANCE
    ):
        raise FrameGeometryError("aspect", "游戏客户区不是 16:9")
    return frame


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
    return cv2.resize(frame, size, interpolation=interpolation)
