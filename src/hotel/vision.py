"""Screen reading for Hilbert's Hotel on the English client.

Ported from silver-palace-bureau ``hilbert_vision.py`` (Copyright (c) 2026
Murasaki, MIT; see third_party/silver-palace-bureau/LICENSE).  Differences: the
text comes from ok-script's OCR, all comparisons ignore spaces because OCR
often drops them, and the optional door sprites were left out.  This module
only reads one frame; it never sends input.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import difflib
from functools import lru_cache
from pathlib import Path
import re

import cv2
import numpy as np

NORM_W, NORM_H = 1280, 720
TEMPLATES = Path(__file__).resolve().parents[2] / "assets/bureau/hotel"

# Door priority (lower index = preferred when multiple doors are visible)
DOOR_PRIORITY_SAFE = ("boss", "battle", "event", "shop", "elite")
DOOR_PRIORITY_ALL = ("boss", "battle", "elite", "event", "shop")


def _norm(text: str) -> str:
    """Lower case without any spaces: the form every comparison uses."""
    return "".join(text.lower().split())


def _words(*texts: str) -> tuple[str, ...]:
    return tuple(_norm(text) for text in texts)


# English strings from c_en.data, matched to the UI scripts that show them (docs/GAME.md, "Hilbert's Hotel screens").
# Shops: "Store" (c_UMG_WP_WantedPosterShop, button "Purchase") and "Catalyst Shop" (c_UMG_WP_WantedPosterGemShop,
# whose buy button reads "Confirm"!). Checked first, so a shop is never taken for a card pick or settlement.
SHOP_TITLES = _words("store",)
# Not "Supplies Shop": that is the label floating over a shop room's door in the world (live bug, 16:29). Not
# "Hospitality Voucher" either: a Memento's text names it on the "Mementos Obtained" tip (190244 snapshot).
SHOP_KEYWORDS = _words(
    "catalyst shop", "privilege card shop", "memento shop", "silvercraft shop", "gift shop",
    "purchase", "sold out", "view path",
)
# Labels floating over each room door, spaces removed because OCR often drops them ("SuppliesShop"): 1910000064..68
# ("Battle", "Elite Battle", "Boss Battle", "Supplies Shop", "Random Event"), the battle variants 1910000057 / 119 and
# 1910000045..47 ("Combat", "Elite Battle", "Boss Battle"; the first room's battle doors read "Combat", 185940 snapshot).
# The shop names (1910000059..61, 98) are the shops' own titles and maybe shop door variants. No "Rest" or "Elite/Boss
# Combat" text exists in the client; "Restore HP" is left out (it is also the clerk's F prompt).
DOOR_LABELS = {
    "bossbattle": "boss", "bosscombat": "boss", "elitebattle": "elite", "elitecombat": "elite",
    "battle": "battle", "combat": "battle", "battle-hard": "battle", "battle-memento": "battle",
    "randomevent": "event", "suppliesshop": "shop", "catalystshop": "shop", "privilegecardshop": "shop",
    "mementoshop": "shop", "silvercraftshop": "shop",
}
# Door-label OCR tiles: two half-width tiles (one wide crop gets shrunk to the detector's 736 px and the small labels
# vanish) from the left edge (a door at x 0.03 has its label there), overlapping by 0.08 so a label one tile cuts is
# read whole by the other. From the top edge: a close door's label sits above y 0.08 just before it scrolls off.
DOOR_TILES, DOOR_Y0, DOOR_Y1 = ((0.0, 0.54), (0.46, 1.0)), 0.0, 0.62
# Objective line under the left HUD (1911000003..18), at about (0.10, 0.285) of the client. Matched with the spaces
# removed and typo tolerant: live OCR read "roomdoor", "roomdoo", "tom door", "rom door to", "room o o" (19:00 run).
DOOR_OBJECTIVE_RE = re.compile(r"r[o0]+md|doorto|selecta?r[o0]+m|nextr[o0]+m")
DOOR_OBJECTIVES = _words("room door", "next room")
# Last room (1911000008/09): "Interact to finish this run and tally the results. / (Optional) Use Vitality to receive
# rewards. / (Optional) Select a room door to enter, and take on a bonus challenge." Any of its lines means the Check
# Out NPC (and the Check-In Incentives), never the optional bonus door.
FINISH_CUES = _words("interact to finish", "finish this run", "tally the results", "bonus challenge", "use vitality to receive")
VITALITY_CUE = FINISH_CUES[-1]
TARGET_OBJECTIVES = _words("interact with the target", "interact to heal") + FINISH_CUES
INWORLD_OBJECTIVES = DOOR_OBJECTIVES + TARGET_OBJECTIVES + ("defeat", "survive")
# Results screen (c_UMG_BW_WPUI_Settlement): title "Check Out" (cleared) or "Cancel Room" (failed) plus summary rows.
SETTLE_TITLES = _words("check out", "cancel room", "challenge failed")
SETTLE_CUES = _words(
    "points level", "weekly earnings", "membership privileges", "points exchange", "partners",
    "activated echoes", "silvercrafts obtained", "try again",
)
# Lobby panel of an ongoing stay (c_UMG_BW_WPUI_Content): "Finish & Check Out" ENDS the run, so never touch it.
ENTRANCE_KEYWORDS = _words("finish & check out", "extend stay", "check-in incentives")
ENTRANCE_LOBBY = _words("finish & check out", "extend stay")
# Esc pause menu ("Leave for Now" / "End and Tally") and its "Stay Summary ... Tally now?" popup: close both with Esc.
PAUSE_KEYWORDS = _words("leave for now", "end and tally")
TALLY_KEYWORDS = _words("stay summary", "tally now")
LEAVE_FOR_NOW = _norm("leave for now")
# After a lost fight (Chinese client: a "battle failed" page whose left button ends the stay). The English page has not
# been seen yet, so it takes a failure text and a known button; the pause menu's "Leave for Now" is never on it.
DEFEAT_RE = re.compile(r"failed|^defeat(ed)?$")
END_STAY = _words("end and tally", "finish & check out")
# Card picks (SMC_WP_WantedPosterBackground titles + tips); the screen's Confirm button is keyboard F, cards are 1/2/3.
CARD_KEYWORDS = _words(
    "select privilege cards", "select memento", "select catalysts", "select silvercraft",
    "select 1 privilege card", "select 1 memento", "select 1 catalyst", "select 1 silvercraft",
    "choose reward", "select completion reward", "reshape catalyst", "reform catalysts",
)
# Reward tips after a pick or an event ("Mementos Obtained" + "Click anywhere to close."): the title at the top, the
# hint anywhere. Checked before shops; the results screen also says "Press anywhere to close", so not on it.
DISMISS_KEYWORDS = _words("click anywhere to close", "tap anywhere to close", "press anywhere to close")
DISMISS_TITLES = _words("mementos obtained", "catalysts obtained", "privilege cards obtained", "silvercrafts obtained",
                  "items obtained")
# Last room's Check-In Incentives popup (c_UMG_BW_WPU_RedeemPopup, 1910000053..55/249/250/259/333): "Give Up",
# "Claim (1×)", "Claim (2×)" left to right. Claim without enough Vitality opens the Vitality top-up
# (c_UMG_StaminaExchangeUI_Redeem_Popup: "Replenish {0}", "Exchanges: N", Confirm / Cancel), which spends items: never
# confirmed, only closed.
REDEEM_KEYWORDS = _words("use vitality", "give up", "claim (", "weekly free rewards")
STAMINA_KEYWORDS = _words("replenish", "restore vitality", "insufficient vitality", "exchange vitality", "top up", "exchanges:")
CLAIM_RE = re.compile(r"claim\W*(\d)?")
FREE_RE = re.compile(r"weeklyfreerewardsremaining\D{0,3}(\d+)")
EVENT_KEYWORDS = _words("event complete", "event ended", "decision", "random event", "the deal", "random rewards")
# Never click these, whatever screen we think we are on.
FORBIDDEN_BUTTONS = _words(
    "purchase", "try again", "end and tally", "leave for now", "finish & check out", "refresh", "give up", "check in",
)
# Battle cues: the time-limit clock above the arena ("04:43.68"), the objective line ("Defeat ...", "Survive until
# time runs out."), or the Endless Adversaries counters. The exploration HUD's "Progress N/M" is not one.
TIMER_RE = re.compile(r"\b\d{1,2}:[0-5]\d(?:[.:]\d{2})?\b")
OBJECTIVE_RE = re.compile(r"defeat(?!ed)|survive")
HORDE_CUES = _words("total defeated", "hits taken")
# F-prompt labels (1910000076..82). "Purchase" (shop clerk) only when the runner asks (classify shop_prompt), "Restore HP"
# only in a rest room ("Interact to heal."); "Awaken Impression" is left alone.
PROMPT_LABELS = _words("start battle", "start event", "claim rewards", "checkout")
REDEEM_PROMPT = "incentives"  # "Check-In Incentives" (1910000112) in the last room; OCR may drop the hyphen
ALL_PROMPTS = PROMPT_LABELS + _words("purchase", "restore hp", "awaken impression", REDEEM_PROMPT)
HEAL_OBJECTIVE = "interacttoheal"
# Exploration HUD "Progress" with N and /M (lt_CSM_PUI_WP_HilbertHUDInfo): a new N means a new room.
PROGRESS_RE = re.compile(r"progress\D{0,12}?(\d{1,2})\s*/\s*(\d{1,2})")
# Reward cards, measured on real frames (185609/185645/190414 snapshots): centres x 0.26 / 0.50 / 0.74, cards about
# 0.17 wide from y 0.18 to 0.70; the emblem at y ~0.30 is clicked (the text below has glossary links), Confirm sits at
# (0.89, 0.92). The UMG layout's 0.30 / 0.70 did not match the real screen.
CARD_SLOTS_X = (0.26, 0.50, 0.74)
CARD_HALF_W, CARD_Y0, CARD_Y1 = 0.065, 0.22, 0.68
CARD_CLICK_Y, CARD_CONFIRM_XY = 0.30, (0.89, 0.92)
# Confirm pill: lit (mean HSV V 210, real 230957 snapshot) once a card is selected and the 0.5 s Timer_BanConfirm is
# over; dark outline (V 25..49 on 14 other real card frames) before that; hidden while the picked card flies off.
CARD_CONFIRM_BOX, CONFIRM_LIT_V = (0.84, 0.90, 0.94, 0.94), 120
DOUBLED_CHIPS = "doubledchips"  # Memento: +50% Hospitality Vouchers, bought before anything else
# Store grid (real captures work/hilbert/real/store.png 2000x1125 and store_520.jpg 1280x720): each card's price pill sits at
# its bottom, the name just above it, "Lv. N" (catalysts) at the top. The quality glow behind the name has hue 18 (gold),
# 133 (purple) or 109 (blue); catalysts are grey (T_RogueQualityBg_07). Every offset is a fraction of the client height.
PRICE_RE = re.compile(r"\D?(\d{2,5})")  # the voucher glyph in front sometimes reads as a stray character
LEVEL_RE = re.compile(r"lv\.?\s*(\d+)")
TIER_NAMES = {4: "gold", 3: "purple", 2: "blue", 1: "plain"}
CARD_CLICK_DY = 0.04  # name row, above the price pill
EVENT_DIALOGUE_XY = (0.50, 0.87)  # Random Event dialogue box (bottom centre); the whole screen advances it


@lru_cache(maxsize=None)
def _sign(name: str, heights: tuple[int, ...], grey: bool = True) -> tuple[np.ndarray, ...]:
    """One pictogram at several heights; cv2.imread fails on paths outside the code page."""
    data = np.fromfile(TEMPLATES / f"{name}.png", np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE if grey else cv2.IMREAD_COLOR)
    return tuple(cv2.resize(image, (round(image.shape[1] * h / image.shape[0]), h), interpolation=cv2.INTER_AREA)
                 for h in heights)


FINAL_SIGN_HEIGHTS = (8, 9, 10, 12, 14, 16, 18, 20, 22, 24, 27, 30, 34, 38, 44, 50, 56)
SCALES_HEIGHTS = (13, 15, 17, 20, 22, 26, 31)
GLASS_HEIGHTS = (80, 90, 100, 112, 126, 140, 152, 168, 188, 210, 235)


def _door_kind(text: str) -> str | None:
    found = difflib.get_close_matches(_norm(text).strip("."), DOOR_LABELS, n=1, cutoff=0.8)
    return DOOR_LABELS[found[0]] if found else None


def _hue_tier(hue: float) -> int:
    """OpenCV hue of a quality glow -> tier: gold 18, purple 133, blue 109 (T_RogueQualityBg_03/04/05)."""
    return 4 if 10 <= hue < 35 else 2 if 90 <= hue < 122 else 3 if 122 <= hue < 165 else 1


def is_inworld_hud(boxes: list[OcrBox]) -> bool:
    """The room objective line is on screen under the left HUD, so this is the 3D world, not a fullscreen panel
    (the Random Event panel shows only its own "Progress" copy)."""
    return any(b.cx < 0.32 and 0.18 <= b.cy <= 0.45 and (any(c in (t := _norm(b.text)) for c in INWORLD_OBJECTIVES)
                                                           or DOOR_OBJECTIVE_RE.search(t.replace(" ", "")))
               for b in boxes)


@dataclass
class OcrBox:
    text: str
    score: float
    cx: float  # normalized 0..1 of full client width
    cy: float  # normalized 0..1 of full client height
    x0: float
    y0: float
    x1: float
    y1: float


def is_clerk_label(b: OcrBox) -> bool:
    """The shopkeeper's floating "Supplies Shop", outside the left HUD."""
    if b.score < .76 or not 0 <= b.cy < .45 or (b.cx < .24 and .08 <= b.cy < .31):
        return False
    return difflib.SequenceMatcher(None, _norm(b.text), "suppliesshop").ratio() >= .82


@dataclass
class DoorTarget:
    kind: str       # 'boss' | 'battle' | 'elite' | 'shop' | 'event'
    nx: float       # normalized x (0..1)
    ny: float       # normalized y (0..1)
    score: float
    size_px: int    # matched icon size in 720p space


@dataclass
class BeaconTarget:
    nx: float
    ny: float
    height_720: int
    kind: str       # 'blue' | 'red' | 'crimson' | door kind | 'event' | last room: 'reward' | 'exit' | 'lobby'


@dataclass
class ShopCard:
    name: str        # OCR name, or "#price@x,y" when none was read
    price: int
    tier: int        # 4 gold, 3 purple, 2 blue, 1 catalyst or unknown glow
    level: int       # catalyst "Lv. N" (the level buying it gives), 0 if none
    sold_out: bool
    nx: float        # click point (name row)
    ny: float

    @property
    def key(self) -> tuple[int, int, int]:
        return (self.tier, self.price, self.level)

    @property
    def rank(self) -> tuple[bool, int, int, int]:
        """Buy order: "Doubled Chips" first (it raises every later balance), then key."""
        return (DOUBLED_CHIPS in _norm(self.name), *self.key)


@dataclass
class ShopScan:
    balance: int | None                    # Hospitality Vouchers, top right
    cards: list[ShopCard]
    selected_price: int | None = None      # right pane's cost pill; None when it reads "Sold Out" or "Not enough ..."
    buy_pos: tuple[float, float] | None = None  # "Purchase" (Store) or "Confirm" (Catalyst Shop)
    buy_enabled: bool = False              # the game greys the button out when it will not sell (bCanBuy)


def pick_card(cards: list[ShopCard], balance: int | None, skip: set[str] | tuple = ()) -> ShopCard | None:
    """Card to buy next: "Doubled Chips", then highest quality, then the dearer one, then the higher catalyst level."""
    if balance is None:
        return None
    return max((c for c in cards if not c.sold_out and c.price <= balance and c.name not in skip),
               key=lambda c: c.rank, default=None)


@dataclass
class RewardCard:
    slot: int        # 1..3, the key that picks it
    tier: int        # TIER_NAMES
    level: int       # catalyst "Lv. N", 0 if none


def best_reward(cards: list[RewardCard]) -> RewardCard | None:
    """Best quality, then the higher level; a tie keeps the leftmost (key 1)."""
    return max(cards, key=lambda c: (c.tier, c.level, -c.slot), default=None)


@dataclass
class HotelObservation:
    state: str
    # States:
    #   menus: 'shop' | 'settlement' | 'entrance' | 'tally_confirm' | 'pause_menu' | 'card_select' |
    #          'dismiss' | 'event' | 'unknown'
    #   world: 'battle' | 'start_prompt' | 'select_door' | 'approach_hourglass' | 'find_target' | 'unknown'
    detail: str = ""
    confirm_pos: tuple[float, float] | None = None
    click_pos: tuple[float, float] | None = None
    door: DoorTarget | None = None
    beacon: BeaconTarget | None = None
    interact_label: str = ""
    menu: bool = False      # classified from a cursor-visible (menu) frame
    ocr: str = ""           # compact OCR text, for logs
    boxes: list[OcrBox] = field(default_factory=list)
    shop: ShopScan | None = None
    progress: str = ""      # exploration HUD "N/M"
    prompt_index: int = 0   # row of interact_label in the F-prompt stack (0 = top, selected when the stack opens)
    prompt_count: int = 0
    cards: list[RewardCard] = field(default_factory=list)
    objective: str = ""     # room objective read: 'door' (room done, pick a door), 'target' (interact first), ''
    final_room: bool = False      # the last room's objective (Check Out, Check-In Incentives)
    confirm_enabled: bool = False  # card pick: Confirm lit (a card is selected)
    confirm_visible: bool = False  # card pick: Confirm on screen (read or lit); hidden while the screen closes
    give_up_pos: tuple[float, float] | None = None   # Check-In Incentives popup buttons
    claim_1x_pos: tuple[float, float] | None = None
    claim_2x_pos: tuple[float, float] | None = None


class HotelVision:
    """Read one English-client frame.

    ``ocr(crop)`` returns ``(text, confidence, x0, y0, x1, y1)`` rows in crop
    pixels, so tests can feed the classifier without an OCR engine.
    """

    def __init__(self, ocr) -> None:
        self._ocr = ocr

    def ocr_region(
        self, frame_bgr: np.ndarray, rx0: float, ry0: float, rx1: float, ry1: float, max_w: int = 960
    ) -> list[OcrBox]:
        h, w = frame_bgr.shape[:2]
        px0, py0 = max(0, int(w * rx0)), max(0, int(h * ry0))
        px1, py1 = min(w, int(w * rx1)), min(h, int(h * ry1))
        if px1 - px0 < 16 or py1 - py0 < 12:
            return []
        crop = frame_bgr[py0:py1, px0:px1]
        scale = 1.0
        if crop.shape[1] > max_w:
            scale = max_w / float(crop.shape[1])
            crop = cv2.resize(
                crop, (max_w, max(12, int(round(crop.shape[0] * scale)))), interpolation=cv2.INTER_AREA
            )
        out: list[OcrBox] = []
        for text, conf, bx0, by0, bx1, by1 in self._ocr(crop) or ():
            if not str(text).strip() or float(conf) < 0.55:
                continue
            x0, x1 = (px0 + bx0 / scale) / w, (px0 + bx1 / scale) / w
            y0, y1 = (py0 + by0 / scale) / h, (py0 + by1 / scale) / h
            out.append(OcrBox(str(text).strip(), float(conf), (x0 + x1) * 0.5, (y0 + y1) * 0.5, x0, y0, x1, y1))
        # Reading order: text lines from top to bottom, then left to right.
        out.sort(key=lambda b: (round(b.cy / 0.012), b.cx))
        return out

    def find_door_labels(self, frame_bgr: np.ndarray, prefer_safe: bool = True) -> tuple[list[DoorTarget], list[OcrBox]]:
        """Room doors by their floating English label ("Combat", "Supplies Shop"...), best first, plus the OCR boxes
        (each text once; the left tile also reads the left HUD, so a cleared room needs no other OCR).

        A box cut by a tile's inner edge is dropped, the other tile has it whole: the hourglass's "Start Battle" read
        as "t Battle" was taken for a battle door (18:56)."""
        boxes: list[OcrBox] = []
        for tx0, tx1 in DOOR_TILES:
            for b in self.ocr_region(frame_bgr, tx0, DOOR_Y0, tx1, DOOR_Y1, max_w=736):
                cut = (tx0 > 0 and b.x0 < tx0 + 0.005) or (tx1 < 1 and b.x1 > tx1 - 0.005)
                if not cut and not any(abs(b.cx - k.cx) < 0.03 and abs(b.cy - k.cy) < 0.015 for k in boxes):
                    boxes.append(b)
        hits: list[DoorTarget] = []
        for b in boxes:
            if b.cx < 0.24 and b.cy < 0.31:  # left HUD; a door label below it (x 0.05, y 0.33) counts
                continue
            kind = _door_kind(b.text)
            if kind:
                hits.append(DoorTarget(kind, b.cx, b.cy, b.score, 0))
        prio = DOOR_PRIORITY_SAFE if prefer_safe else DOOR_PRIORITY_ALL
        hits.sort(key=lambda d: (prio.index(d.kind), -d.score))
        return hits, boxes

    def _top_clerk(self, frame: np.ndarray) -> OcrBox | None:
        """The clerk's label while the top edge of the screen cuts it: continue the letters upwards for the OCR."""
        strip = cv2.resize(frame[:round(frame.shape[0] * .12)], (NORM_W, 86), interpolation=cv2.INTER_AREA)
        padded = cv2.copyMakeBorder(strip, 16, 0, 0, 0, cv2.BORDER_REPLICATE)
        for left, right in ((0., .6), (.4, 1.)):
            for b in self.ocr_region(padded, left, 0, right, 1):
                y0 = max(0., b.y0 * len(padded) - 16) / NORM_H
                y1 = (b.y1 * len(padded) - 16) / NORM_H
                hit = OcrBox(b.text, b.score, b.cx, (y0 + y1) / 2, b.x0, y0, b.x1, y1)
                if y1 > 0 and hit.cy < .08 and is_clerk_label(hit):
                    return hit
        return None

    @staticmethod
    def _far_scales(frame: np.ndarray) -> DoorTarget | None:
        """The clerk's scales pictogram, still too far away for its text to be read."""
        img = cv2.resize(frame, (NORM_W, NORM_H), interpolation=cv2.INTER_AREA)
        area = img[105:350]
        grey = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY)
        best = None
        for mono, colour in zip(_sign("h-shop", SCALES_HEIGHTS), _sign("h-shop", SCALES_HEIGHTS, False)):
            _, rough, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(grey, mono, cv2.TM_CCOEFF_NORMED))
            if rough < .72:
                continue
            h, w = mono.shape
            score = float(cv2.matchTemplate(area[y:y + h, x:x + w], colour, cv2.TM_CCOEFF_NORMED)[0, 0])
            if score <= .80 or (best and score <= best.score):
                continue
            cx, base = x + w // 2, y + 105 + h
            nx, ny = (x + w * .5) / NORM_W, (y + 105 + h * .5) / NORM_H
            caption = img[base:base + 2 * h, max(0, cx - 21):cx + 22]
            if not (nx < .24 and ny < .317) and (caption.min(axis=2) > 130).sum() >= 6:
                best = DoorTarget("shop", nx, ny + h * 1.05 / NORM_H, score, h)
        return best

    @staticmethod
    def _final_sign(small: np.ndarray, redeem: bool) -> BeaconTarget | None:
        """The last room's exit and gift pictograms, each with a bright caption. Blue walls alone are no target."""
        grey = cv2.cvtColor(small[:468], cv2.COLOR_BGR2GRAY)
        for kind in (("gift", "exit") if redeem else ("exit",)):
            best = None
            for sign in _sign(f"h-{kind}", FINAL_SIGN_HEIGHTS):
                _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(grey[:375], sign, cv2.TM_CCOEFF_NORMED))
                h, w = sign.shape
                if score < (.82 if h < 10 else .803) or (best and score <= best[0]):
                    continue
                cx = x + w // 2
                caption = grey[y + h:y + 2 * h + 4, max(0, cx - 2 * h):cx + 2 * h]
                if y >= 6 and (caption > 152).sum() >= max(10, h * h * .09):
                    best = score, cx, y, h
            if best is None:
                continue
            _, cx, y, h = best
            nx, ny = cx / NORM_W, y / NORM_H
            if kind == "gift":
                return BeaconTarget(nx, ny, round((3.65 if h < 24 else 1.38) * h), "lobby" if h < 24 else "reward")
            if redeem and h >= 33:
                continue
            if h < 28 or redeem:  # The incentives stand right of the exit.
                return BeaconTarget(min(.965, nx + (5.15 * h / NORM_W if redeem else 0)), ny, round(3.65 * h), "lobby")
            return BeaconTarget(nx, ny, round(3.8 * h), "exit")
        return None

    def final_beacon(self, frame: np.ndarray, redeem: bool) -> BeaconTarget | None:
        """Where Check Out (or, with redeem, the Check-In Incentives) stands in the last room.

        Only for steering: every action still needs its own F prompt."""
        wanted, kind = ("incentives", "reward") if redeem else ("checkout", "exit")
        small = cv2.resize(frame, (NORM_W, NORM_H), interpolation=cv2.INTER_AREA)
        sign = self._final_sign(small, redeem)
        if sign:
            return sign
        # A blue hologram, a low chest or a tall exit, with its nameplate just above.
        mask = cv2.inRange(cv2.cvtColor(small, cv2.COLOR_BGR2HSV), (102, 30, 94), (132, 210, 255))
        mask[:65] = mask[555:] = 0
        mask[:, :65] = mask[:, 1215:] = 0
        merged = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        _, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
        found = []
        for x, y, width, height, area in stats[1:]:
            nx, ratio = (x + width * .5) / NORM_W, width / height
            if (area >= max(160, .32 * width * height) and 18 <= width <= 295 and 10 <= height <= 450
                    and .09 < nx < .94 and ((1.15 < ratio < 4.8) if redeem else (.26 < ratio < .93))):
                found.append((int(area), nx, y / NORM_H, int(height)))
        for _, nx, ny, height in sorted(found, reverse=True)[:3]:
            for b in self.ocr_region(frame, max(0, nx - .107), max(0, ny - min(.35, .14 + height / NORM_H * .90)),
                                     min(1, nx + .107), min(.79, ny + .045), max_w=540):
                if abs(b.cx - nx) <= .054 and b.cy <= ny + .02 and wanted in _norm(b.text):
                    return BeaconTarget(nx, ny, height, kind)
        # Far away the hologram is washed out; its nameplate may still be readable.
        for x0, x1 in ((.02, .54), (.46, .98)):
            for b in self.ocr_region(frame, x0, 0., x1, .54, max_w=900):
                if b.score < .72 or (b.cx < .28 and b.cy < .36) or wanted not in _norm(b.text):
                    continue
                height = b.y1 - b.y0
                if redeem:
                    return BeaconTarget(b.cx, b.cy, round(height * 1800), kind)
                return BeaconTarget(b.cx, b.cy, round(height * 2600), "lobby" if height < .032 else kind)
        return None

    @staticmethod
    def _crimson_glass(frame: np.ndarray) -> BeaconTarget | None:
        """A close red hourglass, whose sign is already above the top of the screen."""
        small = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
        grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        best = None
        for glass in _sign("h-glass", GLASS_HEIGHTS):
            _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(grey, glass, cv2.TM_CCOEFF_NORMED))
            if score < .61 or (best and score <= best[0]):
                continue
            h, w = glass.shape
            b, g, r = cv2.split(small[y:y + h, x:x + w].astype(np.int16))
            pink = (r >= 165) & (r - b > 32) & (b > 85) & (b >= g - 4) & (r - g >= 45)
            if min(pink[:h // 2].mean(), pink[h // 2:].mean()) > .12:
                best = score, BeaconTarget((x + w / 2) / 640, (y + h / 2) / 360, h * 2, "crimson")
        return best[1] if best else None

    def _combat_sign(self, frame: np.ndarray, boxes: list[OcrBox], last: bool) -> BeaconTarget | None:
        """The hourglass that starts this room's fight, by its floating name or its red glass."""
        names = ("boss",) if last else ("elite", "battle", "boss")

        def find(pool):
            for b in pool:
                if b.score < .72 or not .018 < b.cy < .50 or (b.cx < .24 and b.cy < .31):
                    continue
                kind = _door_kind(b.text)
                if kind in names:
                    return BeaconTarget(b.cx, b.cy, round((b.y1 - b.y0) * 2150), kind)
            return None

        return (find(boxes) or self._crimson_glass(frame)
                or find(self.ocr_region(frame, .012, .012, .988, .49, max_w=1232)))

    def _event_table(self, frame: np.ndarray) -> BeaconTarget | None:
        """The table that starts a random event, by its floating name; the top edge may cut the first letter."""
        for b in self.ocr_region(frame, .02, 0., .98, .54, max_w=1248):
            if (b.score >= .68 and not (b.cx < .24 and .18 < b.cy < .34)
                    and difflib.SequenceMatcher(None, _norm(b.text), "randomevent").ratio() >= .80):
                return BeaconTarget(b.cx, b.cy, round((b.y1 - b.y0) * 3700), "event")
        return None

    def find_hourglass_beacon(self, frame_720: np.ndarray) -> BeaconTarget | None:
        """Locate the glowing blue or crimson combat-start hourglass in the center 3D room."""
        y0, y1 = int(NORM_H * 0.14), int(NORM_H * 0.78)
        x0, x1 = int(NORM_W * 0.08), int(NORM_W * 0.92)
        roi = frame_720[y0:y1, x0:x1]
        b = roi[:, :, 0].astype(np.int16)
        g = roi[:, :, 1].astype(np.int16)
        r = roi[:, :, 2].astype(np.int16)

        blue_glow = ((b >= 175) & (g >= 125) & (b - r >= 22)).astype(np.uint8) * 255
        red_glow = ((r >= 185) & (g <= 145) & (r - b >= 45)).astype(np.uint8) * 255

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        best: tuple[float, BeaconTarget] | None = None

        for kind, mask in (("blue", blue_glow), ("red", red_glow)):
            closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
            n_labels, _, stats, centroids = cv2.connectedComponentsWithStats(closed, connectivity=8)
            for i in range(1, n_labels):
                bw = int(stats[i, cv2.CC_STAT_WIDTH])
                bh = int(stats[i, cv2.CC_STAT_HEIGHT])
                area = int(stats[i, cv2.CC_STAT_AREA])
                # Hourglass is taller than wide (or compact luminous pillar), not a flat floor strip
                if bh < 22 or bh > 260 or bw < 10 or bw > 140 or area < 160:
                    continue
                aspect = bh / max(1.0, float(bw))
                if aspect < 0.9 or aspect > 6.5:
                    continue
                cx = (x0 + float(centroids[i][0])) / NORM_W
                cy = (y0 + float(centroids[i][1])) / NORM_H
                if cx < .22 and cy > .58:  # The party's portraits.
                    continue
                # Prefer beacons nearer horizontal center and larger vertical prominence
                rank = area * (1.2 - abs(cx - 0.5))
                if best is None or rank > best[0]:
                    best = (rank, BeaconTarget(cx, cy, bh, kind))
        return best[1] if best else None

    def shop_scan(self, frame_bgr: np.ndarray) -> ShopScan:
        """Voucher balance, the visible item cards (price, quality, Sold Out), and the buy button's state."""
        h, w = frame_bgr.shape[:2]
        # Two overlapping tiles (one wide crop gets shrunk and loses prices); keep the longer copy of overlap duplicates.
        raw = (self.ocr_region(frame_bgr, 0.0, 0.08, 0.37, 0.98, max_w=736)
               + self.ocr_region(frame_bgr, 0.33, 0.08, 0.72, 0.98, max_w=736))
        grid: list[OcrBox] = []
        for b in sorted(raw, key=lambda b: -len(b.text)):
            if not any(abs(b.cx - k.cx) < 0.02 and abs(b.cy - k.cy) < 0.012 for k in grid):
                grid.append(b)
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        cards: list[ShopCard] = []
        for p in sorted(grid, key=lambda b: (round(b.cy, 2), b.cx)):
            m = PRICE_RE.fullmatch(p.text.strip())
            if not m or p.cx > 0.70:
                continue
            col = sorted((b for b in grid if b is not p and abs(b.cx - p.cx) < 0.03), key=lambda b: b.cy)
            name = " ".join(b.text for b in col if p.cy - 0.07 < b.cy < p.cy - 0.015)
            sold = any("sold" in _norm(b.text) for b in col if p.cy - 0.16 < b.cy < p.cy - 0.05)
            lv = next((int(x.group(1)) for b in col if p.cy - 0.21 < b.cy < p.cy - 0.14
                       and (x := LEVEL_RE.search(_norm(b.text)))), 0)
            band = hsv[int((p.cy - 0.075) * h):int((p.cy - 0.035) * h),
                       max(0, int((p.cx - 0.03) * w)):int((p.cx + 0.03) * w)].reshape(-1, 3)
            lit = band[(band[:, 1] > 60) & (band[:, 2] > 60)]
            hue = float(np.median(lit[:, 0])) if len(lit) > 0.3 * max(1, len(band)) else -1.0
            tier = _hue_tier(hue)
            price = int(m.group(1))
            ny = p.cy - CARD_CLICK_DY
            cards.append(ShopCard(name or f"#{price}@{p.cx:.2f},{ny:.2f}", price, tier, lv, sold, p.cx, ny))
        top = self.ocr_region(frame_bgr, 0.80, 0.0, 0.95, 0.11)
        balance = next((int(x.group(1)) for b in top if 0.84 < b.cx < 0.92
                        and (x := re.fullmatch(r"(\d{1,6})\D{0,2}", b.text.strip()))), None)
        right = self.ocr_region(frame_bgr, 0.70, 0.74, 1.0, 0.98)
        sel = next((int(x.group(1)) for b in right if b.cy < 0.885 and (x := PRICE_RE.fullmatch(b.text.strip()))), None)
        buy = next(((b.cx, b.cy) for b in right if b.cy >= 0.86 and _norm(b.text).strip(" .") in ("purchase", "confirm")),
                   None)
        enabled = False
        if buy:  # enabled: light gold (V ~226); disabled: dark outline (V ~39)
            patch = hsv[int((buy[1] - 0.02) * h):int((buy[1] + 0.02) * h), int((buy[0] - 0.05) * w):int((buy[0] + 0.05) * w), 2]
            enabled = patch.size > 0 and float(patch.mean()) > 120
        return ShopScan(balance, cards, sel, buy, enabled)

    def card_scan(self, frame_bgr: np.ndarray, seen: list[OcrBox] = ()) -> list[RewardCard]:
        """Quality and catalyst level of the three reward cards (keys 1/2/3, left to right).

        Quality: the most common quality hue among bright, saturated pixels of the card (same glow hues as the Store).
        shortcut: assumes three cards; two would be centred at x 0.40 / 0.60 (the box re-centres), and the runner
        falls back to key 1 when a pick does not take. Upgrade once a real 2-card frame is captured."""
        h, w = frame_bgr.shape[:2]
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        boxes = (self.ocr_region(frame_bgr, 0.15, CARD_Y0 - 0.06, 0.52, CARD_Y1 + 0.06, max_w=736)
                 + self.ocr_region(frame_bgr, 0.48, CARD_Y0 - 0.06, 0.85, CARD_Y1 + 0.06, max_w=736) + list(seen))
        out: list[RewardCard] = []
        for slot, cx in enumerate(CARD_SLOTS_X, 1):
            px = hsv[int(CARD_Y0 * h):int(CARD_Y1 * h), int((cx - CARD_HALF_W) * w):int((cx + CARD_HALF_W) * w)].reshape(-1, 3)
            lit = px[(px[:, 1] > 90) & (px[:, 2] > 110)]
            counts = {t: 0 for t in (4, 3, 2)}
            for t in map(_hue_tier, lit[:, 0].astype(float)):
                if t in counts:
                    counts[t] += 1
            tier = max(counts, key=counts.get)
            tier = tier if counts[tier] >= 0.015 * max(1, len(px)) else 1
            # "Lv. 1 > Lv. 2" (an upgrade): the level after the pick, the larger one.
            level = max((int(n) for b in boxes if abs(b.cx - cx) < CARD_HALF_W + 0.02
                         for n in LEVEL_RE.findall(_norm(b.text))), default=0)
            out.append(RewardCard(slot, tier, level))
        return out

    @staticmethod
    def _find_button(boxes: list[OcrBox], words: tuple[str, ...], min_y: float = 0.45) -> tuple[float, float] | None:
        """Exact button label in the lower part of the screen; never a forbidden button (Purchase, Try Again...).
        A key hint in front counts ("FConfirm", live 230957 snapshot)."""
        cands = [b for b in boxes if b.cy >= min_y and not any(f in _norm(b.text) for f in FORBIDDEN_BUTTONS)]
        for w in words:
            for b in cands:
                t = _norm(b.text).strip(" .")
                if t == w or (t[:1] == "f" and t[1:].strip() == w):
                    return (b.cx, b.cy)
        return None

    @staticmethod
    def _find_end_stay(boxes: list[OcrBox]) -> tuple[float, float] | None:
        """The button that ends the stay. Only the runner decides whether it may be clicked."""
        return next(((b.cx, b.cy) for b in boxes if _norm(b.text).strip(" .") in END_STAY), None)

    @staticmethod
    def confirm_lit(frame_bgr: np.ndarray) -> bool:
        """The card pick's Confirm pill is lit (enabled), from its brightness."""
        h, w = frame_bgr.shape[:2]
        x0, y0, x1, y1 = CARD_CONFIRM_BOX
        patch = frame_bgr[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        return patch.size > 0 and float(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)[:, :, 2].mean()) > CONFIRM_LIT_V

    def classify(
        self, frame_bgr: np.ndarray, *, cursor_visible: bool = False, prefer_safe_doors: bool = True,
        shop_prompt: bool = False, door_search: bool = False, redeem: bool = False,
        clerk: bool = False, skip_shop: bool = False,
    ) -> HotelObservation:
        """Classify a full Silver Palace client frame into the active Hilbert's Hotel state.

        cursor_visible: try the menus first (also the unfocused game, whose frame alone has to tell menus from the
        world: GetCursorInfo then describes the user's other app).
        shop_prompt: the shop clerk's F prompt "Purchase" counts as a start prompt (the runner turns it off once the
        room's shop is done).
        door_search: the room is cleared (the runner saw "Select a room door to enter."): read only the door tiles
        (they cover the left HUD too) and the F prompts, and never run the hourglass finder.
        redeem: the runner wants the last room's Check-In Incentives: its F prompt comes first and "Check Out" is not
        taken meanwhile. Off: the Check-In Incentives prompt is never taken.
        clerk: inside a shop room whose clerk is wanted: also look for the clerk's label and scales.
        skip_shop: this room's shop is done. The clerk carries the same label as a shop door, so it is no exit."""
        if cursor_visible:
            obs = self._classify_menu(frame_bgr)
            # The cursor also shows in the world after focus comes back to the game: the room objective decides.
            # Its own crop, as the whole frame gets too small for that line (real close-up frame). "shop" too: the
            # clerk's "Purchase" prompt is a shop keyword; "entrance" too: so is the "Check-In Incentives" prompt.
            if (obs.state not in ("unknown", "event", "shop", "entrance")
                    or not is_inworld_hud(self.ocr_region(frame_bgr, 0.0, 0.10, 0.32, 0.40))):
                return obs
            world = self._classify_world(frame_bgr, prefer_safe_doors, shop_prompt, door_search, redeem, clerk, skip_shop)
            world.detail += " [cursor shown in world]"
            return world
        return self._classify_world(frame_bgr, prefer_safe_doors, shop_prompt, door_search, redeem, clerk, skip_shop)

    def _classify_menu(self, frame_bgr: np.ndarray) -> HotelObservation:
        # Whole frame: the screen titles sit in the top-left corner ("Store", "Catalyst Shop", "Select Catalysts").
        boxes = self.ocr_region(frame_bgr, 0.0, 0.0, 1.0, 1.0, max_w=1280)
        texts = [_norm(b.text).strip(" .") for b in boxes]
        joined = " | ".join(texts)

        def has(words: tuple[str, ...]) -> bool:
            return any(w in joined for w in words)

        def obs(state: str, detail: str, **kw) -> HotelObservation:
            return HotelObservation(state, detail, menu=True, ocr=joined[:160], boxes=boxes, **kw)

        # The Vitality top-up spends items: recognised first, so it is only ever closed.
        if any(k in joined for k in STAMINA_KEYWORDS) and not has(EVENT_KEYWORDS) and not any(t in SHOP_TITLES for t in texts):
            return obs("stamina_topup", "Vitality top-up (closing, never confirmed)")
        if "incentives" in joined and has(REDEEM_KEYWORDS) and not has(ENTRANCE_LOBBY):
            claims: dict[int, tuple[float, float]] = {}
            cl = sorted((b for b, t in zip(boxes, texts) if t.startswith("claim") and "reward" not in t), key=lambda b: b.cx)
            for i, b in enumerate(cl):  # left to right: 1x, 2x; the multiplier when OCR read it
                m = CLAIM_RE.match(_norm(b.text))
                claims.setdefault(int(m.group(1)) if m and m.group(1) in ("1", "2") else i + 1, (b.cx, b.cy))
            give_up = next(((b.cx, b.cy) for b, t in zip(boxes, texts) if "giveup" in t), None)
            free = FREE_RE.search(joined)
            # Without a button these are the words of the room's objective and F prompt, not the popup.
            if claims or give_up:
                return obs("redeem_popup", f"Check-In Incentives (claims {sorted(claims)}, free {free.group(1) if free else '?'})",
                           give_up_pos=give_up, claim_1x_pos=claims.get(1), claim_2x_pos=claims.get(2))
        cues = sum(c in joined for c in SETTLE_CUES)
        settle = (any(t in SETTLE_TITLES for t in texts) and cues >= 1) or cues >= 3
        tip_title = any(t in DISMISS_TITLES for b, t in zip(boxes, texts) if b.cy < 0.15)
        if (has(DISMISS_KEYWORDS) or tip_title) and not settle:
            return obs("dismiss", "Reward tip", click_pos=(0.50, 0.86))
        if any(t in SHOP_TITLES for t in texts) or has(SHOP_KEYWORDS):
            scan = self.shop_scan(frame_bgr)
            return obs("shop", f"Shop ({len(scan.cards)} cards, vouchers {scan.balance})", shop=scan)
        if settle:
            return obs("settlement", "Results screen", confirm_pos=self._find_button(boxes, ("exit",)))
        if LEAVE_FOR_NOW not in joined and not has(ENTRANCE_LOBBY) and any(DEFEAT_RE.search(t) for t in texts):
            button = self._find_end_stay(boxes) or (
                self._find_button(boxes, ("exit",)) if "tryagain" in joined else None)
            if button:
                return obs("defeat", "Lost fight", confirm_pos=button)
        if has(ENTRANCE_KEYWORDS):
            return obs("entrance", "Hotel lobby panel: Check In / Extend Stay yourself",
                       confirm_pos=self._find_end_stay(boxes) if "extendstay" in joined else None)
        if has(TALLY_KEYWORDS):
            return obs("tally_confirm", "Tally popup", confirm_pos=self._find_button(boxes, ("confirm",)))
        if has(PAUSE_KEYWORDS):
            return obs("pause_menu", "Pause menu (closing)")
        if has(CARD_KEYWORDS):
            cards = self.card_scan(frame_bgr, boxes)
            confirm = self._find_button(boxes, ("confirm",), min_y=0.6)
            lit = self.confirm_lit(frame_bgr)
            return obs("card_select", "Card selection: " + " ".join(
                f"{c.slot}={TIER_NAMES[c.tier]}{f'/Lv{c.level}' if c.level else ''}" for c in cards)
                + (" [Confirm lit]" if lit else " [Confirm off]" if confirm else " [Confirm hidden]"),
                confirm_pos=confirm, cards=cards, confirm_enabled=lit, confirm_visible=lit or confirm is not None)
        if has(EVENT_KEYWORDS) or "progress" in texts:
            # Random Event panel (UMG_WP_AdventurePanel_V2): options in List_Select, a column centred at about
            # (0.78, 0.52); the dialogue (SizeBox 308 px) at the bottom centre, y 0.79..0.94; Btn_Click covers the whole
            # screen and advances the dialogue. Pick the topmost option, else click the dialogue box.
            opts = sorted(
                (b for b, t in zip(boxes, texts)
                 if 0.60 <= b.cx <= 0.97 and 0.22 <= b.cy <= 0.80 and len(t) >= 4 and any(c.isalpha() for c in t)
                 and t not in ("progress", "continue") and not any(f in t for f in FORBIDDEN_BUTTONS)),
                key=lambda b: b.cy,
            )
            pick = (opts[0].cx, opts[0].cy) if opts else EVENT_DIALOGUE_XY
            return obs("event", f"Random Event ({'option ' + opts[0].text[:30] if opts else 'dialogue'})",
                       click_pos=pick, confirm_pos=self._find_button(boxes, ("continue",)))
        return obs("unknown", f"menu ({joined[:60]})")

    def _classify_world(self, frame_bgr: np.ndarray, prefer_safe_doors: bool, shop_prompt: bool = False,
                        door_search: bool = False, redeem: bool = False, clerk: bool = False,
                        skip_shop: bool = False) -> HotelObservation:
        doors: list[DoorTarget] | None = None
        label_boxes: list[OcrBox] = []
        if door_search:
            # Cleared room: battle timers do not start here, and the door tiles read the left HUD as well (5 OCR
            # calls per look-around step made the 19:00 run's search slow).
            doors, label_boxes = self.find_door_labels(frame_bgr, prefer_safe=prefer_safe_doors)
            top_boxes, top_txt = [], ""
            obj_boxes = [b for b in label_boxes if b.cx < 0.32 and 0.10 <= b.cy <= 0.40]
        else:
            top_boxes = self.ocr_region(frame_bgr, 0.30, 0.0, 0.70, 0.26)
            top_txt = "".join(_norm(b.text) for b in top_boxes)
            timer = next(filter(None, (TIMER_RE.search(_norm(b.text)) for b in top_boxes)), None)
            if timer or any(c in top_txt for c in HORDE_CUES):
                return HotelObservation("battle", f"Timed battle ({timer.group(0) if timer else 'horde'})",
                                          ocr=top_txt[:80], boxes=top_boxes)
            obj_boxes = self.ocr_region(frame_bgr, 0.0, 0.10, 0.32, 0.40)
        obj_txt = "".join(_norm(b.text) for b in obj_boxes)
        if OBJECTIVE_RE.search(obj_txt):
            return HotelObservation("battle", f"Combat ({obj_txt[:40]})", ocr=obj_txt[:80], boxes=obj_boxes)

        inter_boxes = self.ocr_region(frame_bgr, 0.45, 0.40, 0.80, 0.68) if not door_search or shop_prompt else []
        inter_txt = "".join(_norm(b.text) for b in inter_boxes)
        boxes = top_boxes + obj_boxes + inter_boxes
        pm = PROGRESS_RE.search(" ".join(_norm(b.text) for b in obj_boxes))
        progress = f"{pm.group(1)}/{pm.group(2)}" if pm else ""
        ocr = f"top[{top_txt[:40]}] left[{obj_txt[:90]}] mid[{inter_txt[:40]}]"
        # The F prompts are one vertical list (UMG_BigWorld_InteractingObject_MultiList): rows sorted by action id,
        # the top row is selected whenever the list opens, F runs the selected row, each wheel notch moves one row.
        rows = sorted((b for b in inter_boxes if any(p in _norm(b.text) for p in ALL_PROMPTS)), key=lambda b: b.cy)
        door_objective = bool(DOOR_OBJECTIVE_RE.search(obj_txt))
        # Elite rooms on the way offer the same optional Vitality chest as the last room. Only the last room counts.
        final = (any(c in obj_txt for c in FINISH_CUES if c != VITALITY_CUE)
                 or (VITALITY_CUE in obj_txt and not door_objective))
        if pm and int(pm[1]) < int(pm[2]) and "tallytheresults" not in obj_txt:
            final = False
        redeem = redeem and final
        labels = (REDEEM_PROMPT,) + tuple(p for p in PROMPT_LABELS if p != "checkout") if redeem else PROMPT_LABELS
        wanted = labels + (("purchase",) if shop_prompt else ()) + (("restorehp",) if HEAL_OBJECTIVE in obj_txt else ())
        for kw in wanted:
            if kw == "claimrewards" and not redeem and (final or VITALITY_CUE in obj_txt):
                continue  # It costs Vitality.
            hit = next((b for b in rows if kw in _norm(b.text)), None)
            if hit is None and kw not in inter_txt:
                continue
            # Labels floating in the room can be in the same crop: count only the list around the hit.
            # Without a hit the label was split over two boxes and has no known row.
            stack = [hit] if hit else []
            for b in reversed(rows[:rows.index(hit)] if hit else []):
                if abs(b.cx - hit.cx) < .075 and stack[0].cy - b.cy <= .14:
                    stack.insert(0, b)
            index = len(stack) - 1 if hit else 0
            for b in rows[rows.index(hit) + 1:] if hit else []:
                if abs(b.cx - hit.cx) < .075 and b.cy - stack[-1].cy <= .14:
                    stack.append(b)
            count = max(1, len(stack))
            return HotelObservation("start_prompt", f"Interact: {kw} (row {index + 1}/{count})", interact_label=kw,
                                      ocr=ocr, boxes=boxes, progress=progress, prompt_index=index, prompt_count=count,
                                      final_room=final)

        # "Interact with the target..." wants the hourglass (the doors stay locked until then); "Select a room door
        # to enter." wants a door and never the hourglass finder, which lights up on the glowing floor and thresholds.
        # A rest room ("Interact to heal.") or the last room ("Interact to finish this run ...") wants its NPC.
        target_mode = final or "interactwiththe" in obj_txt or HEAL_OBJECTIVE in obj_txt
        npc = HEAL_OBJECTIVE if HEAL_OBJECTIVE in obj_txt else "finish" if final else ""
        door_mode = not target_mode and door_objective
        objective = "target" if target_mode else "door" if door_mode else ""
        if not target_mode:
            if doors is None:
                doors, label_boxes = self.find_door_labels(frame_bgr, prefer_safe=prefer_safe_doors)
            if skip_shop:
                doors = [d for d in doors if d.kind != "shop"]
            elif clerk and not any(map(is_clerk_label, label_boxes)):
                if label := self._top_clerk(frame_bgr):
                    label_boxes.append(label)
                elif scales := self._far_scales(frame_bgr):
                    doors = [scales, *doors]
            boxes += [b for b in label_boxes if b not in obj_boxes]
            ocr += f" doors[{' | '.join(b.text for b in label_boxes if b not in obj_boxes)[:60]}]"
        # The door tiles run in a door search whatever the objective: the last room's optional bonus door is no next door.
        if not target_mode and (doors or door_mode or door_search):
            return HotelObservation("select_door", f"Next door ({doors[0].kind if doors else 'searching'})",
                                      door=doors[0] if doors else None, ocr=ocr, boxes=boxes, progress=progress,
                                      objective=objective)
        if npc:
            return HotelObservation("find_target", "Rest room: find the healer" if npc == HEAL_OBJECTIVE
                                      else "Last room: find the Check-In Incentives" if redeem
                                      else "Last room: find the Check Out NPC", ocr=ocr, boxes=boxes, progress=progress,
                                      objective=objective, final_room=final,
                                      beacon=self.final_beacon(frame_bgr, redeem) if final else None)

        # A blue glow is also the character's hair, a lamp or an effect: a known start is found by its name.
        if target_mode and "startbattl" in obj_txt:
            start, wanted = self._combat_sign(frame_bgr, boxes + label_boxes, bool(pm and pm[1] == pm[2])), "combat sign"
        elif target_mode and ("randomevent" in obj_txt or "startarand" in obj_txt):
            start, wanted = self._event_table(frame_bgr), "event table"
        else:
            start, wanted = None, ""
        if wanted:
            return HotelObservation("approach_hourglass" if start else "find_target",
                                      f"{'Approaching' if start else 'Looking for'} the {wanted}", beacon=start,
                                      ocr=ocr, boxes=boxes, progress=progress, objective=objective)

        beacon = self.find_hourglass_beacon(cv2.resize(frame_bgr, (NORM_W, NORM_H), interpolation=cv2.INTER_AREA))
        if beacon:
            return HotelObservation("approach_hourglass", "Hourglass beacon visible", beacon=beacon, ocr=ocr, boxes=boxes,
                                      progress=progress, objective=objective)
        return HotelObservation("unknown", f"idle ({obj_txt[:40]})", ocr=ocr, boxes=boxes, progress=progress,
                                  objective=objective)
