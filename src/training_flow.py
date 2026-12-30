"""Automatic training selection and reward flow.

The state machine and the 1920x1080 template coordinates are ported from
Xicheng-Z/ok-sp's ``daily_flow.modules.training_*`` modules.
Every action is gated by a freshly recognised frame: the selected category,
dungeon title, price, difficulty row, reward radio and receipt page are all
verified before the next click.  Unknown or conflicting screens stop input.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
import re
from time import monotonic
import unicodedata

import cv2
import numpy as np

from src.activity_nav import MultipleMatchesError, NavigationError, make_hit, walk_hold_seconds
from src.combat_input import combat_input, send_lock_click
from src.daily_rewards import RewardsError
from src.foreground_click import click_training_point
from src.frame_geometry import (
    FrameGeometryError,
    client_area,
    resize_reference,
)
from src.input_guard import is_background_interaction, is_child_session_interaction
from src.held_inputs import register_pause_listener
from src.training_combat import AttackHold, CombatPolicy, combat_state
from src.training_reader import TRAINING_DUNGEON_OPTIONS, TRAINING_GROUPS


EXERCISE = "实战锻炼"
_RATIO = re.compile(r"(\d{1,4})/(\d{1,4})")
_MAP_TEMPLATES = {
    EXERCISE: "map",
    "燃烧实验": "flame_map",
    "重力实验": "gravity_map",
    "狼王的狩猎": "wolf_map",
    "乱党的骚动": "riot_map",
}
_TABS = {
    "日常筹备": ("prep_entry", 424),
    "潜质探索": ("potential", 520),
    "行装整顿": ("gear", 618),
    "手法积累": ("catalog_method", 716),
}
# These are relative mouse deltas in a 1920-wide game client.  The reference's
# 100px/25px nudges were much too slow on this client.  Live reward steering
# measured about 0.083 screen pixels per mouse count, so the former 900px/300px/
# 100px steps often needed a dozen tiny corrections.  Double every step; after
# crossing the marker, keep using the smaller medium/fine levels instead of
# jumping back to a coarse turn on every frame.
_TURN_STEPS = {
    "left": -1800, "right": 1800,
    "left_small": -600, "right_small": 600,
    "left_fine": -200, "right_fine": 200,
}
_TURNS = {"reward_" + name: name
          for name in ("left", "right", "left_small", "right_small")}
_REWARD_WALK_STEPS = 18
# A full in-place search is bounded so a missed marker/prompt stops with a
# clear reason instead of rotating forever.  Steering turns have their own
# generous cap to contain a pathological feedback loop.
_REWARD_SEARCH_TURNS = 120
_REWARD_TURN_LIMIT = 180
# Direction changes can satisfy each local wait without spending a turn or step.
_REWARD_APPROACH_TIMEOUT = 180.0
# After a forward step the guidance crest may vanish a frame or two before the
# F prompt is drawn.  Poll in place for this long before resuming the search;
# never send another W while the marker is missing.
_REWARD_PROMPT_WAIT = .8
_TURN_CURSOR_MARGIN = 8
# Only walk while the reward crest is tightly centred.  A wider tolerance
# walked diagonally past the interaction point and never produced the F prompt.
_REWARD_ALIGN_PX = 64
_LEVEL_TEMPLATES = (
    "training_level_selected",
    "training_level_row",
    "training_level_lock",
    "training_level_tier",
    "training_level_edge",
    "training_level_lock_selected",
    "training_level_tier_inverse",
)
_APPROACH_STEPS = 42


class TrainingSkip(RuntimeError):
    """The screen is safe to leave but the selected target is not payable."""


@dataclass(frozen=True)
class Scene:
    page: str = "unknown"
    point: tuple | None = None
    energy: int | None = None
    level: int | None = None
    alternate: tuple | None = None
    double_badge: bool = False
    # Steering measurement only; it must not make a stable page look new when
    # template detection jitters by a pixel between frames.
    reward_dx: int | None = field(default=None, compare=False)
    # Diagnostic only: the wide side crest was visible, but neither the forward
    # crest templates nor the distance readout confirmed a reachable reward.
    reward_crest: bool = field(default=False, compare=False)
    # Secondary action on the result page.  Its template position can jitter,
    # and the exit button remains the primary point for leaving the dungeon.
    retry: tuple | None = field(default=None, compare=False)


@dataclass
class _ApproachState:
    """Mutable counters shared by the split approach actions."""

    routes: set[str]
    reward: bool
    moves: int = 0
    walk_moves: int = 0
    scan_turns: int = 0
    turns_made: int = 0
    last_side: str | None = None
    turn_level: int = 0
    last_action: str | None = None
    steps: int = 0
    walk_streak: int = 0


def _turn_anchor_x(width, dx):
    """Return the in-client start closest to centre that fits the whole delta."""
    margin = _TURN_CURSOR_MARGIN
    low = max(margin, margin - dx)
    high = min(width - 1 - margin, width - 1 - margin - dx)
    if low > high:
        raise RuntimeError("历练视角目标超出游戏画面，未调整历练视角")
    return min(max(width // 2, low), high)


@dataclass(frozen=True)
class _Word:
    text: str
    x: float
    y: float


def normalize_frame(frame):
    """Return a 1920x1080 BGR frame for the calibrated training templates."""
    try:
        client = client_area(frame)
    except FrameGeometryError as error:
        if error.reason == "aspect":
            raise RuntimeError(
                "请将游戏客户区设为 16:9（历练按 1920×1080 标定），已停止"
            ) from None
        raise RuntimeError("未捕获到游戏画面，已停止") from None
    frame = resize_reference(client, interpolation=cv2.INTER_LINEAR)
    if frame.ndim == 2:
        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    return np.ascontiguousarray(frame[:, :, :3])


def _ratio(text):
    match = _RATIO.fullmatch(text)
    if match:
        number, total = map(int, match.groups())
        if total and 0 <= number <= total:
            return number, total
    return None


def _read(task, frame, region):
    """OCR one 1920x1080 region, returning normalised coordinates like the reference."""
    x, y, right, bottom = region
    crop = cv2.resize(frame[y:bottom, x:right, :3], None, fx=3, fy=3)
    try:
        boxes = task.ocr(frame=np.ascontiguousarray(crop), threshold=.80,
                         log=False, screenshot=False) or ()
    except TypeError:
        boxes = task.ocr(frame=np.ascontiguousarray(crop), threshold=.80) or ()
    words = []
    for box in boxes:
        raw = getattr(box, "name", None) or getattr(box, "text", "") or ""
        text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(raw)))
        if not text:
            continue
        words.append(_Word(
            text,
            (x + (box.x + box.width / 2) / 3) / 1920,
            (y + (box.y + box.height / 2) / 3) / 1080,
        ))
    return words


def _energy(words):
    right = [word for word in words if word.x > .74 and word.y < .14]
    labels = [word for word in right if word.text.startswith("精力")]
    if labels:
        if len(labels) != 1:
            return None
        anchor = labels[0]
        rest = anchor.text[len("精力"):].lstrip(":").rstrip("+")
        nearby = [word.text.rstrip("+") for word in right
                  if anchor.x < word.x < anchor.x + .22 and abs(word.y - anchor.y) < .025
                  and _ratio(word.text.rstrip("+")) is not None]
        if rest:
            value = _ratio(rest) if not nearby else None
        else:
            value = _ratio(nearby[0]) if len(nearby) == 1 else None
    else:
        readings = [value for word in right
                    if (value := _ratio(word.text.rstrip("+"))) is not None]
        value = readings[0] if len(readings) == 1 else None
    return value[0] if value and value[1] == 240 else None


def _balance(task, frame, x):
    return _energy(_read(task, frame, (x, 34, x + 99, 83)))


def _category(target):
    return next((group for group, names in TRAINING_GROUPS.items() if target in names), None)


def _indirect(hit):
    return bool(
        (hit("training_notice", 878, 360, 1046, 476, .86)
         and hit("training_indirect", 655, 463, 1265, 591, .86))
        or (hit("training_track", 1664, 940, 1842, 1032, .85)
            and hit("training_nearby", 1396, 940, 1595, 1032, .85))
    )


def _direct(frame, hit):
    if _indirect(hit):
        return None
    button = hit("training_travel", 1490, 932, 1793, 1035, .84)
    if (button and hit("training_direct_left", 1385, 943, 1496, 1040, .78)
            and hit("training_direct_right", 1755, 942, 1888, 1040, .78)
            and (frame[975:1000, 1460:1540, :3].min(axis=2) > 153).mean() > .80):
        return button
    return None


def _list_target(frame, hit, target):
    group = _category(target)
    if group not in _TABS or frame is None or frame.shape[:2] != (1080, 1920):
        return None

    def find(key, x, y, right, bottom, threshold=.86):
        return hit("training_" + key, x, y, right, bottom, threshold)

    if not find("heading", 560, 182, 784, 290, .90) or find("notice", 878, 360, 1046, 476):
        return None
    tab_key, base_y = _TABS[group]
    tab = find(tab_key, 267, base_y - 70, 462, base_y + 37)
    active = find("catalog_active", 244, 280, 303, 830, .82)
    if not tab or not active:
        return None
    if abs(tab[1] - active[1] - 10) > 9:
        if target == EXERCISE and find("target", 510, 276, 805, 382):
            if find("exercise", 548, 590, 780, 694):
                point = find("route", 1455, 587, 1610, 722, .83)
                if point:
                    return "list", point
        return "prep", tab

    names = TRAINING_GROUPS[group]
    index = names.index(target)
    if group == "行装整顿":
        x = 673 + 283 * index
        keys = ("wolf", "catalog_inspector", "riot", "catalog_stone")
        if (find(keys[index], x - 148, 284, x + 19, 365)
                and find("catalog_gear_price", x + 65, 293, x + 137, 367)):
            point = find("gear_go", x - 62, 790, x + 64, 880, .83)
            if point:
                return "list", point
        return None

    x = 871 + 379 * (index % 3)
    title_keys = {
        "日常筹备": ("book", "catalog_analysis", "catalog_money"),
        "潜质探索": ("flame", "catalog_ice", "catalog_electric", "gravity",
                     "catalog_radiation", "catalog_pure", "catalog_decay"),
        "手法积累": ("catalog_hero", "catalog_guard", "catalog_killer",
                     "catalog_oracle", "catalog_savior", "catalog_witness"),
    }
    title = find(title_keys[group][index], x - 141, 287, x + 51, 785, .85)
    if not title:
        return None
    button_y = title[1] + 135
    if target == "腐化实验" and 804 < button_y < 904:
        return "scroll", (1160, 672)
    if not 360 <= button_y <= 804:
        return None
    point = find("go" if group == "日常筹备" else "potential_go",
                 x - 52, button_y - 29, x + 53, button_y + 29, .83)
    price = find("catalog_price", x - 133, button_y - 27, x - 53, button_y + 27)
    if (point and price and abs(point[1] - price[1]) <= 6
            and 80 <= point[0] - price[0] <= 104
            and (frame[point[1] - 9:point[1] + 9, x - 50:x - 28, :3].min(axis=2) > 155).mean() > .75):
        return "list", point
    return None


def _locked_detail(frame, hit):
    if not (hit("training_return_enemy", 1415, 306, 1614, 405, .86)
            and hit("training_return_preview", 1415, 779, 1607, 860, .86)):
        return False
    b, g, r = frame[947:1025, 1439:1884, :3].astype("int16").transpose(2, 0, 1)
    return ((r > 148) & (r - g > 78) & (r - b > 75)).sum() >= 120


def _level_point(level):
    if type(level) is not int or not 1 <= level <= 6:
        raise ValueError("历练难度必须为一阶至六阶")
    return 210, 145 + 81 * (level - 1)


def _read_level_row(frame, hit, y):
    def mark(name, left, right, margin, threshold):
        return hit("training_level_" + name, left, y - margin, right, y + margin, threshold)

    tier = mark("tier", 184, 271, 22, .80)
    inverse = not tier and mark("tier_inverse", 184, 271, 22, .87)
    if not (tier or inverse) or abs((tier or inverse)[1] - y) > 5:
        return None
    selected = mark("selected", 12, 68, 36, .86)
    row = mark("row", 21, 64, 36, .87)
    if not selected and not row:
        edge = mark("edge", 12, 52, 36, .88)
        flower = frame[y - 19:y + 20, 44:98, :3].min(axis=2)
        if (not edge or abs(edge[0] - 30) > 3 or (flower > 99).mean() < .72
                or (flower > 231).mean() > .08 or (flower < 45).mean() > .22):
            return None
        selected = edge
    if bool(row) == bool(selected) or abs((row or selected)[1] - y) > 4:
        return None
    lock = mark("lock", 306, 355, 24, .86)
    name = frame[y - 15:y + 14, 102:181, :3].min(axis=2)
    roman = frame[y - 18:y + 18, 52:76, :3].min(axis=2)
    fill = frame[y - 15:y + 19, 263:296, :3].min(axis=2)
    badge = frame[y - 12:y + 17, 317:342, :3].min(axis=2)
    if selected:
        if lock or (fill > 132).mean() < .95:
            return None
        locked_selection = mark("lock_selected", 306, 355, 24, .90)
        if inverse:
            if (not locked_selection or abs(locked_selection[1] - y) > 5
                    or (badge < 112).sum() < 190 or (badge > 172).sum() < 220
                    or (name < 139).sum() < 135 or (roman < 122).sum() < 32):
                return None
            return "selected_locked"
        if (locked_selection or (badge > 128).mean() < .9
                or (name > 193).sum() < 75 or (roman < 92).sum() < 20):
            return None
        return "selected"
    if inverse or not 8 <= fill.mean() <= 42:
        return None
    if lock:
        if (abs(lock[1] - y) > 5 or (badge > 48).sum() < 160 or (name > 70).sum() > 30
                or (name > 31).sum() < 190 or (roman > 32).sum() < 18):
            return None
        return "locked"
    if ((name > 80).sum() < 220 or (roman > 76).sum() < 28
            or not 8 <= badge.mean() <= 42 or (badge > 50).sum() > 25):
        return None
    return "unlocked"


def _read_levels(frame, hit):
    if frame is None or len(frame.shape) != 3 or frame.shape[:2] != (1080, 1920) or frame.shape[2] < 3:
        return None
    selected, first_locked = None, 7
    for level in range(1, 7):
        state = _read_level_row(frame, hit, _level_point(level)[1])
        if state is None:
            return None
        if state in ("selected", "selected_locked"):
            if selected is not None:
                return None
            selected = level
        if state in ("locked", "selected_locked"):
            first_locked = min(first_locked, level)
        elif first_locked <= level:
            return None
    if selected is None or first_locked == 1:
        return None
    return selected, first_locked - 1


def _difficulty(frame, task, hit, target, enter):
    levels = _read_levels(frame, hit)
    if not levels:
        return Scene()
    selected, highest = levels
    if not (1 <= selected <= 6 and 1 <= highest <= 6):
        return Scene()
    if (selected > highest) != (enter is None):
        return Scene()

    def text(box):
        return "".join(word.text for word in _read(task, frame, box)).replace(" ", "")

    if text((97, 37, 292, 98)) != target:
        return Scene()
    expected = target + "·" + "一二三四五六"[selected - 1] + "阶"
    if text((1432, 88, 1720, 157)) != expected:
        return Scene()
    energy = _balance(task, frame, 1623)
    if selected != highest:
        return Scene("difficulty", _level_point(highest), energy, highest)
    return Scene("enter", enter, energy, highest)


def _world_hud(hit):
    """Positive open-world HUD evidence used after the training fight."""
    return bool(
        hit("hud_h", 310, 25, 365, 88, .84)
        and (hit("hud_alt", 1780, 77, 1895, 135, .81)
             or hit("hud_esc", 1780, 77, 1895, 135, .81))
    )


def _reward_distance_visible(frame, centre_x, centre_y):
    """Require the distance readout that accompanies a reachable reward.

    When the reward point is behind the character, its overhead crest is
    replaced by an arrow variant without a distance label.  Walking straight
    at that crest only carries the character farther past it.  On live frames
    the visible forms show a crisp white ``4m``/``5m`` below the crest, while
    the behind forms show only the crest/arrow there.  Bright scenery alone is
    smooth, so count bright pixels with strong local contrast instead of
    testing brightness or saturation over the whole badge area.
    """
    # ``make_hit`` returns the crest centre.  The 41x29 side template's
    # top-left is therefore about (centre_x - 20, centre_y - 14); the distance
    # glyphs sit just below it.  Using the centre keeps the check stable across
    # the close/regular crest templates, whose boxes differ by a few pixels.
    left, top = centre_x - 20, centre_y - 14
    roi = frame[top + 36:top + 57, left + 6:left + 42, :3]
    if roi.shape[:2] != (21, 36):
        return False
    gray = cv2.cvtColor(np.ascontiguousarray(roi), cv2.COLOR_BGR2GRAY).astype(np.float32)
    local = gray - cv2.GaussianBlur(gray, (0, 0), 2.0)
    return int(((gray > 210) & (local > 12)).sum()) >= 24


def _reward_marker(frame, hit):
    if not _world_hud(hit):
        return Scene()
    # The wide side crest is also used by the behind/overshot form, so it must
    # not be the only evidence used for steering.  The forward reward crest is
    # visible in the narrower ROI too: it matches training_mark_close and/or
    # training_mark at high confidence even when no distance text is drawn.
    # Live frames measure .89/.98 for that label-less forward crest, while the
    # side-only behind form measures only .36/.46.  Keep the distance readout as
    # a second, independent confirmation for the nearer side-on form.
    side = hit("training_reward_side", 50, 100, 1870, 700, .70)
    close = hit("training_mark_close", 360, 140, 1560, 435, .65)
    regular = hit("training_mark", 360, 140, 1560, 435, .54)
    marker = side or close or regular
    if not marker:
        # The fight is over and the open-world HUD is present, but the
        # reachable reward is behind us or outside the camera view.  Keep this
        # separate from ``unknown``: only the post-battle caller may turn.
        return Scene("reward_scan")
    forward_crest = bool(close or regular)
    readout = _reward_distance_visible(frame, marker[0], marker[1])
    if not forward_crest and not readout:
        # Only the wide side template matched and there is no distance text.
        # That is the behind/overshot form; walking toward it would carry the
        # character farther away, so let the caller search in place instead.
        return Scene("reward_scan", reward_crest=True)
    dx = marker[0] - 960
    label_less = not readout
    if abs(dx) <= _REWARD_ALIGN_PX:
        return Scene("reward_walk", reward_dx=dx, reward_crest=label_less)
    turn = "right" if dx > 0 else "left"
    return Scene("reward_" + turn + ("_small" if abs(dx) < 340 else ""),
                 reward_dx=dx, reward_crest=label_less)


def _energy_not_lower(before, after):
    """Natural recovery may raise stamina; a loss has no business in this flow."""
    return before is not None and after is not None and before <= after <= 240


def _same_view(before, after):
    if not before or not after or before.page != after.page:
        return False
    # Fight-to-claim takes tens of seconds and stamina can recover one point
    # between two reads.  It is still the same page and the balance is only
    # moving in the safe direction.  A decrease, or a reading appearing or
    # disappearing, must never be treated as the same stable view.
    if before.energy is not None or after.energy is not None:
        if not _energy_not_lower(before.energy, after.energy):
            return False
        before = replace(before, energy=after.energy)
    if before == after:
        return True
    return bool(
        before.page in ("prep", "list", "travel") and before.point and after.point
        and replace(before, point=after.point) == after
        and max(abs(a - b) for a, b in zip(before.point, after.point)) <= 4)


def _recognize_target(frame, task, hit, target):
    if target not in TRAINING_DUNGEON_OPTIONS or _indirect(hit):
        return Scene()

    def words(box):
        return tuple(word.text.strip().replace(" ", "") for word in _read(task, frame, box))

    if hit("training_heading", 560, 182, 784, 290, .90):
        step = _list_target(frame, hit, target)
        if step:
            return Scene(*step, _balance(task, frame, 1571))
        return Scene()
    if hit("training_travel_cost", 1482, 851, 1779, 962, .86):
        point = _direct(frame, hit)
        if point:
            marker = _MAP_TEMPLATES.get(target)
            title = marker and hit("training_" + marker, 1362, 14, 1646, 114, .90)
            if title or words((1412, 33, 1614, 92)) == (target,):
                return Scene("travel", point)
        return Scene()
    if hit("hud_h", 310, 25, 365, 88, .84):
        if target == EXERCISE and any(
                hit("training_" + key, 641, 221, 1055, 473, .76)
                for key in ("gate", "gate_med", "gate_mid", "gate_walk", "gate_near", "portal1", "portal2")):
            return Scene("gate_walk")
        if words((641, 214, 1056, 464)) == (target, _category(target)):
            return Scene("gate_walk")
    return Scene()


def _has_double_badge(hit):
    """Whether any reward card, in one or two rows, carries the x2 badge."""
    try:
        return bool(hit("training_double", 450, 390, 1470, 620, .84))
    except MultipleMatchesError:
        return True  # Several cards carry it.


def recognize(frame, task, hit, in_run=False, target=EXERCISE):
    """Recognise one training page from a 1920x1080 frame (reference contract)."""
    if _indirect(hit):
        raise TrainingSkip("没有副本直达按钮，未前往或追踪")

    def mark(name, x, y, right, bottom, threshold=.90):
        return hit("training_" + name, x, y, right, bottom, threshold)

    unknown = Scene()
    if target not in TRAINING_DUNGEON_OPTIONS:
        return unknown
    if mark("done", 838, 185, 1090, 296, .84):
        leave = mark("exit", 601, 936, 809, 1037, .83)
        if leave and mark("got", 895, 253, 1033, 333):
            return Scene(
                "result", leave,
                double_badge=_has_double_badge(hit),
                retry=mark("retry", 1130, 936, 1300, 1037, .90),
            )
        return unknown
    if mark("payout", 438, 246, 701, 351):
        confirm = mark("confirm", 1040, 711, 1223, 813, .83)
        if not (confirm and mark("confirm_text", 513, 337, 1039, 415)
                and mark("x1", 673, 439, 963, 521, .85)
                and mark("x2", 669, 567, 1004, 669, .85)):
            return unknown
        texts = [tuple(word.text.lower() for word in _read(task, frame, roi))
                 for roi in ((761, 451, 941, 508), (763, 585, 1013, 640))]
        if texts != [("x30获取奖励",), ("x60获取2倍奖励",)]:
            return unknown
        energy = _balance(task, frame, 1742)
        if energy is None or frame[746:780, 1028:1070, :3].mean() < 165:
            return unknown

        def radio(key, y):
            return mark(key, 1284, y - 26, 1345, y + 26, .91)

        one, two = radio("selected", 477), radio("selected", 611)
        empty1 = radio("clear1", 477) or radio("clear", 477)
        empty2 = radio("clear", 611) or radio("clear1", 611)

        def dots(y):
            return (frame[y - 5:y + 6, 1309:1320, :3].min(axis=2) > 93).sum()

        if one and not two and empty2 and not empty1 and dots(477) >= 45 and dots(611) < 10:
            return Scene("single", confirm, energy, alternate=empty2)
        if two and not one and empty1 and not empty2 and dots(611) >= 45 and dots(477) < 10:
            return Scene("double", confirm, energy, alternate=empty1)
        return unknown

    # 限时目标与 E 键提示必须同时可见；残留的倒计时模板不能单独证明仍在战斗。
    if (hit("combat_clock", 870, 140, 999, 214, .74)
            and (hit("combat_objective", 54, 235, 275, 308, .67)
                 or hit("combat_objective_light", 54, 235, 275, 308, .78))
            and hit("combat_e_key", 1740, 870, 1855, 928, .71)):
        return Scene("battle")
    key = mark("interact", 896, 504, 986, 628, .81) or mark("reward_f", 896, 504, 986, 628, .85)
    if key and mark("take", 1021, 505, 1223, 630, .84):
        return Scene("reward_prompt")
    if in_run:
        return unknown if key else _reward_marker(frame, hit)
    if key and mark("start", 1021, 505, 1223, 630, .86):
        return Scene("open_prompt")
    if mark("fee", 1553, 877, 1808, 964):
        enter = mark("enter", 1525, 950, 1817, 1035, .83)
        return _difficulty(frame, task, hit, target, enter) if enter else unknown
    if _locked_detail(frame, hit):
        return _difficulty(frame, task, hit, target, None)
    return unknown if key else _recognize_target(frame, task, hit, target)


def navigation_scene(frame, task, hit):
    """Recognise world/menu/roam/todo pages from the same 1920x1080 frame."""
    if hit("roam", 290, 191, 497, 281, .90):
        point = hit("training_nav_tab", 547, 200, 775, 276, .90)
        if (point and hit("foot", 215, 732, 352, 880, .90)
                and frame[225:255, 251:295, :3].mean() > 135
                and frame[225:255, 540:600, :3].mean() < 55):
            return Scene("roam", point)
        return Scene()
    menu = hit("menu_anchor", 250, 255, 475, 355, .84)
    if menu:
        point = hit("roam_entry", 501, 445, 619, 515, .85)
        if point and hit("menu_label", 490, 568, 632, 644, .90):
            return Scene("menu", point)
        return Scene()
    h = hit("hud_h", 310, 25, 365, 88, .84)
    tab = hit("hud_tab", 1780, 1008, 1895, 1069, .84)
    j = not tab and hit("hud_j", 38, 134, 108, 220, .81)
    esc = hit("hud_esc", 1780, 77, 1895, 135, .81)
    alt = not esc and hit("hud_alt", 1780, 77, 1895, 135, .81)
    if h and (tab or j) and (esc or alt):
        return Scene("world")
    return Scene()


class TrainingFlow:
    """Drive one training run from a confirmed page to a verified reward page."""

    _reward_deadline: float | None = None

    def __init__(self, task, session, target, guard, *, combat_guard=None,
                 clock=monotonic, sleep=None):
        self.task = task
        self.session = session
        self.target = target
        self.guard = guard
        self.combat_guard = combat_guard or guard
        self.clock = clock
        self._sleep = sleep or session.sleep
        self._scrolled = False
        self._holding = False
        self.combat_timeout = 270.0
        self._raw_shape = None

    # ---- session adapters ------------------------------------------------
    def _capture(self):
        raw = self.session.capture()
        if raw is None:
            raise RuntimeError("未捕获到游戏画面，已停止")
        self._raw_shape = getattr(raw, "shape", None)
        return normalize_frame(raw)

    def _click(self, point):
        interaction = getattr(getattr(self.task, "executor", None), "interaction", None)
        if is_background_interaction(interaction):
            # F2 opens the panel through PostMessage, but its category tabs
            # ignore window-message clicks even though the game plays a click
            # sound.  Use a real pointer click only on the recognised training
            # target; the helper restores the cursor and rechecks stop/focus.
            self.guard()
            click_training_point(self.task, point, self._raw_shape)
            return
        # TaskRewardsSession.click uses the old 1280x720 calibration and scales
        # by relative coordinates, so convert from the 1920x1080 reference.
        self.session.click(point[0] * 1280 / 1920, point[1] * 720 / 1080)

    def _press(self, key):
        self.session.press(key)

    @contextmanager
    def _reward_navigation(self, active=True):
        """Share one deadline through the final prompt check, never across attempts."""
        if not active or self._reward_deadline is not None:
            yield
            return
        self._reward_deadline = self.clock() + _REWARD_APPROACH_TIMEOUT
        try:
            yield
        finally:
            self._reward_deadline = None

    def _check_reward_time(self):
        if self._reward_deadline is not None and self.clock() >= self._reward_deadline:
            self.guard()  # Preserve cancellation during a slow frame or guard.
            raise RuntimeError("未确认目标指引或交互提示，停止移动")

    def _hold_key(self, key, seconds):
        self.guard()
        self._check_reward_time()
        if hasattr(self.task, "send_key"):
            self.task.send_key(key, down_time=seconds, after_sleep=.08)
        else:
            self.session.press(key)

    def _scroll(self, point):
        if self._scrolled:
            raise RuntimeError("本次已下翻历练列表，不重复滚动")
        self._scrolled = True
        self.guard()
        # TaskRewardsSession.scroll takes 1280x720 coordinates and count.
        self.session.scroll(point[0] * 1280 / 1920, point[1] * 720 / 1080, -1)

    def _turn(self, direction):
        # A number is a relative mouse delta in a 1920-wide client.
        step = direction if isinstance(direction, int) else _TURN_STEPS.get(direction)
        if step is None:
            raise RuntimeError("历练视角方向不明")
        self.guard()
        self._check_reward_time()
        interaction = getattr(getattr(self.task, "executor", None), "interaction", None)
        if is_background_interaction(interaction):
            capture = getattr(interaction, "capture", None)
            width = int(getattr(capture, "width", 0) or 0)
            height = int(getattr(capture, "height", 0) or 0)
            if width <= 0 or height <= 0 or abs(width / height - 16 / 9) > 0.015:
                raise RuntimeError("游戏画面不是 16:9，未调整历练视角")
            dx = round(step * width / 1920)
            # Doubled coarse turns can be wider than half a 1920-wide client.
            # Pick the valid start closest to the centre so the whole relative
            # delta stays inside the captured frame without being split.
            x = _turn_anchor_x(width, dx)
            y = height // 2
            # 用 PostMessage 向游戏窗口发送 WM_MOUSEMOVE，不移动真实光标。
            interaction.move(x, y)
            interaction.move(x + dx, y)
            return
        if is_child_session_interaction(interaction):
            # 子会话里游戏窗口的 hwnd 只存在于子会话，宿主拿不到（hwnd=0）。
            # 由 agent 在子会话内移动指针：先绝对定位到合法锚点，再发一次相对
            # 移动（对应前台路径的 SetCursorPos + mouse_event），让游戏收到真正
            # 的鼠标位移来转动镜头，同时不碰宿主桌面上的鼠标。
            capture = getattr(interaction, "capture", None)
            width = int(getattr(capture, "width", 0) or 0)
            height = int(getattr(capture, "height", 0) or 0)
            if width <= 0 or height <= 0 or abs(width / height - 16 / 9) > 0.015:
                raise RuntimeError("游戏画面不是 16:9，未调整历练视角")
            dx = round(step * width / 1920)
            x = _turn_anchor_x(width, dx)
            y = height // 2
            interaction.move(x, y)
            interaction.move_relative(dx, 0)
            self.guard()
            return
        if not self.session.foreground():
            raise RuntimeError("游戏失去焦点，未调整历练视角")
        try:
            import win32api
            import win32con
            import win32gui
        except ImportError as exc:
            raise RuntimeError("当前环境无法调整历练视角") from exc
        hwnd = getattr(getattr(self.task, "hwnd", None), "hwnd", None)
        if not isinstance(hwnd, int) or hwnd <= 0:
            raise RuntimeError("未确认游戏窗口，未调整历练视角")
        left, top, right, bottom = win32gui.GetClientRect(hwnd)
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0 or abs(width / height - 16 / 9) > 0.015:
            raise RuntimeError("游戏客户区不是 16:9，未调整历练视角")
        dx = round(step * width / 1920)
        pos = win32gui.GetCursorPos()
        x, y = win32gui.ScreenToClient(hwnd, pos)
        if (not (0 <= x < width and 0 <= y < height)
                or win32gui.WindowFromPoint(pos) != hwnd):
            raise RuntimeError("鼠标位置或目标被遮挡，未调整历练视角")
        if not 0 <= x + dx < width:
            # A full reward search needs more horizontal travel than one
            # cursor sweep.  A doubled coarse step is wider than half of the
            # client, so a fixed centre would still leave from the edge.  Pick
            # the valid start closest to the centre that fits the whole delta.
            anchor_x = _turn_anchor_x(width, dx)
            anchor = win32gui.ClientToScreen(hwnd, (anchor_x, height // 2))
            win32api.SetCursorPos(anchor)
            pos = win32gui.GetCursorPos()
            x, y = win32gui.ScreenToClient(hwnd, pos)
        moved = (pos[0] + dx, pos[1])
        if (not (0 <= x < width and 0 <= x + dx < width and 0 <= y < height)
                or win32gui.WindowFromPoint(pos) != hwnd
                or win32gui.WindowFromPoint(moved) != hwnd):
            raise RuntimeError("鼠标位置或目标被遮挡，未调整历练视角")
        win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, dx, 0, 0, 0)
        self.guard()

    def _mouse_down(self):
        if not self._holding:
            self.task.mouse_down(key="left")
            self._holding = True

    def _mouse_up(self):
        if self._holding:
            self._holding = False
            try:
                self.task.mouse_up(key="left")
            except Exception:
                pass

    # ---- recognition -----------------------------------------------------
    def sample(self, reward=False, in_run=False):
        self.guard()
        frame = self._capture()
        try:
            hit = make_hit(frame)
        except NavigationError as exc:
            raise RuntimeError(str(exc)) from exc
        try:
            view = recognize(frame, self.task, hit, in_run=in_run or reward, target=self.target)
            if not in_run and not reward and view.page == "unknown":
                nav = navigation_scene(frame, self.task, hit)
                if nav.page != "unknown":
                    view = nav
        except NavigationError as exc:
            raise RuntimeError(str(exc)) from exc
        self.guard()
        return view

    def wait(self, accepted, timeout=10, *, reason="未确认历练下一步，停止操作",
             reward=False, expected=None):
        accepted = set(accepted)
        deadline = self.clock() + timeout
        last = None
        while self.clock() < deadline:
            self.guard()
            view = self.sample(reward)
            if expected and view.page == "result":
                if expected == "single" and view.double_badge:
                    raise RuntimeError("单倍提交后出现双倍标记，需人工核对")
                if expected == "double" and not view.double_badge:
                    view = Scene()
            if view.page in accepted and _same_view(last, view):
                return view
            last = view
            self._sleep(.08)
        raise RuntimeError(reason)

    def send(self, view, *, reward=False):
        with self._reward_navigation(reward and view.page == "reward_prompt"):
            self.guard()
            self._check_reward_time()
            fresh = self.sample(reward)
            self._check_reward_time()
        if not _same_view(view, fresh):
            raise RuntimeError("历练目标已变化，未发送")
        view = fresh
        if view.page == "scroll":
            if self.target != "腐化实验":
                raise TrainingSkip("列表与所选目标不符")
            self._scroll(view.point)
            self._sleep(.40)
        elif view.page in ("single", "double"):
            if not view.alternate:
                raise RuntimeError("未确认目标倍率的未选中圆点")
            self._click(view.alternate)
        elif view.point:
            self._click(view.point)
        elif view.page in ("open_prompt", "reward_prompt"):
            self._press("f")
        else:
            raise RuntimeError("没有可执行的历练动作")
        self._sleep(.06)

    # ---- navigation ------------------------------------------------------
    def goto_list(self):
        """Navigate from world/menu/roam/training pages to the target card list."""
        view = self.wait(
            {"world", "menu", "roam", "prep", "scroll", "list", "travel",
             "gate_walk", "open_prompt", "difficulty", "enter", "battle"}, 8,
            reason="未确认历练入口或下一页")
        for _ in range(8):
            if view.page == "world":
                # F2 opens the to-do panel directly.  In the current client a
                # training selection is already visible there, so do not go
                # through Esc -> main menu -> to-do entry first.
                self._press("f2")
                view = self.wait({"roam", "prep", "scroll", "list"}, 8,
                                 reason="按 F2 后未确认历练页签")
            elif view.page == "menu":
                self._press("esc")
                view = self.wait({"world"}, 3,
                                 reason="关闭主菜单后未确认世界界面")
            elif view.page == "roam":
                if not view.point:
                    raise RuntimeError("未确认漫游页中的历练页签")
                self._click(view.point)
                view = self.wait({"prep", "scroll", "list"}, 8,
                                 reason="切换到历练后未确认副本列表")
            elif view.page == "prep":
                if not view.point or view.energy is None:
                    raise TrainingSkip("未确认历练分类或精力读数，未前往")
                self.send(view)
                switched = self.wait({"list", "scroll"}, 8, reason="切换历练分类后未确认副本按钮")
                if not _energy_not_lower(view.energy, switched.energy):
                    raise TrainingSkip("切换历练分类时精力读数变化，未前往")
                view = switched
            elif view.page == "scroll":
                if view.energy is None:
                    raise TrainingSkip("未确认精力读数，未翻动列表")
                self.send(view)
                view = self.wait({"list"}, 4, reason="下翻一次后未确认副本按钮")
            elif view.page == "list":
                if view.energy is None:
                    raise TrainingSkip("未确认历练列表中的精力读数，未前往")
                return view
            else:
                raise TrainingSkip("当前页面不是可选择的历练列表，未继续")
        raise RuntimeError("未能进入历练副本列表")

    def _approach(self, view, walk, prompt, *, reward=False):
        routes = {walk, prompt}
        if reward:
            routes.update(_TURNS)
            routes.add("reward_scan")
        if view.page not in routes:
            return view
        state = _ApproachState(routes=routes, reward=reward)
        with self._reward_navigation(reward):
            return self._follow_target(view, walk, prompt, state)

    def _follow_target(self, view, walk, prompt, state):
        routes, reward = state.routes, state.reward

        # Non-reward entry guidance keeps its old bound.  Reward steering has
        # no small old-mouse budget, but search and total turns are bounded so
        # a missing marker/prompt cannot rotate the camera forever.
        while reward or state.steps < _APPROACH_STEPS:
            self._check_reward_time()
            state.steps += 1
            if view.page == prompt:
                return view
            self.guard()
            fresh = self.sample(reward)
            self._check_reward_time()
            if fresh != view:
                state.walk_streak = 0
                if fresh.page not in routes and fresh.page not in ("unknown", "world"):
                    raise RuntimeError("接近目标时页面变化，停止移动")
                view = self.wait({prompt} if fresh.page == prompt else routes, 3,
                                 reason="未确认目标指引或交互提示，停止移动", reward=reward)
                continue
            if view.page == prompt:
                return view
            if view.page == walk and (
                    (not reward and state.moves < _REWARD_WALK_STEPS)
                    or (reward and state.walk_moves < _REWARD_WALK_STEPS)):
                self._approach_walk(state)
            elif reward and view.page == "reward_scan":
                view, finished = self._approach_scan(view, state, prompt)
                self._check_reward_time()
                if finished:
                    return view
            elif reward and view.page in _TURNS:
                self._approach_turn(view, state)
            else:
                break
            self._sleep(.06)
            view = self.wait(routes, 3, reason="未确认目标指引或交互提示，停止移动", reward=reward)
        raise RuntimeError("接近目标未完成，未继续移动")

    def _report_navigation(self, text):
        reporter = getattr(self.task, "info_set", None)
        if callable(reporter):
            reporter("历练导航", text)

    def _approach_walk(self, state):
        self._hold_key("w", walk_hold_seconds(state.walk_streak))
        state.moves += 1
        state.walk_streak += 1
        if state.reward:
            state.walk_moves += 1
            state.scan_turns = 0
            # Keep the learned correction level across a step.  A lateral
            # drift after walking needs a fine correction, not a fresh coarse
            # turn followed by another blind step.
            state.last_action = "walk"
            self._report_navigation(
                f"领奖标记可见，跟随标记向前移动（第 {state.walk_moves}/{_REWARD_WALK_STEPS} 步）"
            )

    def _approach_scan(self, view, state, prompt):
        """Handle a post-battle reward scan; return ``(view, reached_prompt)``."""
        state.walk_streak = 0
        crest_only = bool(getattr(view, "reward_crest", False))
        if state.last_action == "walk":
            # The marker can disappear in the last stride just before the F
            # prompt is drawn.  Wait for that prompt without sending another W:
            # a missing marker is also what happens after walking past the
            # point, and blind forward taps then push into the scenery.
            state.last_action = "lost_wait"
            self._report_navigation("领奖标记消失，原地等待交互提示")
            deadline = self.clock() + _REWARD_PROMPT_WAIT
            polled = view
            while self.clock() < deadline:
                self._sleep(.08)
                polled = self.sample(True)
                if polled.page == prompt:
                    return polled, True
                if polled.page != "reward_scan":
                    break
            return polled, False

        # Either no crest is visible or only the behind/overshot side form is
        # left.  Never walk in this state; search in place with visible
        # progress and a hard limit.
        state.last_side = None
        state.turn_level = 0
        if state.scan_turns >= _REWARD_SEARCH_TURNS:
            reason = "领奖标记仍在身后" if crest_only else "未找到领奖标记或交互提示"
            raise RuntimeError(
                f"已转动视角寻找 {state.scan_turns} 步，{reason}，停止操作"
            )
        if state.turns_made >= _REWARD_TURN_LIMIT:
            raise RuntimeError(
                f"历练领奖视角调整超过 {_REWARD_TURN_LIMIT} 步仍未确认交互提示，停止操作"
            )
        state.scan_turns += 1
        state.turns_made += 1
        self._turn("right")
        state.last_action = "scan"
        note = "，仅见无距离读数的背向标记" if crest_only else ""
        self._report_navigation(
            f"未看到可交互的领奖标记{note}，向右转动视角寻找"
            f"（第 {state.scan_turns}/{_REWARD_SEARCH_TURNS} 步，"
            f"本步转动 {abs(_TURN_STEPS['right'])} 像素）"
        )
        return view, False

    def _approach_turn(self, view, state):
        state.walk_streak = 0
        state.scan_turns = 0
        direction = _TURNS[view.page]
        side = direction.split("_", 1)[0]
        near_centre = direction.endswith("_small")
        dx = getattr(view, "reward_dx", None)
        # 0: coarse 1800px, 1: medium 600px, 2: fine 200px.  The level is sticky
        # while turning toward the same side; only real feedback changes it.
        if state.last_side is None:
            if dx is not None:
                state.turn_level = 0 if abs(dx) >= 340 else (1 if abs(dx) >= 150 else 2)
            else:
                state.turn_level = 1 if near_centre else 0
        else:
            if side != state.last_side:
                # Crossing the marker switches to a medium correction.  Another
                # flip backs off further; never resume a coarse sweep while
                # fine-adjusting around the target.
                state.turn_level = min(2, state.turn_level + 1)
            if near_centre:
                state.turn_level = max(state.turn_level, 1)
        suffix = ("", "_small", "_fine")[state.turn_level]
        command = side + suffix
        if state.turns_made >= _REWARD_TURN_LIMIT:
            raise RuntimeError(
                f"历练领奖视角调整超过 {_REWARD_TURN_LIMIT} 步仍未确认交互提示，停止操作"
            )
        self._turn(command)
        state.turns_made += 1
        label = "右" if side == "right" else "左"
        offset = f"，偏差 {dx:+d}px" if dx is not None else ""
        self._report_navigation(
            f"领奖目标在{label}侧{offset}，本步转动 {abs(_TURN_STEPS[command])} 像素"
        )
        state.last_side = side
        state.last_action = "turn"

    def _fight(self):
        """Fight from fresh training-HUD frames until the reward page appears.

        Auto Battle / Auto Dodge / Auto Resolve normally watch the same screen.
        Take exclusive input ownership for this fight so two loops cannot hold
        and release the same left button, send a second target-lock click, or
        race a skill with the trigger tasks.  The hold has its own deadline
        timer; every other action releases it first.
        """
        deadline = self.clock() + self.combat_timeout
        policy = CombatPolicy()
        hold = AttackHold(self._mouse_down, self._mouse_up, clock=self.clock)
        unregister_pause = register_pause_listener(self.task, hold.release)
        combat_guard = getattr(self, "combat_guard", None)
        interaction = getattr(
            getattr(self.task, "executor", None), "interaction", None
        )
        last_action = None
        try:
            with combat_input.exclusive_input(self.task):
                while self.clock() < deadline:
                    self._check_combat_guard(hold, combat_guard)
                    frame, hit, view = self._combat_frame()
                    if view.page in ("reward_walk", "reward_prompt", "reward_scan", *_TURNS):
                        hold.release()
                        return view
                    if view.page in ("result", "single", "double"):
                        hold.release()
                        return view
                    action = self._combat_action(
                        frame, hit, view, hold, policy, interaction
                    )
                    if action != last_action and action is not None:
                        self._log_combat_action(action)
                        last_action = action
                    self._sleep(.03)
                raise RuntimeError("历练战斗未在限时内结束；已释放攻击输入")
        finally:
            unregister_pause()
            hold.release()

    def _check_combat_guard(self, hold, combat_guard):
        # A long attack hold sets the same Win32 button state the physical-user
        # probe reads.  While (and only while) the hold owns that exact left
        # button, exclude it from the busy list.  Stop, focus and every other
        # held control are still checked here; after release no exemption
        # remains.
        owns_left = ("Left mouse button",) if hold.holding else ()
        if combat_guard is None:
            self.guard()
        else:
            combat_guard(owned_controls=owns_left)

    def _combat_frame(self):
        frame = self._capture()
        try:
            hit = make_hit(frame)
            view = recognize(frame, self.task, hit, in_run=True, target=self.target)
        except NavigationError as exc:
            raise RuntimeError(str(exc)) from exc
        return frame, hit, view

    def _combat_action(self, frame, hit, view, hold, policy, interaction):
        # Only the current timed training HUD may authorise input.  The generic
        # legacy combat HUD is not training evidence.
        state = combat_state(frame, hit) if view.page == "battle" else None
        action = policy.next_action(state, self.clock())
        if action == "attack":
            # This starts or renews the hold.  The lease expires by itself if
            # the next confirmed frame does not arrive.
            hold.keep_alive(self.clock())
        else:
            hold.release()
            if action is not None:
                self.guard()
                if action == "parry":
                    send_lock_click(
                        "right", hold_seconds=.045, interaction=interaction
                    )
                elif action == "dodge":
                    self._hold_key("shift", .05)
                elif action == "ultimate":
                    self._hold_key("q", .05)
                elif action == "skill":
                    self._hold_key("e", .05)
        return action

    def _log_combat_action(self, action):
        labels = {
            "attack": "左键长按普攻",
            "parry": "右键格挡",
            "dodge": "Shift 闪避",
            "ultimate": "Q 大招",
            "skill": "E 技能",
        }
        try:
            self.task.log_info(f"历练战斗：{labels.get(action, action)}")
        except Exception:
            pass

    def enter_and_reach_claim(self, list_view, *, limit, baseline, combat_timeout=270.0):
        """Select the target card, clear highest difficulty, fight, return claim view."""
        if not _energy_not_lower(baseline, list_view.energy):
            raise TrainingSkip("未确认历练列表精力基线")
        if baseline < limit:
            raise TrainingSkip("精力或授权不足，未从历练列表出发")
        # A natural recovery tick can occur while navigating.  Keep the
        # strongest observed balance so later pages must be at least as high;
        # unlike the old exact-equality check this neither rejects recovery
        # nor accepts a stamina charge before the claim button was pressed.
        stamina = list_view.energy
        self.combat_timeout = float(combat_timeout)
        self.send(list_view)
        view = self.wait({"travel", "open_prompt", "difficulty", "enter"}, 10,
                         reason="选择副本后未确认快速移动或详情")
        if view.page == "travel":
            self.send(view)
            view = self.wait({"gate_walk", "open_prompt", "difficulty", "enter"}, 32,
                             reason="快速移动后未确认历练入口")
        view = self._approach(view, "gate_walk", "open_prompt")
        if view.page == "open_prompt":
            self.send(view)
            view = self.wait({"difficulty", "enter"}, 5,
                             reason="未确认最高已解锁难度或标价")
        if view.page == "difficulty":
            if view.energy is None or view.energy < limit or not _energy_not_lower(stamina, view.energy):
                raise TrainingSkip("切换难度前精力或授权不足")
            stamina = view.energy
            wanted = view.level
            self.send(view)
            view = self.wait({"enter"}, 5, reason="最高档选择后未确认难度")
            if view.level != wanted:
                raise TrainingSkip("选中难度与最高已解锁档不符")
        if view.page == "enter":
            if view.energy is None or view.energy < limit or not _energy_not_lower(stamina, view.energy):
                raise TrainingSkip("入场前未确认精力与授权，未进入")
            self.send(view)
            view = self.wait({"battle"}, 32, reason="入场后未确认限时战斗")
        if view.page != "battle":
            raise RuntimeError("未确认限时战斗")
        return self._reach_claim_after_battle(baseline)

    def _reach_claim_after_battle(self, baseline):
        """Finish this fight and return the verified reward page or result."""
        view = self._fight()
        if view.page in ("result", "single", "double"):
            return view, baseline
        view = self.wait({"reward_walk", "reward_prompt", "reward_scan", *_TURNS}, 14,
                         reason="未确认战后奖励指引，未移动或领奖", reward=True)
        with self._reward_navigation():
            view = self._approach(view, "reward_walk", "reward_prompt", reward=True)
            self.send(view, reward=True)
        view = self.wait({"single", "double"}, 10, reason="未确认历练奖励倍率页面", reward=True)
        return view, baseline

    def retry_and_reach_claim(self, result, *, limit, baseline, combat_timeout=270.0):
        """Use the result page's own retry action for the next planned run.

        This path never opens the training list or repeats fast travel.  The
        click is sent once against a fresh result page; the following fight
        uses the same reward verification as a run entered from the menu.
        """
        if result.page != "result" or not _energy_not_lower(limit, baseline):
            raise TrainingSkip("未确认领奖后的精力预算，未点击再来一次")
        self.combat_timeout = float(combat_timeout)
        self.guard()
        fresh = self.sample(reward=False)
        if not _same_view(result, fresh):
            raise RuntimeError("结算页或奖励倍率已变化，未点击再来一次")
        if fresh.page != "result" or not fresh.retry:
            raise RuntimeError("未确认结算页的再来一次按钮，未重复挑战")
        # The game starts another attempt directly from this button.  No exit,
        # F2, list selection or travel action is sent between these battles.
        self._click(fresh.retry)
        self._sleep(.06)
        view = self.wait(
            {"battle"}, 32, reason="点击再来一次后未确认新的限时战斗，未重复点击")
        return self._reach_claim_after_battle(baseline)

    def choose_rate(self, claim_view, desired, *, baseline):
        if not _energy_not_lower(baseline, claim_view.energy):
            raise TrainingSkip("战后精力已变化，不确认领取")
        stamina = claim_view.energy
        if claim_view.page != desired:
            self.send(claim_view, reward=True)
            claim_view = self.wait({desired}, 10, reason="未确认目标领取倍率", reward=True)
        if (not _energy_not_lower(stamina, claim_view.energy) or not claim_view.point
                or not (1040 <= claim_view.point[0] < 1223 and 711 <= claim_view.point[1] < 813)):
            raise RuntimeError("领奖前未确认精力、倍率选项和领取按钮")
        return claim_view

    def verify_claim(self, claim_view):
        """Re-read the claim page immediately before authorising the click.

        A claim prompt recognised after the battle can disappear (for example
        the player moved the mouse) while recovery or report saving is still
        running.  Never click a saved point from that older frame.
        """
        self.guard()
        fresh = self.sample(reward=False)
        if not _same_view(claim_view, fresh):
            raise RuntimeError("确认领奖前页面、倍率或精力已变化，未发送领取点击")
        if (fresh.page not in ("single", "double") or fresh.energy is None
                or not fresh.alternate or not fresh.point
                or not (1040 <= fresh.point[0] < 1223 and 711 <= fresh.point[1] < 813)):
            raise RuntimeError("确认领奖前未复核到目标倍率、精力与领取按钮")
        return fresh

    def confirm_claim(self, claim_view, *, on_verified=None):
        fresh = self.verify_claim(claim_view)
        # ``on_verified`` lets the runner record its planned charge after the
        # fresh read and immediately before the click.  If the read fails, no
        # action is authorised.
        if on_verified is not None:
            on_verified(fresh)
        self.guard()
        self._click(fresh.point)
        self._sleep(.06)

    def exit_result(self, result):
        # The result page needs the ordinary recognizer: ``reward=True`` forces
        # the in-run detector, which deliberately cannot confirm world/menu
        # navigation.  Using it here made every successful exit end in the
        # fallback ``Scene()`` and prevented a second run.
        self.send(result, reward=False)
        reason = "退出结算后未确认历练入口或世界主界面"
        try:
            end = self.wait({"world", "open_prompt", "gate_walk"}, 20,
                            reason=reason, reward=False)
        except RewardsError:
            raise
        except RuntimeError as exc:
            if str(exc) != reason:
                raise
            return Scene()
        if end.page == "world":
            return end
        # Exiting can leave the player at the gate while the world HUD is still
        # loading.  Wait read-only for the HUD; never press Esc/F at the gate.
        # Twelve seconds covers a scene transition so an "until empty" run can
        # start its next confirmed menu navigation without manual help.
        try:
            return self.wait({"world"}, 12, reason=reason, reward=False)
        except RewardsError:
            raise
        except RuntimeError as exc:
            if str(exc) != reason:
                raise
            return end
