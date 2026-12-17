"""Screen-recognition helpers for the Coffee Workshop UI.

The thresholds and crops mirror the reference ``coffee.py`` helpers.  All
templates are loaded from the project's ``assets/coffee/ui.npz`` relative to
this file, so importing the module never changes the process working
directory.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.template_vision import best_template_match

__all__ = [
    "UI",
    "UI_PATH",
    "match",
    "levels",
    "tile",
    "scores",
    "order",
    "selected",
    "locate_mark",
    "locate_arrow",
    "save",
]


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
UI_PATH = _PROJECT_ROOT / "assets" / "coffee" / "ui.npz"

with np.load(UI_PATH, allow_pickle=False) as _data:
    UI = {key: _data[key] for key in _data.files}

cv2.setNumThreads(2)

# Keep the original score while the template is already a confident match.
# Lower scores may be a bright/dim or slightly different-sized rendering of
# the same UI, so only those pay for the robust fallback.
_ROBUST_RETRY_BELOW = 0.9


def match(a, k):
    """Return the best normalized correlation for template ``k`` near its home."""
    x, y = UI[k + "xy"]
    t = UI[k]
    H, W = t.shape[:2]
    roi = a[y - 5 : y + H + 5, x - 10 : x + W + 10]
    raw = cv2.matchTemplate(roi, t, 5)
    raw_score = float(raw.max())
    if raw_score >= _ROBUST_RETRY_BELOW:
        return raw_score
    match_result = best_template_match(roi, t, threshold=_ROBUST_RETRY_BELOW)
    return raw_score if match_result is None else max(raw_score, match_result.score)


def levels(a):
    """Read the per-level star counts from the daily business list."""
    out = []
    for i in range(7):
        y = round(270 + 106.67 * i)
        if a[y - 38 : y + 6, 280:337].mean() < 155:
            break
        out.append(
            int(
                sum(
                    (a[y - 12 : y + 12, x - 13 : x + 13, 1] < 100).sum() > 90
                    for x in (97, 132, 168)
                )
            )
        )
    return out


def tile(j):
    """Return the 1920x1080 centre of ingredient tile ``j``."""
    return 1505 + 145 * (j % 3), 268 + 226 * (j // 3)


def scores(a, step):
    """Score every visible order icon against every product tile."""
    # 订单图标是当前选项的缩小版，按位置逐个对比，防止把相似颜色当成同一种材料。
    result = []
    for j in range(6 + step):
        x, y = tile(j)
        t = cv2.resize(
            a[y - 53 : y + 53, x - 51 : x + 51], (77, 80), interpolation=cv2.INTER_AREA
        )[5:-5, 5:-5]
        r = cv2.matchTemplate(a[210:330, 146:567], t, 5)
        result.append(
            [
                round(float(r[:, max(0, i * 101 + 2) : i * 101 + 40].max()), 3)
                for i in range(4)
            ]
        )
    return np.array(result).T


def order(a, step):
    """Infer the required tile indices from the current order panel."""
    s = scores(a, step)
    if not step:
        j = s[0, :3].argmax()
        if s[0, j] < 0.69:
            return None
        items = [int(j)]
        v = s[1:, 3:]
        k = np.unravel_index(v.argmax(), v.shape)
        if v[k] > 0.71:
            items.append(int(k[1] + 3))
        return items
    items = []
    for row in s[1:]:
        j = int(row.argmax())
        if row[j] > 0.71:
            items.append(j)
    return items


def selected(a, step):
    """Return the indices of visibly selected ingredient tiles."""
    out = []
    for j in range(6 + step):
        x, y = tile(j)
        x += 44
        y -= 43
        if (a[y - 8 : y + 8, x - 8 : x + 8, 1] > 145).sum() > 30:
            out.append(j)
    return out


def locate_mark(a):
    """Locate the exact-heat marker inside the reference ROI.

    Returns ``(value, (x, y))`` where ``y`` is relative to the ROI and the
    screen-space goal row is ``289 + y``.
    """
    roi = a[275:805, 1320:1460]
    r = cv2.matchTemplate(roi, UI["mark"], 5)
    _, val, _, loc = cv2.minMaxLoc(r)
    if float(val) >= _ROBUST_RETRY_BELOW:
        return val, loc
    result = best_template_match(roi, UI["mark"], threshold=_ROBUST_RETRY_BELOW)
    if result is None or result.mode == "raw":
        return val, loc
    return result.score, (result.x, result.y)


def locate_arrow(a):
    """Locate the foaming arrow inside the reference ROI.

    Returns ``(value, (x, y))`` where the screen-space arrow row is ``266 + y``.
    """
    roi = a[240:830, 1205:1270]
    m = cv2.matchTemplate(roi, UI["arrow"], 5)
    _, val, _, loc = cv2.minMaxLoc(m)
    if float(val) >= _ROBUST_RETRY_BELOW:
        return val, loc
    result = best_template_match(roi, UI["arrow"], threshold=_ROBUST_RETRY_BELOW)
    if result is None or result.mode == "raw":
        return val, loc
    return result.score, (result.x, result.y)


def save(a, name="state"):
    """Reference debug-save helper; the engine uses ``session.save`` instead."""
    cv2.imwrite(name + ".jpg", cv2.resize(a, (960, 540)))
