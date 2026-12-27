import unittest

import numpy as np
from ok import Box

from src.estate_reader import (button_point, client, milestone_layout_unknown,
                               numbers)


def box(x, y, name, width=40, height=20):
    return Box(x, y, width, height, 0.95, name)


class TestEstateReaderHelpers(unittest.TestCase):
    def test_isolated_timer_and_unreadable_label(self):
        from unittest.mock import Mock
        from src.estate_reader import EstateReader, ESTATE, INCOME
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[45:80, 110:225] = frame[142:160, 190:210] = 255
        for digits, expected in [("00:59", 59), ("00:99", None)]:
            reader = EstateReader(Mock())
            reader._scan = Mock(side_effect=[
                [box(110, 50, "CityProperty"), box(180, 140, "88"), box(390, 140, "8")],
                [], [box(370, 100, digits)],
                [box(80, 254, "Milestone"), box(85, 365, "PossibleRewards:")],
                [box(910, 140, "PlanningStage")], [], []])
            result = reader.read(frame)
            self.assertEqual((result.view.page, result.view.cooldown), (ESTATE, expected))
            self.assertIsNone(result.buttons.get(INCOME))
            if expected is None:
                self.assertEqual(result.reason, "claim_labels_unreadable")

    def test_bright_cooldown_retry_without_visible_rate_never_claims(self):
        from unittest.mock import Mock
        from src.estate_reader import EstateReader, ESTATE, INCOME
        reader = EstateReader(Mock())
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[45:80, 110:225] = 255
        frame[142:160, 190:210] = 255
        frame[170:182, 270:420] = 255
        panel = [box(110, 50, "CityProperty"), box(180, 140, "88"), box(390, 140, "8")]
        reader._scan = Mock(side_effect=[panel, [box(227, 100, "Claimrevenuein00:55", 180)],
                            [box(80, 254, "Milestone"), box(85, 365, "PossibleRewards:")],
                            [box(910, 140, "PlanningStage")], [], []])
        result = reader.read(frame)
        self.assertEqual((result.view.page, result.view.cooldown), (ESTATE, 55))
        self.assertIsNone(result.buttons[INCOME])
        reader._scan = Mock(return_value=panel + [box(310, 104, "Available", 95)])
        self.assertEqual(reader.read(frame).reason, "panel_animating")

    def test_english_revenue_countdown_with_new_income(self):
        from unittest.mock import Mock
        from src.estate_reader import EstateReader, ESTATE, INCOME
        reader = EstateReader(Mock())
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[45:80, 110:225] = 255
        frame[142:160, 190:210] = 255
        panel = [box(110, 50, "CityProperty"), box(230, 100, "Claimrevenuein"),
                 box(365, 100, "03:56"), box(180, 140, "22"), box(390, 140, "2"),
                 box(55, 184, "+22/m"), box(350, 184, "+2/m")]
        reader._scan = Mock(side_effect=[panel, [box(80, 254, "Milestone"),
                            box(85, 365, "PossibleRewards:")],
                            [box(910, 140, "PlanningStage")], [], []])
        result = reader.read(frame)
        self.assertEqual(result.view.page, ESTATE)
        self.assertEqual(result.view.cooldown, 236)
        self.assertFalse(result.view.available)
        self.assertIsNone(result.buttons[INCOME])

    def test_available_must_be_unique_and_in_bounds(self):
        from src.estate_reader import english_income_point
        label = box(310, 104, "Available", 95, 18)
        self.assertEqual(english_income_point([label]), (358, 113))
        for words in ([], [label, label], [box(40, 100, "Available")],
                      [box(340, 100, "Unavailable")]):
            self.assertIsNone(english_income_point(words))

    def test_english_property_requires_city_heading_and_unique_tile(self):
        from unittest.mock import Mock
        from src.estate_reader import EstateReader, CITY
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        heading = [box(110, 56, "City"), box(160, 56, "Affairs")]
        tile = [box(480, 580, "Property", 76)]
        for panel, buttons, expected in [
                (heading, tile, True), ([], tile, False), (heading, tile * 2, False),
                (heading, [box(1380, 580, "Property")], False)]:
            reader = EstateReader(Mock())
            reader._scan = Mock(side_effect=[panel, buttons] + [[]] * 6)
            result = reader.read(frame)
            self.assertEqual(result.view.page == CITY, expected)
            self.assertEqual(result.buttons, {"地产": (518, 590)} if expected else {})

    def test_english_property_zoom_retry(self):
        from unittest.mock import Mock
        from src.estate_reader import EstateReader, CITY
        task = Mock()
        task.ocr.side_effect = [[], [], [box(120, 63, "City Affairs", 240, 40)],
                                [box(320, 68, "Property", 310, 80)]]
        result = EstateReader(task).read(np.zeros((720, 1280, 3), dtype=np.uint8))
        self.assertEqual(result.view.page, CITY)
        self.assertEqual(result.buttons, {"地产": (518, 590)})

    def test_english_menu_requires_target_and_neighbors(self):
        from src.estate_reader import english_city_point
        neighbors = [box(428, 472, "City Events"), box(650, 472, "Characters"),
                     box(539, 589, "Inventory")]
        self.assertEqual(english_city_point(neighbors[:2] + [
            box(396, 589, "City"), box(449, 589, "Affairs.")]), (448, 596))
        self.assertEqual(english_city_point(neighbors + [box(428, 589, "CityAffalrs")]),
                         (448, 596))
        self.assertIsNone(english_city_point(neighbors + [box(428, 589, "Property")]))
        self.assertIsNone(english_city_point(neighbors[:1] + [box(428, 589, "CityAffairs")]))

    def test_assist_dot_requires_full_text_even_after_zoom(self):
        from unittest.mock import Mock
        from src.estate_reader import ASSIST, EstateReader
        img = np.zeros((1080, 1920, 3), dtype=np.uint8)
        img[130:140, 1860:1870, 2] = 250
        reader = EstateReader(Mock())
        rows = [box(1574, 138, "Assistancecomplete.", 196, 25),
                box(1574, 162, "Youmayclaim", 140, 25), box(1572, 188, "rewards.", 82, 24)]
        reader._scan = Mock(side_effect=[rows[:2], rows, [], rows[:2]])
        self.assertEqual(reader._assist_button(img), {ASSIST: (1838, 170)})
        self.assertEqual(reader._assist_button(img), {})

    def test_assist_prompt_needs_the_whole_message(self):
        from src.estate_reader import assist_prompt_point
        rows = [box(1574, 138, "Assistancecomplete.", 196, 25), box(1574, 162, "Youmayclaim", 140, 25),
                box(1572, 188, "rewards.", 82, 24)]
        self.assertEqual(assist_prompt_point(rows), (1838, 170))
        self.assertEqual(assist_prompt_point(rows[::-1]), (1838, 170))
        self.assertEqual(assist_prompt_point([box(1571, 155, "协助完成，可领取奖励", 200, 26)]),
                         (1838, 170))
        for words in ([], rows[:2], rows + rows[:1], [box(1571, 155, "协助完成", 90, 26)]):
            self.assertIsNone(assist_prompt_point(words))

    def test_assist_report_needs_its_title_and_one_quick_assist_button(self):
        from unittest.mock import Mock
        from src.estate_reader import EstateReader, ONE_KEY, REPORT, UNKNOWN
        title, close = box(846, 226, "AssistanceReport", 228, 38), box(676, 974, "Close", 60, 32)
        quick = box(1158, 976, "QuickAssist", 115, 32)
        for words, page, point in (
                ([title, close, quick], REPORT, (1216, 992)),
                ([title, close], REPORT, None),
                ([title, quick, quick], REPORT, None),
                ([box(846, 226, "协助报告", 228, 38), box(1158, 976, "一键协助", 115, 32)],
                 REPORT, (1216, 992)),
                ([close, quick], UNKNOWN, None)):
            reader = EstateReader(Mock())
            reader._scan = lambda image, x, y, r, b, *a, **k: [
                w for w in words if x <= w.x < r and y <= w.y < b]
            result = reader.read(np.zeros((1080, 1920, 3), dtype=np.uint8))
            self.assertEqual(result.view.page, page)
            self.assertEqual(result.buttons.get(ONE_KEY), point)

    def test_property_page_with_the_thin_english_title_offers_the_assist_prompt(self):
        from unittest.mock import Mock
        from src.estate_reader import ASSIST, ESTATE, EstateReader, INCOME
        words = [box(102, 52, "CityProperty", 137), box(222, 102, "Claimrevenuein02:05", 196),
                 box(170, 139, "141", 50), box(405, 139, "6", 14), box(71, 186, "+53/m", 62),
                 box(363, 188, "+2/m", 58), box(897, 139, "PlanningStage", 120),
                 box(70, 256, "Milestone", 80), box(63, 388, "PossibleRewards:", 150),
                 box(1574, 138, "Assistancecomplete.", 196, 25), box(1574, 162, "Youmayclaim", 140, 25),
                 box(1572, 188, "rewards.", 82, 24)]
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[45:50, 110:121] = 255  # 55 bright pixels, as thin as the live English title
        frame[142:160, 190:210] = 255
        reader = EstateReader(Mock())
        reader._scan = lambda image, x, y, r, b, *a, **k: [
            w for w in words if x <= w.x < r and y <= w.y < b]
        result = reader.read(frame)
        self.assertEqual((result.view.page, result.view.cooldown), (ESTATE, 125))
        self.assertEqual(result.buttons, {INCOME: None, ASSIST: (1838, 170)})

    def test_client_normalizes_16_9_and_refuses_other_aspects(self):
        self.assertEqual(client(np.zeros((720, 1280, 3), dtype=np.uint8)).shape[:2], (1080, 1920))
        self.assertEqual(client(np.zeros((1440, 2560, 3), dtype=np.uint8)).shape[:2], (1080, 1920))
        self.assertIsNone(client(np.zeros((800, 1280, 3), dtype=np.uint8)))
        self.assertIsNone(client(None))

    def test_numbers_require_one_unambiguous_value_in_the_column(self):
        words = [box(100, 150, "33"), box(100, 150, "5")]
        self.assertIsNone(numbers(words, 78, 135, 230, 171))
        self.assertEqual(numbers([box(100, 150, "1,234")], 78, 135, 230, 171), 1234)
        self.assertIsNone(numbers([box(100, 150, "33?")], 78, 135, 230, 171))
        self.assertIsNone(numbers([box(100, 180, "33")], 78, 135, 230, 171))  # wrong row

    def test_button_point_must_be_unique_and_inside_its_region(self):
        target = (317, 96, 428, 129)
        good = box(350, 100, "当前可领取", 60, 16)
        self.assertEqual(button_point([good], "当前可领取", target), (380, 108))
        self.assertIsNone(button_point([good, box(352, 101, "当前可领取", 60, 16)],
                                       "当前可领取", target))
        self.assertIsNone(button_point([box(10, 10, "当前可领取")], "当前可领取", target))
        self.assertIsNone(button_point([good], "当前可领取收益", target))

    def test_mid_rearrange_milestone_panel_is_never_readable(self):
        self.assertTrue(milestone_layout_unknown([box(30, 250, "里程碑")]))
        self.assertFalse(milestone_layout_unknown([box(30, 250, "里程碑"), box(90, 380, "可获得奖励")]))
        self.assertFalse(milestone_layout_unknown([box(30, 250, "里程碑"), box(90, 300, "某一行")]))


if __name__ == "__main__":
    unittest.main()
