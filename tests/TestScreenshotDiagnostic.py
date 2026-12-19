"""Offline tests for the read-only screenshot diagnostic tool."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from src.screenshot_diagnostic import (DEFAULT_MASKS, MASK_PRESETS, diagnose, diagnose_file,
                                       mask_private, masks_from_args, parse_region)
from tests.TestDailyRewards import (blank, got, menu, pass_frame, plan_frame, finished_roam,
                                     world)
from tools.diagnose_screenshot import main


def write_png(path, image):
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    encoded.tofile(str(path))


class TestMasking(unittest.TestCase):
    def test_parse_region_presets_and_custom(self):
        self.assertEqual(parse_region("uid"), ("uid",) + MASK_PRESETS["uid"])
        self.assertEqual(parse_region("0.1, 0.2, 0.4, 0.5"), ("custom", 0.1, 0.2, 0.4, 0.5))
        self.assertEqual(set(MASK_PRESETS), {"uid"})
        for removed in ("chat", "minimap", "topbar"):
            with self.subTest(removed=removed), self.assertRaises(ValueError):
                parse_region(removed)

    def test_parse_region_rejects_bad_specs(self):
        for bad in ("", "everything", "0,0,1", "0.5,0.2,0.3,0.4", "0,0,1.2,1", "a,b,c,d",
                    "-0.1,0,0.5,0.5", "0,0.6,0.5,0.3"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_region(bad)

    def test_masks_from_args_default_is_uid_only_and_disable_wins(self):
        self.assertEqual(masks_from_args(None), (("uid",) + MASK_PRESETS["uid"],))
        self.assertEqual(masks_from_args(["uid", "0,0,0.1,0.1"]),
                         (("uid",) + MASK_PRESETS["uid"], ("custom", 0.0, 0.0, 0.1, 0.1)))
        self.assertEqual(masks_from_args(["uid"], disable=True), ())

    def test_mask_private_paints_only_the_uid_box_solid_black_on_a_copy(self):
        rng = np.random.default_rng(7)
        image = rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8)
        before = image.copy()
        masked = mask_private(image, (("uid",) + MASK_PRESETS["uid"],))
        self.assertTrue(np.array_equal(image, before), "source frame was modified")
        height, width = image.shape[:2]
        x1, y1, x2, y2 = (round(v * s) for v, s in zip(MASK_PRESETS["uid"], (width, height, width, height)))
        expected = image.copy()
        expected[y1:y2, x1:x2] = 0
        self.assertTrue(np.array_equal(masked, expected), "mask must be solid black and touch nothing else")
        self.assertLess(x2, width // 2, "UID box must be on the left")
        self.assertGreater(y1, height // 2, "UID box must be near the bottom")

    def test_mask_private_multiple_regions_and_no_regions(self):
        image = np.full((720, 1280, 3), 128, np.uint8)
        image[50, 50] = (0, 0, 255)      # inside a custom diagnostic region
        image[700, 120] = (0, 0, 255)    # inside the bottom-left uid box
        masked = mask_private(image, (("custom", 0.0, 0.0, 0.2, 0.2),
                                      ("uid",) + MASK_PRESETS["uid"]))
        self.assertEqual(masked[50, 50].tolist(), [0, 0, 0])
        self.assertEqual(masked[700, 120].tolist(), [0, 0, 0])
        self.assertEqual(image[50, 50].tolist(), [0, 0, 255])
        self.assertTrue(np.array_equal(mask_private(image, ()), image))

    def test_mask_private_clamps_boxes_and_ignores_empty_or_inverted_ones(self):
        image = np.full((10, 10, 3), 255, np.uint8)
        masked = mask_private(image, (("edge", -0.5, -0.5, 0.2, 0.2),))
        self.assertTrue(np.all(masked[:2, :2] == 0))
        self.assertTrue(np.all(masked[2:, :] == 255))
        for box in ((0.8, 0.8, 0.2, 0.2), (0.5, 0.5, 0.5, 0.9), (1.2, 0.2, 1.5, 0.4)):
            self.assertTrue(np.array_equal(mask_private(image, (("bad",) + box,)), image))
        rgba = np.full((100, 100, 4), 200, np.uint8)
        masked_rgba = mask_private(rgba, (("uid",) + MASK_PRESETS["uid"],))
        rows = slice(round(MASK_PRESETS["uid"][1] * 100), round(MASK_PRESETS["uid"][3] * 100))
        cols = slice(round(MASK_PRESETS["uid"][0] * 100), round(MASK_PRESETS["uid"][2] * 100))
        expected_rgba = rgba.copy()
        expected_rgba[rows, cols, :3] = 0
        expected_rgba[rows, cols, 3] = 255
        self.assertTrue(np.array_equal(masked_rgba, expected_rgba))
        self.assertTrue(np.all(masked_rgba[rows, cols, :3] == 0))


class TestDiagnose(unittest.TestCase):
    def test_blank_frame_is_unknown_but_usable(self):
        report = diagnose(blank(), source="blank.png")
        self.assertTrue(report["usable"])
        self.assertEqual(report["source"], "blank.png")
        self.assertEqual(report["checks"]["scene"]["value"], "")
        self.assertFalse(report["checks"]["world_hud"]["value"])
        self.assertTrue(report["findings"])
        self.assertFalse(any("error" in check for check in report["checks"].values()))

    def test_world_menu_got_and_reward_pages_are_classified(self):
        world_report = diagnose(world())
        self.assertTrue(world_report["checks"]["world_hud"]["value"])
        self.assertEqual(world_report["checks"]["scene"]["value"], "")

        menu_report = diagnose(menu())
        self.assertTrue(menu_report["checks"]["menu"]["value"])
        self.assertIsNotNone(menu_report["checks"]["menu_point_pass"]["value"])
        self.assertIsNotNone(menu_report["checks"]["menu_point_plan"]["value"])

        got_report = diagnose(got())
        self.assertEqual(got_report["checks"]["scene"]["value"], "got")

        plan_report = diagnose(plan_frame(ready=True))
        self.assertEqual(plan_report["checks"]["scene"]["value"], "plan")
        self.assertIsInstance(plan_report["checks"]["stage_reward"]["value"], list)
        self.assertEqual(len(plan_report["checks"]["stage_reward"]["value"]), 2)
        self.assertEqual(diagnose(plan_frame())["checks"]["stage_reward"]["value"], [])

        for tab in ("pass_tasks", "pass_track"):
            report = diagnose(pass_frame(tab, ready=True))
            self.assertEqual(report["checks"]["scene"]["value"], tab)
            value = report["checks"][f"{tab}_reward"]["value"]
            self.assertEqual(len(value), 2)
            self.assertEqual(diagnose(pass_frame(tab))["checks"][f"{tab}_reward"]["value"], [])

    def test_roam_page_does_not_need_ocr(self):
        report = diagnose(finished_roam())
        self.assertEqual(report["checks"]["scene"]["value"], "roam")
        # OCR is unavailable offline, so the finished-task row is "not confirmed", not an error.
        self.assertIn("value", report["checks"]["roam_finished_task"])
        self.assertIn(report["checks"]["roam_finished_task"]["value"], (None, []))
        self.assertFalse(any("error" in check for check in report["checks"].values()))
        self.assertTrue(all(isinstance(line, str) for line in report["findings"]))

    def test_unusable_frames_report_instead_of_raising(self):
        for bad in (None, np.zeros((10, 10), np.uint8), np.zeros((100, 100, 3), np.uint8)):
            report = diagnose(bad)
            self.assertFalse(report["usable"])
            self.assertIn("error", report)

    def test_reader_exception_is_recorded_per_check(self):
        class Broken:
            def scene(self, image):
                raise RuntimeError("boom")

        report = diagnose(world(), reader=Broken())
        self.assertTrue(report["usable"])
        self.assertEqual(report["checks"]["scene"]["error"], "RuntimeError: boom")
        self.assertIn("check failed", report["findings"][0])

    def test_json_serializable(self):
        report = diagnose(plan_frame(ready=True))
        json.dumps(report)
        self.assertIsInstance(report["checks"]["stage_reward"]["value"], list)


class TestDiagnoseFileAndCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_diagnose_file_writes_masked_preview_and_json_only(self):
        rng = np.random.default_rng(3)
        image = rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8)
        # Keep the templates visible on top of the noise so a scene is read.
        world_image = world()
        image[:] = world_image
        # Noise only inside the bottom-left UID box; the world HUD keycap hint sits bottom-right.
        image[700:718, 28:138] = rng.integers(0, 255, (18, 110, 3), dtype=np.uint8)
        source = self.root / "我的截图.png"
        write_png(source, image)
        before = source.read_bytes()
        out_dir = self.root / "out"
        report, masked_path, json_path = diagnose_file(source, out_dir, masks_from_args(None))
        self.assertEqual(source.read_bytes(), before, "source screenshot modified")
        self.assertEqual(report["source"], "我的截图.png")
        self.assertNotIn(str(self.root), json.dumps(report, ensure_ascii=False))
        self.assertTrue(masked_path.exists() and json_path.exists())
        self.assertEqual(sorted(p.name for p in out_dir.iterdir()),
                         sorted(["我的截图.masked.png", "我的截图.json"]))
        masked = cv2.imdecode(np.fromfile(str(masked_path), np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(masked.shape, image.shape)
        self.assertTrue(np.array_equal(masked[:680], image[:680]))
        x1, y1, x2, y2 = (round(v * s) for v, s in zip(MASK_PRESETS["uid"], (1280, 720, 1280, 720)))
        self.assertTrue(np.all(masked[y1:y2, x1:x2] == 0))
        self.assertTrue(np.array_equal(masked[706:718, 1100:1270], image[706:718, 1100:1270]))
        stored = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(stored["checks"]["world_hud"]["value"], True)

    def test_diagnose_file_missing_or_invalid_raises_value_error(self):
        with self.assertRaises((OSError, ValueError)):
            diagnose_file(self.root / "missing.png", self.root / "o")
        bad = self.root / "bad.png"
        bad.write_bytes(b"not an image")
        with self.assertRaises(ValueError):
            diagnose_file(bad, self.root / "o")

    def test_cli_usable_frame(self):
        source = self.root / "shot.png"
        write_png(source, world())
        out = self.root / "out"
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main([str(source), "--out", str(out), "--mask", "uid", "--mask", "0,0,0.1,0.1"])
        self.assertEqual(code, 0, stderr.getvalue())
        text = stdout.getvalue()
        self.assertIn("result: usable", text)
        self.assertIn("world HUD: detected", text)
        self.assertIn("regions: uid, custom(0.0,0.0,0.1,0.1)", text)
        self.assertTrue((out / "shot" / "shot.masked.png").exists())
        self.assertTrue((out / "shot" / "shot.json").exists())

    def test_cli_no_mask_and_unusable_exit_code(self):
        source = self.root / "small.png"
        write_png(source, np.full((100, 100, 3), 127, np.uint8))
        out = self.root / "out"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main([str(source), "--out", str(out), "--no-mask"])
        self.assertEqual(code, 2)
        self.assertIn("result: unusable", stdout.getvalue())
        self.assertIn("regions: none", stdout.getvalue())
        stored = json.loads((out / "small" / "small.json").read_text(encoding="utf-8"))
        self.assertFalse(stored["usable"])

    def test_cli_rejects_bad_mask_spec(self):
        source = self.root / "shot.png"
        write_png(source, world())
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as caught:
            main([str(source), "--mask", "everything"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("Unknown mask", stderr.getvalue())

    def test_cli_missing_file_returns_2(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main([str(self.root / "nope.png"), "--out", str(self.root / "out")])
        self.assertEqual(code, 2)
        self.assertIn("[FAILED]", stderr.getvalue())

    def test_default_masks_cover_only_uid(self):
        self.assertEqual(tuple(DEFAULT_MASKS), ("uid",))
        self.assertEqual(set(MASK_PRESETS), {"uid"})


if __name__ == "__main__":
    unittest.main()
