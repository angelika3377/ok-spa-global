"""Offline replay only. No game, spending, or device input."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock

import cv2
import numpy as np

from src import gift_plan as plan
from src.daily_gift_reader import GiftReader, Page, Slot, Words, gift, gifts_left, slots
from src.daily_gifts import GiftRunner
from src.daily_plan import DEFAULT_PLAN_ORDER, ORDER_KEY, VERSION_KEY, migrate_plan
from src.gift_plan import Counts


NAME = "阿芙"
PURPLE = "大耳兔牛奶糖"
GOLD = "观赏型液银生物"
WORLD = Page("world")
MENU = Page("menu")
PROFILE = Page("profile", NAME, 2)
OFFICE = Page("office", NAME, button=(754, 424))
TALK = Page("talk", button=(720, 401))
VISITOR = Page("visitor", NAME, 2, button=(995, 375), leave=(970, 475))
BAG = Page("bag", NAME, 2, Counts(3, 12),
           (Slot(73, "gold", True), Slot(137, "purple", True), Slot(200, "blue", False)))
EMPTY = replace(BAG, tiles=())
SEND = (1150, 660)
START = [WORLD, MENU, PROFILE, OFFICE, TALK, VISITOR]


def config(goal=1, allow=None):
    row = plan.default_row(NAME)
    row["goal"] = goal
    if allow is not None:
        row["allow"] = allow
    return {plan.PLAN_KEY: {"rows": [row]},
            plan.SWITCH: True, "Read Only (No Claim)": False}


def selected(bag=BAG, item="蓝色礼物"):
    return replace(bag, kind="selected", button=SEND, item=item,
                   selected_x={GOLD: 73, PURPLE: 137}.get(item, 200))


class Replay:
    """Keep showing the same page until one input is dispatched."""
    def __init__(self, pages):
        self.actions = []
        self.pages = pages
        self.time = 0
        self.image = np.zeros((720, 1280, 3), np.uint8)
        self.runner = GiftRunner(self, self, clock=lambda: self.time, poll=.5)

    def capture(self):
        return self.image

    def read(self, frame):
        return self.pages[min(len(self.actions), len(self.pages) - 1)]

    def world(self, frame):
        return self.read(frame) == WORLD

    def stopped(self):
        return False

    def foreground(self):
        return True

    def log(self, message):
        pass

    def press(self, key):
        self.actions.append(key)

    def click(self, x, y):
        self.actions.append((x, y))

    def scroll(self, x, y, count):
        self.actions.append(("wheel", count))

    def save_frame(self, name):
        self.saved = name

    def sleep(self, seconds):
        self.time += seconds


class TestDailyGifts(TestCase):
    def test_upgrade_and_defaults(self):
        order = [step for step in reversed(DEFAULT_PLAN_ORDER) if step != "gifts"]
        saved = {VERSION_KEY: 2, ORDER_KEY: order}
        migrate_plan(saved)
        self.assertEqual(saved[ORDER_KEY], [*order, "gifts"])
        self.assertNotIn(GOLD, plan.default_row(NAME)["allow"])
        self.assertTrue(plan.invalid(config(4)[plan.PLAN_KEY]))
        self.assertTrue(plan.invalid(config(allow=["永生花束"])[plan.PLAN_KEY]))

    def test_no_input_without_authorization(self):
        for patch in ({"Read Only (No Claim)": True}, {plan.SWITCH: False},
                      {plan.PLAN_KEY: plan.defaults()}, {plan.PLAN_KEY: {}}):
            replay = Replay([WORLD])
            self.assertFalse(replay.runner.run({**config(), **patch}).success)
            self.assertFalse(replay.actions)

    def test_priority_office_and_receipt(self):
        replay = Replay([*START, BAG, selected(), replace(BAG, counts=Counts(2, 11)), VISITOR, WORLD])
        result = replay.runner.run(config(allow=[GOLD, PURPLE, "blue"]))
        self.assertTrue(result.success, result.report)
        self.assertEqual(replay.actions[1:], [(757, 382), (547, 192), OFFICE.button, TALK.button,
                                              (995, 375), (200, 594), SEND, (1231, 41), (970, 475)])
        self.assertFalse(replay.runner.unconfirmed)

    def test_seek_both_directions_skip_level_ten(self):
        other = replace(PROFILE, name="法索")
        replay = Replay([WORLD, MENU, other, other, replace(PROFILE, level=10), WORLD])
        result = replay.runner.run(config())
        self.assertTrue(result.success, result.report)
        self.assertEqual(replay.actions[2:4], ["e", "q"])
        self.assertNotIn((547, 192), replay.actions)

    def test_starts_from_an_open_menu_or_profile(self):
        done = [BAG, selected(), replace(BAG, counts=Counts(2, 11)), VISITOR, WORLD]
        for before in ([MENU], [PROFILE, MENU], [PROFILE, WORLD, MENU]):
            replay = Replay([*before, *START[2:], *done])
            result = replay.runner.run(config(allow=["blue"]))
            self.assertTrue(result.success, result.report)
            self.assertEqual(replay.actions[:len(before)], ["esc"] * (len(before) - 1) + [(757, 382)])

    def test_mismatch_never_confirms(self):
        for page in (OFFICE, VISITOR, BAG):
            pages = [*START, BAG]
            index = pages.index(page)
            pages[index] = replace(page, name="法索")
            replay = Replay(pages)
            self.assertFalse(replay.runner.run(config()).success)
            self.assertEqual(len(replay.actions), index)

    def test_shared_zero_stops_before_next_recipient(self):
        cfg = config()
        cfg[plan.PLAN_KEY]["rows"].append(plan.default_row("法索"))
        replay = Replay([*START, replace(EMPTY, counts=Counts(3, 0)), WORLD])
        result = replay.runner.run(cfg)
        self.assertTrue(result.success, result.report)
        self.assertEqual(replay.actions.count((757, 382)), 1)

    def test_no_prompt_partial_day_and_shared_limits(self):
        for counts in (Counts(2, 11), Counts(3, 0), Counts(0, 3)):
            replay = Replay([WORLD, MENU, PROFILE, TALK, VISITOR, replace(BAG, counts=counts),
                             VISITOR, WORLD])
            result = replay.runner.run(config())
            self.assertTrue(result.success, result.report)
            self.assertNotIn(SEND, replay.actions)

    def test_three_two_one_zero_closes_once_after_animation(self):
        pages = [*START]
        for left in range(3, 0, -1):
            bag = replace(BAG, counts=Counts(left, 9 + left))
            pages.extend([bag, selected(bag)])
        pages.extend([replace(EMPTY, counts=Counts(0, 9)), VISITOR, WORLD])
        replay = Replay(pages)
        normal_read = replay.read

        def animated(frame):
            if replay.actions and replay.actions[-1] == SEND and replay.time < 9:
                return None
            return normal_read(frame)

        replay.read = animated
        result = replay.runner.run(config(3))
        self.assertTrue(result.success, result.report)
        self.assertEqual(replay.actions.count(SEND), 3)
        self.assertEqual(replay.actions.count((1231, 41)), 1)
        self.assertEqual(replay.actions[-2:], [(1231, 41), (970, 475)])

    def test_enter_at_zero_closes_without_selecting(self):
        replay = Replay([*START, replace(EMPTY, counts=Counts(0, 9)), WORLD])
        result = replay.runner.run(config(3))
        self.assertTrue(result.success, result.report)
        self.assertEqual(replay.actions[-1], (1231, 41))
        self.assertNotIn(SEND, replay.actions)

    def test_unconfirmed_is_not_retried_or_reopened(self):
        for receipt in (BAG, replace(BAG, counts=Counts(2, 12)), replace(BAG, counts=Counts(3, 11)),
                        replace(BAG, name="法索", counts=Counts(2, 11))):
            replay = Replay([*START, BAG, selected(), receipt])
            result = replay.runner.run(config(3))
            self.assertEqual(result.status, "blocked")
            self.assertTrue(replay.runner.unconfirmed)
            self.assertEqual(replay.saved, "gifts")
            self.assertEqual(replay.actions.count(SEND), 1)

    def test_unapproved_gold_or_missing_heart_skips(self):
        bag = replace(BAG, tiles=(Slot(73, "gold", True), Slot(137, "purple", False)))
        replay = Replay([*START, bag, VISITOR, WORLD])
        self.assertTrue(replay.runner.run(config()).success)
        self.assertNotIn((73, 594), replay.actions)
        self.assertNotIn((137, 594), replay.actions)

    def test_english_prompt_selects_talk_before_f(self):
        interact = Page("talk", button=(719, 400), selected="interact")
        talk = replace(interact, selected="talk")
        visitor = replace(VISITOR, button=(988, 399), leave=(977, 448))
        gift = [visitor, BAG, selected(), replace(BAG, counts=Counts(2, 11)), visitor, WORLD]
        replay = Replay([WORLD, MENU, PROFILE, OFFICE, interact, talk, *gift])
        self.assertTrue(replay.runner.run(config()).success)
        self.assertEqual(replay.actions[4:7], [("wheel", -1), "f", (988, 399)])
        self.assertEqual(replay.actions[-1], (977, 448))
        # The wheel did not move the highlight: F would start Interact.
        replay = Replay([WORLD, MENU, PROFILE, OFFICE, interact])
        self.assertFalse(replay.runner.run(config()).success)
        self.assertNotIn("f", replay.actions)

    def test_gold_requires_named_permission(self):
        replay = Replay([*START, BAG, selected(item=GOLD), replace(BAG, counts=Counts(2, 11)), VISITOR, WORLD])
        self.assertTrue(replay.runner.run(config(allow=[GOLD])).success)
        self.assertIn((73, 594), replay.actions)
        self.assertEqual(replay.actions.count(SEND), 1)

    def test_changed_selection_or_quality_blocks(self):
        for page in (selected(item=GOLD), replace(selected(), name="法索"),
                     replace(selected(), counts=Counts(2, 11)), selected(EMPTY)):
            replay = Replay([*START, BAG, page])
            self.assertFalse(replay.runner.run(config()).success)
            self.assertNotIn(SEND, replay.actions)


class TestGiftReader(TestCase):
    def test_color_and_dimmed_tiles(self):
        hsv = np.zeros((720, 1280, 3), np.uint8)
        for x, hue, light in ((73, 22, 248), (137, 132, 246), (200, 110, 245), (263, 22, 82)):
            hsv[618:620, x-20:x+20] = (hue, 120, light)
        hsv[575:587, 121:134] = (0, 144, 255)
        self.assertEqual(slots(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)),
                         (Slot(73, "gold", False), Slot(137, "purple", True), Slot(200, "blue", False)))

    def test_ambiguous_counts_block(self):
        image = np.zeros((720, 1280, 3), np.uint8)
        image[25:57, 1215:1247:6] = (105, 175, 205)
        base = [("今日可赠送:12", 1192, 536), ("请选择要赠送的礼物", 1179, 663)]
        for counter in ("3/3(+0)", "3/3(+1)", "4/3", "3/8"):
            page = GiftReader(templates=Mock())._bag(image, Words(base + [(counter, 1203, 507)]), NAME, 2)
            self.assertEqual(page == EMPTY, counter == "3/3(+0)")

    def test_temporary_bonus_is_not_an_ordinary_gift(self):
        for row, left in (("3/3", 3), ("3/3(+0)", 3), ("3/3(+1)", 2), ("3/3（+1）", 2), ("2/3 (+1)", 1),
                          ("1/3(+1)", 0), ("0/3", 0)):
            self.assertEqual(gifts_left(row), left, row)
        for row in (None, "", "0/3(+1)", "1/3(+2)", "4/3(+1)", "1/3(+", "1/3()", "1/3(+D)", "1/30"):
            self.assertIsNone(gifts_left(row), row)

    def test_selected_stack_must_be_single_and_unambiguous(self):
        reader = GiftReader(templates=Mock())
        frame = np.zeros((720, 1280, 3), np.uint8)
        frame[25:57, 1215:1247:6] = (105, 175, 205)
        frame[618:620, 53:93] = (75, 190, 250)
        frame[567:588, 83:102] = 255
        words = Words([("今日可赠送:12", 1192, 536), ("3/3(+0)", 1203, 507),
                       ("赠送", 1168, 658), ("清空选择", 991, 658), ("永生花束", 158, 446)])
        for count in ("2/10", "1/0", "1/10"):
            reader.words = Mock(return_value=[(count, 73, 609)])
            page = reader._bag(frame, words, NAME, 2)
            if count == "1/10":
                self.assertEqual((page.item, page.selected_x), ("永生花束", 73))
            else:
                self.assertIsNone(page)
        frame[25:57, 1215:1247] = 0
        self.assertIsNone(reader._bag(frame, words, NAME, 2))

    def test_prompt_is_specific(self):
        reader = GiftReader(templates=Mock())
        for prompt in ("是否返回事务所,向阿芙赠送礼物?", "是否返回事务所?", "确认购买?"):
            reader.words = Mock(return_value=[("提示", 640, 276), (prompt, 635, 352),
                                               ("确认", 754, 424), ("取消", 524, 425)])
            self.assertEqual(reader.read(None), OFFICE if NAME in prompt else None)


class TestEnglishGiftReader(TestCase):
    """Texts and places as OCR read them on the English client."""

    def read(self, words, zoom=()):
        reader = GiftReader(templates=Mock())
        reader.words = Mock(side_effect=lambda frame, x, y, right, bottom, **_: (
            words if (x, y) == (0, 0) else
            [w for w in zoom if x <= w[1] <= right and y <= w[2] <= bottom]))
        frame = np.zeros((720, 1280, 3), np.uint8)
        frame[25:57, 1215:1247:6] = (105, 175, 205)
        frame[618:620, 53:93] = (240, 150, 170)
        frame[575:587, 57:70] = (70, 70, 230)
        self.frame = frame
        return reader.read(frame)

    TRUST = [("TrustLevel", 1190, 110), ("1", 1193, 152)]
    BAG = [("GiveGift", 102, 45), ("Lorin", 1028, 155), ("Today,Lorincanaccept", 1186, 480),
           ("3/3(+0)", 1204, 505), ("Youcangive12giftstoday", 1166, 536)]

    def test_names_cover_the_catalogue(self):
        self.assertEqual(set(plan.PARTNERS_EN), set(plan.PARTNERS))
        self.assertEqual(set(plan.ITEMS_EN), set(plan.CATALOG))
        self.assertEqual(gift("Pocket Silverium Calliper"), "袖珍液银卡尺")
        self.assertEqual(gift("Scientific Frontiers: The"), "科学尖端(合订本)")
        self.assertIsNone(gift("Sil"))

    def test_office_hint(self):
        hint = [("Hint", 640, 276), ("Cancel", 526, 426), ("Confirm", 754, 426),
                ("Lorinhasnotbeeninvitedyet.GototheDetective'sOffice", 638, 342)]
        question = ("entranceandgiveagifttoLorin?", 640, 360)
        self.assertEqual(self.read([*hint, question]), Page("office", "劳伦", button=(754, 426)))
        self.assertIsNone(self.read(hint))
        self.assertIsNone(self.read([*hint, ("BuyagiftforLorin?", 640, 360)]))
        self.assertIsNone(self.read([*hint, ("entranceandgiveagifttoAlf?", 640, 360)]))

    def test_menu_profile_prompt_and_visitor(self):
        self.assertEqual(self.read([("Acquaintances", 757, 400), ("ArgentPort", 978, 400)]), MENU)
        profile = [("Profile", 88, 33), ("Alf", 84, 51), ("Alf", 214, 216), ("Gift", 562, 162)]
        zoom = [("TrustLevel", 455, 182), ("-1", 455, 235)]
        self.assertEqual(self.read(profile, zoom), Page("profile", NAME, 1))
        # The flower behind the Gift label turns, so OCR loses that label most of the time.
        for label in ([], [("GAfi", 562, 161)]):
            self.assertEqual(self.read([*profile[:3], *label], zoom), Page("profile", NAME, 1))
        prompt = [("Interact", 724, 349), ("Talk", 717, 399)]
        for y, choice in ((350, "interact"), (400, "talk")):
            self.assertEqual(self.read(prompt, [("F", 629, y)]).selected, choice)
        self.assertIsNone(self.read(prompt))
        visitor = [("Lorin", 1026, 154), ("GiveGift", 988, 399), ("Leave", 977, 448)]
        self.assertEqual(self.read(visitor, self.TRUST),
                         Page("visitor", "劳伦", 1, button=(988, 399), leave=(977, 448)))

    def test_bag_and_selected_gift(self):
        page = self.read(self.BAG, self.TRUST)
        self.assertEqual((page.kind, page.name, page.counts, page.tiles),
                         ("bag", "劳伦", Counts(3, 12), (Slot(73, "purple", True),)))
        for row, left in (("3/3(+1)", 2), ("1/3(+1)", 0)):
            bonus = [w if w[1] != 1204 else (row, 1204, 505) for w in self.BAG]
            self.assertEqual(self.read(bonus, self.TRUST).counts, Counts(left, 12))
        wrong = [w if w[1] != 1186 else ("Today,Alfcanaccept", 1186, 480) for w in self.BAG]
        self.assertIsNone(self.read(wrong, self.TRUST))
        # Selection buttons without the minus badge on a tile are not trusted.
        chosen = [*self.BAG, ("AutomatonCatDoll", 184, 445), ("ClearSelection", 990, 656), ("Gift", 1168, 658)]
        self.assertIsNone(self.read(chosen, self.TRUST))
        reader = GiftReader(templates=Mock())
        self.frame[567:588, 83:102] = 255
        zoom = [*self.TRUST, ("1/1", 88, 608)]
        reader.words = Mock(side_effect=lambda frame, x, y, right, bottom, **_: (
            chosen if (x, y) == (0, 0) else
            [w for w in zoom if x <= w[1] <= right and y <= w[2] <= bottom]))
        page = reader.read(self.frame)
        self.assertEqual((page.kind, page.item, page.button), ("selected", "自律机械猫咪玩偶", (1168, 658)))
