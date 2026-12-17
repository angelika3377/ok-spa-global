"""Offline, read-only diagnosis of a single screenshot.

Nothing in this module reads the game, sends input, or runs OCR.  It loads one
image, asks the existing ``RewardsReader`` vision helpers what a page looks
like, and saves a privacy-masked preview plus a JSON report under ``reports/``.
The source screenshot is never modified and never copied into the output.

Mask regions are relative to the image (``0..1``) so they apply to any capture
resolution.  ``DEFAULT_MASKS`` only covers the bottom-right UID / watermark
strip; pass ``--mask chat`` / ``--mask minimap`` or custom relative rectangles
when the capture shows those private areas as well.
"""
from __future__ import annotations

from pathlib import Path
import json

import cv2
import numpy as np

from src.daily_rewards_reader import HEIGHT, WIDTH, RewardsReader, gray, normalize_frame

# (name, x1, y1, x2, y2) with relative coordinates.
MASK_PRESETS = {
    "uid": (0.84, 0.95, 1.0, 1.0),        # UID / watermark, bottom-right
    "chat": (0.0, 0.68, 0.34, 1.0),       # in-game chat box, bottom-left of the world HUD
    "minimap": (0.0, 0.0, 0.20, 0.36),    # minimap, top-left
    "topbar": (0.60, 0.0, 1.0, 0.07),     # currency / nickname strip, top-right
}
DEFAULT_MASKS = ("uid",)
MOSAIC_BLOCK = 16

PASS_TABS = ("pass_tasks", "pass_track")


def parse_region(spec):
    """Return ``(name, x1, y1, x2, y2)`` for a preset name or ``x1,y1,x2,y2``.

    Raises ``ValueError`` for anything else; nothing is guessed.
    """
    text = str(spec).strip()
    if text in MASK_PRESETS:
        return (text,) + MASK_PRESETS[text]
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 4:
        raise ValueError(
            f"Unknown mask {spec!r}: use one of {', '.join(MASK_PRESETS)} "
            "or a relative rectangle x1,y1,x2,y2 inside 0..1.")
    try:
        x1, y1, x2, y2 = (float(part) for part in parts)
    except ValueError:
        raise ValueError(f"Mask {spec!r} is not a relative rectangle x1,y1,x2,y2.") from None
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        raise ValueError(f"Mask {spec!r} must satisfy 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1.")
    return ("custom", x1, y1, x2, y2)


def masks_from_args(specs, disable=False):
    """Resolve CLI mask arguments; ``disable`` wins and returns an empty tuple."""
    if disable:
        return ()
    return tuple(parse_region(spec) for spec in (specs or DEFAULT_MASKS))


def mosaic(image, box, block=MOSAIC_BLOCK):
    """Return a copy of ``image`` with the absolute pixel box mosaicked."""
    out = image.copy()
    height, width = out.shape[:2]
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    x1, y1 = max(0, min(width, x1)), max(0, min(height, y1))
    x2, y2 = max(0, min(width, x2)), max(0, min(height, y2))
    if x2 <= x1 or y2 <= y1:
        return out
    region = out[y1:y2, x1:x2]
    block = max(1, int(block))
    small = cv2.resize(region, (max(1, (x2 - x1) // block), max(1, (y2 - y1) // block)),
                       interpolation=cv2.INTER_AREA)
    out[y1:y2, x1:x2] = cv2.resize(small, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST)
    return out


def mask_private(image, regions=DEFAULT_MASKS):
    """Return a masked copy; ``image`` itself is never modified."""
    out = np.array(image, copy=True)
    height, width = out.shape[:2]
    for _name, x1, y1, x2, y2 in regions:
        out = mosaic(out, (round(x1 * width), round(y1 * height),
                           round(x2 * width), round(y2 * height)))
    return out


def _plain(value):
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (list,)):
        return [_plain(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _describe(name, result):
    """One readable line for a check result."""
    if "error" in result:
        return f"{name}: check failed ({result['error']})"
    value = result["value"]
    if name == "scene":
        return (f"scene: {value}" if value
                else "scene: unknown (no known reward-page or menu template matched)")
    if name == "world_hud":
        return "world HUD: detected" if value else "world HUD: not detected"
    if name == "menu":
        return "Esc menu: detected" if value else "Esc menu: not detected"
    if name == "roam_finished_task":
        if value is None:
            return ("roam finished task: not confirmed (no claim row on the page, "
                    "OCR is not used offline, or the page is not 城中漫游)")
        if not value:
            return "roam finished task: no claimable row"
        return f"roam finished task: claimable row {value[0]!r} at ({value[1]}, {value[2]})"
    if name == "roam_milestone":
        if value is None:
            return "roam activity milestone: not on the 城中漫游 page"
        if not value:
            return "roam activity milestone: no claimable milestone"
        return (f"roam activity milestone: {value[0]} points claimable at "
                f"({value[1]}, {value[2]})")
    if name == "roam_tier_100_collected":
        if value is None:
            return "roam 100-point tier: not on the 城中漫游 page"
        return "roam 100-point tier: collected mark shown" if value else "roam 100-point tier: not collected"
    if name.startswith("menu_point_"):
        which = name.rsplit("_", 1)[1]
        if value is None:
            return f"menu entry {which}: not found (or not on the Esc menu)"
        return f"menu entry {which}: at ({value[0]}, {value[1]})"
    if name in ("pass_tasks_reward", "pass_track_reward"):
        tab = name[:-len("_reward")]
        if value is None:
            return f"{tab} reward: not on that tab"
        if not value:
            return f"{tab} reward: no red dot"
        return f"{tab} reward: one-click collect at ({value[0]}, {value[1]})"
    if name == "stage_reward":
        if value is None:
            return "stage reward: not on the 阶段计划 page"
        if not value:
            return "stage reward: no claimable stage reward"
        return f"stage reward: claimable at ({value[0]}, {value[1]})"
    return f"{name}: {value}"


CHECKS = (
    ("scene", lambda reader, image, g: reader.scene(image)),
    ("world_hud", lambda reader, image, g: reader.world(g)),
    ("menu", lambda reader, image, g: reader.is_menu(g)),
    ("menu_point_pass", lambda reader, image, g: reader.menu_point(g, "pass")),
    ("menu_point_plan", lambda reader, image, g: reader.menu_point(g, "plan")),
    ("roam_finished_task", lambda reader, image, g: reader.finished_task(image)),
    ("roam_milestone", lambda reader, image, g: reader.milestone(image)),
    ("roam_tier_100_collected", lambda reader, image, g: reader.collected(image, 100)),
    ("pass_tasks_reward", lambda reader, image, g: reader.pass_reward(image, "pass_tasks")),
    ("pass_track_reward", lambda reader, image, g: reader.pass_reward(image, "pass_track")),
    ("stage_reward", lambda reader, image, g: reader.stage_reward(image)),
)


def diagnose(frame, reader=None, source=""):
    """Read a BGR frame with the existing vision helpers; never raises on a bad frame."""
    reader = reader or RewardsReader()
    report = {
        "source": Path(source).name if source else "",
        "width": None, "height": None, "usable": False,
        "normalized": None, "ocr": "not used (offline diagnosis is vision-only)",
        "checks": {}, "findings": [],
    }
    if frame is None or getattr(frame, "ndim", 0) != 3 or frame.shape[2] < 3:
        report["error"] = "not a color image"
        return report
    report["height"], report["width"] = int(frame.shape[0]), int(frame.shape[1])
    image = normalize_frame(frame)
    if image is None:
        report["error"] = "not a usable 16:9 color frame"
        return report
    report["usable"] = True
    report["normalized"] = [WIDTH, HEIGHT]
    g = gray(image)
    checks = {}
    for name, probe in CHECKS:
        try:
            checks[name] = {"value": _plain(probe(reader, image, g))}
        except Exception as exc:  # report, never crash the diagnosis
            checks[name] = {"error": f"{type(exc).__name__}: {exc}"}
    report["checks"] = checks
    report["findings"] = [_describe(name, checks[name]) for name, _ in CHECKS]
    return report


def read_image(path):
    """Read a color image from a path that may contain non-ASCII characters."""
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Could not read a color image from {path}")
    return image


def diagnose_file(path, out_dir, mask_regions=DEFAULT_MASKS):
    """Diagnose one file; write ``<stem>.masked.png`` and ``<stem>.json`` to ``out_dir``.

    Returns ``(report, masked_path, json_path)``.  The source image is only read.
    """
    path = Path(path)
    out_dir = Path(out_dir)
    image = read_image(path)
    report = diagnose(image, source=path.name)
    masked = mask_private(image, tuple(mask_regions))
    out_dir.mkdir(parents=True, exist_ok=True)
    masked_path = out_dir / f"{path.stem}.masked.png"
    json_path = out_dir / f"{path.stem}.json"
    ok, encoded = cv2.imencode(".png", masked)
    if not ok:
        raise ValueError("Could not encode the masked preview as PNG")
    encoded.tofile(str(masked_path))
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report, masked_path, json_path
