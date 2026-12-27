"""OCR reader for the City Estate ordinary-income panel (16:9, Simplified Chinese).

All search rectangles and click points are expressed on a 1920x1080 reference
client area. They are the public-UI calibration used by the upstream ok-sp
project; they still need a first run on this repository's real game capture
before the claim option is enabled. The reader never invents missing numbers.
"""
import re
from unicodedata import normalize

import cv2
from ok import Box

from src.estate import (ASSIST, CITY, EMPTY, ESTATE, HOME, INCOME, MENU, ONE_KEY,
                        REPORT, UNKNOWN, EstateReading, EstateView)
from src.frame_geometry import (
    FrameGeometryError,
    REF_HEIGHT,
    REF_WIDTH,
    client_area,
    resize_reference,
)

INCOME_BUTTON = (317, 96, 428, 129)
CITY_BUTTON = (318, 552, 507, 623)
ESTATE_BUTTON = (414, 556, 631, 619)
ASSIST_PROMPT_REGION = (1520, 130, 1790, 215)
ASSIST_BUTTON = (1838, 170)  # round icon beside the prompt, same place in both languages
ASSIST_PROMPTS = {"assistancecompleteyoumayclaimrewards", "协助完成可领取奖励"}
REPORT_TITLE_REGION = (780, 170, 1130, 300)
ONE_KEY_REGION = (1080, 940, 1330, 1040)


def client(frame):
    """Return a 1920x1080 BGR image, or None for a non-16:9 client area."""
    try:
        image = client_area(frame, inset_sides=True)
    except FrameGeometryError:
        return None
    return resize_reference(
        image[:, :, :3],
        interpolation=cv2.INTER_CUBIC,
        always=True,
    )


def _unique(items):
    return items[0] if len(items) == 1 else None


def _center(box):
    return box.x + box.width / 2, box.y + box.height / 2


def numbers(words, left, top, right, bottom):
    values = [
        int(box.name.replace(",", "")) for box in words
        if left < _center(box)[0] < right and top < _center(box)[1] < bottom
        and re.fullmatch(r"\d{1,3}(?:,\d{3})+|\d{1,9}", box.name)
    ]
    return _unique(values)


def button_point(words, label, target):
    left, top, right, bottom = target
    points = [
        (round(_center(box)[0]), round(_center(box)[1]))
        for box in words
        if box.name == label and left < _center(box)[0] < right
        and top < _center(box)[1] < bottom
    ]
    return _unique(points)


def english_city_point(words):
    """Confirm adjacent menu tiles before targeting City Affairs."""
    def label(x, y):
        text = "".join(b.name.casefold() for b in sorted(words, key=lambda b: b.x)
                       if abs(_center(b)[0] - x) < 54 and abs(_center(b)[1] - y) < 26)
        return re.sub("[^a-z]", "", text)

    target = label(448, 599)
    anchors = ((448, 482, "cityevents"), (559, 482, "agenda"),
               (670, 482, "characters"), (559, 599, "inventory"),
               (670, 599, "commissions"))
    hits = sum(label(x, y) == name for x, y, name in anchors)
    if target == "cityaffairs" and hits >= 2:
        return (448, 596)
    if target in {"cityaffalrs", "cityafairs", "affairs"} and hits >= 3:
        return (448, 596)
    return None


def english_tile(words, rect):
    left, top, right, bottom = rect
    parts = [b for b in words if left < _center(b)[0] < right
             and top < _center(b)[1] < bottom]
    return "".join(b.name.casefold() for b in sorted(parts, key=lambda b: b.x))


def english_income_point(panel):
    candidates = [b for b in panel if b.name.casefold() == "available"]
    if len(candidates) != 1:
        return None
    return button_point(candidates, candidates[0].name, INCOME_BUTTON)


def _letters(text):
    return re.sub("[^a-z\u4e00-\u9fff]", "", text.casefold())


def assist_prompt_point(words):
    """The icon beside the finished-assistance message, only when all of it was read."""
    rows = sorted(words, key=lambda box: (round((_center(box)[1] - 150) / 25), box.x))
    return ASSIST_BUTTON if _letters("".join(box.name for box in rows)) in ASSIST_PROMPTS else None


def milestone_layout_unknown(words):
    """The milestone panel is mid-rearrange: neither its claim label nor its lower rows exist."""
    return not any(box.name == "可获得奖励" for box in words) and not any(box.y > 286 for box in words)


class EstateReader:
    """Scans one captured frame and returns an :class:`EstateReading`.

    ``task`` needs ``ocr(frame=..., threshold=...)`` and ``next_frame()``.
    """

    def __init__(self, task, threshold=0.75):
        self.task = task
        self.threshold = float(threshold)

    def _scan(self, image, x, y, right, bottom, zoom=2, pad=False):
        part = image[y:bottom, x:right]
        dx, dy = (10, 5) if pad else (0, 0)
        if pad:
            part = cv2.copyMakeBorder(part, dy, dy, dx, dx, cv2.BORDER_REPLICATE)
        part = cv2.resize(part, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
        found = []
        for box in self.task.ocr(frame=part, threshold=self.threshold) or ():
            text = "".join(normalize("NFKC", box.name or "").split())
            found.append(Box(x - dx + box.x / zoom, y - dy + box.y / zoom,
                             box.width / zoom, box.height / zoom,
                             box.confidence, text))
        return found

    @staticmethod
    def _names(words):
        return {box.name for box in words}

    def read(self, frame=None):
        if frame is None:
            frame = self.task.next_frame()
        if frame is None:
            return EstateReading(EstateView(), reason="capture")
        image = client(frame)
        if image is None:
            return EstateReading(EstateView(), reason="aspect")
        try:
            return self._read_client(image)
        except (cv2.error, IndexError, ValueError) as error:
            return EstateReading(EstateView(), reason=f"reader_error:{type(error).__name__}")

    def _read_assist_report(self, image):
        title = _letters("".join(box.name for box in sorted(
            self._scan(image, *REPORT_TITLE_REGION), key=lambda box: box.x)))
        if title not in ("assistancereport", "协助报告"):
            return None
        labels = [box for box in self._scan(image, *ONE_KEY_REGION, zoom=1.4)
                  if _letters(box.name) in ("quickassist", ONE_KEY)]
        point = button_point(labels, labels[0].name, ONE_KEY_REGION) if len(labels) == 1 else None
        return EstateReading(EstateView(REPORT), {ONE_KEY: point})

    def _assist_button(self, image):
        point = assist_prompt_point(self._scan(image, *ASSIST_PROMPT_REGION))
        if not point:
            # Thin lettering against bright buildings may lose a line at 2x.
            # Only retry when the notification dot beside the report is present.
            dot = image[121:151, 1851:1886, :3].astype("int16")
            if ((dot[:, :, 2] > 170) & (dot[:, :, 2] - dot[:, :, 1] > 65)
                    & (dot[:, :, 2] - dot[:, :, 0] > 70)).sum() >= 15:
                point = assist_prompt_point(self._scan(image, 1550, 126, 1794, 219, 3, pad=True))
        return {ASSIST: point} if point else {}

    def _read_client(self, image):
        panel = self._scan(image, 16, 32, 490, 251)
        title = self._names(box for box in panel if box.y < 86)
        english = english_tile(panel, (90, 42, 275, 91)) == "cityproperty"
        if "城市地产" not in title and not english:
            buttons = self._scan(image, 238, 385, 811, 660, 1.4)
            button_names = self._names(buttons)
            if "城中动向" in title:
                if "地产" in button_names:
                    return EstateReading(
                        EstateView(CITY), {"地产": button_point(buttons, "地产", ESTATE_BUTTON)})
                return EstateReading(EstateView(), reason="city_button")
            if "城中动向" in button_names and {"待办事项", "背包"} <= button_names:
                return EstateReading(
                    EstateView(MENU),
                    {"城中动向": button_point(buttons, "城中动向", CITY_BUTTON)})
            heading = (95, 42, 252, 92)
            tile = (444, 571, 591, 608)
            city = english_tile(panel, heading) == "cityaffairs"
            estate = english_tile(buttons, tile) == "property"
            if city or estate or len(buttons) < 3:
                if not city:
                    city = english_tile(self._scan(image, 98, 40, 260, 96, 3, pad=True),
                                        heading) == "cityaffairs"
                if city:
                    if not estate:
                        estate = english_tile(self._scan(image, 409, 568, 625, 611, 4, pad=True),
                                              tile) == "property"
                    if estate:
                        return EstateReading(EstateView(CITY), {"地产": (518, 590)})
                    return EstateReading(EstateView(), reason="city_button")
            point = english_city_point(buttons)
            if not point and len(buttons) >= 3:
                # Retry just the two label rows at a higher scale, excluding icons.
                rows = self._scan(image, 383, 457, 734, 504, 3, pad=True)
                rows += self._scan(image, 383, 572, 734, 625, 3, pad=True)
                point = english_city_point(rows)
            if point:
                return EstateReading(EstateView(MENU), {"城中动向": point})
            hud = self._scan(image, 20, 10, 380, 230)
            corner = self._scan(image, 1700, 0, 1915, 150)
            if "H" in self._names(hud) and self._names(corner) & {"Esc", "Alt"}:
                return EstateReading(EstateView(HOME))
            # Expanded shortcut bar moves Alt away from the top-right corner.
            small = cv2.resize(image, (1280, 720), interpolation=cv2.INTER_AREA)
            mini = self._scan(small, 0, 0, 320, 170)
            if english_tile(mini, (205, 18, 240, 52)) == "h":
                bar = self._scan(small, 685, 0, 1260, 93)
                keys = ((722, "alt"), (889, "f1"), (946, "f2"), (1002, "f3"), (1226, "esc"))
                if all(english_tile(bar, (x-20, 54, x+20, 86)) == key for x, key in keys):
                    return EstateReading(EstateView(HOME))
            # The English HUD lists its controls bottom right; menus do not.
            controls = {re.sub("[^a-z]", "", name.casefold())
                        for name in self._names(self._scan(image, 1680, 735, 1905, 1065))}
            if len(controls & {"grab", "inspect", "summon", "mount", "jump", "dash",
                               "walk", "function", "wheel"}) >= 3:
                return EstateReading(EstateView(HOME))
            return (self._read_assist_report(image)
                    or EstateReading(EstateView(), reason="page_unrecognized"))

        if "城中动向" in title:
            return EstateReading(EstateView(), reason="page_transition")

        def bright(x, y, right, bottom):
            return int((image[y:bottom, x:right].min(axis=2) > 214).sum())

        # Dark frames still OCR their underlying labels; income-flight animation
        # covers the normally dark progress bars.
        # The thin English title has about 60 bright pixels, the Chinese one far more.
        if bright(107, 42, 227, 88) < (40 if english else 60) or bright(145, 139, 221, 167) < 20:
            return EstateReading(EstateView(), reason="panel_loading")
        bright_bars = bright(267, 165, 424, 190) > 210 or bright(48, 165, 210, 187) > 340

        labels = [box.name for box in panel if 94 < _center(box)[1] < 131]
        timers = [match.groups() for text in labels
                  if (match := re.fullmatch(r"(\d{1,2}):([0-5]\d)后可领取收益", text))]
        ready = "当前可领取" in labels
        if english:
            ready = english_tile(panel, (302, 94, 440, 131)) == "available"
            countdown = english_tile(panel, (180, 94, 440, 131))
            pattern = r"(?:claimrevenuein|availablein|nextin|claimin)?(\d{1,2}):([0-5]\d)"
            timer = re.fullmatch(pattern, countdown)
            if not ready and not timer:
                # Retry only the countdown strip. Never infer a claim from this crop.
                strip = self._scan(image, 214, 93, 442, 133, 4, pad=True)
                timer = re.fullmatch(pattern, english_tile(strip, (214, 94, 440, 131)))
                if not timer:
                    digits = self._scan(image, 361, 96, 431, 128, 5, pad=True)
                    timer = re.fullmatch(r"(\d{1,2}):([0-5]\d)",
                                         english_tile(digits, (361, 96, 431, 128)))
            timers = [timer.groups()] if timer else []
        # A nearly full bar can be bright even on a stable cooldown screen.
        if bright_bars and not (english and timers and not ready):
            return EstateReading(EstateView(), reason="panel_animating")
        conflict = len(timers) > 1 or (ready and any("后可" in text or ":" in text for text in labels))
        unreadable = not ready and not timers and not conflict
        if unreadable and not english:
            return EstateReading(EstateView(), reason="claim_labels")
        cooldown = (int(timers[0][0]) * 60 + int(timers[0][1])
                    if len(timers) == 1 else None)

        side = self._scan(image, 22, 246, 482, 512, 1.65)
        plan = self._scan(image, 810, 10, 1120, 215)
        if english:
            if (english_tile(side, (60, 248, 239, 293)) != "milestone" or
                    english_tile(plan, (841, 125, 1080, 180)) != "planningstage"):
                return EstateReading(EstateView(), reason="panel_titles")
        elif "里程碑" not in self._names(side) or "计划阶段" not in self._names(plan):
            return EstateReading(EstateView(), reason="panel_titles")
        if milestone_layout_unknown(side):
            # A frame taken while the milestone panel is rearranging can show
            # the unchanged labels but not their real layout; never claim from it.
            return EstateReading(EstateView(), reason="milestone_layout")

        if unreadable:
            # Confirm navigation only. No button or values that could verify a receipt.
            return EstateReading(EstateView(ESTATE), self._assist_button(image),
                                 reason="claim_labels_unreadable")

        wallet = self._scan(image, 1420, 25, 1740, 110, 2.5)
        balance = tuple(numbers(wallet, x, 39, right, 82)
                        for x, right in ((1460, 1587), (1612, 1735)))

        amounts, rates = [], []
        for x, right in ((78, 230), (300, 437)):
            value = numbers(panel, x, 135, right, 171)
            if value is None:
                zoomed = self._scan(image, x, 133, right, 170, 3, pad=True)
                value = numbers(zoomed, x, 135, right, 171)
            if (value is None and bright(x, 138, right, 168) > 20
                    and bright(x, 138, right - 35, 168) < 12):
                value = self._read_zero(image, x, right)
            amounts.append(value)
            rates.append(_unique([
                int(match[1]) for box in panel
                if (35 if english and x == 78 else x) < _center(box)[0] < right and box.y > 171
                and (match := re.fullmatch(r"\+?(\d{1,6})/m" if english else r"\+?(\d{1,6})/分钟", box.name))
            ]))

        if cooldown is not None and None in rates and not english:
            return EstateReading(EstateView(), reason="rate_obscured")

        income_point = None
        if ready and not conflict:
            income_point = (english_income_point(panel) if english else
                            button_point(panel, INCOME, INCOME_BUTTON))
        view = EstateView(ESTATE, tuple(amounts), tuple(rates), balance,
                          ready, cooldown, conflict)
        return EstateReading(view, {INCOME: income_point, **self._assist_button(image)})

    def _read_zero(self, image, x, right):
        """Single-zero fallback: one high-confidence '0' row, never an inferred zero."""
        line = image[133:170, x:right]
        line = cv2.copyMakeBorder(line, 5, 5, 10, 10, cv2.BORDER_REPLICATE)
        line = cv2.resize(line, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        rows = [box for box in self.task.ocr(frame=line, threshold=0.93) or ()
                if box.confidence >= 0.93]
        if len(rows) == 1 and rows[0].name == "0":
            return 0
        return None
