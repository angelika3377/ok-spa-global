import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src import bureau_guide as guide
from src.coffee import peak


class BureauTest(unittest.TestCase):
    def test_guide(self):
        self.assertEqual(19, len(guide.gift_guide()))
        person, = guide.gift_guide("alf")
        self.assertIn(person, guide.gift_guide(person["name_zh"]))

    def test_checklist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(guide, "ROOT", Path(tmp)):
            (guide.ROOT / "configs").mkdir()
            game = guide.ROOT / "SilverPalace"
            exe = game / "Binaries/Win64/test.exe"
            (guide.ROOT / "configs/devices.json").write_text(json.dumps({"pc_full_path": str(exe)}))
            self.assertIn("note", guide.exploration_left())
            path = game / "Saved/LocalCache/BureauExploration.txt"
            path.parent.mkdir(parents=True)
            path.write_text("Dayfair Way\tChest\t3\t7\nOther\tChest\t1\t1\nDayfair Way\tBad\t8\t1")
            rows = guide.exploration_left("dayfair")["last_recorded"]
            self.assertEqual([3], [r["left"] for r in rows])

    def test_templates(self):
        peak.load_templates()
        frame = np.zeros((1440,2560,3), np.uint8)
        for key in peak.SEARCH:
            t = peak.T[key]
            x,y,*_ = peak.SEARCH[key]
            frame.fill(0)
            frame[y:y+t.shape[0],x:x+t.shape[1]] = t
            self.assertTrue(peak.seen(frame,key),key)

    def test_reserve(self):
        for free in range(301):
            self.assertLessEqual(peak.chest_count(free,50,12)*2, max(0, free-50))
        self.assertEqual(12, peak.chest_count(300,0,12))

    def test_free_time_reads_above_its_cap_but_chests_do_not(self):
        runner = peak.Peak(Mock(), 10, 1)
        frame = np.zeros((1440, 2560, 3), np.uint8)

        def read(text, box):
            shown = Mock()
            shown.name = text
            runner.s.task.ocr.return_value = [shown]
            return runner.fraction(frame, box)

        self.assertEqual((320, 300), read("320/300", peak.FT_BOX))  # after a refill item
        self.assertEqual((0, 300), read("0/300", peak.FT_BOX))
        self.assertIsNone(read("320/200", peak.FT_BOX))
        self.assertEqual((8, 8), read("8/8", peak.CHEST_BOX))
        self.assertIsNone(read("9/8", peak.CHEST_BOX))
        self.assertIsNone(read("0/0", peak.CHEST_BOX))

    def test_no_repeat(self):
        s = Mock()
        runner = peak.Peak(s, 10, 1)
        runner.fraction = Mock(side_effect=[(18,300),(4,4),(18,300),(4,4)])
        runner.grab = Mock()
        with patch.object(peak,"seen",return_value=(1732,1320)):
            runner.rewards(None)
            with self.assertRaises(RuntimeError):
                runner.rewards(None)
        s.click.assert_called_once()

    def test_uncertain_selector(self):
        s = Mock()
        runner = peak.Peak(s, 10, 1)
        runner.fraction = Mock(side_effect=[(18,300),(4,4),(18,300),None])
        runner.grab = Mock()
        with patch.object(peak,"seen",return_value=(1732,1320)), self.assertRaises(RuntimeError):
            runner.rewards(None)
        s.click.assert_not_called()

    def test_walk_turns_towards_the_counter_without_overshooting(self):
        runner = peak.Peak(Mock(), 0, 1)
        for x, counts in ((1280+300, 1200), (1280-900, -1800)):
            with patch.object(peak, "find_marker", return_value=(x, 400)), \
                    patch.object(peak, "TaskRewardsSession") as session:
                runner.walk(None)
            session.return_value.turn.assert_called_once_with(counts)
        runner.s.key_down.assert_not_called()

    def test_templates_at_1080p_with_larger_text(self):
        """A 1080p game draws softer and about 2.5% larger text; City Affairs was not recognised (18:43)."""
        peak.load_templates()
        for key in peak.SEARCH:
            x, y, r, b = peak.SEARCH[key]
            t = cv2.resize(peak.T[key], None, fx=1.025, fy=1.025)
            frame = np.zeros((1440, 2560, 3), np.uint8)
            y0, x0 = min(y+6, b-t.shape[0]), min(x+6, r-t.shape[1])
            frame[y0:y0+t.shape[0], x0:x0+t.shape[1]] = t
            frame = cv2.resize(cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_AREA), (2560, 1440))
            self.assertTrue(peak.seen(frame, key), key)
            for other in ("ca_title", "rp_title", "map_coffee", "menu_logo", "claim", "start_peak"):
                if other != key:
                    self.assertFalse(peak.seen(frame, other), (key, other))

    def test_order_with_several_bases(self):
        """Milk and ice can be ordered together; only the milk was read and the drink refused (19:08)."""
        peak.load_templates()
        for order in (("liquor", "small", "milk", "ice"), ("woody", "milk", "ice", "hotwater", "vanilla"),
                      ("fruity", "large", "ice", "caramel", "float"), ("fruity",), ("woody", "medium")):
            frame = np.full((1440, 2560, 3), 30, np.uint8)
            for k, name in enumerate(order):
                t = peak.T[name]
                x, y = 268 + 133*k - t.shape[1]//2, 370 - t.shape[0]//2
                frame[y:y+t.shape[0], x:x+t.shape[1]] = t
            self.assertEqual(order, peak.read_order(frame))

    def test_route_is_read_from_text(self):
        city = [("City Affairs", 243, 88), ("Recreational Pursuits", 1280, 539), ("Property", 688, 786)]
        self.assertEqual(("city", (1280, 539)), peak.read_route(city))
        self.assertEqual(("recreation", (250, 1060)), peak.read_route(
            [("City Affairs", 200, 80), ("Recreational Pursuits", 260, 115), ("Coffeehouse", 250, 1060)]))
        self.assertEqual(("menu", (600, 801)), peak.read_route([("City Events", 600, 643), ("City Affairs", 600, 801)]))
        self.assertEqual(("map", None), peak.read_route([("Coffeehouse", 1990, 85)]))
        self.assertIsNone(peak.read_route([("Store", 200, 80), ("Purchase", 2200, 1300)]))

    def test_unrecognised_screen_is_read_and_clicked_on_its_text(self):
        s = Mock()
        s.task.ocr.return_value = [Mock(x=44, y=42, width=186, height=47), Mock(x=882, y=394, width=156, height=20)]
        s.task.ocr.return_value[0].name = "City Affairs"
        s.task.ocr.return_value[1].name = "Recreational Pursuits"
        runner = peak.Peak(s, 0, 1)
        self.assertTrue(runner.read_screen(np.zeros((1440, 2560, 3), np.uint8), 10))
        s.click.assert_called_once_with(960, 404)

    def test_unknown_frame_after_start_does_not_crash(self):
        """The world check used a method that does not exist; a plain Mock session hid it (19:20)."""
        s = Mock()
        s.task = type("Task", (), {"ocr": lambda self, **kw: []})()
        runner = peak.Peak(s, 0, 1)
        frame = np.zeros((1440, 2560, 3), np.uint8)
        self.assertFalse(runner.read_screen(frame, 10))
        runner.grab, runner.fraction = Mock(return_value=frame), Mock(return_value=(238, 300))
        with patch.object(peak, "seen", return_value=(2200, 1253)):
            runner.menu(frame, 100)
        s.click.assert_called_once()
        self.assertTrue(runner.in_run)
        self.assertFalse(runner.read_screen(frame, 200))

    def test_peak_claim_is_followed_by_one_exit(self):
        runner = peak.Peak(Mock(), 0, 1)
        runner.expect_ft, runner.grab = 222, Mock()
        runner.fraction = Mock(side_effect=[(238, 300), (223, 300)])   # the counter is still running down
        with patch.object(peak, "seen", return_value=(940, 1320)):
            runner.after_claim(None)
        runner.s.click.assert_called_once()
        self.assertEqual(0, runner.runs)

    def test_no_click_without_fast_travel(self):
        runner = peak.Peak(Mock(), 0, 1)
        runner.words = Mock(return_value=[("Go", 2150, 1320)])
        with self.assertRaisesRegex(RuntimeError, "Fast Travel"):
            runner.go("map", None, None)
        runner.s.click.assert_not_called()

    def test_unknown_screen_is_saved_once_then_stops(self):
        runner = peak.Peak(Mock(), 0, 1)
        frame = np.zeros((1440, 2560, 3), np.uint8)
        for now in (0, 9, 20):
            runner.unknown(frame, now)
        runner.s.save.assert_called_once()
        with self.assertRaises(RuntimeError):
            runner.unknown(frame, 91)
