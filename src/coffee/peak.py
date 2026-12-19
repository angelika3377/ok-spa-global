"""Peak Service adapted from MurasakiYou/silver-palace-bureau (MIT, see third_party)."""
import random
import re
from pathlib import Path

import cv2
import numpy as np

from src.daily_rewards import TaskRewardsSession

TPL_DIR = Path(__file__).resolve().parents[2] / "assets/bureau/coffee"
W, H = 2560, 1440

BEANS, CUPS = ["fruity", "liquor", "woody"], ["small", "medium", "large"]
BASES, SYRUPS = ["milk", "ice", "hotwater"], ["vanilla", "hazelnut", "caramel"]
STEP2 = BASES + SYRUPS + ["float"]
CATEGORY = {n: c for c, names in enumerate([BEANS, CUPS, BASES, SYRUPS, ["float"]]) for n in names}
COLX = (2008, 2200, 2393)
TILE = {**{n: (COLX[i], 370) for i, n in enumerate(BEANS)}, **{n: (COLX[i], 672) for i, n in enumerate(CUPS)},
        **{n: (COLX[i], 370) for i, n in enumerate(BASES)}, **{n: (COLX[i], 672) for i, n in enumerate(SYRUPS)},
        "float": (2008, 975)}

# name: (video time, crop box) for --build-templates; icon boxes are 64x80 around each icon's centre
ICON_AT = {"fruity": (13, 268, 344), "hazelnut": (13, 400, 360), "woody": (25, 269, 360), "hotwater": (25, 402, 375),
           "liquor": (33, 268, 360), "milk": (36, 402, 384), "vanilla": (39, 400, 378), "medium": (42, 395, 376),
           "ice": (52, 402, 371), "caramel": (52, 536, 374), "large": (71, 393, 356), "small": (85, 397, 380),
           "float": (93, 671, 361)}
UI_AT = {"hdr_beans": (13, (1920, 198, 2100, 245)), "hdr_base": (18.3, (1920, 198, 2210, 245)),
         "tamp_label": (120.6, (2205, 1335, 2480, 1372)), "adjust_label": (120.6, (1757, 580, 2035, 622)),
         "froth_btn": (144.6, (2200, 1100, 2400, 1300)), "complete": (104, (1130, 290, 1430, 345)),
         "try_again": (105.5, (1190, 1300, 1370, 1340)), "start": (5, (2140, 1220, 2300, 1270)),
         "arrow": (144.6, (1620, 700, 1678, 746)),
         "claim": (105.5, (1640, 1300, 1830, 1340)), "exit2": (108, (880, 1300, 1000, 1340))}
# from the second capture (the route from anywhere to the Coffeehouse)
NAV_AT = {"menu_logo": (6.0, (320, 340, 600, 460)), "ca_title": (10.0, (60, 62, 300, 116)),
          "rp_title": (11.5, (60, 55, 420, 126)), "map_coffee": (15.0, (1830, 60, 2100, 110)),
          "prompt_coffee": (19.4, (1250, 730, 1560, 780)), "hud": (19.4, (55, 1340, 220, 1400)), "marker": (19.4, (870, 300, 1180, 485)),
          "start_peak": (23.5, (2100, 1228, 2300, 1278))}
# where to look for each UI template (a bit larger than the template)
SEARCH = {"hdr_beans": (1890, 170, 2260, 275), "hdr_base": (1890, 170, 2260, 275),
          "tamp_label": (2150, 1300, 2540, 1410), "froth_btn": (2140, 1040, 2460, 1360),
          "complete": (1050, 240, 1510, 400), "try_again": (1100, 1270, 1900, 1370),
          "start": (1900, 1150, 2520, 1340), "adjust_label": (1740, 340, 2080, 1080),
          "claim": (1560, 1270, 1900, 1370), "exit2": (760, 1270, 1100, 1370),
          "menu_logo": (250, 280, 700, 520), "ca_title": (20, 30, 420, 160),
          "rp_title": (20, 30, 480, 170), "map_coffee": (1780, 30, 2180, 140),
          "prompt_coffee": (700, 400, 2200, 1100), "hud": (0, 1260, 420, 1440),
          "start_peak": (1900, 1150, 2520, 1340)}
NEXT_SPACE, BAR_X = "space", 1705
T = {}


def load_templates():
    for p in TPL_DIR.glob("*.png"):
        T[p.stem] = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
    missing = (ICON_AT.keys() | UI_AT.keys() | NAV_AT.keys()) - T.keys()
    if missing:
        raise RuntimeError(f"missing templates {sorted(missing)}; run --build-templates VIDEO first")


def best(img, name):
    r = cv2.matchTemplate(img, T[name], cv2.TM_CCOEFF_NORMED)
    _, s, _, loc = cv2.minMaxLoc(r)
    return s, loc


TEXT_SCALES = (1.025, 1.05)   # a 1920x1080 game draws its text slightly larger than the 1440p templates
_VIEWS = {}


def _views(name):
    """The template, then the same one as a 1080p game shows it: softer and with larger text."""
    t = T[name]
    cached = _VIEWS.get(name)
    if cached is None or cached[0] is not t:
        soft = cv2.resize(cv2.resize(t, None, fx=.75, fy=.75, interpolation=cv2.INTER_AREA), t.shape[1::-1])
        cached = _VIEWS[name] = [t, soft] + [cv2.resize(soft, None, fx=k, fy=k) for k in TEXT_SCALES]
    return cached


def seen(f, name, thr=0.75):
    x0, y0, x1, y1 = SEARCH[name]
    area = f[y0:y1, x0:x1]
    for t in _views(name):
        th, tw = t.shape[:2]
        if th > area.shape[0] or tw > area.shape[1]:
            continue
        _, s, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED))
        if s >= thr:
            return x0 + x + tw // 2, y0 + y + th // 2
    return None


def letters(text):
    return re.sub(r"[^a-z]", "", text.lower())


def read_route(words):
    """The route step for a screen given as (text, centre x, centre y) in 2560x1440 pixels: (step, text point).

    Only used when no template matched. Screen titles count in their own corner only."""
    def find(name, x0, y0, x1, y1):
        return next(((round(x), round(y)) for t, x, y in words
                     if letters(t) == name and x0 <= x <= x1 and y0 <= y <= y1), None)

    if find("recreationalpursuits", 60, 60, 640, 180):
        return "recreation", find("coffeehouse", 60, 500, 1000, 1300)
    if find("cityaffairs", 60, 40, 640, 140):
        return "city", find("recreationalpursuits", 700, 200, 1900, 1000)
    if find("coffeehouse", 1780, 30, 2300, 150):
        return "map", None
    if find("cityaffairs", 400, 700, 700, 850) and find("cityevents", 400, 560, 720, 700):
        return "menu", find("cityaffairs", 400, 700, 700, 850)
    return None


def read_order(f, thr=0.72):
    """Icons of the topmost live order, e.g. ('fruity', 'medium'), or None."""
    col = f[230:760, 200:345]
    maps = [cv2.matchTemplate(col, T[b], cv2.TM_CCOEFF_NORMED) for b in BEANS]
    score = np.max(maps, axis=0)
    ys, xs = np.nonzero(score >= thr)
    if not len(ys):
        return None
    y = ys.min()  # topmost live row; take the best match within that row
    band = score[y:y + 40]
    yy, xx = np.unravel_index(np.argmax(band), band.shape)
    y, x = y + yy, xx
    bean = BEANS[int(np.argmax([m[y, x] for m in maps]))]
    cx, cy = 200 + x + 32, 230 + y + 40
    order, last = [bean], 0
    for k in range(1, 7):   # a cup, up to three bases (they can be combined), a syrup and a float
        sx = cx + 133 * k
        win = f[max(0, cy - 95):cy + 95, sx - 85:sx + 85]
        scores = {n: best(win, n)[0] for n in CUPS + STEP2
                  if CATEGORY[n] > last or (CATEGORY[n] == last and n in BASES and n not in order)}
        n = max(scores, key=scores.get) if scores else None
        if n is None or scores[n] < thr:
            break
        order.append(n)
        last = CATEGORY[n]
    return tuple(order)


def is_selected(f, name):
    """The tile's corner radio shows a bright ring when picked."""
    cx, cy = TILE[name]
    x, y = cx + 57, cy - 70
    v = cv2.cvtColor(f[y - 20:y + 21, x - 20:x + 21], cv2.COLOR_BGR2HSV)[..., 2].astype(int)
    yy, xx = np.mgrid[-20:21, -20:21]
    r = np.hypot(yy, xx)
    return v[(r >= 11) & (r <= 17)].mean() > SEL_THR


SEL_THR = 120


BAR_TOP, BAR_BOT = 372, 1052          # inside of the mini-game bar (empty = V~12, fill/band = V 150-250)
TAMP_BOX = (BAR_X - 6, BAR_TOP, BAR_X + 7, BAR_BOT)
FROTH_BOX = (1610, BAR_TOP, 1925, 1140)  # arrow strip, bar and the progress ring
_ang = np.linspace(-np.pi / 2, 1.5 * np.pi, 72, endpoint=False)[4:]  # clockwise from 12 o'clock, minus the fixed tick
RING = ((1062 - BAR_TOP + 67 * np.sin(_ang)).astype(int), (1845 - 1610 + 67 * np.cos(_ang)).astype(int))


def fill_top(img):
    """Tamping: y of the top of the fill, from a TAMP_BOX grab (BAR_BOT when empty)."""
    v = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[..., 2].mean(axis=1)
    dark = np.nonzero(v[::-1] <= 120)[0]
    return BAR_BOT - (dark[0] if len(dark) else len(v))


def froth_read(img):
    """Froth: (arrow y, (band top, band bottom), ring progress 0-1) from a FROTH_BOX grab; None where unseen."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(int)
    col = hsv[:BAR_BOT - BAR_TOP, BAR_X + 5 - 1610:BAR_X + 17 - 1610, 2].mean(axis=1)  # right half: the arrow tip pokes into the left
    band = np.nonzero(col > 100)[0]
    if len(band):  # longest unbroken run; the arrow's glow adds a separate bright patch
        band = max(np.split(band, np.nonzero(np.diff(band) > 3)[0] + 1), key=len)
    s, (_, y) = best(img[:BAR_BOT - BAR_TOP + 40, :1712 - 1610], "arrow")  # brass behind it defeats colour masks
    ring = float((hsv[RING[0], RING[1], 2] > 200).mean())
    return (y + 23 + BAR_TOP if s > 0.5 else None,
            (band.min() + BAR_TOP, band.max() + BAR_TOP) if len(band) else None, ring)


# ---------------------------------------------------------------- frame sources
FT_BOX, CHEST_BOX = (1900, 40, 2560, 125), (1180, 770, 1380, 830)  # "213/300" top right, "8/8" chests
CHEST_COST = 2  # Free Time per Peak chest (16 for 8, 38 for 19, 24 for 12)
def find_marker(f, thr=0.6):
    """Centre of the floating 'Coffeehouse' marker over the counter, at any distance, or None."""
    best = (thr, None)
    for s in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3):
        t = cv2.resize(T["marker"], None, fx=s, fy=s)
        _, m, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(f[100:1000], t, cv2.TM_CCOEFF_NORMED))
        if m > best[0]:
            best = (m, (x + t.shape[1] // 2, 100 + y + t.shape[0] // 2))
    return best[1]



def chest_count(free, floor, maximum):
    return min(maximum, max(0, free-floor)//CHEST_COST)


class Peak:
    def __init__(self, session, floor, runs):
        self.s = session
        self.floor, self.runs = floor, runs
        self.src = self
        self.served = self.steps_walked = 0
        self.arrived = self.last_menu = -1000
        self.route_seen = {}
        self.unknown_since = None
        self.last_read = -1000
        self.saved = False
        self.expect_ft = None
        self.lead, self.pace = .02, 1
        self.in_run = False
        self.settle = .5
        self.last_order, self.same_orders = None, 0
        self.travel = False

    def grab(self, box=(0, 0, W, H)):
        x, y, r, b = box
        return cv2.resize(self.s.screen(), (W, H))[y:b, x:r]

    def click(self, x, y):
        self.s.click(round(x*.75), round(y*.75))

    def think(self, lo, hi):
        self.s.sleep((lo+hi)/2)

    def key(self, down):
        (self.s.key_down if down else self.s.key_up)("space")

    def tap(self):
        self.s.press("space")

    def snap(self, tag):
        self.s.task.info_set("Peak Service", tag)

    def run(self):
        load_templates()
        deadline = self.s.now()+180
        end = self.s.now()+900*self.runs
        while self.s.now() < min(deadline, end):
            f = self.grab()
            if self.dispatch(f, self.s.now()) or self.read_screen(f, self.s.now()):
                deadline = self.s.now()+180
                self.unknown_since = None
            else:
                self.unknown(f, self.s.now())
            if not self.runs:
                return
            self.s.sleep(.12)
        raise RuntimeError("Coffeehouse timed out. Check the screen.")

    def dispatch(self, f, now):
        """Act on the screen if it is one we know. False if nothing matched."""
        if seen(f, "hdr_beans"):
            self.in_run = True
            self.make_drink()
        elif seen(f, "tamp_label"):
            self.in_run = True
            self.tamp()
        elif seen(f, "froth_btn"):
            self.in_run = True
            self.froth()
        elif seen(f, "claim"):  # rewards: Skip and Exit / Try Again / Claim Rewards
            self.rewards(f)
        elif seen(f, "exit2"):  # after a claim: Exit / Try Again
            self.after_claim(f)
        elif seen(f, "complete"):
            self.in_run = False
            self.click(1280, 1100)  # "press anywhere to continue"
            self.s.sleep(1.5)
        elif seen(f, "start_peak") or seen(f, "start"):
            self.menu(f, now)
        # the route from anywhere (second capture): world -> menu -> City Affairs -> Recreational Pursuits
        # -> Coffeehouse -> Fast Travel -> walk to the counter -> F
        elif seen(f, "prompt_coffee"):
            self.route("at the counter -> F")
            self.s.press("f")
            self.s.sleep(2)
        elif seen(f, "map_coffee"):
            self.go("map", None, f)
        elif seen(f, "rp_title"):  # screen titles: the node labels sit on animated art and match poorly live
            self.go("recreation", None, f)
        elif seen(f, "ca_title"):
            self.go("city", None, f)
        elif seen(f, "menu_logo"):
            self.go("menu", None, f)
        elif seen(f, "hud"):  # walking around the world
            self.world(f, now)
        else:
            return False
        return True

    def world(self, f, now):
        if self.travel:
            self.travel = False
            self.arrived = now
        if self.arrived > 0 and (now - self.arrived >= 45 or self.steps_walked >= 25):
            raise RuntimeError("Approach the Coffeehouse counter manually.")
        if now - self.arrived < 45 and self.steps_walked < 25:
            self.walk(f)  # just fast-travelled: head for the counter until the F prompt shows
        else:
            self.route("open the main menu")
            self.s.press("esc")
            self.s.sleep(1.5)

    def go(self, step, point, f):
        """Click one step of the route: on the text that was read, else at its usual place."""
        name, usual, wait = {"menu": ("City Affairs", (520, 770), 3), "city": ("Recreational Pursuits", (1282, 400), 2.5),
                             "recreation": ("Coffeehouse", (244, 740), 3), "map": ("Fast Travel", (2156, 1320), 5)}[step]
        if step == "map":
            button = {letters(t) for t, _, _ in self.words(f, (1800, 1240, 2560, 1400))}
            if button & {"go", "track", "untrack", "stoptracking"}:
                raise RuntimeError("The Coffeehouse has no Fast Travel yet. Walk to its counter and start again.")
            self.travel = True
        self.route(name)
        self.click(*(point or usual))
        self.s.sleep(wait)

    def words(self, f, box=(0, 0, W, H)):
        """OCR of one area as (text, centre x, centre y) in 2560x1440 pixels."""
        x, y, r, b = box
        crop = cv2.resize(f[y:b, x:r], None, fx=.75, fy=.75, interpolation=cv2.INTER_AREA)
        found = self.s.task.ocr(frame=np.ascontiguousarray(crop), threshold=.7, log=False, screenshot=False) or ()
        return [(o.name or "", x + (o.x + o.width/2)/.75, y + (o.y + o.height/2)/.75) for o in found]

    def read_screen(self, f, now):
        """Second opinion for a screen no template knows, at most once a second and never during a shift."""
        if self.in_run or now - self.last_read < 1:
            return False
        self.last_read = now
        step = read_route(self.words(f))
        if step:
            self.go(*step, f)
        elif TaskRewardsSession(self.s.task)._is_world(cv2.resize(f, (1280, 720), interpolation=cv2.INTER_AREA)):
            self.world(f, now)
        else:
            return False
        return True

    def unknown(self, f, now):
        """Keep a picture of a screen that stays unknown, then stop instead of waiting for minutes."""
        if self.unknown_since is None:
            self.unknown_since = now
        waited = now - self.unknown_since
        if waited >= 8 and not self.saved:
            self.saved = True
            self.s.log("Peak Service: unknown screen, picture saved.")
            self.s.save(cv2.resize(f, (1920, 1080), interpolation=cv2.INTER_AREA), "peak_unknown")
        if waited >= 90:
            raise RuntimeError("Peak Service does not know this screen. A picture is in the screenshots folder.")

    def route(self, step):
        """Log a route step. Any step a 4th time before the café menu is reached means we are going in circles."""
        self.route_seen[step] = self.route_seen.get(step, 0) + 1
        if self.route_seen[step] > 3:
            self.snap("lost")
            raise RuntimeError(f"lost: '{step}' repeated without reaching the Coffeehouse menu")
        self.s.log(f"Peak Service route: {step}")


    def walk(self, f):
        marker = find_marker(f)
        if marker is None:
            return
        dx = marker[0]-W//2
        if abs(dx)>160:
            self.s._ensure_running()
            # About half of the measured distance, so a faster camera cannot swing back and forth.
            if not TaskRewardsSession(self.s.task).turn(max(-1800, min(1800, dx*4))):
                raise RuntimeError("Cannot turn toward the coffee counter.")
        else:
            self.s.key_down("w")
            try:
                self.s.sleep(.3)
            finally:
                self.s.key_up("w")
        self.steps_walked += 1
        self.s.sleep(.25)

    def fraction(self, f, box):
        x,y,r,b = box
        results = self.s.task.ocr(frame=np.ascontiguousarray(f[y:b,x:r]), threshold=.82) or []
        values = [re.fullmatch(r"(\d{1,3})/(\d{1,3})", "".join(o.name.split())) for o in results]
        pairs = [tuple(map(int,m.groups())) for m in values if m]
        if len(pairs) != 1:
            return None
        n,total = pairs[0]
        if 0 <= n <= total and (total == 300 if box == FT_BOX else 0 < total <= 99):
            return n,total

    def menu(self, f, now):
        if now-self.last_menu < 8:
            return
        self.arrived = -1000
        if not seen(f, "start_peak"):
            self.route("Peak tab")
            self.click(564,166)
            self.s.sleep(1)
            f = self.grab()
            end = self.s.now() + 5   # the tab fades in
            while not seen(f, "start_peak") and self.s.now() < end:
                self.s.sleep(.3)
                f = self.grab()
        start = seen(f, "start_peak")
        ft = self.fraction(f, FT_BOX)
        if not start or not ft:
            self.s.save(cv2.resize(f, (1920, 1080), interpolation=cv2.INTER_AREA), "peak_menu")
            raise RuntimeError("Free Time is unclear." if start else
                               "Peak Service shows no Start button; it may still be locked. A picture was saved.")
        if ft[0]-self.floor < CHEST_COST:
            self.runs = 0
            return
        self.last_menu = now
        self.route_seen.clear()
        self.click(*start)
        self.s.sleep(3)

    def rewards(self, f):
        if self.expect_ft is not None:
            raise RuntimeError("Previous claim still pending.")
        ft, boxes = self.fraction(f, FT_BOX), self.fraction(f, CHEST_BOX)
        if not ft or not boxes:
            raise RuntimeError("Check Free Time and chest count manually.")
        k = chest_count(ft[0], self.floor, boxes[1])
        if not k or boxes[0] < k:
            raise RuntimeError("No safe claim. Rewards left open.")
        for count in range(boxes[0], k, -1):
            if not seen(f,"claim") or self.fraction(f,CHEST_BOX) != (count, boxes[1]):
                raise RuntimeError("Chest selector changed.")
            self.click(1060,700)
            self.s.sleep(.4)
            f = self.grab()
        f = self.grab()
        claim = seen(f,"claim")
        if not claim or self.fraction(f,FT_BOX)!=ft or self.fraction(f,CHEST_BOX)!=(k,boxes[1]):
            raise RuntimeError("Reward amount unclear. Nothing claimed.")
        self.expect_ft = ft[0]-k*CHEST_COST
        self.click(*claim)
        self.s.sleep(3)

    def after_claim(self, f):
        ft = self.fraction(f,FT_BOX)
        if not ft or ft[0] != self.expect_ft:
            raise RuntimeError("Verify claimed rewards before continuing.")
        self.runs -= 1
        self.expect_ft = None
        again = seen(f, "try_again")
        if self.runs and ft[0]-self.floor >= CHEST_COST and again:
            self.click(*again)
        else:
            self.runs = 0
            self.click(*seen(f,"exit2"))
        self.s.sleep(3)

    def read_order_stable(self, timeout=3.0):
        end, prev = self.s.now() + timeout, None
        while self.s.now() < end:
            o = read_order(self.src.grab())
            if o and o == prev:
                return o
            prev = o
            self.s.sleep(0.06)
        return None

    def pick(self, items, header, timeout=3.0):
        """Click each tile until its radio shows selected. False if the panel never accepted them."""
        end = self.s.now() + timeout
        todo, steady = list(items), 0
        while self.s.now() < end:
            f = self.src.grab()
            steady = steady + 1 if seen(f, header) else 0
            if steady < 2:  # panel still sliding/fading in: clicks there are often dropped
                self.s.sleep(0.05)
                continue
            todo = [n for n in todo if not is_selected(f, n)]
            if not todo:
                return True
            self.click(*TILE[todo[0]])
            shown = self.s.now() + .6   # a second click on a slowly drawn choice would undo it
            self.s.sleep(0.15)
            while self.s.now() < shown and not is_selected(self.src.grab(), todo[0]):
                self.s.sleep(0.05)
        self.s.log(f"Peak Service: tiles not accepted {todo}")
        return False

    def wait_for(self, name, timeout):
        end = self.s.now() + timeout
        while self.s.now() < end:
            if seen(self.src.grab(), name):
                return True
            self.s.sleep(0.05)
        return False

    def make_drink(self):
        order = self.read_order_stable()
        if not order:
            return
        self.s.log("Coffee order: " + "+".join(order))
        self.same_orders = self.same_orders + 1 if order == self.last_order else 1
        self.last_order = order
        if self.same_orders == 4:   # probably a drink the customer keeps refusing
            self.s.log("Coffeehouse: the same order came four times in a row, picture saved.")
            self.s.save(cv2.resize(self.grab(), (1920, 1080), interpolation=cv2.INTER_AREA), "same_order")
        self.think(0.1, 0.3)  # read the ticket; Peak adds 3-4 s per drink, so ~3 s per order keeps the clock alive
        if random.random() < 0.04:
            self.think(0.3, 0.9)  # the occasional hesitation
        step1 = [n for n in order if n in BEANS + CUPS]
        step2 = [n for n in order if n in STEP2]
        if not self.pick(step1, "hdr_beans"):
            return self.snap("step1_fail")
        self.tap()
        if not self.wait_for("hdr_base", 2.5):
            return self.snap("no_step2")
        if step2 and not self.pick(step2, "hdr_base"):
            return self.snap("step2_fail")
        self.tap()
        self.served += 1
        # let the hand-off start before the next order is read (the old order stays visible briefly)
        end = self.s.now() + 4.0
        self.s.sleep(self.settle)
        while self.s.now() < end:
            f = self.src.grab()
            if seen(f, "tamp_label"):
                self.tamp()
            elif seen(f, "froth_btn"):
                self.froth()
            elif seen(f, "hdr_beans") or seen(f, "complete"):
                return
            self.s.sleep(0.05)

    def tamp(self):
        """Hold Space; release when the fill reaches the notch (minus lag lead)."""
        f = self.src.grab()
        lab = seen(f, "adjust_label", 0.6)
        if not lab:
            return self.snap("tamp_no_notch")
        notch = lab[1]
        if fill_top(self.src.grab(TAMP_BOX)) < BAR_BOT - 10:  # already tamped; its result is still on screen
            return self.s.sleep(0.1)
        lead = self.lead + random.uniform(-0.01, 0.02) * (self.pace > 0)  # a hand is never exact
        trace, t0, presses = [], self.s.now(), 1
        self.key(True)
        try:
            while self.s.now() - t0 < 6:
                top = fill_top(self.src.grab(TAMP_BOX))
                now = self.s.now() - t0
                if top >= BAR_BOT - 2 and now > 0.6 * presses and presses < 4:  # press landed before the UI took input
                    self.key(False)
                    self.s.sleep(0.08)
                    self.key(True)
                    presses += 1
                trace.append((now, top))
                old = [s for s in trace if now - s[0] <= 0.2]
                v = (old[0][1] - top) / max(1e-3, now - old[0][0]) if len(old) > 1 else 0
                if top - v * lead <= notch:
                    break
        finally:
            self.key(False)
        self.s.log(f"Peak Service tamp: notch {notch}, released at {top} after {trace[-1][0]:.2f} s")
        self.s.sleep(0.35)
        self.snap("tamp_result")

    def froth(self):
        """Hold Space while the arrow is inside the gold band (the ring only fills then, per the
        capture). If the arrow sits below the band, hold too, in case Space is what lifts it."""
        if froth_read(self.src.grab(FROTH_BOX))[2] >= 0.8:  # finished round still fading out
            return self.s.sleep(0.1)
        hold, t0, gone, below_since, shot = False, self.s.now(), 0, None, -1.0
        try:
            while self.s.now() - t0 < 20:
                now = self.s.now() - t0
                img = self.src.grab(FROTH_BOX)
                ay, band, ring = froth_read(img)

                if ay is None or band is None or ring >= 0.97:  # the arrow template is the reliable "UI is up" signal
                    gone += 1
                    if hold and ring >= 0.97:
                        self.key(False)
                        hold = False
                    if gone > 25:  # ~0.3 s
                        break
                    continue
                gone = 0
                m = (band[1] - band[0]) * 0.15
                inside = ay is not None and band[0] + m <= ay <= band[1] - m
                below = ay is not None and ay > band[1] - m  # screen y grows downward
                below_since = (below_since or now) if below else None
                want = inside or (below_since is not None and now - below_since > 0.5)
                if want != hold:
                    self.key(want)
                    hold = want

        finally:
            if hold:
                self.key(False)

        self.s.log(f"Peak Service froth: {self.s.now() - t0:.1f} s")
        self.snap("froth_result")


# ---------------------------------------------------------------- offline replay
