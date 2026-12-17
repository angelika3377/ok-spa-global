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
                                       mask_private, masks_from_args, mosaic, parse_region)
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
        self.assertEqual(parse_region("chat"), ("chat",) + MASK_PRESETS["chat"])
        self.assertEqual(parse_region("0.1, 0.2, 0.4, 0.5"), ("custom", 0.1, 0.2, 0.4, 0.5))

    def test_parse_region_rejects_bad_specs(self):
        for bad in ("", "everything", "0,0,1", "0.5,0.2,0.3,0.4", "0,0,1.2,1", "a,b,c,d",
                    "-0.1,0,0.5,0.5", "0,0.6,0.5,0.3"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_region(bad)

    def test_masks_from_args_default_is_uid_only_and_disable_wins(self):
        self.assertEqual(masks_from_args(None), (("uid",) + MASK_PRESETS["uid"],))
        self.assertEqual(masks_from_args(["chat", "0,0,0.1,0.1"]),
                         (("chat",) + MASK_PRESETS["chat"], ("custom", 0.0, 0.0, 0.1, 0.1)))
        self.assertEqual(masks_from_args(["chat"], disable=True), ())

    def test_mask_private_mosaics_only_the_region_on_a_copy(self):
        rng = np.random.default_rng(7)
        image = rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8)
        before = image.copy()
        masked = mask_private(image, (("uid",) + MASK_PRESETS["uid"],))
        self.assertTrue(np.array_equal(image, before), "source frame was modified")
        self.assertFalse(np.array_equal(masked, image))
        height, width = image.shape[:2]
        x1, y1, x2, y2 = (round(v * s) for v, s in zip(MASK_PRESETS["uid"], (width, height, width, height)))
        self.assertTrue(np.array_equal(masked[:y1], image[:y1]))
        self.assertTrue(np.array_equal(masked[y1:, :x1], image[y1:, :x1]))
        changed = (masked != image).any(axis=2)
        outside = changed.copy()
        outside[y1:y2, x1:x2] = False
        self.assertFalse(outside.any(), "pixels outside the mask changed")
        # Mosaic: 16-pixel blocks are flat, so the region leaks far less detail.
        region = masked[y1:y2, x1:x2]
        self.assertEqual(region[0, 0].tolist(), region[0, 15].tolist())

    def test_mask_private_multiple_regions_and_no_regions(self):
        image = np.full((720, 1280, 3), 128, np.uint8)
        image[50, 50] = (0, 0, 255)      # inside minimap
        image[700, 1200] = (0, 0, 255)   # inside uid
        masked = mask_private(image, (("minimap",) + MASK_PRESETS["minimap"],
                                      ("uid",) + MASK_PRESETS["uid"]))
        self.assertEqual(masked[50, 50].tolist(), [128, 128, 128])
        self.assertEqual(masked[700, 1200].tolist(), [128, 128, 128])
        self.assertEqual(image[50, 50].tolist(), [0, 0, 255])
        self.assertTrue(np.array_equal(mask_private(image, ()), image))

    def test_mosaic_out_of_range_box_is_clamped_or_ignored(self):
        image = np.zeros((10, 10, 3), np.uint8)
        self.assertTrue(np.array_equal(mosaic(image, (-5, -5, 5, 5)), image))
        self.assertTrue(np.array_equal(mosaic(image, (20, 20, 30, 30)), image))
        self.assertTrue(np.array_equal(mosaic(image, (8, 8, 2, 2)), image))
        self.assertEqual(mosaic(image, (-50, -50, 50, 50)).shape, image.shape)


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
        # Noise only in the bottom strip: the world HUD keycap hint sits at rows 681-700.
        image[705:720, 1080:1280] = rng.integers(0, 255, (15, 200, 3), dtype=np.uint8)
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
        self.assertFalse(np.array_equal(masked[706:718, 1100:1270], image[706:718, 1100:1270]))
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
            code = main([str(source), "--out", str(out), "--mask", "uid", "--mask", "chat"])
        self.assertEqual(code, 0, stderr.getvalue())
        text = stdout.getvalue()
        self.assertIn("result: usable", text)
        self.assertIn("world HUD: detected", text)
        self.assertIn("regions: uid, chat", text)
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
        self.assertNotIn("chat", DEFAULT_MASKS)


if __name__ == "__main__":
    unittest.main()
