"""Vision for the daily reward pages (城中漫游 / 侦探行令 / 阶段计划).

The page layout follows the 1280x720 normalized viewport used by the upstream
ok-sp daily route.  ``assets/daily/ui.npz`` keeps only the public game-UI
template patches needed to locate controls (todo/roam tabs, reward red dots,
one-click buttons, Esc-menu entries); no upstream code is included.

Every helper is a pure reading of one frame.  The runner decides what to click
and re-reads a fresh frame before sending any input.
"""
from functools import lru_cache
from pathlib import Path
import re
from unicodedata import normalize as _unicode_normalize

import cv2
import numpy as np

from src.frame_geometry import FrameGeometryError, client_area

WIDTH = 1280
HEIGHT = 720
PASS = ("pass_tasks", "pass_track")
# Detective's Gauntlets on the English client, in the order of the cards.  The
# weekly Case Review uses a separate party flow and is not offered.
GAUNTLET_CATEGORIES = {
    "Daily Routine": ("Combat Training", "Motive Analysis", "Funds Gathering"),
    "Potential Exploration": (
        "Experimentum Ignis", "Experimentum Glaciei", "Experimentum Fulminis",
        "Experimentum Gravitatis", "Experimentum Radiationis", "Experimentum Albi",
        "Experimentum Ferruginis"),
    "Implement Overhaul": (
        "Wolf King's Hunt", "Superintendence", "Rebels' Turmoil", "Stonefall Artillery"),
    "Method Mastery": (
        "Hero's Path", "Guardian's Resilience", "Outlaw's Determination",
        "Victim's Decree", "Saviour's Aid", "Witness's Verdict"),
}
GAUNTLET_CATEGORY = {name: category for category, names in GAUNTLET_CATEGORIES.items()
                     for name in names}
VITALITY_TARGETS = tuple(GAUNTLET_CATEGORY)
TEMPLATES_PATH = Path(__file__).resolve().parent.parent / "assets" / "daily" / "ui.npz"

# Keycap crops used by world_key.  Alt is contextual and Tab drops below the
# match cutoff after some UI pages close, while H stays sharp on real world
# captures (and is absent from menu/receipt captures).
_KEYCAPS = {
    "mini_alt": (5, 4, 37, 15),
    "mini_tab": (58, 4, 84, 16),
    "mini_h": (40, 5, 53, 19),
}
_WORLD_KEYS = ("mini_h",)

# The 1920x1080 client resampled to 1280x720 keeps the Tab keycap at .844-.850
# on real world captures; receipt and menu captures stay below .32.
_KEYCAP_MATCH = .80


_ENGLISH_CONTROLS = {"grab", "inspect", "summon", "mount", "jump", "dash", "walk",
                     "function", "wheel"}


def _letters(text):
    return re.sub("[^a-z]", "", text.casefold())


def normalize_frame(frame):
    """Return a BGR 1280x720 client image, or None when the frame is unusable."""
    if frame is None or getattr(frame, "ndim", 0) != 3 or frame.shape[2] < 3:
        return None
    try:
        client = client_area(frame, inset_sides=True)
    except FrameGeometryError:
        return None
    height, width = client.shape[:2]
    image = client[:, :, :3]
    if image.dtype != np.uint8:
        image = np.clip(image, 0, 255).astype(np.uint8)
    if (width, height) != (WIDTH, HEIGHT):
        image = cv2.resize(image, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(image)


def gray(image):
    return image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def number(text):
    """Normalize OCR punctuation the same way the progress regex expects."""
    return re.sub(r"\s+", "", text).replace("×", "x").replace("X", "x").replace("：", ":")


@lru_cache(maxsize=4)
def load_templates(path=TEMPLATES_PATH):
    return Templates(path)


class Templates:
    """Grayscale template patches with their 1280x720 anchor positions."""

    def __init__(self, path=TEMPLATES_PATH):
        with np.load(path, allow_pickle=False) as data:
            self.bank = {name: np.ascontiguousarray(data[name]) for name in data.files}
        self.keycaps = {}
        for name, (x1, y1, x2, y2) in _KEYCAPS.items():
            template = np.ascontiguousarray(self.bank[name][y1:y2, x1:x2])
            x, y = (int(v) for v in self.bank["xy_" + name])
            self.keycaps[name] = (template, (x + x1, y + y1))

    def visible(self, g, key, q=0.77, box=None, *, dimmed=False):
        template = self.bank[key]
        h, w = template.shape
        if box is None:
            x, y = (int(v) for v in self.bank["xy_" + key])
            box = (max(0, x - 5), max(0, y - 5), x + w + 5, y + h + 5)
        return self._visible(g, template, box, q, dimmed)

    def _visible(self, g, template, box, threshold, dimmed=False):
        h, w = template.shape
        x, y, right, bottom = (int(v) for v in box)
        x, y = max(0, x), max(0, y)
        roi = g[y:bottom, x:right]
        if roi.shape[0] < h or roi.shape[1] < w:
            return False
        _, value, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED))
        # Correlation alone also matches a disabled or dimmed control behind a modal.
        if value < threshold:
            return False
        patch = roi[v:v + h, u:u + w]
        if dimmed:
            return .18 * template.std() < patch.std() < .72 * template.std()
        return patch.std() > template.std() * .72 and patch.max() >= template.max() * .74

    def locate(self, g, key, box, q=0.73):
        template = self.bank[key] if isinstance(key, str) else key
        return self._locate(g, template, box, q)

    def _locate(self, g, template, box, threshold):
        h, w = template.shape
        x, y, right, bottom = (int(v) for v in box)
        x, y = max(0, x), max(0, y)
        roi = g[y:bottom, x:right]
        if roi.shape[0] < h or roi.shape[1] < w:
            return None
        _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED))
        if score >= threshold and roi[v:v + h, u:u + w].std() >= max(4, .43 * template.std()):
            return x + u + w // 2, y + v + h // 2
        return None

    def world_key(self, g, key):
        if self.visible(g, key, .70):
            return True
        template, (x, y) = self.keycaps[key]
        h, w = template.shape
        box = (max(0, x - 5), max(0, y - 5), x + w + 5, y + h + 5)
        return self._visible(g, template, box, _KEYCAP_MATCH)

    @staticmethod
    def red(img, x, y, size=7):
        part = img[max(0, y - size):y + size + 1, max(0, x - size):x + size + 1]
        if part.ndim != 3 or part.shape[2] < 3:
            return False
        b, g, r = cv2.split(part[:, :, :3])
        return int(np.count_nonzero((r > 183) & (g < 112) & (b < 98))) >= 8


class RewardsReader:
    """Reads reward-page state from one 1280x720 color frame.

    ``task`` is only needed for OCR (the finished-task rows on 城中漫游); it
    must provide ``ocr(frame=..., threshold=...)`` returning ``Box`` objects.
    """

    def __init__(self, task=None, templates=None, templates_path=TEMPLATES_PATH):
        self.task = task
        self.tpl = templates if templates is not None else load_templates(templates_path)

    # ---- navigation -------------------------------------------------
    def scene(self, img):
        g = gray(img)
        has = self.tpl.visible
        # Newer clients show a much larger 已获得 title instead of the old
        # got + dismiss pair.  Both are receipts and use the same dismissal.
        if has(g, "got_large", .74) or (has(g, "got") and has(g, "dismiss", .68)):
            return "got"
        if self.task is not None and g[185:320].mean() < 65 and g[141:172, 560:720].std() > 10:
            title = self.words(img, 560, 141, 720, 172, .8, 3)
            if any(s.casefold() == "obtained" and abs(x - 640) <= 20 for s, x, _ in title):
                prompt = self.words(img, 530, 641, 750, 681, .75, 3)
                if any(s.casefold() == "pressanywheretoclose" and abs(x - 640) <= 25
                       for s, x, _ in prompt):
                    return "got"
        if has(g, "pass_tasks") and has(g, "task_tab", .70):
            return "pass_tasks"
        if has(g, "pass_track") and has(g, "track_tab", .70):
            return "pass_track"
        if self.task is not None:
            track = has(g, "track_tab", .70)
            tasks = has(g, "task_tab", .70)
            if track != tasks:
                header = self.words(img, 62, 15, 295, 75, .78, 3)
                title = "".join(s for s, x, y in sorted(header, key=lambda row: row[1])
                                if 22 <= y <= 43)
                if re.sub("[^a-z]", "", title.casefold()) == "truthfinderswarrant":
                    if track and any(s.casefold() == "journal" and y > 43 for s, x, y in header):
                        return "pass_track"
                    if tasks and not any(s.casefold() == "journal" for s, _, _ in header):
                        return "pass_tasks"
        if has(g, "pass_up", .79):
            return "pass_up"
        todo = has(g, "todo", .70)
        if has(g, "levels", .68):
            if todo and has(g, "roam"):
                return "roam"
            if self._english_roam(img):
                return "roam"
        if todo:
            return "todo"
        if has(g, "plan") and has(g, "plan_bar"):
            return "plan"
        if self.task is not None and g[32:57, 65:157].std() > 8:
            title = self.words(img, 55, 17, 210, 74, .75, 2.5)
            if any(s.casefold() == "phaseplan" for s, _, _ in title):
                bar = self.words(img, 385, 87, 610, 127, .75, 2.5)
                if any(s.casefold() == "completedevents" for s, _, _ in bar):
                    return "plan"
        return ""

    def world(self, g):
        # The Alt keycap is only shown while a contextual prompt exists, so it
        # is not required.
        return (all(self.tpl.world_key(g, key) for key in _WORLD_KEYS)
                or self._english_world(g))

    def _english_world(self, g):
        """The English HUD lists its controls bottom right; no menu or fight does."""
        if self.task is None:
            return False
        found = {_letters(s) for s, _, _ in self.words(g, 1120, 490, 1270, 710, .7, 3)}
        return len(found & _ENGLISH_CONTROLS) >= 3

    def is_menu(self, g):
        return (self.tpl.visible(g, "menu_pass") or self.tpl.visible(g, "menu_plan")
                or bool(self._english_menu(g)))

    def _english_menu(self, g):
        if self.task is None:
            return {}
        left = self.words(g, 188, 302, 590, 422, .78, 3)

        def tile(words, x, y):
            parts = [(cy, cx, text) for text, cx, cy in words
                     if abs(cx - x) < 35 and abs(cy - y) < 18]
            return re.sub("[^a-z]", "", "".join(t for _, _, t in sorted(parts)).casefold())

        if tile(left, 372, 321) != "agenda" or tile(left, 371, 400) != "inventory":
            return {}
        points = {}
        if tile(left, 519, 400) == "phaseplan":
            points["plan"] = (519, 399)
        right = self.words(g, 705, 307, 1100, 425, .78, 3)
        if (tile(right, 977, 321) == "truthfinderswarrant"
                and tile(right, 1051, 321) == "map"):
            points["pass"] = (977, 322)
        return points

    def menu_point(self, g, key):
        if key not in ("pass", "plan"):
            return None
        if not self.tpl.visible(g, "menu_" + key):
            english = self._english_menu(g)
            if english:
                return english.get(key)
            if not (self.tpl.visible(g, "menu_pass") or self.tpl.visible(g, "menu_plan")):
                return None
        template = self.tpl.bank["menu_" + key]
        x, y = (int(v) for v in self.tpl.bank["xy_menu_" + key])
        h, w = template.shape
        box = (x - 17, y - 15, x + w + 17, y + h + 19)
        for scale in (1., .85, .70, .55):
            t = template if scale == 1. else cv2.resize(
                template, None, fx=1, fy=scale, interpolation=cv2.INTER_AREA)
            point = self.tpl._locate(g, t, box, .74)
            if point:
                return point
        return None

    # ---- 城中漫游 ---------------------------------------------------
    def _english_roam(self, img):
        if self.task is None:
            return False
        for rect in ((80, 12, 271, 84), (180, 138, 369, 180)):
            words = self.words(img, *rect, .78, 2.5)
            if not any(s.casefold() == "cityroaming" for s, _, _ in words):
                return False
        return True

    def _english_claim_y(self, img):
        buttons = self.words(img, 970, 193, 1110, 574, .78, 2.5)
        rows = [(s.casefold(), y) for s, x, y in buttons if abs(x - 1028) <= 23]
        claims = [y for s, y in rows if s == "claim"]
        if not claims:
            if not rows or any(s not in ("go", "inprogress", "claimed", "completed") for s, _ in rows):
                return None
            # A bright unreadable control must not count as a vanished claim.
            if any(gray(img)[y-10:y+10, 1004:1052].mean() >= 140 for y in (245, 357, 469)):
                return None
            return ()
        y = min(claims)
        return y if sum(abs(v - y) < 30 for _, v in rows) == 1 else None

    def finished_task(self, img):
        """Return (name, x, y) for the first ready row, () if none, None if unsure."""
        if self.scene(img) != "roam":
            return None
        g = gray(img)
        claim = self.tpl.bank["roam_claim"]
        scores = cv2.matchTemplate(g[193:575, 990:1066], claim, cv2.TM_CCOEFF_NORMED)
        hits = np.where(scores.max(axis=1) >= .83)[0]
        # scene() already confirmed both English labels if the Chinese tab was absent.
        english = not (self.tpl.visible(g, "todo", .70) and self.tpl.visible(g, "roam"))
        if english:
            y = self._english_claim_y(img)
            if not y:
                return y
        elif len(hits):
            y = int(hits[0]) + 193 + claim.shape[0] // 2
        else:
            return ()
        # A 前往 button occupies the same slot before completion; require the
        # bright 领取 button and its own points badge before trusting OCR.
        if not 231 <= y <= 532 or g[y - 13:y + 14, 1004:1052].mean() < 140:
            return None
        if not self.tpl.locate(g, "roam_pts", (815, y - 23, 872, y + 24), .80):
            return None
        try:
            rows = self.words(img, 354, y - 48, 697, y + 48, .78, 2.5)
        except RuntimeError:
            # OCR is not available: the row is present but cannot be named.
            return None
        names = [s for s, x, v in rows if 12 <= y - v <= 32 and 362 <= x < 636]
        progress = [number(s) for s, x, v in rows if 17 <= v - y <= 38 and 365 <= x < 530]
        if len(names) != 1 or len(progress) != 1:
            return None
        prefix = "Progress" if english else "进度"
        if not re.fullmatch(prefix + r"([1-9]\d{0,2})/\1", progress[0], re.I):
            return None
        return names[0], 1028, round(y / 4) * 4

    def vitality_row(self, img, include_progress=False):
        if self.scene(img) != "roam":
            return None
        rows = self.words(img, 347, 191, 745, 575, .75, 2.5)
        titles = [y for s, _, y in rows if s.casefold().rstrip(".") == "spendatotalof150vitality"]
        if not titles:
            return () if any(s.startswith("Progress") for s, _, _ in rows) else None
        if len(titles) != 1:
            return None
        y = titles[0]
        progress = [int(m[1]) for s, _, v in rows if 34 <= v-y <= 58
                    and (m := re.fullmatch(r"Progress(\d{1,3})/150", s, re.I))]
        if len(progress) != 1 or progress[0] > 150:
            return None
        if progress[0] == 150:
            return ()
        buttons = self.words(img, 970, 193, 1110, 574, .78, 2.5)
        go = [(x, v) for s, x, v in buttons if s.casefold() == "go"
              and abs(x-1028) < 23 and 10 <= v-y <= 32]
        if include_progress and len(go) == 1:
            return (*go[0], progress[0])
        return go[0] if len(go) == 1 else None

    def _gauntlet_list(self, img):
        heading = self.words(img, 55, 15, 330, 76, .75, 2.5)
        return any(_letters(s) == "detectivesgauntlets" for s, _, _ in heading)

    def gauntlet_tab(self, img, target):
        """Point of the sidebar tab that holds ``target``, read by its label."""
        if target not in GAUNTLET_CATEGORY or not self._gauntlet_list(img):
            return None
        wanted = _letters(GAUNTLET_CATEGORY[target])
        rows = self.words(img, 190, 205, 352, 570, .72, 2)
        hits = [(x, y) for s, x, y in rows if _letters(s) == wanted]
        # Labels shift by a pixel with the highlight; a fixed column is enough.
        return (258, round(hits[0][1] / 4) * 4) if len(hits) == 1 else None

    def _gauntlet_title(self, rows, target, left, width, gap):
        """Return the first-line y of the only card title matching ``target``."""
        wanted = _letters(target)
        column = sorted((y, x, _letters(s)) for s, x, y in rows if left <= x < left + width)
        hits = []
        for y, _, first in column:
            if len(first) < 4 or not wanted.startswith(first[:len(wanted)]):
                continue
            # A title can wrap onto a second line, or share a line with the cost.
            line = "".join(t for _, t in sorted((u, t) for v, u, t in column if abs(v - y) <= 6))
            below = "".join(t for _, t in sorted((u, t) for v, u, t in column
                                                 if 12 <= v - y <= gap))
            if line == wanted or line + below == wanted or (line + below).startswith(wanted):
                if not hits or abs(hits[-1] - y) > 6:
                    hits.append(y)
        return hits[0] if len(hits) == 1 else None

    def gauntlet_card(self, img, target):
        """Return the card's Go point, "scroll" when Go is cut off, or None."""
        if target not in GAUNTLET_CATEGORY or not self._gauntlet_list(img):
            return None
        category = GAUNTLET_CATEGORY[target]
        index = GAUNTLET_CATEGORIES[category].index(target)
        tall = category == "Implement Overhaul"
        if tall:
            left, width = (363, 552, 741, 930)[index], 174
            rows = self.words(img, left, 200, left + width, 574, .72, 2)
        else:
            left, width = (369, 622, 875)[index % 3], 238
            rows = self.words(img, left, 190, left + width, 552, .72, 2)
        title = self._gauntlet_title(rows, target, left, width, 26)
        if title is None:
            return None
        if tall:
            cost_y, go_x, go_y = title, 86, 559
        else:
            cost_y, go_x, go_y = title + 89, 218, title + 89
        if go_y > 542 and not tall:
            return "scroll"
        costs = [1 for s, x, y in rows if re.fullmatch(r"\D*30", s) and abs(y - cost_y) <= 8]
        go = [(x, y) for s, x, y in rows if s == "Go" and abs(x - left - go_x) <= 16
              and abs(y - go_y) <= 10]
        return go[0] if len(costs) == 1 and len(go) == 1 else None

    def vitality_card(self, img, target):
        point = self.gauntlet_card(img, target)
        return point if isinstance(point, tuple) else None

    def vitality_map(self, img, target):
        header = self.words(img, 905, 12, 1200, 69, .75, 2.5)
        text = "".join(_letters(s) for s, _, _ in sorted(header, key=lambda row: row[1]))
        return True if text == _letters(target) else None

    def fast_travel_point(self, img, target):
        if target not in VITALITY_TARGETS or not self.vitality_map(img, target):
            return None
        words = self.words(img, 920, 630, 1240, 689, .83, 3)
        if len(words) != 1:
            return None
        label, x, y = words[0]
        if label.casefold() == "fasttravel" and abs(x - 1084) <= 25 and abs(y - 660) <= 12:
            return (1084, 660)
        return None

    def nearby_travel_point(self, img, target):
        """Go on a map page without Fast Travel; it only leads near the gauntlet."""
        if target not in VITALITY_TARGETS or not self.vitality_map(img, target):
            return None
        words = sorted(self.words(img, 905, 630, 1260, 689, .83, 3), key=lambda row: row[1])
        if [s.casefold() for s, _, _ in words] != ["go", "track"]:
            return None
        (_, x, y), (_, u, v) = words
        if abs(x - 994) <= 15 and abs(u - 1169) <= 20 and max(abs(y - 660), abs(v - 660)) <= 12:
            return (994, 660)
        return None

    def gauntlet_state(self, img, target):
        if target not in VITALITY_TARGETS:
            return None
        name = _letters(target)
        category = _letters(GAUNTLET_CATEGORY[target])
        marker = self.words(img, 345, 105, 735, 298, .75, 3)
        centers = [(x, y) for s, x, y in marker if _letters(s) == name]
        if len(centers) != 1:
            return None
        x, y = centers[0]
        if not any(_letters(s) == category and abs(x-u) < 35 and 10 < v-y < 45
                   for s, u, v in marker):
            return None
        prompt = self.words(img, 604, 345, 850, 405, .75, 3)
        if (any(s.casefold() == "f" and abs(u-630) < 15 for s, u, v in prompt)
                and any(s.casefold() == "startgauntlet" and abs(u-744) < 35
                        for s, u, v in prompt)):
            return "interact"
        if not prompt and 440 <= x <= 730 and y >= 135:
            return "approach"
        return None

    def gauntlet_menu(self, img, target):
        title = self.words(img, 55, 17, 300, 70, .75, 2)
        if not any(_letters(s) == _letters(target) for s, _, _ in title):
            return None
        buttons = self.words(img, 950, 630, 1260, 690, .75, 2)
        return True if any(s.casefold() == "entergauntlet" for s, _, _ in buttons) else None

    def milestone(self, img):
        if self.scene(img) != "roam":
            return None
        g = gray(img)
        for i in range(5):
            y = 459 - round(i * 57.5)
            if self.tpl.red(img, 235, y - 14) and self.tpl.visible(g, "gift", .67, (194, y - 23, 245, y + 24)):
                return 20 * (i + 1), 219, y
        return ()

    def collected(self, img, tier):
        y = 459 - round((tier // 20 - 1) * 57.5)
        return (self.scene(img) == "roam"
                and self.tpl.visible(gray(img), "check", .73, (194, y - 23, 245, y + 24))
                and not self.tpl.red(img, 235, y - 14))

    def activity_step(self, img):
        """Prefer any remaining red dot. The 100-point tick is final even above 100."""
        target = self.milestone(img)
        if target == () and self.collected(img, 100):
            return "complete"
        return target

    # ---- 侦探行令 / 阶段计划 ---------------------------------------
    def pass_reward(self, img, tab):
        """() when the tab has no red dot, the 一键收取 point when ready, None if unsure."""
        if tab not in PASS or self.scene(img) != tab:
            return None
        dot = self.tpl.red(img, 615 if tab == "pass_tasks" else 555, 18, 9)
        if not dot:
            return ()
        region = (814, 630, 1266, 688)
        point = self.tpl.locate(gray(img), "pass_all", region, .84)
        if point or self.task is None:
            return point
        words = self.words(img, *region, .85, 3)
        # The adjacent right-hand button unlocks the premium track.
        targets = [(x, y) for s, x, y in words if s.casefold() in {"claimall", "collectall"}
                   and 840 < x < 1035 and 640 < y < 680]
        return targets[0] if len(targets) == 1 else None

    def stage_rewards(self, img):
        """Every red-dotted 领取 button on the Stage Plan page, left to right.

        ``None`` when the frame is not the Stage Plan page and ``()`` when no
        claim is ready.  Several completed stages can be claimable at once, so
        every template peak is checked instead of only the strongest match.
        """
        if self.scene(img) != "plan":
            return None
        g = gray(img)
        if self.task is not None and not (self.tpl.visible(g, "plan") and self.tpl.visible(g, "plan_bar")):
            buttons = self.words(img, 25, 524, 1240, 594, .83, 2.5)
            return tuple(sorted((x, y) for label, x, y in buttons
                                if label.casefold() == "claim" and 110 <= x <= 1160 and 545 <= y <= 580
                                and self.tpl.red(img, x + 101, y - 269, 12)))
        template = self.tpl.bank["plan_claim"]
        h, w = template.shape
        x, y, right, bottom = (22, 510, 1245, 615)
        roi = g[y:bottom, x:right]
        if roi.shape[0] < h or roi.shape[1] < w:
            return ()
        scores = cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED)
        floor = max(4, .43 * template.std())
        points = []
        while True:
            _, score, _, (u, v) = cv2.minMaxLoc(scores)
            if score < .82:
                break
            # Hide this peak and its slopes so the next-best button is read next.
            scores[max(0, v - h // 2):v + h // 2 + 1,
                   max(0, u - w // 2):u + w // 2 + 1] = -1
            if roi[v:v + h, u:u + w].std() < floor:
                continue
            cx, cy = x + u + w // 2, y + v + h // 2
            if self.tpl.red(img, cx + 101, cy - 269, 12):
                points.append((cx, cy))
        return tuple(sorted(points))

    def stage_reward(self, img):
        points = self.stage_rewards(img)
        if points is None:
            return None
        return points[0] if points else ()

    # ---- OCR --------------------------------------------------------
    def words(self, image, x, y, right, bottom, threshold=.83, scale=1.0):
        if self.task is None:
            raise RuntimeError("OCR task is not attached")
        roi = image[y:bottom, x:right]
        if roi.ndim == 2:
            roi = cv2.cvtColor(roi, cv2.COLOR_GRAY2BGR)
        if scale != 1.0:
            roi = cv2.resize(roi, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        found = self.task.ocr(frame=np.ascontiguousarray(roi), threshold=threshold) or ()
        rows = []
        for box in found:
            text = re.sub(r"\s+", "", _unicode_normalize("NFKC", box.name or ""))
            cx = x + (box.x + box.width / 2) / scale
            cy = y + (box.y + box.height / 2) / scale
            rows.append((text, round(cx), round(cy)))
        return rows
