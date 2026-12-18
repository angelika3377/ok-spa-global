import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.coffee import vision
from src.tasks.AutoCollectCluesTask import AutoCollectCluesTask
from src.tasks.AutoLoginTask import AutoLoginTask
from src.tasks.AutoSkipStoryTask import AutoSkipStoryTask
from src.tasks.GameTriggerTask import GameTriggerTask
from src.tasks.MyBaseTask import MyBaseTask
from src.tasks.robust_feature import RobustFeatureMixin
from src.template_vision import RobustMatch, best_template_match, find_template_matches


ROOT = Path(__file__).resolve().parents[1]


class _RawLookupStub:
    """Stand-in for the original ok-script feature lookup."""

    def __init__(self, result):
        self.result = result
        self.calls = []

    def find_feature(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.result


class _FeatureTask(RobustFeatureMixin, _RawLookupStub):
    pass


def _read_image(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


class TemplateVisionTests(unittest.TestCase):
    def test_raw_clue_match_is_returned_unchanged(self):
        frame = _read_image(ROOT / "tests" / "images" / "clue_collection_16x9.png")
        template = _read_image(ROOT / "assets" / "templates" / "线索1_1920x1080_1056_285.png")
        matches = find_template_matches(frame, template, threshold=0.8)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.mode, "raw")
        self.assertEqual((match.x, match.y, match.width, match.height), (1056, 285, 95, 61))
        self.assertEqual(match.scale, 1.0)
        self.assertAlmostEqual(match.score, 1.0, places=4)

    def test_scaled_mark_recovers_through_coffee_match(self):
        template = vision.UI["mark"]
        scaled = cv2.resize(template, None, fx=0.9, fy=0.9, interpolation=cv2.INTER_AREA)
        height, width = scaled.shape[:2]
        x, y = (int(value) for value in vision.UI["markxy"])
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        left, top = x - 5, y
        frame[top : top + height, left : left + width] = scaled

        raw = float(
            cv2.matchTemplate(
                frame[y - 5 : y + template.shape[0] + 5, x - 10 : x + template.shape[1] + 10],
                template,
                5,
            ).max()
        )
        self.assertLess(raw, vision._ROBUST_RETRY_BELOW)
        self.assertGreaterEqual(vision.match(frame, "mark"), 0.9)

    def test_robust_match_reports_scaled_box(self):
        template = vision.UI["mark"]
        scaled = cv2.resize(template, None, fx=0.9, fy=0.9, interpolation=cv2.INTER_AREA)
        height, width = scaled.shape[:2]
        frame = np.zeros((220, 260, 3), dtype=np.uint8)
        frame[80 : 80 + height, 30 : 30 + width] = scaled

        result = best_template_match(frame, template, threshold=0.9)

        self.assertIsInstance(result, RobustMatch)
        self.assertEqual(result.mode, "robust")
        self.assertAlmostEqual(result.scale, 0.9, places=4)
        self.assertGreaterEqual(result.score, 0.9)
        self.assertLessEqual(abs(result.x - 30), 1)
        self.assertLessEqual(abs(result.y - 80), 1)
        self.assertEqual((result.width, result.height), (width - 1, height))

    def test_multiple_scaled_matches_are_found(self):
        template = vision.UI["mark"]
        scaled = cv2.resize(template, None, fx=0.9, fy=0.9, interpolation=cv2.INTER_AREA)
        height, width = scaled.shape[:2]
        frame = np.zeros((260, 360, 3), dtype=np.uint8)
        for left, top in ((20, 80), (150, 190)):
            frame[top : top + height, left : left + width] = scaled

        matches = find_template_matches(frame, template, threshold=0.9)

        self.assertEqual(len(matches), 2)
        self.assertTrue(all(match.mode == "robust" for match in matches))
        self.assertTrue(all(abs(match.scale - 0.9) < 1e-6 for match in matches))
        self.assertTrue(
            any(abs(match.x - 20) <= 1 and abs(match.y - 80) <= 1 for match in matches)
        )
        self.assertTrue(
            any(abs(match.x - 150) <= 1 and abs(match.y - 190) <= 1 for match in matches)
        )

    def test_noise_does_not_match(self):
        rng = np.random.default_rng(7)
        noise = rng.integers(0, 256, (220, 260, 3), dtype=np.uint8)

        result = best_template_match(noise, vision.UI["mark"], threshold=0.9)

        self.assertLess(result.score, 0.9)
        self.assertEqual(find_template_matches(noise, vision.UI["mark"], threshold=0.9), [])

    def test_mixin_keeps_raw_results(self):
        sentinel = [object()]
        task = _FeatureTask(sentinel)

        self.assertIs(task.find_feature("mark"), sentinel)
        self.assertEqual(len(task.calls), 1)

    def test_mixin_retries_empty_lookup_with_inline_feature_set(self):
        template = vision.UI["mark"]
        scaled = cv2.resize(template, None, fx=0.9, fy=0.9, interpolation=cv2.INTER_AREA)
        height, width = scaled.shape[:2]
        frame = np.zeros((260, 360, 3), dtype=np.uint8)
        for left, top in ((20, 80), (150, 190)):
            frame[top : top + height, left : left + width] = scaled

        feature = SimpleNamespace(mat=template, mask=None, scaling=1.0, x=0, y=0, width=width, height=height)
        feature_set = SimpleNamespace(
            default_threshold=0.8,
            default_horizontal_variance=0.0,
            default_vertical_variance=0.0,
            width=360,
            height=260,
            feature_dict={"mark": feature},
            ensure_feature=lambda name: None,
        )
        task = _FeatureTask([])
        task.executor = SimpleNamespace(frame=frame, feature_set=feature_set)

        boxes = task.find_feature("mark", threshold=0.9, x=0, y=0, to_x=1, to_y=1)

        self.assertEqual(len(boxes), 2)
        self.assertTrue(all(box.name == "mark" for box in boxes))
        self.assertTrue(all(box.confidence >= 0.9 for box in boxes))
        self.assertTrue(any(abs(box.x - 20) <= 1 and abs(box.y - 80) <= 1 for box in boxes))
        self.assertTrue(any(abs(box.x - 150) <= 1 and abs(box.y - 190) <= 1 for box in boxes))
        limited = task.find_feature("mark", threshold=0.9, x=0, y=0, to_x=1, to_y=1, limit=1)
        self.assertEqual(len(limited), 1)

    def test_robust_region_limits_only_the_retry(self):
        rng = np.random.default_rng(5)
        mark = cv2.GaussianBlur(rng.integers(0, 255, (40, 60, 3), dtype=np.uint8), (0, 0), 2)
        frame = np.zeros((300, 400, 3), dtype=np.uint8)
        frame[20:60, 300:360] = mark
        frame[220:260, 20:80] = mark
        task = _FeatureTask([])
        task.ROBUST_REGIONS = {"mark": (0.5, 0.0, 1.0, 0.5)}
        task.executor = SimpleNamespace(frame=frame, feature_set=SimpleNamespace(
            width=400, height=300, default_threshold=0.8,
            default_horizontal_variance=0, default_vertical_variance=0,
            feature_dict={"mark": SimpleNamespace(mat=mark, mask=None, scaling=1)},
            ensure_feature=lambda name: None,
        ))
        boxes = task.find_feature("mark", threshold=0.9, x=0, y=0, to_x=1, to_y=1)
        self.assertEqual([(box.x, box.y) for box in boxes], [(300, 20)])
        self.assertEqual(task.calls[0][1]["to_x"], 1)

    def test_mixin_skips_custom_lookups(self):
        task = _FeatureTask([])
        self.assertEqual(task.find_feature("mark", use_gray_scale=True), [])
        self.assertEqual(task.find_feature("mark", template=np.zeros((2, 2), np.uint8)), [])
        self.assertEqual(len(task.calls), 2)

    def test_template_using_tasks_inherit_robust_lookup(self):
        for task_class in (MyBaseTask, GameTriggerTask, AutoCollectCluesTask, AutoLoginTask, AutoSkipStoryTask):
            with self.subTest(task=task_class.__name__):
                self.assertTrue(issubclass(task_class, RobustFeatureMixin))


if __name__ == "__main__":
    unittest.main()
