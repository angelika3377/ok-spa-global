"""Offline tests for the opt-in Auto Training port.

No game input is sent: page frames are composed from copied public UI
templates, OCR is a region-sized fake, and complete-flow tests use mocks.
"""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.daily import ModuleResult
from src.daily_rewards import RewardsError
from src.daily_rewards_reader import gray
from src.foreground_click import (ForegroundClickError, click_training_point,
                                  normalized_to_raw_point)
from src.tasks.AutoDailyTask import AutoDailyTask
from src.tasks.AutoTrainingTask import AutoTrainingTask
from src.training import TrainingReport, TrainingRunner, training_report_text
from src.training_options import (CHOOSE, NOT_SELECTED, SUPPORTED_CATEGORIES,
                                  TRAINING_DUNGEON_CATEGORY, dungeons_in)
from src.training_budget import TrainingBudget, TrainingBudgetError, TrainingCharge
from src.training_flow import (Scene, TrainingSkip, _REWARD_ALIGN_PX,
                               _REWARD_PROMPT_WAIT, _REWARD_SEARCH_TURNS,
                               _REWARD_TURN_LIMIT, _TURN_STEPS, _Word,
                               _difficulty, _energy, _reward_marker,
                               _same_view, _turn_anchor_x, normalize_frame,
                               recognize, TrainingFlow)
from src.training_reader import (TRAINING_DUNGEON_OPTIONS, TRAINING_GROUPS,
                                 TrainingBill, TrainingDetail,
                                 TrainingReader, TrainingReceipt, parse_bill,
                                 training_group, training_unit)
from tests.TestDailyRewards import FakeOcrTask, FakeSession, T, blank, put, world


def claim_frame():
    frame = blank()
    put(frame, "reward")
    put(frame, "collect")
    put(frame, "opt1")
    put(frame, "opt2")
    return frame


def reward_distance_frame(*centres):
    """Dark 16:9 frame with crisp distance glyphs below the given crest centres."""
    frame = np.full((1080, 1920, 3), 35, np.uint8)
    for centre_x, centre_y in centres:
        cv2.putText(frame, "4m", (centre_x - 14, centre_y + 41),
                    cv2.FONT_HERSHEY_SIMPLEX, .62, (255, 255, 255), 2, cv2.LINE_AA)
    return frame


def result_frame(*, doubled):
    frame = blank()
    for key in ("success", "retry", "exit"):
        put(frame, key)
    if doubled:
        put(frame, "x2")
    return frame


def training_frame():
    frame = blank()
    for key in ("todo", "training", "training_side"):
        put(frame, key)
    return frame


def local_box(text, x, y, width=90, height=34):
    """Box in one already-resized OCR ROI, not in 1280x720 coordinates."""
    return SimpleNamespace(name=text, x=x - width / 2, y=y - height / 2,
                           width=width, height=height, confidence=.95)


class RegionOcr:
    """Return training OCR only for the three expected resized ROI shapes."""

    def __init__(self, *, available=180, points=30, retry=True):
        self.available = available
        self.points = points
        self.retry = retry
        self.shapes = []

    def ocr(self, frame=None, threshold=None):
        height, width = frame.shape[:2]
        self.shapes.append((width, height))
        if (width, height) == (285, 105):             # energy: scale 3
            return [local_box(f"{self.available}/240", 135, 54)]
        if (width, height) == (753, 447):             # bill: scale 3
            return [
                local_box("消耗30获取奖励", 180, (320 - 293) * 3),
                local_box("消耗60获取2倍奖励", 180, (408 - 293) * 3),
            ]
        if width == 1635 and height in (367, 368):    # receipt: scale 2.5
            boxes = [local_box(f"消耗:{self.points}", 1310, (625 - 551) * 2.5)]
            if self.retry:
                boxes.append(local_box("再来一次", 1310, (659 - 551) * 2.5))
            return boxes
        return []


class FlowOcr(RegionOcr):
    """OCR values follow the live balance and receipt drawn by the fake game."""

    def __init__(self, session):
        super().__init__()
        self.session = session

    def ocr(self, frame=None, threshold=None):
        self.available = self.session.available
        self.points = self.session.points
        return super().ocr(frame, threshold)


class SelectionOcr(FlowOcr):
    """Detail-page OCR with a fixed shown title and per-run price."""

    def __init__(self, session, *, dungeon="实战锻炼", shown="实战锻炼", cost=30):
        super().__init__(session)
        self.dungeon = dungeon
        self.shown = shown
        self.cost = cost

    def ocr(self, frame=None, threshold=None):
        height, width = frame.shape[:2]
        shape = (width, height)
        if shape == (480, 114):                       # detail title, scale 2
            return [local_box(f"{self.shown}·一阶", (1100 - 952) * 2, (85 - 56) * 2,
                              190, 38)]
        if shape == (414, 102):                       # detail cost, scale 3
            return [
                local_box("消耗", (1094 - 1037) * 3, (622 - 603) * 3, 62, 24),
                local_box(str(self.cost), (1143 - 1037) * 3, (622 - 603) * 3, 42, 24),
            ]
        if shape == (387, 90):                        # detail stamina, scale 3
            return [local_box("30/240", (1120 - 1056) * 3, (41 - 26) * 3, 100, 26)]
        return super().ocr(frame, threshold)


class CatalogueOcr:
    """OCR at the three 1280x720-relative rectangles used for list selection."""

    def __init__(self, *, categories=None, grid=None, cards=None, buttons=None):
        self.data = {
            (606, 1254): categories or [],
            (1530, 790): grid or [],
            (2277, 144): cards or [],
            (2277, 156): buttons or [],
        }
        self.shapes = []

    def ocr(self, frame=None, threshold=None):
        shape = (frame.shape[1], frame.shape[0])
        self.shapes.append(shape)
        geometry = {
            (606, 1254): (158, 178, 3),
            (1530, 790): (354, 188, 2),
            (2277, 144): (354, 188, 3),
            (2277, 156): (354, 526, 3),
        }
        x0, y0, scale = geometry[shape]
        return [SimpleNamespace(
            name=text, x=(x - x0) * scale - 45, y=(y - y0) * scale - 17,
            width=90, height=34, confidence=.95,
        ) for text, x, y in self.data.get(shape, [])]


class TestTrainingBudget(unittest.TestCase):
    def test_auto_prefers_double_when_affordable_then_uses_single(self):
        budget = TrainingBudget("until_empty", multiplier="auto")
        self.assertEqual(budget.next_charge(90), TrainingCharge(60, 1, True))
        budget.settle(TrainingReceipt(60, 1, True))
        self.assertEqual(budget.next_charge(30), TrainingCharge(30, 1, False))
        budget.settle(TrainingReceipt(30, 1, False))
        self.assertTrue(budget.finished(0))
        self.assertEqual((budget.confirmed_runs, budget.confirmed_points), (2, 90))

    def test_fixed_mode_counts_each_battle_claim_once_even_when_doubled(self):
        budget = TrainingBudget("fixed", limit_runs=3, multiplier="auto")
        for balance in (240, 180, 120):
            self.assertEqual(budget.next_charge(balance), TrainingCharge(60, 1, True))
            budget.settle(TrainingReceipt(60, 1, True))
        self.assertEqual((budget.confirmed_runs, budget.confirmed_points), (3, 180))
        self.assertTrue(budget.finished(60))
        self.assertIsNone(budget.next_charge(60))

    def test_explicit_double_never_switches_to_single(self):
        budget = TrainingBudget("until_empty", multiplier="2x")
        self.assertEqual(budget.next_charge(30), None)
        self.assertEqual(budget.next_charge(90), TrainingCharge(60, 1, True))
        budget.settle(TrainingReceipt(60, 1, True))
        self.assertTrue(budget.finished(30))
        self.assertFalse(budget.can_afford_next(30))
        self.assertIsNone(budget.next_charge(30))
        self.assertEqual((budget.confirmed_runs, budget.confirmed_points), (1, 60))

    def test_requested_fixed_rounds_are_not_reported_complete_when_stamina_is_short(self):
        budget = TrainingBudget("fixed", limit_runs=5, multiplier="2x")
        for balance in (240, 180, 120, 60):
            self.assertEqual(budget.next_charge(balance), TrainingCharge(60, 1, True))
            budget.settle(TrainingReceipt(60, 1, True))
        self.assertEqual((budget.confirmed_runs, budget.confirmed_points), (4, 240))
        self.assertFalse(budget.finished(0))
        self.assertFalse(budget.can_afford_next(0))
        self.assertIsNone(budget.next_charge(0))

    def test_fixed_one_run_with_explicit_double_is_one_doubled_battle(self):
        budget = TrainingBudget("fixed", limit_runs=1, multiplier="2x")
        self.assertEqual(budget.next_charge(240), TrainingCharge(60, 1, True))
        budget.settle(TrainingReceipt(60, 1, True))
        self.assertTrue(budget.finished(180))
        self.assertEqual((budget.confirmed_runs, budget.confirmed_points), (1, 60))
        self.assertIsNone(budget.next_charge(180))

    def test_mismatched_receipt_does_not_advance_or_disarm_the_plan(self):
        budget = TrainingBudget("fixed", limit_runs=4, multiplier="auto")
        self.assertEqual(budget.next_charge(180), TrainingCharge(60, 1, True))
        with self.assertRaises(TrainingBudgetError):
            budget.settle(TrainingReceipt(60, 1, False))
        self.assertEqual((budget.confirmed_runs, budget.confirmed_points), (0, 0))
        self.assertEqual(budget.pending, TrainingCharge(60, 1, True))
        with self.assertRaises(TrainingBudgetError):
            budget.next_charge(180)

    def test_invalid_stamina_and_counter_values_are_rejected(self):
        budget = TrainingBudget()
        for value in (-1, 241, True, "180", 18.5):
            with self.assertRaises(TrainingBudgetError):
                budget.next_charge(value)
        for kwargs in ({"mode": "other"}, {"multiplier": "3x"}, {"limit_runs": 0},
                       {"limit_runs": True}, {"limit_runs": 100}, {"unit": 45}):
            with self.assertRaises(ValueError):
                TrainingBudget(**kwargs)

    def test_current_selection_adopts_a_verified_60_stamina_bill_once(self):
        budget = TrainingBudget("until_empty", multiplier="auto")
        budget.observe_unit(60)
        self.assertEqual(budget.next_charge(120), TrainingCharge(120, 1, True))
        budget.settle(TrainingReceipt(120, 1, True))
        with self.assertRaises(TrainingBudgetError):
            budget.observe_unit(30)
        self.assertEqual((budget.confirmed_runs, budget.confirmed_points), (1, 120))
        self.assertEqual(training_unit("告别与焚毁"), 60)
        self.assertEqual(training_unit("实战锻炼"), 30)
        self.assertEqual(training_group("告别与焚毁"), "重案回顾")


class TestTrainingReader(unittest.TestCase):
    def test_scene_recognizes_only_the_supported_training_pages(self):
        reader = TrainingReader(task=FakeOcrTask([]))
        self.assertEqual(reader.scene(claim_frame()), "claim")
        self.assertEqual(reader.scene(result_frame(doubled=False)), "result")
        detail = blank()
        put(detail, "start")
        self.assertEqual(reader.scene(detail), "detail")
        self.assertEqual(reader.scene(blank()), "")
        self.assertTrue(reader.world(gray(world())))
        self.assertEqual(reader.scene(training_frame()), "training")
        plain = blank()
        put(plain, "todo")
        self.assertEqual(reader.scene(plain), "todo")

    def test_detail_reads_title_difficulty_price_and_stamina(self):
        session = SimpleNamespace(available=30, points=0)
        detail = blank()
        put(detail, "start")
        reader = TrainingReader(task=SelectionOcr(session, shown="告别与焚毁", cost=60))
        self.assertEqual(reader.detail(detail), TrainingDetail("告别与焚毁", 0, 60, 30))

    def test_catalogue_reader_locates_a_unique_category_and_grid_link(self):
        task = CatalogueOcr(
            categories=[("日常筹备", 250, 220), ("潜质探索", 250, 285),
                        ("行装整顿", 250, 350)],
            grid=[("实战锻炼", 470, 286), ("前往", 470, 365),
                  ("动机分析", 748, 286), ("前往", 750, 365)],
        )
        reader = TrainingReader(task=task)
        self.assertEqual(reader.category(training_frame(), "潜质探索"), (250, 285))
        self.assertIsNone(reader.category(training_frame(), "重案回顾"))
        self.assertEqual(reader.destination(training_frame(), "实战锻炼"), (470, 365))
        self.assertEqual(reader.destination(training_frame(), "动机分析"), (750, 365))
        self.assertIsNone(reader.destination(training_frame(), "资金筹集"))
        self.assertIsNone(reader.destination(blank(), "实战锻炼"))

    def test_catalogue_reader_handles_row_cards_and_rejects_ambiguous_links(self):
        reader = TrainingReader(task=CatalogueOcr(
            grid=[("狼王的狩猎", 480, 246), ("前往", 1010, 246)],
            cards=[("督察的管制", 520, 209), ("前往", 518, 552),
                   ("乱党的骚动", 520, 209), ("前往", 518, 552)],
            buttons=[("前往", 518, 552), ("前往", 518, 552)],
        ))
        self.assertEqual(reader.destination(training_frame(), "狼王的狩猎"), (1010, 246))
        self.assertIsNone(reader.destination(training_frame(), "督察的管制"))
        self.assertIsNone(reader.destination(training_frame(), "乱党的骚动"))

    def test_bill_requires_both_options_and_one_radio_at_the_expected_slot(self):
        reader = TrainingReader(task=RegionOcr())
        frame = claim_frame()
        put(frame, "radio", dy=319 - 408)
        self.assertEqual(reader.bill(frame), TrainingBill(180, 30, 1))
        put(frame, "radio")                            # now both slots look selected
        self.assertIsNone(reader.bill(frame))
        self.assertIsNone(TrainingReader(task=RegionOcr(available=None)).bill(claim_frame()))

    def test_bill_parser_rejects_nonstandard_prices_duplicate_rows_and_bad_anchors(self):
        rows = [("消耗30获取奖励", 520, 320), ("消耗60获取2倍奖励", 520, 408)]
        kwargs = dict(opt1=True, opt2=True, selected=1)
        self.assertEqual(parse_bill(180, rows, **kwargs), TrainingBill(180, 30, 1))
        for bad_rows in (
            rows + [("消耗30获取奖励", 520, 320)],
            [("消耗45获取奖励", 520, 320), ("消耗90获取2倍奖励", 520, 408)],
            [("消耗30获取奖励", 520, 340), rows[1]],
        ):
            self.assertIsNone(parse_bill(180, bad_rows, **kwargs))
        self.assertIsNone(parse_bill(None, rows, **kwargs))
        self.assertIsNone(parse_bill(180, rows, opt1=True, opt2=False, selected=1))
        self.assertIsNone(parse_bill(180, rows, opt1=True, opt2=True, selected=None))
        self.assertIsNone(parse_bill(180, rows[:1], **kwargs))

    def test_receipt_requires_retry_amount_and_reads_double_from_the_x2_badge(self):
        self.assertEqual(TrainingReader(task=RegionOcr(points=60)).receipt(result_frame(doubled=True)),
                         TrainingReceipt(60, 1, True))
        self.assertEqual(TrainingReader(task=RegionOcr(points=30)).receipt(result_frame(doubled=False)),
                         TrainingReceipt(30, 1, False))
        self.assertIsNone(TrainingReader(task=RegionOcr(retry=False)).receipt(result_frame(doubled=False)))
        self.assertIsNone(TrainingReader(task=RegionOcr(points=45)).receipt(result_frame(doubled=False)))


class TestTrainingFlowRecognition(unittest.TestCase):
    def test_energy_requires_one_unambiguous_reading_of_240(self):
        word = _Word
        self.assertEqual(_energy([word("精力", .80, .05), word("120/240", .90, .05)]), 120)
        self.assertEqual(_energy([word("精力:90/240", .80, .05)]), 90)
        self.assertEqual(_energy([word("45/240", .85, .05)]), 45)
        self.assertIsNone(_energy([word("90/240", .80, .05), word("100/240", .90, .05)]))
        self.assertIsNone(_energy([word("90/160", .85, .05)]))
        self.assertIsNone(_energy([word("精力", .80, .05)]))

    def test_normalize_frame_crops_titlebar_and_rejects_non_16_9(self):
        self.assertEqual(normalize_frame(np.zeros((720, 1280, 3), np.uint8)).shape,
                         (1080, 1920, 3))
        self.assertEqual(normalize_frame(np.zeros((1134, 1924, 3), np.uint8)).shape,
                         (1080, 1920, 3))
        self.assertEqual(normalize_frame(np.zeros((1296, 2304, 3), np.uint8)).shape,
                         (1080, 1920, 3))
        with self.assertRaises(RuntimeError):
            normalize_frame(np.zeros((800, 1280, 3), np.uint8))

    def test_same_view_allows_only_small_card_shift_on_list_like_pages(self):
        self.assertTrue(_same_view(Scene("prep", (100, 200), 90),
                                   Scene("prep", (102, 198), 90)))
        self.assertTrue(_same_view(Scene("list", (100, 200), 90),
                                   Scene("list", (104, 200), 90)))
        self.assertFalse(_same_view(Scene("list", (100, 200), 90),
                                    Scene("list", (106, 200), 90)))
        self.assertFalse(_same_view(Scene("battle", (100, 200), 90),
                                    Scene("battle", (101, 200), 90)))

    def test_same_view_allows_natural_stamina_recovery_but_not_a_loss_or_rate_change(self):
        single = Scene("single", (1160, 477), 133, alternate=(1290, 611))
        self.assertTrue(_same_view(single, Scene("single", (1160, 477), 134,
                                                 alternate=(1290, 611))))
        self.assertFalse(_same_view(single, Scene("single", (1160, 477), 132,
                                                  alternate=(1290, 611))))
        self.assertFalse(_same_view(single, Scene("double", (1160, 477), 134,
                                                  alternate=(1290, 611))))
        self.assertFalse(_same_view(single, Scene("single", (1160, 477), None,
                                                  alternate=(1290, 611))))
        self.assertFalse(_same_view(single, Scene("single", (1160, 477), 241,
                                                  alternate=(1290, 611))))

    def test_result_recognizer_returns_the_retry_button_without_requiring_it(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        points = {
            "training_done": (970, 240),
            "training_got": (960, 292),
            "training_exit": (700, 980),
            "training_retry": (1213, 987),
        }
        thresholds = {}

        def hit(name, left, top, right, bottom, threshold=.90):
            thresholds[name] = (left, top, right, bottom, threshold)
            return points.get(name)

        result = recognize(frame, object(), hit)
        self.assertEqual(result.page, "result")
        self.assertEqual((result.point, result.retry),
                         ((700, 980), (1213, 987)))
        self.assertEqual(thresholds["training_retry"], (1130, 936, 1300, 1037, .90))

        del points["training_retry"]
        optional_retry = recognize(frame, object(), hit)
        self.assertEqual((optional_retry.page, optional_retry.retry), ("result", None))

        del points["training_got"]
        self.assertEqual(recognize(frame, object(), hit).page, "unknown")

    def test_combat_requires_clock_objective_and_e_key_together(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        present = {"combat_clock"}

        def hit(name, *args, **kwargs):
            return (960, 540) if name in present else None

        self.assertEqual(recognize(frame, object(), hit, in_run=True).page, "unknown")
        present.add("combat_objective")
        self.assertEqual(recognize(frame, object(), hit, in_run=True).page, "unknown")
        present.add("combat_e_key")
        self.assertEqual(recognize(frame, object(), hit, in_run=True).page, "battle")
        present.remove("combat_objective")
        present.add("combat_objective_light")
        self.assertEqual(recognize(frame, object(), hit, in_run=True).page, "battle")

    def test_f2_training_overview_selects_the_target_category(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        points = {
            "training_heading": (664, 239),
            "training_catalog_method": (352, 716),
            "training_catalog_active": (270, 314),
        }

        def hit(name, *args, **kwargs):
            return points.get(name)

        with patch("src.training_flow._balance", return_value=240):
            view = recognize(frame, object(), hit, target="英雄的道路")

        self.assertEqual((view.page, view.point, view.energy),
                         ("prep", (352, 716), 240))

    def test_f2_training_overview_has_a_direct_exercise_card(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        points = {
            "training_heading": (664, 239),
            "training_prep_entry": (352, 424),
            "training_catalog_active": (270, 314),
            "training_target": (656, 317),
            "training_exercise": (656, 646),
            "training_route": (1524, 646),
        }

        def hit(name, *args, **kwargs):
            return points.get(name)

        with patch("src.training_flow._balance", return_value=240):
            view = recognize(frame, object(), hit, target="实战锻炼")

        self.assertEqual((view.page, view.point, view.energy),
                         ("list", (1524, 646), 240))

    def _difficulty_scene(self, *, name="动机分析", label="动机分析·一阶",
                          levels=(1, 3), enter=(1160, 990)):
        def fake_read(task, frame, region):
            if region == (97, 37, 292, 98):
                return [_Word(name, .05, .05)]
            if region == (1432, 88, 1720, 157):
                return [_Word(label, .70, .05)]
            return []

        with patch("src.training_flow._read_levels", return_value=levels), \
                patch("src.training_flow._read", side_effect=fake_read), \
                patch("src.training_flow._balance", return_value=90):
            return _difficulty(np.zeros((1080, 1920, 3), np.uint8), object(),
                               lambda *args, **kwargs: None, "动机分析", enter)

    def test_difficulty_upgrades_to_highest_unlocked_and_checks_title(self):
        scene = self._difficulty_scene()
        self.assertEqual((scene.page, scene.point, scene.level, scene.energy),
                         ("difficulty", (210, 307), 3, 90))
        wrong_name = self._difficulty_scene(name="实战锻炼")
        self.assertEqual(wrong_name.page, "unknown")
        wrong_label = self._difficulty_scene(label="动机分析·二阶")
        self.assertEqual(wrong_label.page, "unknown")
        missing_enter = self._difficulty_scene(levels=(2, 2), enter=None)
        self.assertEqual(missing_enter.page, "unknown")
        ready = self._difficulty_scene(levels=(2, 2), label="动机分析·二阶",
                                      enter=(1160, 990))
        self.assertEqual((ready.page, ready.level, ready.energy), ("enter", 2, 90))


class _FakeTrainingFlow:
    """Deterministic flow surface: records decisions without touching a game."""

    def __init__(self, balances, *, fail_confirm=False, fail_wait=False,
                 goto_error=None, exit_page="world", claim_gain=0, retry_error=None):
        self.balances = list(balances)
        self.fail_confirm = fail_confirm
        self.fail_wait = fail_wait
        self.goto_error = goto_error
        self.exit_page = exit_page
        self.claim_gain = claim_gain
        self.retry_error = retry_error
        self.calls = []
        self.released = False

    def _record(self, name, *args):
        self.calls.append((name,) + args)

    def goto_list(self):
        if self.goto_error:
            raise TrainingSkip(self.goto_error)
        energy = self.balances.pop(0) if len(self.balances) > 1 else self.balances[0]
        self._record("goto_list", energy)
        return Scene("list", (1240, 145), energy=energy)

    def enter_and_reach_claim(self, list_view, *, limit, baseline, combat_timeout):
        self._record("enter", limit, baseline, combat_timeout)
        page = "double" if limit == 60 else "single"
        y = 611 if page == "double" else 477
        return Scene(page, (1160, y), energy=baseline + self.claim_gain), baseline

    def retry_and_reach_claim(self, result, *, limit, baseline, combat_timeout):
        self._record("retry", result.page, limit, baseline, combat_timeout)
        if self.retry_error:
            raise RuntimeError(self.retry_error)
        page = "double" if limit == 60 else "single"
        y = 611 if page == "double" else 477
        return Scene(page, (1160, y), energy=baseline + self.claim_gain), baseline

    def choose_rate(self, claim_view, desired, *, baseline):
        self._record("choose_rate", claim_view.page, desired, baseline)
        if claim_view.page != desired:
            raise AssertionError("fake flow only returns the already-selected rate")
        return claim_view

    def confirm_claim(self, claim_view, *, on_verified=None):
        self._record("confirm", claim_view.page)
        if on_verified is not None:
            on_verified(claim_view)
        if self.fail_confirm:
            raise RuntimeError("foreground rejected")

    def wait(self, accepted, timeout=10, *, reason="", reward=False, expected=None):
        self._record("wait", tuple(sorted(accepted)), reward, expected)
        if self.fail_wait:
            raise RuntimeError("settlement not found")
        return Scene("result", double_badge=expected == "double")

    def exit_result(self, result):
        self._record("exit_result", result.page)
        return Scene(self.exit_page)

    def _mouse_up(self):
        self.released = True


class TestTrainingRunnerGuard(unittest.TestCase):
    def test_runner_requires_a_chosen_dungeon(self):
        session = FakeSession(world(), task=FakeOcrTask([]))
        with self.assertRaises(ValueError):
            TrainingRunner(session, stability_timeout=.03, poll=.001)

    def test_unconfirmed_entry_page_stops_without_input(self):
        session = FakeSession(world(), task=FakeOcrTask([]))
        flow = _FakeTrainingFlow([90], goto_error="未确认历练入口")
        runner = TrainingRunner(session, dungeon="实战锻炼",
                                stability_timeout=.03, poll=.001)
        runner.flow = flow
        report = runner.run()
        self.assertEqual(report.outcome, "failed")
        self.assertEqual(report.confirmed_runs, 0)
        self.assertIn("未确认", report.reason)
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.keys, [])
        self.assertEqual(flow.calls, [])
        self.assertTrue(flow.released)

class TestTrainingRunnerFlow(unittest.TestCase):
    def make_runner(self, flow, *, mode="until_empty",
                    limit_runs=3, multiplier="auto"):
        session = FakeSession(world(), task=FakeOcrTask([]))
        runner = TrainingRunner(
            session, dungeon="实战锻炼", mode=mode, limit_runs=limit_runs,
            multiplier=multiplier, stability_timeout=.03, poll=.001,
            combat_timeout=12)
        runner.flow = flow
        return runner, session

    def test_auto_until_empty_retries_from_result_then_exits_after_final_claim(self):
        flow = _FakeTrainingFlow([90, 30])
        runner, session = self.make_runner(flow)
        report = runner.run()
        self.assertEqual(report.outcome, "completed")
        self.assertTrue(report.claim_confirmed)
        self.assertTrue(report.returned_home)
        self.assertEqual((report.confirmed_runs, report.confirmed_points), (2, 90))
        self.assertEqual(report.started_battles, 2)
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.keys, [])
        self.assertEqual(flow.calls, [
            ("goto_list", 90),
            ("enter", 60, 90, 12),
            ("choose_rate", "double", "double", 90),
            ("confirm", "double"),
            ("wait", ("result",), True, "double"),
            ("retry", "result", 30, 30, 12),
            ("choose_rate", "single", "single", 30),
            ("confirm", "single"),
            ("wait", ("result",), True, "single"),
            ("exit_result", "result"),
        ])
        self.assertTrue(flow.released)

    def test_fixed_double_stops_before_an_unaffordable_next_battle(self):
        flow = _FakeTrainingFlow([90])
        runner, session = self.make_runner(flow, mode="fixed", limit_runs=4,
                                           multiplier="2x")
        report = runner.run()
        self.assertEqual(report.outcome, "partial")
        self.assertEqual(report.confirmed_runs, 1)
        self.assertEqual(report.confirmed_points, 60)
        self.assertTrue(report.claim_confirmed)
        self.assertTrue(report.returned_home)
        self.assertIn("Training target not reached: 1 of 4 run(s) verified", report.reason)
        self.assertIn("30 stamina cannot pay the next selected bill", report.reason)
        self.assertEqual(sum(1 for call in flow.calls if call[0] == "confirm"), 1)
        self.assertEqual(sum(1 for call in flow.calls if call[0] == "goto_list"), 1)
        self.assertNotIn("retry", [call[0] for call in flow.calls])
        self.assertEqual(flow.calls[-1], ("exit_result", "result"))
        self.assertEqual(session.clicks, [])

    def test_auto_chooses_one_run_for_the_odd_remainder(self):
        flow = _FakeTrainingFlow([45])
        runner, _ = self.make_runner(flow)
        report = runner.run()
        self.assertEqual(report.outcome, "completed")
        self.assertEqual((report.confirmed_runs, report.confirmed_points), (1, 30))
        self.assertIn(("enter", 30, 45, 12), flow.calls)
        self.assertIn(("choose_rate", "single", "single", 45), flow.calls)
        self.assertNotIn("double", [call[1] for call in flow.calls
                                    if call[0] == "choose_rate"])

    def test_natural_recovery_before_claim_is_carried_into_the_next_budget(self):
        # 59 only affords one single run.  Naturally recovering to 60 before
        # the claim leaves 30, enough for a second run.  Settling against the
        # stale 59 baseline would incorrectly leave 29 and stop early.
        flow = _FakeTrainingFlow([59, 30], claim_gain=1)
        runner, _ = self.make_runner(flow)
        report = runner.run()
        self.assertEqual(report.outcome, "completed")
        self.assertEqual((report.confirmed_runs, report.confirmed_points), (2, 60))
        self.assertEqual(report.started_battles, 2)
        self.assertEqual([call[1] for call in flow.calls if call[0] == "goto_list"], [59])
        self.assertIn(("retry", "result", 30, 30, 12), flow.calls)
        self.assertEqual(sum(1 for call in flow.calls if call[0] == "enter"), 1)
        self.assertEqual(sum(1 for call in flow.calls if call[0] == "confirm"), 2)

    def test_retry_rejection_after_a_verified_receipt_is_partial_and_does_not_reenter(self):
        flow = _FakeTrainingFlow([90], retry_error="未确认结算页的再来一次按钮")
        runner, session = self.make_runner(flow)
        report = runner.run()
        self.assertEqual(report.outcome, "partial")
        self.assertTrue(report.claim_confirmed)
        self.assertFalse(report.returned_home)
        self.assertEqual((report.confirmed_runs, report.confirmed_points), (1, 60))
        self.assertIn("未确认结算页的再来一次按钮", report.reason)
        self.assertEqual([call[0] for call in flow.calls], [
            "goto_list", "enter", "choose_rate", "confirm", "wait", "retry",
        ])
        self.assertEqual(sum(1 for call in flow.calls if call[0] == "goto_list"), 1)
        self.assertNotIn("exit_result", [call[0] for call in flow.calls])
        self.assertEqual(session.clicks, [])
        self.assertTrue(flow.released)

    def test_retry_keeps_auto_multiplier_for_the_next_round(self):
        flow = _FakeTrainingFlow([150])
        runner, _ = self.make_runner(flow, mode="fixed", limit_runs=2)
        report = runner.run()
        self.assertEqual(report.outcome, "completed")
        self.assertEqual((report.confirmed_runs, report.confirmed_points), (2, 120))
        self.assertEqual(flow.calls, [
            ("goto_list", 150),
            ("enter", 60, 150, 12),
            ("choose_rate", "double", "double", 150),
            ("confirm", "double"),
            ("wait", ("result",), True, "double"),
            ("retry", "result", 60, 90, 12),
            ("choose_rate", "double", "double", 90),
            ("confirm", "double"),
            ("wait", ("result",), True, "double"),
            ("exit_result", "result"),
        ])
        self.assertEqual(sum(1 for call in flow.calls if call[0] in ("enter", "goto_list")), 2)

    def test_claim_click_failure_stops_without_waiting_for_result(self):
        flow = _FakeTrainingFlow([90], fail_confirm=True)
        runner, _ = self.make_runner(flow)
        report = runner.run()
        self.assertEqual(report.outcome, "failed")
        self.assertFalse(report.claim_confirmed)
        self.assertEqual((report.confirmed_runs, report.confirmed_points), (0, 0))
        self.assertEqual([call[0] for call in flow.calls],
                         ["goto_list", "enter", "choose_rate", "confirm"])
        self.assertNotIn("wait", [call[0] for call in flow.calls])
        self.assertNotIn("exit_result", [call[0] for call in flow.calls])

    def test_stale_claim_check_stops_before_authorising_or_clicking(self):
        flow = _FakeTrainingFlow([90])

        def stale(claim_view, *, on_verified=None):
            flow._record("confirm", claim_view.page)
            raise RuntimeError("领奖页面已变化")

        flow.confirm_claim = stale
        runner, _ = self.make_runner(flow)
        report = runner.run()
        self.assertEqual(report.outcome, "failed")
        self.assertIn("未发送领取点击", report.reason)
        self.assertEqual([call[0] for call in flow.calls],
                         ["goto_list", "enter", "choose_rate", "confirm"])

    def test_unconfirmed_settlement_stops_without_retrying(self):
        flow = _FakeTrainingFlow([90], fail_wait=True)
        runner, _ = self.make_runner(flow)
        report = runner.run()
        self.assertEqual(report.outcome, "failed")
        self.assertFalse(report.claim_confirmed)
        self.assertIn(("wait", ("result",), True, "double"), flow.calls)
        self.assertNotIn("exit_result", [call[0] for call in flow.calls])

    def test_entrance_view_after_exit_is_not_reported_as_world(self):
        flow = _FakeTrainingFlow([90], exit_page="gate_walk")
        runner, _ = self.make_runner(flow, mode="fixed", limit_runs=2,
                                     multiplier="2x")
        report = runner.run()
        self.assertEqual(report.outcome, "partial")
        self.assertTrue(report.claim_confirmed)
        self.assertEqual((report.confirmed_runs, report.confirmed_points), (1, 60))
        self.assertFalse(report.returned_home)
        self.assertIn("未确认回到世界主界面", report.reason)
        self.assertEqual(sum(1 for call in flow.calls if call[0] == "goto_list"), 1)

    def test_fixed_one_run_with_explicit_double_completes_one_doubled_battle(self):
        flow = _FakeTrainingFlow([240])
        runner, session = self.make_runner(flow, mode="fixed", limit_runs=1,
                                           multiplier="2x")
        report = runner.run()
        self.assertEqual(report.outcome, "completed")
        self.assertTrue(report.claim_confirmed)
        self.assertEqual((report.confirmed_runs, report.confirmed_points), (1, 60))
        self.assertEqual(report.started_battles, 1)
        self.assertIn(("enter", 60, 240, 12), flow.calls)
        self.assertIn(("choose_rate", "double", "double", 240), flow.calls)
        self.assertIn(("confirm", "double"), flow.calls)
        self.assertEqual(sum(1 for call in flow.calls if call[0] == "goto_list"), 1)
        self.assertNotIn("retry", [call[0] for call in flow.calls])
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.keys, [])
        self.assertTrue(flow.released)


class _FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _FlowSession:
    def __init__(self):
        self.clicks = []
        self.keys = []
        self.scrolls = []

    def click(self, x, y):
        self.clicks.append((x, y))

    def press(self, key):
        self.keys.append(key)

    def scroll(self, x, y, count):
        self.scrolls.append((x, y, count))


class TestTrainingFlowExit(unittest.TestCase):
    def make_flow(self, pages, *, task=None):
        pages = list(pages)
        clock = _FakeClock()
        session = _FlowSession()

        def sleep(seconds):
            clock.sleep(seconds)

        flow = TrainingFlow(task or SimpleNamespace(), session, "实战锻炼", lambda: None,
                            clock=clock, sleep=sleep)
        seen = []

        def sample(reward=False, in_run=False):
            seen.append((reward, in_run))
            return pages.pop(0) if len(pages) > 1 else pages[0]

        flow.sample = sample
        return flow, session, seen

    def test_exit_clicks_result_with_ordinary_recognizer_and_confirms_world(self):
        flow, session, seen = self.make_flow([
            Scene("result", (700, 980)), Scene("world"),
        ])
        end = flow.exit_result(Scene("result", (700, 980)))
        self.assertEqual(end.page, "world")
        self.assertEqual(seen, [(False, False), (False, False), (False, False)])
        self.assertEqual(len(session.clicks), 1)
        self.assertAlmostEqual(session.clicks[0][0], 700 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 980 * 720 / 1080)
        self.assertEqual(session.keys, [])

    def test_retry_clicks_result_button_once_and_enters_combat_flow(self):
        result = Scene("result", (700, 980), double_badge=True, retry=(1213, 987))
        flow, session, seen = self.make_flow([
            result, Scene("battle"), Scene("battle"),
        ])
        expected_claim = Scene("single", (1160, 477), 30)
        flow._fight = lambda: expected_claim
        claim, base = flow.retry_and_reach_claim(result, limit=30, baseline=30,
                                                 combat_timeout=12)
        self.assertEqual((claim, base), (expected_claim, 30))
        self.assertEqual(len(session.clicks), 1)
        self.assertAlmostEqual(session.clicks[0][0], 1213 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 987 * 720 / 1080)
        self.assertEqual(session.keys, [])
        self.assertEqual(seen, [(False, False)] * 3)
        self.assertEqual(flow.combat_timeout, 12)

    def test_retry_without_a_confirmed_button_clicks_nothing(self):
        result = Scene("result", (700, 980), retry=(1213, 987))
        for fresh, message in [
            (Scene("result", (700, 980)), "未确认结算页的再来一次按钮"),
            (Scene("single", (1160, 477), 30), "结算页或奖励倍率已变化"),
        ]:
            with self.subTest(message=message):
                flow, session, seen = self.make_flow([fresh])
                with self.assertRaisesRegex(RuntimeError, message):
                    flow.retry_and_reach_claim(result, limit=30, baseline=30)
                self.assertEqual(session.clicks, [])
                self.assertEqual(session.keys, [])
                self.assertEqual(seen, [(False, False)])

    def test_retry_requires_an_affordable_verified_budget_before_reading_the_frame(self):
        result = Scene("result", (700, 980), retry=(1213, 987))
        flow, session, seen = self.make_flow([result])
        with self.assertRaisesRegex(TrainingSkip, "未确认领奖后的精力预算"):
            flow.retry_and_reach_claim(result, limit=60, baseline=30)
        self.assertEqual((session.clicks, session.keys, seen), ([], [], []))

    def test_retry_timing_out_after_one_click_never_repeats_the_input(self):
        result = Scene("result", (700, 980), retry=(1213, 987))
        flow, session, seen = self.make_flow([result, result])
        with self.assertRaisesRegex(RuntimeError, "未重复点击"):
            flow.retry_and_reach_claim(result, limit=30, baseline=30)
        self.assertEqual(len(session.clicks), 1)
        self.assertEqual(session.keys, [])
        self.assertGreaterEqual(len(seen), 2)
        self.assertTrue(all(flag == (False, False) for flag in seen))

    def test_transient_entrance_is_observed_without_extra_input(self):
        flow, session, seen = self.make_flow([
            Scene("result", (700, 980)), Scene("gate_walk"),
        ])
        end = flow.exit_result(Scene("result", (700, 980)))
        self.assertEqual(end.page, "gate_walk")
        self.assertEqual(len(session.clicks), 1)
        self.assertEqual(session.keys, [])
        self.assertGreater(len(seen), 3)
        self.assertTrue(all(flag == (False, False) for flag in seen))

    def test_delayed_world_hud_after_exit_is_awaited_read_only(self):
        flow, session, seen = self.make_flow(
            [Scene("result", (700, 980))] + [Scene("gate_walk")] * 20 + [Scene("world")])
        end = flow.exit_result(Scene("result", (700, 980)))
        self.assertEqual(end.page, "world")
        self.assertGreater(flow.clock(), 1.5)
        self.assertEqual(len(session.clicks), 1)
        self.assertEqual(session.keys, [])
        self.assertTrue(all(flag == (False, False) for flag in seen))

    def test_reward_hud_without_a_marker_requests_bounded_camera_search(self):
        frame = reward_distance_frame((960, 540))
        present = set()

        def hit(name, *args, **kwargs):
            return (960, 540) if name in present else None

        self.assertEqual(_reward_marker(frame, hit).page, "unknown")
        present.update({"hud_h", "hud_alt"})
        self.assertEqual(_reward_marker(frame, hit).page, "reward_scan")
        present.add("training_mark")
        self.assertEqual(_reward_marker(frame, hit).page, "reward_walk")
        present.remove("training_mark")
        present.add("training_mark_close")
        self.assertEqual(_reward_marker(frame, hit).page, "reward_walk")
        present.remove("hud_alt")
        self.assertEqual(_reward_marker(frame, hit).page, "unknown")

    def test_reward_marker_uses_side_icon_position_without_the_old_artifacts(self):
        placements = [(324, 366), (1644, 366), (700, 366), (1250, 366), (930, 366)]
        frame = reward_distance_frame(*placements)
        point = {"side": (324, 366)}
        requested = []

        def hit(name, *args, **kwargs):
            requested.append(name)
            if name in {"hud_h", "hud_alt"}:
                return 960, 540
            if name == "training_reward_side":
                return point["side"]
            return None

        # A side crest with its distance readout is valid at any horizontal
        # position; visible real frames measure below the old right-edge gate.
        for x, page in [(324, "reward_left"), (1644, "reward_right"),
                        (700, "reward_left_small"), (1250, "reward_right_small"),
                        (930, "reward_walk")]:
            point["side"] = (x, 366)
            self.assertEqual(_reward_marker(frame, hit).page, page)
        self.assertNotIn("training_reward_right", requested)
        self.assertNotIn("training_reward_arrow", requested)
        # The narrow forward-crest templates are checked independently of the
        # wide side template; they confirm whether an unlabeled crest is ahead.
        self.assertIn("training_mark", requested)
        self.assertIn("training_mark_close", requested)

    def test_reward_marker_admits_the_close_marker_measured_on_real_frames(self):
        frame = reward_distance_frame((1046, 196))
        thresholds = {}

        def hit(name, *args, **kwargs):
            if name in {"hud_h", "hud_alt"}:
                return 960, 540
            if name == "training_reward_side":
                return None
            if name == "training_mark_close":
                thresholds[name] = args[-1]
                return 1046, 196
            if name == "training_mark":
                thresholds[name] = args[-1]
            return None

        marker = _reward_marker(frame, hit)
        self.assertEqual(marker.page, "reward_right_small")
        self.assertEqual(marker.reward_dx, 86)
        self.assertEqual(thresholds, {"training_mark_close": .65, "training_mark": .54})

    def test_reward_marker_separates_label_less_forward_crest_from_behind_side_form(self):
        # The wide side template also matches the behind/overshot form.  The
        # forward reward crest without its distance text matches the narrower
        # close/regular templates as well.  Live measurements: forward
        # .89/.98, behind side-only .36/.46 for those two templates.
        frame = np.full((1080, 1920, 3), 35, np.uint8)
        centre = [1105, 183]
        present = {"training_reward_side"}

        def hit(key, *args, **kwargs):
            if key in {"hud_h", "hud_alt"}:
                return 960, 540
            return tuple(centre) if key in present else None

        behind = _reward_marker(frame, hit)
        self.assertEqual(behind.page, "reward_scan")
        self.assertTrue(behind.reward_crest)

        for forward in ("training_mark_close", "training_mark"):
            present.add(forward)
            marker = _reward_marker(frame, hit)
            self.assertEqual(marker.page, "reward_right_small")
            self.assertEqual(marker.reward_dx, 145)
            self.assertTrue(marker.reward_crest)
            present.remove(forward)

        # Either narrow forward template alone is also enough at screen centre.
        centre[0] = 960
        present.clear()
        for forward in ("training_mark_close", "training_mark"):
            present.add(forward)
            marker = _reward_marker(frame, hit)
            self.assertEqual(marker.page, "reward_walk")
            self.assertTrue(marker.reward_crest)
            present.remove(forward)

    def test_reward_readout_uses_local_contrast_not_just_a_bright_background(self):
        centre = (1046, 196)
        frame = reward_distance_frame(centre)

        def side_only(key, *args, **kwargs):
            if key in {"hud_h", "hud_alt"}:
                return 960, 540
            return centre if key == "training_reward_side" else None

        self.assertEqual(_reward_marker(frame, side_only).page, "reward_right_small")
        # Smooth bright scenery is not a distance readout.  With only the wide
        # side template present, it must not be mistaken for a forward crest.
        bright = np.full((1080, 1920, 3), 230, np.uint8)
        behind = _reward_marker(bright, side_only)
        self.assertEqual(behind.page, "reward_scan")
        self.assertTrue(behind.reward_crest)
        missing = _reward_marker(bright, lambda key, *a, **k: (
            (960, 540) if key in {"hud_h", "hud_alt"} else None
        ))
        self.assertEqual(missing.page, "reward_scan")
        self.assertFalse(missing.reward_crest)

    def test_reward_approach_turns_until_marker_is_visible_then_walks(self):
        flow, session, _ = self.make_flow([])
        state = {"turns": 0, "prompt": False}

        def sample(reward=False, in_run=False):
            if state["prompt"]:
                return Scene("reward_prompt")
            return Scene("reward_walk") if state["turns"] >= 3 else Scene("reward_scan")

        def turn(direction):
            self.assertEqual(direction, "right")
            state["turns"] += 1

        def walk(key, seconds):
            self.assertEqual((key, seconds), ("w", .12))
            state["prompt"] = True

        flow.sample = sample
        flow._turn = turn
        flow._hold_key = walk
        result = flow._approach(
            Scene("reward_scan"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(state["turns"], 3)
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_camera_search_keeps_going_after_the_old_bounded_sweep(self):
        flow, session, _ = self.make_flow([])
        state = {"turns": 0, "prompt": False}
        calls = []

        def sample(reward=False, in_run=False):
            if state["prompt"]:
                return Scene("reward_prompt")
            return (Scene("reward_walk") if state["turns"] >= 40
                    else Scene("reward_scan"))

        def turn(direction):
            calls.append(direction)
            state["turns"] += 1

        def walk(key, seconds):
            state["prompt"] = True

        flow.sample = sample
        flow._turn = turn
        flow._hold_key = walk
        result = flow._approach(
            Scene("reward_scan"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(calls, ["right"] * 40)
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_approach_turns_left_and_overshoot_reverses_only_one_small_step(self):
        flow, session, _ = self.make_flow([])
        state = {"stage": "reward_left", "turns": []}

        def sample(reward=False, in_run=False):
            return Scene(state["stage"])

        def turn(direction):
            state["turns"].append(direction)
            state["stage"] = ("reward_right" if direction == "left"
                              else "reward_prompt")

        flow.sample = sample
        flow._turn = turn
        result = flow._approach(
            Scene("reward_left"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(state["turns"], ["left", "right_small"])
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_marker_lost_after_facing_waits_without_blind_walk(self):
        flow, session, _ = self.make_flow([])
        state = {"stage": "reward_left"}
        pressed = []
        turns = []

        def sample(reward=False, in_run=False):
            return Scene(state["stage"])

        def turn(direction):
            turns.append(direction)
            # The marker disappears after the left correction without drawing
            # the prompt yet.  The next right search finds the prompt.
            state["stage"] = "reward_scan" if direction == "left" else "reward_prompt"

        def walk(key, seconds):
            pressed.append((key, seconds))

        flow.sample = sample
        flow._turn = turn
        flow._hold_key = walk
        result = flow._approach(
            Scene("reward_left"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(pressed, [])
        self.assertEqual(turns, ["left", "right"])
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_turn_following_does_not_stop_at_the_old_mouse_budget(self):
        flow, session, _ = self.make_flow([])
        calls = []
        state = {"prompt": False}

        def sample(reward=False, in_run=False):
            if state["prompt"]:
                return Scene("reward_prompt")
            return (Scene("reward_walk") if len(calls) >= 42
                    else Scene("reward_left"))

        flow._turn = calls.append
        flow._hold_key = lambda key, seconds: state.update(prompt=True)
        flow.sample = sample

        result = flow._approach(
            Scene("reward_left"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(len(calls), 42)
        self.assertEqual(set(calls), {"left"})
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_approach_keeps_fine_correcting_after_overshoot(self):
        flow, session, _ = self.make_flow([])
        state = {"stage": "reward_left", "turns": []}

        def sample(reward=False, in_run=False):
            return Scene(state["stage"])

        def turn(command):
            state["turns"].append(command)
            # First coarse turn overshoots, the medium correction also crosses
            # the centre, then fine corrections stay on the needed side and
            # eventually reach the centred walk state.
            if state["stage"] == "reward_left" and command == "left":
                state["stage"] = "reward_right"
            elif state["stage"] == "reward_right" and command == "right_small":
                state["stage"] = "reward_left_small"
            elif state["stage"] == "reward_left_small" and command == "left_fine":
                state["stage"] = "reward_walk"
            elif state["stage"] == "reward_right_small" and command == "right_fine":
                state["stage"] = "reward_prompt"

        def walk(key, seconds):
            if state["stage"] == "reward_walk":
                state["stage"] = "reward_right_small"

        flow.sample = sample
        flow._turn = turn
        flow._hold_key = walk
        result = flow._approach(
            Scene("reward_left"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(state["turns"], ["left", "right_small", "left_fine", "right_fine"])
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_marker_lost_after_walking_waits_then_searches_without_blind_taps(self):
        flow, session, _ = self.make_flow([])
        state = {"stage": "reward_walk"}
        pressed = []
        turns = []
        infos = []
        flow.task = SimpleNamespace(
            info_set=lambda title, message: infos.append((title, message))
        )

        def sample(reward=False, in_run=False):
            return Scene(state["stage"])

        def walk(key, seconds):
            pressed.append((key, seconds))
            # The last step carried the character past the interaction point;
            # the guidance marker is gone rather than showing a close prompt.
            state["stage"] = "reward_scan"

        def turn(command):
            turns.append(command)
            state["stage"] = "reward_prompt"

        flow.sample = sample
        flow._hold_key = walk
        flow._turn = turn
        result = flow._approach(
            Scene("reward_walk"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        # One visible-marker step, then a stationary prompt poll; no forward
        # taps while the marker is missing.  Only then does it turn.
        self.assertEqual(pressed, [("w", .12)])
        self.assertEqual(turns, ["right"])
        self.assertGreaterEqual(flow.clock(), _REWARD_PROMPT_WAIT)
        self.assertTrue(any("原地等待交互提示" in message for _, message in infos))
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_marker_lost_after_walking_catches_late_prompt_while_waiting(self):
        flow, session, _ = self.make_flow([])
        state = {"stage": "reward_walk", "polls": 0}
        pressed = []
        turns = []

        def sample(reward=False, in_run=False):
            if state["stage"] == "reward_scan":
                state["polls"] += 1
                if state["polls"] >= 8:
                    return Scene("reward_prompt")
            return Scene(state["stage"])

        def walk(key, seconds):
            pressed.append((key, seconds))
            state["stage"] = "reward_scan"

        flow.sample = sample
        flow._hold_key = walk
        flow._turn = lambda command: turns.append(command)
        result = flow._approach(
            Scene("reward_walk"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(pressed, [("w", .12)])
        # The F prompt appeared while polling in place, so the camera never
        # turned away from it and no extra forward tap was sent.
        self.assertEqual(turns, [])
        self.assertGreaterEqual(flow.clock(), .2)
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_drift_after_a_step_uses_fine_correction_before_walking_again(self):
        flow, session, _ = self.make_flow([])
        state = {"stage": "reward_walk", "dx": 0}
        pressed = []
        turns = []

        def sample(reward=False, in_run=False):
            return Scene(state["stage"], reward_dx=state["dx"])

        def walk(key, seconds):
            pressed.append((key, seconds))
            # Walking drifts the crest slightly to the right (86px).  It is
            # still visible, but no longer centred enough for another step.
            state["stage"] = "reward_right_small"
            state["dx"] = 86

        def turn(command):
            turns.append(command)
            self.assertEqual(command, "right_fine")
            state["stage"] = "reward_prompt"

        flow.sample = sample
        flow._hold_key = walk
        flow._turn = turn
        result = flow._approach(
            Scene("reward_walk", reward_dx=0), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(pressed, [("w", .12)])
        self.assertEqual(turns, ["right_fine"])
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_walk_lengthens_hold_toward_visible_marker_then_stops_at_prompt(self):
        flow, session, _ = self.make_flow([])
        state = {"prompt": False}
        pressed = []

        def walk(key, seconds):
            self.assertEqual(key, "w")
            pressed.append(seconds)
            state["prompt"] = len(pressed) >= 7

        flow.sample = lambda reward=False, in_run=False: (
            Scene("reward_prompt") if state["prompt"] else Scene("reward_walk")
        )
        flow._hold_key = walk
        result = flow._approach(
            Scene("reward_walk"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(pressed, [.12, .12, .22, .22, .36, .36, .36])
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_walk_resets_to_short_probe_after_marker_is_lost(self):
        flow, session, _ = self.make_flow([])
        state = {"stage": "reward_walk", "walks": 0}
        pressed = []
        turns = []
        flow.task = SimpleNamespace(info_set=lambda title, message: None)

        def walk(key, seconds):
            self.assertEqual(key, "w")
            pressed.append(seconds)
            state["walks"] += 1
            if state["walks"] == 5:
                state["stage"] = "reward_scan"
            elif state["walks"] == 7:
                state["stage"] = "reward_prompt"

        def turn(command):
            turns.append(command)
            state["stage"] = "reward_walk"

        flow.sample = lambda reward=False, in_run=False: Scene(state["stage"])
        flow._hold_key = walk
        flow._turn = turn
        result = flow._approach(
            Scene("reward_walk"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(pressed, [.12, .12, .22, .22, .36, .12, .12])
        self.assertEqual(turns, ["right"])
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_gate_walk_uses_the_same_tiered_holds_and_stops_at_open_prompt(self):
        flow, session, _ = self.make_flow([])
        pressed = []

        flow.sample = lambda reward=False, in_run=False: (
            Scene("open_prompt") if len(pressed) >= 5 else Scene("gate_walk")
        )
        flow._hold_key = lambda key, seconds: pressed.append((key, seconds))
        result = flow._approach(Scene("gate_walk"), "gate_walk", "open_prompt")

        self.assertEqual(result.page, "open_prompt")
        self.assertEqual(
            pressed,
            [("w", .12), ("w", .12), ("w", .22), ("w", .22), ("w", .36)],
        )
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_turn_steps_are_doubled(self):
        self.assertEqual(_TURN_STEPS, {
            "left": -1800, "right": 1800,
            "left_small": -600, "right_small": 600,
            "left_fine": -200, "right_fine": 200,
        })

    def test_turn_anchor_fits_every_large_step_inside_the_client(self):
        for width in (1280, 1600, 1920):
            for step in _TURN_STEPS.values():
                dx = round(step * width / 1920)
                x = _turn_anchor_x(width, dx)
                self.assertGreaterEqual(x, 8)
                self.assertGreaterEqual(x + dx, 8)
                self.assertLessEqual(x, width - 1 - 8)
                self.assertLessEqual(x + dx, width - 1 - 8)
        with self.assertRaises(RuntimeError):
            _turn_anchor_x(1280, 2000)

    def test_reward_crest_without_distance_never_walks_again_and_searches(self):
        flow, session, _ = self.make_flow([])
        state = {"stage": "reward_walk", "crest": False}
        pressed = []
        turns = []
        infos = []
        flow.task = SimpleNamespace(
            info_set=lambda title, message: infos.append((title, message))
        )

        def sample(reward=False, in_run=False):
            return Scene(state["stage"], reward_crest=state["crest"])

        def walk(key, seconds):
            pressed.append((key, seconds))
            # After the step only the behind/arrow crest remains: no distance
            # readout and no interaction prompt.  Walking again hits the wall.
            state.update(stage="reward_scan", crest=True)

        def turn(command):
            turns.append(command)
            state.update(stage="reward_prompt", crest=False)

        flow.sample = sample
        flow._hold_key = walk
        flow._turn = turn
        result = flow._approach(
            Scene("reward_walk"), "reward_walk", "reward_prompt", reward=True
        )

        self.assertEqual(result.page, "reward_prompt")
        self.assertEqual(pressed, [("w", .12)])
        self.assertEqual(turns, ["right"])
        self.assertEqual(infos[0][0], "历练导航")
        self.assertIn("背向标记", infos[-1][1])
        self.assertIn(str(abs(_TURN_STEPS["right"])), infos[-1][1])
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_approach_bounds_changing_confirmed_views(self):
        flow, session, _ = self.make_flow([])
        reads = 0

        def sample(reward=False, in_run=False):
            nonlocal reads
            # A new direction, then two matching frames: every local wait succeeds.
            if flow.clock() > 181:
                self.fail("The reward search restarted its total timeout")
            side = "right" if reads // 3 % 2 == 0 else "left"
            reads += 1
            flow.clock.sleep(.04)
            return Scene("reward_" + side)

        flow.sample = sample
        flow._turn = flow._hold_key = lambda *args: self.fail("no stable direction")
        with self.assertRaisesRegex(RuntimeError, "未确认目标指引或交互提示"):
            flow._approach(Scene("reward_left"), "reward_walk", "reward_prompt", reward=True)
        self.assertEqual((session.keys, session.clicks), ([], []))
        self.assertAlmostEqual(flow.clock(), 180, delta=.25)

    def test_late_reward_frame_neither_moves_nor_authorizes_interaction(self):
        for page in ("reward_walk", "reward_right", "reward_scan", "reward_prompt"):
            with self.subTest(page=page):
                flow, session, _ = self.make_flow([])

                def delayed(reward=False, in_run=False):
                    flow.clock.sleep(181)
                    return Scene(page)

                flow.sample = delayed
                flow._turn = flow._hold_key = lambda *args: self.fail("late input")
                first = "reward_walk" if page == "reward_prompt" else page
                with self.assertRaisesRegex(RuntimeError, "未确认目标指引或交互提示"):
                    flow._approach(Scene(first), "reward_walk", "reward_prompt", reward=True)
                self.assertEqual((session.keys, session.clicks), ([], []))
                self.assertLessEqual(flow.clock(), 181)

    def test_reward_timeout_rejects_late_prompt_after_last_stride(self):
        flow, session, _ = self.make_flow([])
        steps = []
        flow._hold_key = lambda *args: steps.append(args)
        flow._turn = lambda *args: self.fail("unexpected turn")

        def sample(reward=False, in_run=False):
            if not steps:
                return Scene("reward_walk")
            if flow.clock() < .20:
                return Scene("reward_scan")
            flow.clock.sleep(181)
            return Scene("reward_prompt")

        flow.sample = sample
        with self.assertRaisesRegex(RuntimeError, "未确认目标指引或交互提示"):
            flow._approach(Scene("reward_walk"), "reward_walk", "reward_prompt", reward=True)
        self.assertEqual(len(steps), 1)
        self.assertEqual((session.keys, session.clicks), ([], []))

    def test_reward_timeout_in_final_movement_guard_never_sends_stale_input(self):
        for page in ("reward_walk", "reward_right", "reward_scan"):
            with self.subTest(page=page):
                flow, session, seen = self.make_flow([Scene(page)])

                def guard():
                    if seen and flow.clock() < 180:
                        flow.clock.sleep(181)

                flow.guard = guard
                with patch.object(session, "foreground", create=True,
                                  side_effect=AssertionError("turned on an expired frame")):
                    with self.assertRaisesRegex(RuntimeError, "未确认目标指引或交互提示"):
                        flow._approach(Scene(page), "reward_walk", "reward_prompt", reward=True)
                self.assertEqual((session.keys, session.clicks), ([], []))
                # An aborted search must not time out the next ordinary movement.
                flow._hold_key("w", .05)
                self.assertEqual(session.keys, ["w"])

    def test_reward_timeout_rechecks_stop_and_never_sends_a_late_prompt(self):
        for cancelled in (False, True):
            with self.subTest(cancelled=cancelled):
                flow, session, _ = self.make_flow([])

                def sample(reward=False):
                    flow.clock.sleep(181)
                    return Scene("reward_prompt")

                def guard():
                    if cancelled and flow.clock() >= 180:
                        raise RuntimeError("cancelled")

                flow.sample, flow.guard = sample, guard
                reason = "cancelled" if cancelled else "未确认目标指引或交互提示"
                with self.assertRaisesRegex(RuntimeError, reason):
                    flow.send(Scene("reward_prompt"), reward=True)
                self.assertEqual((session.keys, session.clicks), ([], []))

    def test_reward_timeout_shares_one_deadline_with_the_final_interaction(self):
        for finished in (False, True):
            with self.subTest(finished=finished):
                flow, session, _ = self.make_flow([])
                prompts = []

                def sample(reward=False, in_run=False):
                    if flow.clock() < 179:
                        return Scene("reward_walk")
                    prompts.append(flow.clock())
                    if len(prompts) == 3:  # send() rechecks the two matching frames.
                        flow.clock.sleep(2)
                    return Scene("reward_prompt")

                flow.sample = sample
                flow._hold_key = lambda *args: flow.clock.sleep(179)
                flow._fight = lambda: Scene("battle_done" if finished else "reward_walk")
                with self.assertRaisesRegex(RuntimeError, "未确认目标指引或交互提示"):
                    flow._reach_claim_after_battle(60)
                self.assertEqual(len(prompts), 3)
                self.assertLess(prompts[-1], 180)
                self.assertGreater(flow.clock(), 180)
                self.assertEqual((session.keys, session.clicks), ([], []))
                # A new, independently verified prompt must not inherit this timeout.
                flow.send(Scene("reward_prompt"), reward=True)
                self.assertEqual(len(session.keys), 1)

    def test_reward_timeout_starts_after_combat_and_preserves_all_steps(self):
        flow, session, _ = self.make_flow([])
        steps = []

        def fight():
            flow.clock.sleep(240)
            return Scene("reward_walk")

        def sample(reward=False, in_run=False):
            if session.keys:
                return Scene("single", energy=60)
            return Scene("reward_prompt" if len(steps) == 18 else "reward_walk")

        flow._fight, flow.sample = fight, sample
        flow._hold_key = lambda *args: steps.append(args)
        claim, before = flow._reach_claim_after_battle(60)
        self.assertEqual((claim.page, before, len(steps)), ("single", 60, 18))
        self.assertEqual((len(session.keys), session.clicks), (1, []))

    def test_reward_search_is_bounded_with_progress_logs(self):
        flow, session, _ = self.make_flow([])
        turns = []
        infos = []
        flow.task = SimpleNamespace(
            info_set=lambda title, message: infos.append((title, message))
        )
        flow.sample = lambda reward=False, in_run=False: Scene("reward_scan")
        flow._turn = turns.append
        flow._hold_key = lambda key, seconds: self.fail("must not walk without a marker")

        with self.assertRaisesRegex(RuntimeError, f"寻找 {_REWARD_SEARCH_TURNS} 步"):
            flow._approach(
                Scene("reward_scan"), "reward_walk", "reward_prompt", reward=True
            )

        self.assertEqual(turns, ["right"] * _REWARD_SEARCH_TURNS)
        self.assertEqual(len(infos), _REWARD_SEARCH_TURNS)
        self.assertIn(
            f"第 {_REWARD_SEARCH_TURNS}/{_REWARD_SEARCH_TURNS} 步", infos[-1][1]
        )
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_reward_steering_has_a_total_turn_limit(self):
        flow, session, _ = self.make_flow([])
        turns = []
        flow.sample = lambda reward=False, in_run=False: Scene("reward_left")
        flow._turn = turns.append
        flow._hold_key = lambda key, seconds: self.fail("must not walk while steering")

        with self.assertRaisesRegex(RuntimeError, f"超过 {_REWARD_TURN_LIMIT} 步"):
            flow._approach(
                Scene("reward_left"), "reward_walk", "reward_prompt", reward=True
            )

        self.assertEqual(turns, ["left"] * _REWARD_TURN_LIMIT)
        self.assertEqual(session.keys, [])
        self.assertEqual(session.clicks, [])

    def test_turn_recenters_cursor_before_a_full_step_would_leave_the_client(self):
        flow, session, _ = self.make_flow([])
        session.foreground = lambda: True
        flow.task = SimpleNamespace(hwnd=SimpleNamespace(hwnd=123))
        cursor = {"pos": (1900, 500)}
        moved = []

        class Win32api:
            @staticmethod
            def SetCursorPos(point):
                cursor["pos"] = point

            @staticmethod
            def mouse_event(flag, dx, dy, data, extra):
                moved.append((dx, dy))
                cursor["pos"] = (cursor["pos"][0] + dx, cursor["pos"][1] + dy)

        class Win32gui:
            @staticmethod
            def GetClientRect(hwnd):
                return 0, 0, 1920, 1080

            @staticmethod
            def GetCursorPos():
                return cursor["pos"]

            @staticmethod
            def ScreenToClient(hwnd, point):
                return point[0], point[1]

            @staticmethod
            def ClientToScreen(hwnd, point):
                return point

            @staticmethod
            def WindowFromPoint(point):
                return 123 if 0 <= point[0] < 1920 and 0 <= point[1] < 1080 else 999

        with patch.dict(sys.modules, {
            "win32api": Win32api,
            "win32gui": Win32gui,
            "win32con": SimpleNamespace(MOUSEEVENTF_MOVE=1),
        }):
            flow._turn("right")

        self.assertEqual(moved, [(1800, 0)])
        # A doubled coarse step is wider than half the client.  Start at the
        # closest valid anchor to the middle that still fits the full delta.
        self.assertEqual((cursor["pos"][0] - moved[0][0], cursor["pos"][1] - moved[0][1]),
                         (111, 540))

    def test_claim_is_rechecked_and_authorised_immediately_before_click(self):
        claim = Scene("single", (1160, 760), energy=90, alternate=(1290, 590))
        flow, session, seen = self.make_flow([claim])
        authorised = []

        def arm(verified):
            self.assertEqual(verified, claim)
            self.assertEqual(session.clicks, [])
            authorised.append(verified.page)

        flow.confirm_claim(claim, on_verified=arm)
        self.assertEqual(authorised, ["single"])
        self.assertEqual(len(session.clicks), 1)
        self.assertAlmostEqual(session.clicks[0][0], 1160 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 760 * 720 / 1080)
        self.assertEqual(seen, [(False, False)])

    def test_claim_recheck_failure_never_authorises_or_clicks_stale_point(self):
        claim = Scene("single", (1160, 760), energy=90, alternate=(1290, 590))
        changed = Scene("single", (1160, 760), energy=60, alternate=(1290, 590))
        flow, session, _ = self.make_flow([changed])
        authorised = []
        with self.assertRaises(RuntimeError):
            flow.confirm_claim(claim, on_verified=authorised.append)
        self.assertEqual(authorised, [])
        self.assertEqual(session.clicks, [])

    def test_recovered_stamina_is_accepted_through_rate_selection_and_fresh_claim_check(self):
        flow, session, _ = self.make_flow([])
        claim = Scene("single", (1160, 760), 133, alternate=(1290, 611))
        # Two stable reads are required after each UI change.  Stamina can
        # recover between them: 133 on arrival, 134 before the radio click,
        # then 135 once the double rate is selected.
        pages = [
            Scene("single", (1160, 760), 134, alternate=(1290, 611)),
            Scene("single", (1160, 760), 135, alternate=(1290, 611)),
            Scene("double", (1160, 760), 135, alternate=(1290, 477)),
            Scene("double", (1160, 760), 135, alternate=(1290, 477)),
        ]
        flow.sample = lambda reward=False, in_run=False: pages.pop(0)
        chosen = flow.choose_rate(claim, "double", baseline=132)
        self.assertEqual(chosen, Scene("double", (1160, 760), 135,
                                       alternate=(1290, 477)))
        self.assertEqual(len(session.clicks), 1)
        self.assertAlmostEqual(session.clicks[0][0], 1290 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 611 * 720 / 1080)

        fresh = Scene("double", (1160, 760), 136, alternate=(1290, 477))
        flow.sample = lambda reward=False, in_run=False: fresh
        authorised = []
        flow.confirm_claim(chosen, on_verified=authorised.append)
        self.assertEqual(authorised, [fresh])
        self.assertEqual(len(session.clicks), 2)
        self.assertAlmostEqual(session.clicks[1][0], 1160 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[1][1], 760 * 720 / 1080)

    def test_already_selected_rate_is_payable_after_natural_recovery(self):
        flow, session, _ = self.make_flow([])
        claim = Scene("double", (1160, 760), 133, alternate=(1290, 477))
        self.assertEqual(flow.choose_rate(claim, "double", baseline=132), claim)
        self.assertEqual(session.clicks, [])

    def test_claim_verification_rejects_stamina_loss_after_recovery(self):
        flow, session, _ = self.make_flow([])
        claim = Scene("double", (1160, 760), 134, alternate=(1290, 477))
        flow.sample = lambda reward=False, in_run=False: Scene(
            "double", (1160, 760), 133, alternate=(1290, 477))
        authorised = []
        with self.assertRaisesRegex(RuntimeError, "页面、倍率或精力已变化"):
            flow.confirm_claim(claim, on_verified=authorised.append)
        self.assertEqual(authorised, [])
        self.assertEqual(session.clicks, [])

    def test_exit_does_not_swallow_stop_or_foreground_guard_errors(self):
        flow, session, _ = self.make_flow([
            Scene("result", (700, 980)), Scene("reward_prompt"),
        ])

        def denied(reward=False, in_run=False):
            if reward or in_run:
                raise AssertionError("exit must not use the in-run recognizer")
            raise RewardsError("task stopped", code="stopped")

        flow.sample = denied
        with self.assertRaises(RewardsError) as caught:
            flow.exit_result(Scene("result", (700, 980)))
        self.assertEqual(caught.exception.code, "stopped")
        self.assertEqual(session.clicks, [])

    def test_goto_list_never_presses_escape_at_a_training_entrance(self):
        flow, session, _ = self.make_flow([Scene("gate_walk")])
        with self.assertRaises(TrainingSkip):
            flow.goto_list()
        self.assertEqual(session.clicks, [])
        self.assertEqual(session.keys, [])

    def test_goto_list_opens_training_from_world_with_f2(self):
        prep = Scene("prep", (352, 424), energy=90)
        target = Scene("list", (1240, 145), energy=90)
        flow, session, _ = self.make_flow([
            Scene("world"), Scene("world"),
            prep, prep,
            prep,
            target, target,
        ])

        selected = flow.goto_list()

        self.assertEqual(selected, target)
        self.assertEqual(session.keys, ["f2"])
        self.assertEqual(len(session.clicks), 1)
        self.assertAlmostEqual(session.clicks[0][0], 352 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 424 * 720 / 1080)

    def test_goto_list_closes_main_menu_then_uses_f2_instead_of_entry_click(self):
        menu = Scene("menu", (560, 480))
        prep = Scene("prep", (352, 424), energy=90)
        target = Scene("list", (1240, 145), energy=90)
        flow, session, _ = self.make_flow([
            menu, menu,
            Scene("world"), Scene("world"),
            prep, prep,
            prep,
            target, target,
        ])

        selected = flow.goto_list()

        self.assertEqual(selected, target)
        self.assertEqual(session.keys, ["esc", "f2"])
        self.assertEqual(len(session.clicks), 1)
        self.assertAlmostEqual(session.clicks[0][0], 352 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 424 * 720 / 1080)

    def test_goto_list_accepts_already_open_training_page_without_input(self):
        prep = Scene("prep", (352, 424), energy=90)
        target = Scene("list", (1240, 145), energy=90)
        flow, session, _ = self.make_flow([
            prep, prep,
            prep,
            target, target,
        ])

        selected = flow.goto_list()

        self.assertEqual(selected, target)
        self.assertEqual(session.keys, [])
        self.assertEqual(len(session.clicks), 1)
        self.assertAlmostEqual(session.clicks[0][0], 352 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 424 * 720 / 1080)

    def test_goto_list_f2_category_click_opens_cards_without_switching_tabs(self):
        prep = Scene("prep", (352, 716), energy=90)
        target = Scene("list", (1240, 145), energy=90)
        flow, session, _ = self.make_flow([
            Scene("world"), Scene("world"),
            prep, prep,
            prep,
            target, target,
        ])

        selected = flow.goto_list()

        self.assertEqual(selected, target)
        self.assertEqual(session.keys, ["f2"])
        self.assertEqual(len(session.clicks), 1)
        self.assertAlmostEqual(session.clicks[0][0], 352 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 716 * 720 / 1080)

    def test_goto_list_f2_roam_tab_switches_to_training(self):
        roam = Scene("roam", (659, 238))
        prep = Scene("prep", (352, 424), energy=90)
        target = Scene("list", (1240, 145), energy=90)
        flow, session, _ = self.make_flow([
            Scene("world"), Scene("world"),
            roam, roam,
            prep, prep,
            prep,
            target, target,
        ])

        selected = flow.goto_list()

        self.assertEqual(selected, target)
        self.assertEqual(session.keys, ["f2"])
        self.assertEqual(len(session.clicks), 2)
        self.assertAlmostEqual(session.clicks[0][0], 659 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[0][1], 238 * 720 / 1080)
        self.assertAlmostEqual(session.clicks[1][0], 352 * 1280 / 1920)
        self.assertAlmostEqual(session.clicks[1][1], 424 * 720 / 1080)

    def test_goto_list_does_not_click_when_f2_page_is_not_recognised(self):
        flow, session, _ = self.make_flow([
            Scene("world"), Scene("world"), Scene(),
        ])

        with self.assertRaisesRegex(RuntimeError, "按 F2 后未确认历练页签"):
            flow.goto_list()

        self.assertEqual(session.keys, ["f2"])
        self.assertEqual(session.clicks, [])

    def test_background_training_click_uses_real_foreground_pointer(self):
        from ok.device.interaction_methods.post_message import PostMessageInteraction

        interaction = object.__new__(PostMessageInteraction)
        task = SimpleNamespace(
            executor=SimpleNamespace(interaction=interaction),
            exit_is_set=lambda: False,
        )
        flow, session, _ = self.make_flow([], task=task)
        flow._raw_shape = (1134, 1924)

        with patch("src.training_flow.click_training_point") as real_click:
            flow._click((352, 716))

        real_click.assert_called_once_with(task, (352, 716), (1134, 1924))
        self.assertEqual(session.clicks, [])


class TestTrainingForegroundClick(unittest.TestCase):
    def test_maps_normalised_points_back_to_capture_coordinates(self):
        self.assertEqual(normalized_to_raw_point((352, 716), (1080, 1920)), (352, 716))
        x, y = normalized_to_raw_point((352, 716), (1134, 1924))
        self.assertAlmostEqual(x, 352 * 1924 / 1920)
        self.assertEqual(y, 768)
        with self.assertRaises(ForegroundClickError):
            normalized_to_raw_point((352, 716), (1200, 1600))

    def make_click(self):
        hwnd = 100
        cursor = [[5, 5]]
        events = []
        api = Mock()
        api.GetCursorPos.side_effect = lambda: tuple(cursor[0])

        def move(position):
            cursor[0] = [position[0], position[1]]

        api.SetCursorPos.side_effect = move
        api.mouse_event.side_effect = lambda *args: events.append(args)
        gui = Mock()
        gui.IsWindow.return_value = True
        gui.IsWindowVisible.return_value = True
        gui.IsIconic.return_value = False
        gui.GetForegroundWindow.return_value = hwnd
        gui.GetAncestor.side_effect = lambda handle, flag: handle
        gui.WindowFromPoint.return_value = hwnd
        con = SimpleNamespace(MOUSEEVENTF_LEFTDOWN=2, MOUSEEVENTF_LEFTUP=4)
        capture = SimpleNamespace(get_abs_cords=Mock(side_effect=lambda x, y: (x + 1000, y + 200)))
        task = SimpleNamespace(
            hwnd=SimpleNamespace(hwnd=hwnd),
            exit_is_set=lambda: False,
            executor=SimpleNamespace(interaction=SimpleNamespace(capture=capture)),
        )
        return task, api, gui, con, capture, cursor, events

    def test_real_click_releases_button_and_restores_user_cursor(self):
        task, api, gui, con, capture, cursor, events = self.make_click()
        with patch.dict(sys.modules, {"win32api": api, "win32gui": gui, "win32con": con}), \
                patch("src.quick_launch._activate_window", return_value=True), \
                patch("src.foreground_click.held_user_controls", return_value=()), \
                patch("src.foreground_click.time.sleep"):
            click_training_point(task, (352, 716), (1080, 1920))

        capture.get_abs_cords.assert_called_once_with(352, 716)
        self.assertEqual([entry[0] for entry in events], [2, 4])
        self.assertEqual(cursor[0], [5, 5])

    def test_covered_target_is_not_clicked(self):
        task, api, gui, con, capture, cursor, events = self.make_click()
        gui.WindowFromPoint.return_value = 999
        with patch.dict(sys.modules, {"win32api": api, "win32gui": gui, "win32con": con}), \
                patch("src.quick_launch._activate_window", return_value=True), \
                patch("src.foreground_click.held_user_controls", return_value=()), \
                patch("src.foreground_click.time.sleep"):
            with self.assertRaisesRegex(ForegroundClickError, "遮挡"):
                click_training_point(task, (352, 716), (1080, 1920))

        self.assertEqual(events, [])
        self.assertEqual(cursor[0], [5, 5])

    def test_user_input_prevents_focus_change_and_click(self):
        task, api, gui, con, capture, cursor, events = self.make_click()
        with patch.dict(sys.modules, {"win32api": api, "win32gui": gui, "win32con": con}), \
                patch("src.quick_launch._activate_window") as activate, \
                patch("src.foreground_click.held_user_controls", return_value=("鼠标左键",)), \
                patch("src.foreground_click.time.sleep"):
            with self.assertRaisesRegex(ForegroundClickError, "用户正在使用输入"):
                click_training_point(task, (352, 716), (1080, 1920))

        activate.assert_not_called()
        capture.get_abs_cords.assert_called_once_with(352, 716)
        self.assertEqual(events, [])
        self.assertEqual(cursor[0], [5, 5])


class TestAutoTrainingIntegration(unittest.TestCase):
    def make_task(self):
        task = AutoDailyTask(Mock(), None)
        task._enabled = True  # executor enables a task before run()
        task.config = dict(task.default_config)
        task.config.update({"Run Auto Training": True, "Read Only (No Claim)": False,
                            "Claim Daily Rewards": False})
        task.info_set = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.sleep = Mock()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.report_dir = self.temp / "reports" / "daily"
        task._reports_dir = lambda: self.report_dir
        return task

    @staticmethod
    def fake_estate(task):
        from src.estate import EstateRun
        run = EstateRun(0)
        run.outcome, run.home, run.confirmed, run.notes = "verified", True, True, []
        task._report(run)
        return run.succeeded

    @staticmethod
    def training_result(status="completed"):
        report = TrainingReport(outcome=("completed" if status == "completed" else "failed"),
                                returned_home=True, claim_confirmed=status == "completed",
                                mode="fixed",
                                requested_runs=3, confirmed_runs=(3 if status == "completed" else 0),
                                confirmed_points=(90 if status == "completed" else 0))
        result = ModuleResult(module="auto_training", status=status,
                              success=status == "completed", outcome=report.outcome,
                              returned_home=True, report=training_report_text(report))
        return report, result

    def saved_report(self):
        files = list(self.report_dir.glob("*.json"))
        self.assertEqual(len(files), 1)
        return json.loads(files[0].read_text(encoding="utf-8"))

    def test_training_runs_before_estate_and_success_allows_estate(self):
        task = self.make_task()
        order = []
        def training():
            order.append("training")
            return self.training_result()
        def estate():
            order.append("estate")
            return self.fake_estate(task)
        task._run_training = training
        with patch.object(AutoDailyTask.__mro__[1], "run", side_effect=estate), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic", return_value=""):
            self.assertTrue(task.run())
        self.assertEqual(order, ["training", "estate"])
        report = self.saved_report()
        self.assertEqual(report["status"], "completed")
        self.assertEqual([m["module"] for m in report["modules"]],
                         ["auto_training", "city_estate"])

    def test_failed_training_does_not_skip_estate_and_rewards(self):
        task = self.make_task()
        task.config["Claim Daily Rewards"] = True
        order = []
        def training():
            order.append("training")
            return self.training_result("failed")
        def estate():
            order.append("estate")
            return self.fake_estate(task)
        def rewards(sections=None):
            order.append(("rewards", list(sections)))
            return ModuleResult(
                module="daily_rewards", status="completed", success=True,
                outcome="; ".join(f"{name}=claimed" for name in sections),
                returned_home=True, claim_confirmed=True,
                steps={name: "completed" for name in sections},
            )
        task._run_training = training
        task._run_rewards = rewards
        with patch.object(AutoDailyTask.__mro__[1], "run", side_effect=estate) as estate_mock, \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic", return_value=""):
            self.assertFalse(task.run())
        self.assertEqual(order, ["training", "estate",
                                 ("rewards", ["roam", "pass", "plan"])])
        estate_mock.assert_called_once()
        report = self.saved_report()
        self.assertEqual(report["status"], "failed")
        self.assertEqual([m["module"] for m in report["modules"]],
                         ["auto_training", "city_estate", "daily_rewards"])
        self.assertEqual([m["status"] for m in report["modules"]],
                         ["failed", "completed", "completed"])
        self.assertIn(
            "Step results: Auto Training=failed; City Estate income=completed; "
            "Roam rewards=completed; Truthfinder's Warrant rewards=completed; "
            "Phase Plan rewards=completed.",
            report["message"],
        )
        self.assertNotIn("Skipped remaining daily steps", report["message"])

    def test_wrong_start_page_is_explained_and_normal_daily_still_runs(self):
        task = self.make_task()
        report = TrainingReport(outcome="not_applicable", mode="until_empty",
                                reason="Open a training dungeon detail page or its earned claim screen first.")
        task._run_training = Mock(return_value=(report, None))
        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=lambda: self.fake_estate(task)), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            self.assertTrue(task.run())
        saved = self.saved_report()
        self.assertEqual([m["module"] for m in saved["modules"]], ["city_estate"])
        self.assertIn("Open a training dungeon detail page", saved["message"])

    def test_read_only_does_not_call_training_and_explains_skip(self):
        task = self.make_task()
        task.config["Read Only (No Claim)"] = True
        task._run_training = Mock()
        with patch.object(AutoDailyTask.__mro__[1], "run",
                          side_effect=lambda: self.fake_estate(task)), \
                patch("src.tasks.AutoDailyTask.record_event"), \
                patch("src.tasks.AutoDailyTask.record_diagnostic"):
            self.assertTrue(task.run())
        task._run_training.assert_not_called()
        self.assertIn("Read Only (No Claim) is on", self.saved_report()["message"])

    def test_training_configuration_is_validated(self):
        task = self.make_task()
        for key, good, bad in (
            ("Run Auto Training", True, "yes"),
            ("Training Mode", "Fixed Number of Runs", "one"),
            ("Training Claim Multiplier", "2x", "3x"),
            (TRAINING_DUNGEON_CATEGORY, SUPPORTED_CATEGORIES[0], "永恒与瞬息"),
            (SUPPORTED_CATEGORIES[0], dungeons_in(SUPPORTED_CATEGORIES[0])[0], "告别与焚毁"),
            ("Training Runs", 3, 0),
            ("Training Combat Timeout (s)", 300.0, 29),
        ):
            self.assertIsNone(task.validate_config(key, good))
            self.assertIsNotNone(task.validate_config(key, bad))
        self.assertEqual(task.validate_config("Training Mode", "Fixed Number of Runs"), None)
        self.assertEqual(task.validate_config(TRAINING_DUNGEON_CATEGORY, NOT_SELECTED), None)
        self.assertEqual(task.config_type[TRAINING_DUNGEON_CATEGORY]["options"],
                         [NOT_SELECTED, *SUPPORTED_CATEGORIES])
        self.assertEqual(task.config_type[TRAINING_DUNGEON_CATEGORY]["sub_configs"],
                         {group: [group] for group in SUPPORTED_CATEGORIES})
        self.assertNotIn("重案回顾", task.config_type[TRAINING_DUNGEON_CATEGORY]["options"])
        self.assertNotIn("Training Dungeon", task.default_config)
        for group in SUPPORTED_CATEGORIES:
            self.assertEqual(task.config_type[group]["options"], [CHOOSE, *dungeons_in(group)])
            self.assertEqual(task.default_config[group], CHOOSE)
            self.assertEqual(task.validate_config(group, CHOOSE), None)
        self.assertEqual(task.default_config[TRAINING_DUNGEON_CATEGORY], NOT_SELECTED)
        self.assertEqual(
            {name for group in SUPPORTED_CATEGORIES for name in dungeons_in(group)},
            set(TRAINING_DUNGEON_OPTIONS))
        self.assertNotIn("Current Game Selection", TRAINING_DUNGEON_OPTIONS)
        self.assertNotIn("Current Game Selection",
                         task.config_type[TRAINING_DUNGEON_CATEGORY]["options"])

    def test_configured_training_dungeon_is_passed_to_the_runner(self):
        task = self.make_task()
        category = SUPPORTED_CATEGORIES[1]
        dungeon = dungeons_in(category)[0]
        task.config[TRAINING_DUNGEON_CATEGORY] = category
        task.config[category] = dungeon
        training = Mock()
        training.run.return_value = TrainingReport(outcome="failed", mode="until_empty",
                                                   dungeon=dungeon)
        with patch("src.tasks.AutoDailyTask.TrainingRunner", return_value=training) as factory, \
                patch("src.tasks.AutoDailyTask.TaskRewardsSession"):
            task._run_training()
        self.assertEqual(factory.call_args.kwargs["dungeon"], dungeon)

    def test_not_selected_refuses_without_constructing_a_runner(self):
        task = self.make_task()
        self.assertEqual(task.config[TRAINING_DUNGEON_CATEGORY], NOT_SELECTED)
        with patch("src.tasks.AutoDailyTask.TrainingRunner") as factory, \
                patch("src.tasks.AutoDailyTask.TaskRewardsSession"):
            report, result = task._run_training()
        factory.assert_not_called()
        self.assertIsNone(result)
        self.assertEqual(report.outcome, "not_applicable")
        self.assertEqual(report.dungeon, "")
        self.assertIn("Choose a training dungeon category", report.reason)
        self.assertNotIn("Dungeon:", training_report_text(report))

    def test_english_gauntlet_runs_in_the_training_step_only(self):
        from src.daily_rewards import RewardsReport
        for switched_on in (True, False):
            task = self.make_task()
            task.config.update({"Run Auto Training": switched_on, "Run City Estate Income": False,
                                "Claim Roam Rewards": True, "Claim Pass Rewards": False,
                                "Claim Stage Plan Rewards": False, "Daily Plan Version": 2,
                                "Vitality Destination": "Combat Training"})
            made = []

            def build(*_args, **kwargs):
                runner = Mock()
                runner.run.return_value = RewardsReport(
                    outcome="completed", returned_home=True,
                    sections={name: "claimed" for name in kwargs["sections"]})
                made.append((tuple(kwargs["sections"]), runner))
                return runner
            with patch("src.tasks.AutoDailyTask.DailyRewardsRunner", side_effect=build), \
                    patch("src.tasks.AutoDailyTask.TrainingRunner") as chinese, \
                    patch("src.tasks.AutoDailyTask.write_report") as written, \
                    patch("src.tasks.AutoDailyTask.record_event"), \
                    patch("src.tasks.AutoDailyTask.record_diagnostic"):
                self.assertTrue(task.run())
            chinese.assert_not_called()
            targets = [runner.vitality_target for _, runner in made]
            modules = [m["module"] for m in written.call_args.args[0]["modules"]]
            if switched_on:
                self.assertEqual(targets, ["Combat Training", "Off"])
                self.assertEqual(modules, ["auto_training", "daily_rewards"])
                self.assertIn("Auto Training · Combat Training: completed",
                              written.call_args.args[0]["message"])
            else:
                self.assertEqual(targets, ["Off"])

    def test_incomplete_or_mismatched_selection_refuses_without_constructing_a_runner(self):
        category = SUPPORTED_CATEGORIES[0]
        other_category = SUPPORTED_CATEGORIES[1]
        for overrides in (
            {TRAINING_DUNGEON_CATEGORY: NOT_SELECTED},
            {TRAINING_DUNGEON_CATEGORY: category},
            {TRAINING_DUNGEON_CATEGORY: category,
             category: dungeons_in(other_category)[0]},
            {TRAINING_DUNGEON_CATEGORY: "不存在的分类"},
        ):
            task = self.make_task()
            task.config.update(overrides)
            with patch("src.tasks.AutoDailyTask.TrainingRunner") as factory, \
                    patch("src.tasks.AutoDailyTask.TaskRewardsSession"):
                report, result = task._run_training()
            factory.assert_not_called()
            self.assertIsNone(result)
            self.assertEqual(report.outcome, "not_applicable")
            self.assertIn("Choose a training dungeon category", report.reason)
            self.assertNotIn("Dungeon:", training_report_text(report))


class TestAutoTrainingTask(unittest.TestCase):
    def test_standalone_is_visible_in_manual_task_list(self):
        from types import SimpleNamespace
        from ok.ui.qt.tasks.tasks_page import visible_tasks

        training = AutoTrainingTask(Mock(), None)
        daily = AutoDailyTask(Mock(), None)
        daily._enabled = True  # executor enables a task before run()
        other = SimpleNamespace(visible=True)
        executor = SimpleNamespace(onetime_tasks=[daily, training, other], trigger_tasks=[])

        self.assertTrue(training.visible)
        self.assertFalse(daily.visible)
        self.assertEqual(visible_tasks(executor), ([training, other], []))

    def test_standalone_exposes_only_training_configuration_and_no_estate(self):
        task = AutoTrainingTask(Mock(), None)
        self.assertEqual(task.name, "Auto Training")
        self.assertEqual(set(task.default_config), {
            TRAINING_DUNGEON_CATEGORY, *SUPPORTED_CATEGORIES, "Training Mode", "Training Runs",
            "Training Claim Multiplier", "Training Combat Timeout (s)",
        })
        self.assertIn("Fixed Number of Runs", task.config_type["Training Mode"]["options"])
        self.assertIn("Auto", task.config_type["Training Claim Multiplier"]["options"])
        self.assertEqual(task.config_type[TRAINING_DUNGEON_CATEGORY]["sub_configs"],
                         {group: [group] for group in SUPPORTED_CATEGORIES})
        first_category = SUPPORTED_CATEGORIES[0]
        other_category = SUPPORTED_CATEGORIES[1]
        self.assertEqual(task.config_type[first_category]["options"],
                         [CHOOSE, *dungeons_in(first_category)])
        self.assertIn(dungeons_in(first_category)[0],
                      task.config_type[first_category]["options"])
        self.assertNotIn(dungeons_in(other_category)[0],
                         task.config_type[first_category]["options"])
        every_option = [option
                        for info in task.config_type.values()
                        for option in info.get("options", ())]
        self.assertNotIn("告别与焚毁", every_option)
        self.assertNotIn("永恒与瞬息", every_option)
        self.assertNotIn("Current Game Selection", every_option)
        self.assertIn(NOT_SELECTED, task.config_type[TRAINING_DUNGEON_CATEGORY]["options"])
        self.assertEqual(task.default_config[TRAINING_DUNGEON_CATEGORY], NOT_SELECTED)
        self.assertNotIn("重案回顾", task.config_type[TRAINING_DUNGEON_CATEGORY]["options"])
        self.assertTrue(task._reports_dir().as_posix().endswith("reports/training"))
        self.assertNotIn("Run Auto Training", task.default_config)
        daily = AutoDailyTask(Mock(), None)
        daily._enabled = True  # executor enables a task before run()
        for key in (TRAINING_DUNGEON_CATEGORY, *SUPPORTED_CATEGORIES):
            self.assertTrue(daily.config_type[key]["hidden"])
            standalone_schema = {
                field: value for field, value in task.config_type[key].items()
                if field != "hidden"
            }
            daily_schema = {
                field: value for field, value in daily.config_type[key].items()
                if field != "hidden"
            }
            self.assertEqual(standalone_schema, daily_schema)

    def test_standalone_runs_the_english_gauntlet_outside_the_chinese_interface(self):
        from src.daily_rewards import RewardsReport
        from src.daily_rewards_reader import VITALITY_TARGETS
        seen = set()
        for category in SUPPORTED_CATEGORIES:
            for dungeon in dungeons_in(category):
                task = AutoTrainingTask(Mock(), None)
                task.config = dict(task.default_config)
                task.config.update({TRAINING_DUNGEON_CATEGORY: category, category: dungeon,
                                    "Training Mode": "Fixed Number of Runs", "Training Runs": 2,
                                    "Training Claim Multiplier": "1x"})
                runner = Mock()
                runner.run.return_value = RewardsReport(
                    outcome="completed", returned_home=True, sections={"roam": "training_complete"})
                with patch("src.tasks.AutoTrainingTask.uses_simplified_chinese_ui",
                           return_value=False), \
                        patch("src.tasks.AutoDailyTask.DailyRewardsRunner", return_value=runner), \
                        patch("src.tasks.AutoDailyTask.TrainingRunner") as chinese:
                    _, result = task._run_training()
                chinese.assert_not_called()
                self.assertTrue(result.success)
                self.assertEqual(result.module, "auto_training")
                self.assertEqual((runner.vitality_mode, runner.vitality_runs), ("x1", 2))
                seen.add(runner.vitality_target)
        self.assertEqual(seen, set(VITALITY_TARGETS))

    def test_standalone_success_has_its_own_report_and_never_calls_estate(self):
        task = AutoTrainingTask(Mock(), None)
        task.config = dict(task.default_config)
        task.info_set = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.sleep = Mock()
        with TemporaryDirectory() as tmp:
            task._reports_dir = lambda: Path(tmp)
            task._runtime_guard_check = Mock()
            report = TrainingReport(outcome="completed", returned_home=True,
                                    claim_confirmed=True, mode="until_empty",
                                    confirmed_runs=3, confirmed_points=90)
            task._run_training = Mock(return_value=(
                report, ModuleResult(module="auto_training", status="completed", success=True,
                                     outcome="completed", returned_home=True, report="ok"),
            ))
            with patch.object(AutoDailyTask.__mro__[1], "run") as estate, \
                    patch("src.tasks.AutoDailyTask.record_event"), \
                    patch("src.tasks.AutoDailyTask.record_diagnostic"):
                self.assertTrue(task.run())
            estate.assert_not_called()
            files = list(Path(tmp).glob("*.json"))
            self.assertEqual(len(files), 1)
            saved = json.loads(files[0].read_text(encoding="utf-8"))
            self.assertEqual(saved["task"], "AutoTrainingTask")
            self.assertEqual(saved["modules"][0]["module"], "auto_training")

    def test_standalone_wrong_page_is_not_success_and_has_clear_report(self):
        task = AutoTrainingTask(Mock(), None)
        task.config = dict(task.default_config)
        task.info_set = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.sleep = Mock()
        with TemporaryDirectory() as tmp:
            task._reports_dir = lambda: Path(tmp)
            task._runtime_guard_check = Mock()
            report = TrainingReport(outcome="not_applicable", reason="Open a training detail page first.")
            task._run_training = Mock(return_value=(report, None))
            with patch("src.tasks.AutoDailyTask.record_event"), \
                    patch("src.tasks.AutoDailyTask.record_diagnostic"):
                self.assertFalse(task.run())
            saved = json.loads(next(Path(tmp).glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "failed")
            self.assertEqual(saved["modules"][0]["outcome"], "not_applicable")
            self.assertEqual(saved["task"], "AutoTrainingTask")
            self.assertIn("Open a training detail page first", saved["message"])


if __name__ == "__main__":
    unittest.main()
