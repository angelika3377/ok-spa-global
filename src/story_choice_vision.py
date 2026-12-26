"""Read the answer menu of a story dialogue by its icons.

Every answer starts with the same speech bubble, F sits beside the selected
answer, and a mouse-wheel icon joins F as soon as there is more than one
answer.  Counting icons works in every client language, while the answers
themselves are ordinary sentences that OCR cannot tell from subtitles.

Measured on 1920x1080 screenshots of the English client.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re

import cv2
import numpy as np

from src.f_prompt_vision import reference_frame


_ICONS = Path(__file__).resolve().parents[1] / "assets" / "story"

# Search areas at 1920x1080 as (left, top, right, bottom).
_LOG_AREA = (30, 40, 120, 120)
_ROWS_AREA = (1180, 380, 1300, 960)
# Relative to the bubble of the row: the icons left of it, the text right of it.
_KEY_AREA = (-105, -12, -50, 40)
_SCROLL_AREA = (-160, -12, -95, 40)
_TEXT_AREA = (26, -16, 430, 42)

# Dialogues score 0.94-1.00 and other screens up to 0.66.
_LOG_SCORE = 0.80
# Answers score 0.81-0.98, already used (greyed) ones included; others up to 0.53.
_BUBBLE_SCORE = 0.65
_KEY_SCORE = 0.65     # 0.71-0.97 beside the selected answer, 0.26 beside others
_SCROLL_SCORE = 0.45  # 0.62-1.00 in menus, up to 0.29 beside an only answer
_ROW_GAP = 40         # rows are 75 apart

_SPENDING = re.compile(
    r"\b(?:pay|buy|purchase|spend|consume|unlock|exchange|redeem|recharge|top[\s-]?up)\b"
    r"|支付|购买|消耗|解锁|充值|兑换",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ChoiceMenu:
    rows: int
    only: bool  # exactly one answer, selected and ready for F
    y: int      # top of the first bubble at 1920x1080
    text_image: np.ndarray  # picture of the first answer's text


@lru_cache(maxsize=None)
def template(name):
    data = np.fromfile(_ICONS / f"{name}_1920x1080.png", np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)


def _scores(gray, name, area):
    left, top, right, bottom = area
    return cv2.matchTemplate(gray[top:bottom, left:right], template(name), cv2.TM_CCOEFF_NORMED)


def _beside(gray, name, bubble, area):
    x, y = bubble
    left, top, right, bottom = area
    return float(_scores(gray, name, (x + left, y + top, x + right, y + bottom)).max())


def _bubbles(gray):
    scores = _scores(gray, "choice_bubble", _ROWS_AREA)
    found = []
    while True:
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score < _BUBBLE_SCORE:
            return sorted(found, key=lambda bubble: bubble[1])
        found.append((_ROWS_AREA[0] + x, _ROWS_AREA[1] + y))
        scores[max(0, y - _ROW_GAP):y + _ROW_GAP + 1] = -1.0


def read_choice_menu(frame):
    """The answer menu on screen, or None when no dialogue offers answers."""
    frame = reference_frame(frame)
    if frame is None:
        return None
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    if _scores(gray, "dialogue_log", _LOG_AREA).max() < _LOG_SCORE:
        return None
    bubbles = _bubbles(gray)
    if not bubbles:
        return None
    x, y = bubbles[0]
    only = (
        len(bubbles) == 1
        and _beside(gray, "choice_key", (x, y), _KEY_AREA) >= _KEY_SCORE
        and _beside(gray, "choice_scroll", (x, y), _SCROLL_AREA) < _SCROLL_SCORE
    )
    left, top, right, bottom = _TEXT_AREA
    text_image = np.ascontiguousarray(frame[y + top:y + bottom, x + left:x + right])
    return ChoiceMenu(len(bubbles), only, y, text_image)


def choice_is_safe(text):
    """Whether an answer was read and does not mention spending anything."""
    return bool(text.strip()) and not _SPENDING.search(text)
