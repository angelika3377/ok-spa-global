"""Offline tests for the Coffee Workshop vision helpers and state machine.

Every frame is synthetic.  The engine tests replace the vision functions with
small scripted recognizers and drive the real engine loop on a fake clock.
No game window, real keyboard/mouse input, or real sleep is involved.
"""

import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.coffee import vision
from src.coffee.engine import CoffeeEngine, CoffeeExit


def make_frame(red_cost=False, bright_next=False, bright_edge=False):
    a = np.zeros((1080, 1920, 3), dtype=np.uint8)
    if red_cost:
        a[925:952, 1332:1362, 2] = 255
    if bright_next:
        a[976:1000, 1650:1720, 1] = 255
    if bright_edge:
        a[868:908, 50:58, 1] = 255  # level 6 edge, round(248 + 106.67 * 6) == 888
    return a


def paste(frame, key, x, y):
    template = vision.UI[key]
    h, w = template.shape[:2]
    frame[y : y + h, x : x + w] = template


def stars_frame(star_counts):
    """Paint the daily-list background and the green star cells."""
    a = np.full((1080, 1920, 3), 255, dtype=np.uint8)
    for i in range(7):
        y = round(270 + 106.67 * i)
        if i >= len(star_counts):
            a[y - 38 : y + 6, 280:337] = 0  # stops levels() at this row
            continue
        for n, x in enumerate((97, 132, 168)):
            if n < star_counts[i]:
                a[y - 12 : y + 12, x - 13 : x + 13, 1] = 0
    return a


class TestCoffeeVision(unittest.TestCase):
    def test_assets_are_loaded_and_tile_centres_match(self):
        self.assertEqual(len(vision.UI), 55)
        self.assertEqual(vision.UI_PATH.name, "ui.npz")
        self.assertEqual(vision.UI_PATH.parent.name, "coffee")
        self.assertEqual(vision.UI_PATH.parent.parent.name, "assets")
        self.assertIsInstance(vision.UI["daily"], np.ndarray)
        self.assertEqual(vision.UI["daily"].dtype, np.uint8)
        self.assertEqual(vision.tile(0), (1505, 268))
        self.assertEqual(vision.tile(2), (1795, 268))
        self.assertEqual(vision.tile(3), (1505, 494))
        self.assertEqual(vision.tile(7), (1650, 720))

    def test_match_finds_every_template_at_allowed_offsets(self):
        # "arrow" has no anchored "arrowxy"; it is searched only by locate_arrow().
        keys = [k for k in vision.UI if not k.endswith("xy") and k != "arrow"]
        for index, key in enumerate(keys):
            with self.subTest(key=key):
                a = np.zeros((1080, 1920, 3), dtype=np.uint8)
                x, y = (int(v) for v in vision.UI[key + "xy"])
                dx = 5 if index % 2 else -5
                dy = 3 if index % 3 else -3
                paste(a, key, x + dx, y + dy)
                score = float(vision.match(a, key))
                self.assertGreater(score, 0.999)
                self.assertEqual(float(vision.match(np.zeros_like(a), key)), 0.0)

    def test_match_is_local_to_the_reference_search_window(self):
        a = np.zeros((1080, 1920, 3), dtype=np.uint8)
        key = "daily"
        x, y = (int(v) for v in vision.UI[key + "xy"])
        # ±10 horizontally and ±5 vertically are searched by match().
        paste(a, key, x + 10, y - 5)
        self.assertGreater(float(vision.match(a, key)), 0.999)
        far = np.zeros_like(a)
        paste(far, key, x + 80, y + 40)  # outside the search crop, entirely absent
        self.assertLess(float(vision.match(far, key)), 0.69)

    def test_levels_reads_each_row_until_background_stops(self):
        self.assertEqual(vision.levels(stars_frame([1, 0, 2, 3, 0, 2, 1])), [1, 0, 2, 3, 0, 2, 1])
        self.assertEqual(vision.levels(stars_frame([3, 3, 3])), [3, 3, 3])
        self.assertEqual(vision.levels(stars_frame([])), [])

    def test_scores_and_order_for_both_order_layouts(self):
        # Fill all product tiles with distinct textures so every crop is a
        # unique, non-degenerate template.
        rng = np.random.default_rng(7)
        a = np.zeros((1080, 1920, 3), dtype=np.uint8)
        tile_templates = {}
        for j in range(8):
            x, y = vision.tile(j)
            a[y - 53 : y + 53, x - 51 : x + 51] = rng.integers(
                20, 240, size=(106, 102, 3), dtype=np.uint8
            )
            tile_templates[j] = cv2.resize(
                a[y - 53 : y + 53, x - 51 : x + 51], (77, 80), interpolation=cv2.INTER_AREA
            )[5:-5, 5:-5]

        def place(j, slot, y=230):
            # matchTemplate sample (2, 20) lies in slot i's [i*101+2:i*101+40] window.
            x = 146 + slot * 101 + 2
            h, w = tile_templates[j].shape[:2]
            a[y : y + h, x : x + w] = tile_templates[j]

        place(1, 0)
        place(5, 2, y=235)
        s = vision.scores(a, 0)
        self.assertEqual(s.shape, (4, 6))
        self.assertAlmostEqual(float(s[0, 1]), 1.0, places=3)
        self.assertGreaterEqual(float(s[2, 5]), 0.71)
        self.assertEqual(vision.order(a, 0), [1, 5])

        # Layout with "more" (step=1): 7 tiles and 7 rows; rows 1..3 select the best.
        a2 = np.zeros((1080, 1920, 3), dtype=np.uint8)
        templates2 = {}
        for j in range(7):
            x, y = vision.tile(j)
            a2[y - 53 : y + 53, x - 51 : x + 51] = rng.integers(
                20, 240, size=(106, 102, 3), dtype=np.uint8
            )
            templates2[j] = cv2.resize(
                a2[y - 53 : y + 53, x - 51 : x + 51], (77, 80), interpolation=cv2.INTER_AREA
            )[5:-5, 5:-5]
        for j, slot in ((0, 1), (1, 2), (2, 3)):
            x, y = 146 + slot * 101 + 2, 230 + slot * 5
            h, w = templates2[j].shape[:2]
            a2[y : y + h, x : x + w] = templates2[j]
        self.assertEqual(vision.scores(a2, 1).shape, (4, 7))
        self.assertEqual(vision.order(a2, 1), [0, 1, 2])

    def test_selected_reads_green_selection_flags(self):
        a = np.zeros((1080, 1920, 3), dtype=np.uint8)
        for j in (0, 4, 6):
            x, y = vision.tile(j)
            x += 44
            y -= 43
            a[y - 8 : y + 8, x - 8 : x + 8, 1] = 146
        self.assertEqual(vision.selected(a, 0), [0, 4])
        self.assertEqual(vision.selected(a, 1), [0, 4, 6])
        # The check is channel 1 > 145, not >= 145.
        b = np.zeros((1080, 1920, 3), dtype=np.uint8)
        x, y = vision.tile(0)
        b[y - 43 - 8 : y - 43 + 8, x + 44 - 8 : x + 44 + 8, 1] = 145
        self.assertEqual(vision.selected(b, 0), [])

    def test_locate_mark_and_arrow_return_roi_relative_locations(self):
        a = np.zeros((1080, 1920, 3), dtype=np.uint8)
        paste(a, "mark", 1325, 305)
        val, loc = vision.locate_mark(a)
        self.assertGreater(float(val), 0.999)
        self.assertEqual(loc, (5, 30))
        self.assertEqual(289 + loc[1], 319)

        b = np.zeros((1080, 1920, 3), dtype=np.uint8)
        paste(b, "arrow", 1210, 350)
        val, loc = vision.locate_arrow(b)
        self.assertGreater(float(val), 0.999)
        self.assertEqual(loc, (5, 110))
        self.assertEqual(loc[1] + 266, 376)


class SessionBase:
    """Common fake protocol implementation; all time is virtual."""

    def __init__(self, start=1000.0):
        self.clock = float(start)
        self.logs = []
        self.clicks = []
        self.keys_down = []
        self.keys_up = []
        self.presses = []
        self.sleeps = []
        self.saves = []
        self.screen_calls = 0
        self.last_tag = "unknown"

    def now(self):
        return self.clock

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.clock += seconds

    def log(self, *args):
        self.logs.append(" ".join(map(str, args)))

    def click(self, x, y):
        self.clicks.append((x, y))

    def key_down(self, name):
        self.keys_down.append(name)

    def key_up(self, name):
        self.keys_up.append(name)

    def press(self, name):
        self.presses.append(name)

    def save(self, frame, tag):
        self.saves.append((self.last_tag, tag))

    def screen(self):
        raise NotImplementedError

    def levels(self, a):
        return []

    def order(self, a, step):
        return None

    def selected(self, a, step):
        return []


def patch_vision(session):
    """Route the engine's vision calls to a fake session's recognizers."""
    return patch.multiple(
        vision,
        match=session.match,
        levels=session.levels,
        order=session.order,
        selected=session.selected,
    )


class TestCoffeeFrameCache(unittest.TestCase):
    def test_each_key_is_matched_once_per_capture_including_misses(self):
        session = RuleSession("unknown", rules={"daily": 0.91})
        engine = CoffeeEngine(session)
        calls = []

        def fake_match(frame, key):
            calls.append((id(frame), key))
            return session.rules.get(key, 0.0)

        with patch.object(vision, "match", side_effect=fake_match):
            first = engine._screen()
            self.assertEqual(engine._match(first, "daily"), 0.91)
            self.assertEqual(engine._match(first, "daily"), 0.91)
            # Negative results are reusable for this frame too.
            self.assertEqual(engine._match(first, "heat"), 0.0)
            self.assertEqual(engine._match(first, "heat"), 0.0)
            self.assertEqual([key for _, key in calls], ["daily", "heat"])

            replacement = make_frame(red_cost=True)
            session.frame = replacement
            second = engine._screen()
            self.assertIsNot(first, second)
            self.assertEqual(engine._match(second, "daily"), 0.91)
            self.assertEqual(engine._match(second, "heat"), 0.0)
        self.assertEqual([key for _, key in calls], ["daily", "heat", "daily", "heat"])


class RuleSession(SessionBase):
    """A session stuck on one screen, with fixed recognizer results."""

    def __init__(self, tag="blank", rules=None, level_values=None, jump_after=None, jump_by=0.0):
        super().__init__()
        self.rules = dict(rules or {})
        self.level_values = list(level_values or [])
        self.jump_after = jump_after
        self.jump_by = jump_by
        self.frame = make_frame()
        self.last_tag = tag

    def screen(self):
        self.screen_calls += 1
        if self.jump_after is not None and self.screen_calls == self.jump_after:
            self.clock += self.jump_by
        return self.frame

    def match(self, a, key):
        return self.rules.get(key, 0.0)

    def levels(self, a):
        return list(self.level_values)


class ClickClockRuleSession(RuleSession):
    """Record when a level-start button is clicked so timeout bounds are exact."""

    def click(self, x, y):
        if (x, y) in ((1666, 933), (1645, 940)):
            self.start_click_at = self.clock
        super().click(x, y)


class FastSession(SessionBase):
    """A tiny model of one fast-mode shop: list -> five cups -> claim -> refill."""

    RECIPES = {0: [0, 3], 1: [1, 4]}
    SCORES = {
        "list": {"daily": 0.99, "start": 0.99},
        "beans": {"beans": 0.99, "next": 0.99},
        "mix": {"mix": 0.99, "next": 0.99},
        "paused": {"paused": 0.99},
        "endrun": {"endrun": 0.99},
        "ending": {},
        "reward": {"claim3": 0.99},
        "reward_red": {"claim3": 0.99},
        "claimed": {"exit": 0.99, "again": 0.99},
        "refill": {"refill": 0.99},
    }

    def __init__(self, red_cost=False, refill_after_rechallenge=True):
        super().__init__()
        self.red_cost = red_cost
        self.refill_after_rechallenge = refill_after_rechallenge
        self.phase = "list"
        self.chosen = False
        self.cups = 0
        self.cups_completed = 0
        self.order_step = 0
        self.selected_count = 0
        self.paused = False
        self.exit_dialog = False
        self.ending = False
        self.confirm_at = None
        self.rechallenge_count = 0
        self.next_clicks = 0
        self.canceled = False
        self.park_calls = 0
        self.events = []
        self.frames = {
            "list": make_frame(bright_edge=True),
            "beans": make_frame(bright_next=True),
            "mix": make_frame(bright_next=True),
            "paused": make_frame(),
            "endrun": make_frame(),
            "ending": make_frame(),
            "reward": make_frame(),
            "reward_red": make_frame(red_cost=True),
            "claimed": make_frame(),
            "refill": make_frame(),
        }

    def screen(self):
        self.screen_calls += 1
        if (
            self.refill_after_rechallenge
            and self.phase == "playing"
            and self.rechallenge_count >= 1
        ):
            tag = "refill"
        elif self.phase == "list":
            tag = "list"
        elif self.phase == "playing":
            if self.ending:
                if self.clock - self.confirm_at >= 1.6:
                    self.phase = "reward"
                    tag = "reward_red" if self.red_cost else "reward"
                else:
                    tag = "ending"
            elif self.exit_dialog:
                tag = "endrun"
            elif self.paused:
                tag = "paused"
            elif self.cups >= 5:
                tag = "beans"  # sixth order appears; engine must start quitting
            else:
                tag = "beans" if self.order_step == 0 else "mix"
        elif self.phase == "reward":
            tag = "reward_red" if self.red_cost else "reward"
        elif self.phase == "claimed":
            tag = "claimed"
        else:
            raise AssertionError(f"bad fake phase {self.phase}")
        self.last_tag = tag
        return self.frames[tag]

    def match(self, a, key):
        return self.SCORES[self.last_tag].get(key, 0.0)

    def levels(self, a):
        return [3, 3, 3, 3, 3, 3, 0]

    def order(self, a, step):
        return list(self.RECIPES[step])

    def selected(self, a, step):
        return list(self.RECIPES[step][: self.selected_count])

    def park_cursor(self):
        # Optional protocol hook: must run immediately after the tile click and
        # before the tile-settle wait, without moving the fake clock.
        self.park_calls += 1
        self.events.append(("park", self.clicks[-1], self.clock))

    def sleep(self, seconds):
        if seconds == 0.095:
            self.events.append(("sleep", seconds, self.clock))
        super().sleep(seconds)

    def click(self, x, y):
        self.events.append(("click", (x, y), self.clock))
        super().click(x, y)
        if self.last_tag == "refill":
            self.canceled = True
            return
        if self.phase == "list":
            expected_row = 248 + 6 * 106.67
            if x == 230 and abs(y - expected_row) < 1e-9:
                self.chosen = True
            elif (x, y) == (1666, 933):
                if not self.chosen:
                    raise AssertionError("start clicked before selecting level 6")
                self.phase = "playing"
                self.cups = 0
                self.order_step = 0
                self.selected_count = 0
            else:
                raise AssertionError(f"unexpected list click {(x, y)}")
            return
        if self.phase == "playing":
            if self.last_tag == "paused":
                if (x, y) != (191, 985):
                    raise AssertionError(f"unexpected paused click {(x, y)}")
                self.paused = False
                self.exit_dialog = True
                return
            if self.last_tag == "endrun":
                if (x, y) != (1131, 640):
                    raise AssertionError(f"unexpected endrun click {(x, y)}")
                self.exit_dialog = False
                self.ending = True
                self.confirm_at = self.clock
                return
            if self.last_tag in ("beans", "mix") and self.cups < 5:
                step = 0 if self.last_tag == "beans" else 1
                recipe = self.RECIPES[step]
                if self.selected_count < len(recipe):
                    expected = vision.tile(recipe[self.selected_count])
                    if (x, y) != expected:
                        raise AssertionError(f"clicked {(x, y)}, expected tile {expected}")
                    self.selected_count += 1
                else:
                    if (x, y) != (1610, 988):
                        raise AssertionError(f"unexpected next click {(x, y)}")
                    self.next_clicks += 1
                    if step == 0:
                        self.order_step = 1
                        self.selected_count = 0
                    else:
                        self.cups += 1
                        self.cups_completed += 1
                        self.order_step = 0
                        self.selected_count = 0
                return
        if self.phase == "reward" and (x, y) == (1298, 988):
            self.phase = "claimed"
            return
        if self.phase == "claimed" and (x, y) == (1213, 988):
            self.phase = "playing"
            self.cups = 0
            self.order_step = 0
            self.selected_count = 0
            self.paused = self.exit_dialog = self.ending = False
            self.rechallenge_count += 1
            return
        raise AssertionError(f"unexpected click {(x, y)} in phase {self.phase}/{self.last_tag}")

    def press(self, name):
        super().press(name)
        if name == "esc" and self.phase == "playing" and self.cups >= 5:
            self.paused = True


class PeakSession(SessionBase):
    """Menu -> first completion -> daily tab -> menu -> reward -> red cost."""

    SCORES = {
        "peak_menu": {"peak": 0.99, "peakstart": 0.99, "two": 0.99},
        "peak_done": {"done": 0.99, "rating": 0.99},
        "peak_daily": {"daily": 0.99},
        "peak_reward": {"claim3": 0.99},
        "peak_claimed": {"exit": 0.99, "again": 0.99},
        "peak_reward_red": {"claim3": 0.99},
    }

    def __init__(self):
        super().__init__()
        self.phase = "menu"
        self.starts = 0
        self.frames = {
            "peak_menu": make_frame(),
            "peak_done": make_frame(),
            "peak_daily": make_frame(),
            "peak_reward": make_frame(),
            "peak_claimed": make_frame(),
            "peak_reward_red": make_frame(red_cost=True),
        }
        self.tags = {
            "menu": "peak_menu",
            "done": "peak_done",
            "after_daily": "peak_daily",
            "reward": "peak_reward",
            "claim_page": "peak_claimed",
            "reward_red": "peak_reward_red",
        }

    def screen(self):
        self.screen_calls += 1
        self.last_tag = self.tags[self.phase]
        return self.frames[self.last_tag]

    def match(self, a, key):
        return self.SCORES[self.last_tag].get(key, 0.0)

    def click(self, x, y):
        super().click(x, y)
        if self.phase == "menu" and (x, y) == (1645, 940):
            self.starts += 1
            self.phase = "done" if self.starts == 1 else "reward"
        elif self.phase == "done" and (x, y) == (960, 860):
            self.phase = "after_daily"
        elif self.phase == "after_daily" and (x, y) == (422, 124):
            self.phase = "menu"
        elif self.phase == "reward" and (x, y) == (1298, 988):
            self.phase = "claim_page"
        elif self.phase == "claim_page" and (x, y) == (1213, 988):
            self.phase = "reward_red"
        else:
            raise AssertionError(f"unexpected peak click {(x, y)} in {self.phase}")


class PeakToFastSession(FastSession):
    """A Fast run entered from the world: the workshop first shows Peak."""

    SCORES = {
        **FastSession.SCORES,
        "peak_menu": {"peak": 0.99, "peakstart": 0.99},
    }

    def __init__(self):
        super().__init__()
        self.phase = "peak_menu"
        self.frames["peak_menu"] = make_frame()

    def screen(self):
        if self.phase == "peak_menu":
            self.screen_calls += 1
            self.last_tag = "peak_menu"
            return self.frames["peak_menu"]
        return super().screen()

    def click(self, x, y):
        if self.phase == "peak_menu":
            if (x, y) != (178, 124):
                raise AssertionError(f"unexpected peak-to-daily click {(x, y)}")
            SessionBase.click(self, x, y)
            self.phase = "list"
            return
        super().click(x, y)


class PeakToDailySession(RuleSession):
    """A Daily run entered from the world: the workshop first shows Peak."""

    def __init__(self, rules=None):
        super().__init__("peak", rules or {"peak": 0.99, "peakstart": 0.99})
        self.switched = False

    def match(self, a, key):
        if self.switched:
            return 0.99 if key == "daily" else 0.0
        return self.rules.get(key, 0.0)

    def click(self, x, y):
        if not self.switched and (x, y) == (178, 124):
            self.last_tag = "daily"
            self.switched = True
        super().click(x, y)

    def levels(self, a):
        return [3] * 7


class ScriptedSession(SessionBase):
    """Queue of frames for directly exercising heat/foam helpers."""

    def __init__(self, frames=(), screen_error=None, sleep_error=None):
        super().__init__()
        self.frames = list(frames)
        self.screen_error = screen_error
        self.sleep_error = sleep_error

    def screen(self):
        self.screen_calls += 1
        if self.screen_error is not None:
            raise self.screen_error
        return self.frames.pop(0)

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        if self.sleep_error is not None and seconds == self.sleep_error[0]:
            raise self.sleep_error[1]
        self.clock += seconds


class TestCoffeeEngine(unittest.TestCase):
    def test_daily_stamina_dialog_only_cancels_and_stops(self):
        session = RuleSession("refill", {"refill": 0.99})
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Daily")
        self.assertEqual(str(caught.exception), "体力不足（弹出空闲行程补充，已点取消），已停止。")
        self.assertEqual(session.clicks, [(788, 763)])
        self.assertEqual(session.saves, [("refill", "state")])
        self.assertEqual(session.screen_calls, 2)
        self.assertEqual(session.sleeps[:2], [0.04, 0.4])
        self.assertIn("开始，模式： 日常营业", session.logs)

    def test_daily_full_stars_returns_success_message(self):
        session = RuleSession("list", {"daily": 0.99}, [3] * 7)
        with patch_vision(session):
            result = CoffeeEngine(session).run("daily")
        self.assertEqual(result, "全部七关满星")
        self.assertEqual(session.logs[-1], "全部七关满星")
        self.assertIn("关卡星数 [3, 3, 3, 3, 3, 3, 3]", session.logs)
        self.assertEqual(session.saves, [("list", "state")])
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.screen_calls, 2)
        self.assertEqual(session.sleeps, [0.04, 0.65])

    def test_daily_no_candidates_returns_stop_message(self):
        # Not all levels are three-star, but none is still untouched (z == 0).
        session = RuleSession("list", {"daily": 0.99}, [1, 1, 2, 2, 1, 1, 2])
        with patch_vision(session):
            result = CoffeeEngine(session).run("Daily")
        self.assertEqual(result, "无可继续的未通关关卡，已停止")
        self.assertEqual(session.logs[-1], "无可继续的未通关关卡，已停止")
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.saves, [("list", "state")])
        self.assertEqual(session.sleeps, [0.04, 0.65])

    def test_daily_start_transition_polls_then_still_aborts_when_list_sticks(self):
        session = ClickClockRuleSession(
            "list", {"daily": 0.99, "start": 0.99}, [1] * 6 + [0]
        )
        session.frame = make_frame(bright_edge=True)
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Daily")
        self.assertEqual(str(caught.exception), "返回列表，未确认领奖")
        self.assertEqual(session.saves, [("list", "state"), ("list", "state")])
        # The start page may linger briefly, but a daily run must not spin or
        # wait forever on it: the old immediate abort is still enforced.
        elapsed = session.clock - session.start_click_at
        self.assertGreater(elapsed, 2.5)
        self.assertLessEqual(elapsed, 2.6)
        self.assertNotIn(2.0, session.sleeps)

    def test_peak_start_transition_still_aborts_when_menu_sticks(self):
        session = ClickClockRuleSession(
            "peak",
            {"peak": 0.99, "peakstart": 0.99, "two": 0.99},
        )
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Peak")
        self.assertEqual(
            str(caught.exception),
            "点了开始仍停在峰值营业页面，可能资源不足，已停止，共完成 0 局，领奖 0 次",
        )
        self.assertEqual(session.saves, [("peak", "peak_state")])
        elapsed = session.clock - session.start_click_at
        self.assertGreater(elapsed, 6.0)
        self.assertLessEqual(elapsed, 6.1)
        self.assertNotIn(3.0, session.sleeps)

    def test_fast_mode_full_clear_claim_and_rechallenge(self):
        session = FastSession()
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Fast")
        self.assertEqual(
            str(caught.exception), "体力不足（弹出空闲行程补充，已点取消），已停止。共领奖 1 次"
        )
        self.assertEqual(session.cups_completed, 5)
        self.assertEqual(session.rechallenge_count, 1)
        self.assertEqual(session.next_clicks, 10)
        self.assertEqual(session.presses, ["esc"])
        self.assertTrue(session.canceled)
        self.assertEqual(session.clicks.count((788, 763)), 1)
        self.assertEqual(session.clicks.count((1610, 988)), 10)
        tile_positions = {(1505, 268), (1650, 268), (1505, 494), (1650, 494)}
        self.assertEqual(sum(1 for c in session.clicks if c in tile_positions), 20)
        self.assertEqual(session.clicks[:2], [(230, 248 + 6 * 106.67), (1666, 933)])
        self.assertIn((191, 985), session.clicks)
        self.assertIn((1131, 640), session.clicks)
        self.assertIn((1298, 988), session.clicks)
        self.assertIn((1213, 988), session.clicks)
        self.assertEqual(session.keys_down, [])
        self.assertEqual(session.keys_up, [])
        self.assertEqual(
            session.saves,
            [
                ("list", "state"),
                ("paused", "fast_quit"),
                ("reward", "reward"),
                ("claimed", "received"),
                ("refill", "state"),
            ],
        )
        for expected in (
            "速刷「理论与实践」，第 1 局",
            "下一步 0 [0, 3]",
            "下一步 1 [1, 4]",
            "速刷：已做 5 杯，按 Esc 暂停",
            "速刷：点击退出经营",
            "速刷：确认结束经营",
            "领取奖励，第 1 局",
            "已领取，累计 1 次",
            "速刷：重新挑战，第 2 局",
        ):
            self.assertIn(expected, session.logs)
        self.assertEqual(session.logs.count("下一步 0 [0, 3]"), 5)
        self.assertEqual(session.logs.count("下一步 1 [1, 4]"), 5)
        # step 0 waits 0.3 s, step 1 on target 6 waits 0.36 s; selection waits 0.095 s.
        self.assertEqual(session.sleeps.count(0.3), 5)
        self.assertEqual(session.sleeps.count(0.36), 5)
        self.assertEqual(session.sleeps.count(0.095), 20)
        self.assertLess(max(session.sleeps), 1.6)
        # Optional cursor parking: click tile -> park (same instant) -> settle wait.
        self.assertEqual(session.park_calls, 20)
        tile_events = [
            i
            for i, event in enumerate(session.events)
            if event[0] == "click" and event[1] in tile_positions
        ]
        self.assertEqual(len(tile_events), 20)
        for i in tile_events:
            click, park, wait = session.events[i : i + 3]
            self.assertEqual(park[0], "park")
            self.assertEqual(park[1], click[1])
            self.assertEqual(park[2], click[2])
            self.assertEqual(wait, ("sleep", 0.095, click[2]))

    def test_fast_mode_red_cost_number_stops_before_claim_click(self):
        session = FastSession(red_cost=True)
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("fast")
        self.assertEqual(
            str(caught.exception), "体力不足，不再领取，已停止。共领奖 0 次"
        )
        self.assertEqual(session.clicks.count((1298, 988)), 0)
        self.assertIn((1610, 988), session.clicks)
        self.assertEqual(session.presses, ["esc"])
        self.assertEqual(session.cups_completed, 5)
        self.assertEqual(session.rechallenge_count, 0)
        self.assertIn(("reward_red", "reward"), session.saves)
        self.assertNotIn(("claimed", "received"), session.saves)

    def test_peak_menu_completion_reward_and_red_cost(self):
        session = PeakSession()
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Peak")
        self.assertEqual(
            str(caught.exception),
            "体力不足，不再领取，已停止。共领奖 1 次，峰值营业完成 1 局",
        )
        self.assertEqual(session.starts, 2)
        self.assertEqual(
            session.clicks,
            [
                (1645, 940),
                (960, 860),
                (422, 124),
                (1645, 940),
                (1298, 988),
                (1213, 988),
            ],
        )
        self.assertEqual(
            session.saves,
            [
                ("peak_done", "peak_done"),
                ("peak_reward", "reward"),
                ("peak_claimed", "received"),
                ("peak_reward_red", "reward"),
            ],
        )
        for expected in (
            "峰值营业，第 1 局",
            "营业完成，第 1 局",
            "已回到峰值营业页面",
            "峰值营业，第 2 局",
            "领取奖励，第 2 局",
            "已领取，累计 1 次",
            "重新挑战，峰值营业第 3 局",
        ):
            self.assertIn(expected, session.logs)
        self.assertEqual(session.keys_down, [])
        self.assertEqual(session.presses, [])

    def test_fast_start_from_peak_tab_switches_once_and_runs(self):
        session = PeakToFastSession()
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Fast")
        self.assertEqual(
            str(caught.exception),
            "体力不足（弹出空闲行程补充，已点取消），已停止。共领奖 1 次",
        )
        self.assertEqual(session.clicks[0], (178, 124))
        self.assertEqual(session.clicks.count((178, 124)), 1)
        self.assertEqual(session.cups_completed, 5)
        self.assertEqual(session.rechallenge_count, 1)
        self.assertIn("切换到日常营业", session.logs)
        self.assertEqual(session.logs.count("已回到日常营业页面"), 1)
        self.assertEqual(session.sleeps[:2], [0.04, 0.6])

    def test_daily_start_from_peak_tab_switches_once_and_reads_list(self):
        session = PeakToDailySession()
        with patch_vision(session):
            result = CoffeeEngine(session).run("Daily")
        self.assertEqual(result, "全部七关满星")
        self.assertEqual(session.clicks, [(178, 124)])
        self.assertEqual(session.saves, [("daily", "state")])
        self.assertIn("切换到日常营业", session.logs)
        self.assertIn("已回到日常营业页面", session.logs)
        self.assertEqual(session.logs[-1], "全部七关满星")

    def test_daily_switch_detects_peak_page_without_start_button(self):
        session = PeakToDailySession({"peak": 0.99})
        with patch_vision(session):
            result = CoffeeEngine(session).run("Daily")
        self.assertEqual(result, "全部七关满星")
        self.assertEqual(session.clicks, [(178, 124)])

    def test_daily_switch_timeout_stops_without_repeating_the_tab_click(self):
        session = RuleSession("peak", {"peak": 0.99})
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Daily")
        self.assertEqual(
            str(caught.exception), "切换日常营业超时，请确认已解锁日常营业"
        )
        self.assertEqual(session.clicks, [(178, 124)])
        self.assertEqual(session.saves, [("peak", "state")])
        self.assertEqual(session.sleeps.count(0.6), 1)
        elapsed = session.clock - 1000.0
        self.assertGreater(elapsed, 6.0)
        self.assertLess(elapsed, 6.4)

    def test_peak_requires_open_peak_menu_before_start(self):
        session = RuleSession("blank")
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Peak")
        self.assertEqual(str(caught.exception), "请打开峰值营业页面后再启动")
        self.assertEqual(session.clicks, [])

    def test_unknown_screens_time_out_save_state_and_stop(self):
        session = RuleSession("blank", jump_after=3, jump_by=29.0)
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Daily")
        self.assertEqual(str(caught.exception), "等待界面超时，已停止")
        self.assertEqual(session.screen_calls, 3)
        self.assertEqual(session.saves, [("blank", "state")])
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.logs, ["开始，模式： 日常营业"])

    def test_peak_timeout_reports_completion_counters(self):
        class PeakStall(RuleSession):
            def match(self, a, key):
                if self.screen_calls <= 2:  # menu shown, then the round stalls
                    return {"peak": 0.99, "peakstart": 0.99, "two": 0.99}.get(key, 0.0)
                return 0.0

        session = PeakStall("blank", jump_after=4, jump_by=26.0)
        with patch_vision(session), self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session).run("Peak")
        self.assertEqual(
            str(caught.exception), "等待界面超时，已停止（峰值营业已完成 0 局，领奖 0 次）"
        )
        self.assertEqual(session.saves, [("blank", "peak_state")])

    def test_invalid_mode_is_rejected_before_touching_session(self):
        session = RuleSession("blank")
        with self.assertRaises(ValueError):
            CoffeeEngine(session).run("Turbo")
        self.assertEqual(session.screen_calls, 0)
        self.assertEqual(session.logs, [])

    def test_logging_redacts_uids_even_when_split_across_args(self):
        session = RuleSession("blank")
        engine = CoffeeEngine(session)
        engine._log("账号 UID: 123456789，uid：98765, UID 42")
        engine._log("UID:", "12345")
        self.assertEqual(session.logs[0], "账号 UID:****，UID:****, UID:****")
        self.assertEqual(session.logs[1], "UID:****")

    def test_debug_save_is_optional_and_best_effort(self):
        class Empty:
            pass

        class BrokenSave:
            def save(self, frame, tag):
                raise RuntimeError("disk full")

        class StopSave:
            def save(self, frame, tag):
                raise CoffeeExit("save stop")

        frame = make_frame()
        CoffeeEngine(Empty())._save(frame, "state")  # absent is fine
        CoffeeEngine(BrokenSave())._save(frame, "state")  # ordinary failure is swallowed
        with self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(StopSave())._save(frame, "state")
        self.assertEqual(str(caught.exception), "save stop")


class TestCoffeeMiniGames(unittest.TestCase):
    def test_heat_controls_to_goal_logs_feedback_and_releases_space(self):
        a = np.zeros((1080, 1920, 3), dtype=np.uint8)
        paste(a, "mark", 1325, 305)  # loc.y == 30 -> goal == 319
        trigger = np.zeros((1080, 1920, 3), dtype=np.uint8)
        trigger[319 + 18 : 319 + 27, 1268:1288, 2] = 255
        feedback = np.zeros((1080, 1920, 3), dtype=np.uint8)
        feedback[400:421, 1270:1286, 1] = 255
        session = ScriptedSession([trigger, feedback])
        CoffeeEngine(session)._heat(a)
        self.assertEqual(session.keys_down, ["space"])
        self.assertEqual(session.keys_up, ["space"])
        self.assertEqual(session.logs[0], "控制火候 319 0.0")
        self.assertEqual(session.logs[1], "火候偏差 81")
        self.assertEqual(session.sleeps, [0.25, 1.53])
        self.assertEqual(session.screen_calls, 2)

    def test_heat_releases_space_when_screen_raises(self):
        a = np.zeros((1080, 1920, 3), dtype=np.uint8)
        paste(a, "mark", 1325, 305)
        session = ScriptedSession(screen_error=CoffeeExit("模拟中断"))
        with self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session)._heat(a)
        self.assertEqual(str(caught.exception), "模拟中断")
        self.assertEqual(session.keys_down, ["space"])
        self.assertEqual(session.keys_up, ["space"])
        self.assertEqual(session.logs, [])
        self.assertEqual(session.sleeps, [])

    def test_foam_taps_space_near_goal_and_averages_speed_compensation(self):
        a = np.zeros((1080, 1920, 3), dtype=np.uint8)
        x, y = (int(v) for v in vision.UI["foamxy"])
        paste(a, "foam", x, y)
        a[380:440, 1280:1291] = (100, 190, 220)  # BGR: bright gold, median rel. row 129.5
        paste(a, "arrow", 1205, 390)  # ROI loc.y == 150 -> screen y == 416
        session = ScriptedSession([a])
        CoffeeEngine(session)._foam(a)
        self.assertEqual(session.keys_down, ["space"])
        self.assertEqual(session.keys_up, ["space"])
        self.assertEqual(session.logs, ["牛奶打发 416 409.5"])
        self.assertEqual(session.sleeps, [0.055, 0.82])
        self.assertEqual(session.screen_calls, 0)

    def test_foam_releases_space_when_timed_sleep_raises(self):
        a = np.zeros((1080, 1920, 3), dtype=np.uint8)
        x, y = (int(v) for v in vision.UI["foamxy"])
        paste(a, "foam", x, y)
        a[380:440, 1280:1291] = (100, 190, 220)
        paste(a, "arrow", 1205, 390)
        session = ScriptedSession([a], sleep_error=(0.055, CoffeeExit("模拟中断")))
        with self.assertRaises(CoffeeExit) as caught:
            CoffeeEngine(session)._foam(a)
        self.assertEqual(str(caught.exception), "模拟中断")
        self.assertEqual(session.keys_down, ["space"])
        self.assertEqual(session.keys_up, ["space"])
        self.assertEqual(session.logs, [])


if __name__ == "__main__":
    unittest.main()
