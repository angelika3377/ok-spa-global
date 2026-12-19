"""Offline tests for default-on UID blackout privacy masking."""
from types import SimpleNamespace
import unittest

import numpy as np
from PIL import Image

from src.screenshot_diagnostic import MASK_PRESETS
from src.screenshot_privacy import (
    EXTRA_PRIVATE_REGIONS,
    MASK_ENABLED_KEY,
    install_screenshot_privacy,
    mask_frame,
    privacy_mask_option,
)


def _noise(width=320, height=180):
    return np.random.default_rng(7).integers(0, 256, (height, width, 3), dtype=np.uint8)


def _uid_slices(width, height):
    x1, y1, x2, y2 = MASK_PRESETS['uid']
    return (slice(round(y1 * height), round(y2 * height)),
            slice(round(x1 * width), round(x2 * width)))


class _FakeScreenshot:
    def to_pil_image(self, frame, processor=None):
        return Image.fromarray(frame).copy()


class _FakeNotifications:
    def __init__(self):
        self.received = None

    def _send(self, title, message, images):
        self.received = images
        return True


class _FakeGlobalConfig:
    def __init__(self, values):
        self.values = values

    def get_config(self, option):
        return self.values


class TestPrivacyPolicy(unittest.TestCase):
    def test_option_has_only_the_uid_blackout_switch(self):
        self.assertEqual(privacy_mask_option.default_config, {MASK_ENABLED_KEY: True})
        self.assertEqual(set(privacy_mask_option.config_type), {MASK_ENABLED_KEY})
        self.assertEqual(set(privacy_mask_option.config_description), {MASK_ENABLED_KEY})
        self.assertNotIn('Screenshot Privacy Regions', privacy_mask_option.default_config)
        description = privacy_mask_option.description.lower()
        detail = privacy_mask_option.config_description[MASK_ENABLED_KEY].lower()
        for text in (description, detail):
            self.assertIn('uid', text)
            self.assertIn('solid black', text)
            self.assertNotIn('mosaic', text)
        self.assertIn('Game recognition still uses the original image.', privacy_mask_option.config_description[MASK_ENABLED_KEY])
        self.assertIn('Template captures, logs, and reports are not masked', privacy_mask_option.description)

    def test_default_mask_blacks_out_only_nickname_uid_and_chat(self):
        frame = _noise()
        original = frame.copy()
        masked = mask_frame(frame)
        self.assertIsNot(masked, frame)
        self.assertTrue(np.array_equal(frame, original), 'masking mutated the input')
        height, width = frame.shape[:2]
        rows, cols = _uid_slices(width, height)
        self.assertLess(cols.stop, width // 2, 'UID box must be on the left')
        self.assertGreater(rows.start, height // 2, 'UID box must be near the bottom')
        self.assertTrue(np.all(masked[rows, cols] == 0), 'UID box must be solid black')

        expected = original.copy()
        expected[rows, cols] = 0
        self.assertEqual([region[0] for region in EXTRA_PRIVATE_REGIONS], ['topbar', 'chat'])
        for _name, x1, y1, x2, y2 in EXTRA_PRIVATE_REGIONS:
            expected[round(y1 * height):round(y2 * height), round(x1 * width):round(x2 * width)] = 0
        self.assertTrue(np.array_equal(masked, expected), 'pixels outside the private areas changed')

    def test_disable_and_legacy_region_values(self):
        frame = _noise()
        disabled = {MASK_ENABLED_KEY: False, 'Screenshot Privacy Regions': ['Chat panel']}
        self.assertIs(mask_frame(frame, disabled), frame)
        for corrupt in (None, 0, 'false', []):
            with self.subTest(corrupt=corrupt):
                self.assertTrue(np.array_equal(mask_frame(frame, {MASK_ENABLED_KEY: corrupt}), mask_frame(frame)))

        # An old saved region list must not re-enable extra masks or disable the UID mask.
        legacy = {MASK_ENABLED_KEY: True, 'Screenshot Privacy Regions': ['Chat panel']}
        self.assertTrue(np.array_equal(mask_frame(frame, legacy), mask_frame(frame)))
        self.assertTrue(np.array_equal(mask_frame(frame, {}), mask_frame(frame)))

    def test_pil_and_numpy_types_are_preserved(self):
        rgb = _noise()
        image = Image.fromarray(rgb)
        masked_image = mask_frame(image)
        self.assertIsInstance(masked_image, Image.Image)
        self.assertEqual(masked_image.mode, 'RGB')
        self.assertTrue(np.array_equal(np.asarray(image), rgb), 'PIL input was mutated')
        self.assertTrue(np.array_equal(mask_frame(rgb), mask_frame(image)))
        rows, cols = _uid_slices(rgb.shape[1], rgb.shape[0])
        self.assertTrue(np.all(np.asarray(masked_image)[rows, cols] == 0))

        rgba = Image.fromarray(np.dstack((rgb, np.full(rgb.shape[:2], 128, np.uint8))), 'RGBA')
        masked_rgba = np.asarray(mask_frame(rgba))
        self.assertEqual(masked_rgba.shape[2], 4)
        self.assertTrue(np.all(masked_rgba[rows, cols, :3] == 0))
        self.assertTrue(np.all(masked_rgba[rows, cols, 3] == 255), 'blackout must stay opaque in RGBA images')

        gray = Image.fromarray(np.full((90, 160), 200, np.uint8), 'L')
        masked_gray = mask_frame(gray)
        self.assertEqual(masked_gray.mode, 'RGB')
        rows, cols = _uid_slices(160, 90)
        self.assertTrue(np.all(np.asarray(masked_gray)[rows, cols] == 0))


class TestPrivacyInstall(unittest.TestCase):
    def test_screenshot_and_notification_wrappers_follow_live_setting(self):
        config = {MASK_ENABLED_KEY: True}
        app = SimpleNamespace(global_config=_FakeGlobalConfig(config))
        screenshot = _FakeScreenshot()
        notifications = _FakeNotifications()

        install_screenshot_privacy(app, screenshot_cls=_FakeScreenshot, notification_cls=_FakeNotifications)
        wrapped_shot = _FakeScreenshot.to_pil_image
        wrapped_send = _FakeNotifications._send
        install_screenshot_privacy(app, screenshot_cls=_FakeScreenshot, notification_cls=_FakeNotifications)
        self.assertIs(_FakeScreenshot.to_pil_image, wrapped_shot)
        self.assertIs(_FakeNotifications._send, wrapped_send)

        frame = _noise()
        raw_copy = frame.copy()
        expected = mask_frame(frame, config)

        image = screenshot.to_pil_image(frame)
        self.assertIsInstance(image, Image.Image)
        self.assertTrue(np.array_equal(np.asarray(image), expected))
        self.assertTrue(np.array_equal(frame, raw_copy), 'saving a screenshot mutated the live frame')

        sent = [frame.copy()]
        notifications._send('title', 'message', sent)
        self.assertEqual(len(notifications.received), 1)
        self.assertTrue(np.array_equal(notifications.received[0], expected))
        self.assertTrue(np.array_equal(sent[0], frame), 'notification masking mutated its input')

        # Turning the setting off takes effect on the next save without restarting.
        config[MASK_ENABLED_KEY] = False
        self.assertTrue(np.array_equal(np.asarray(screenshot.to_pil_image(frame)), frame))
        notifications._send('title', 'message', [frame.copy()])
        self.assertTrue(np.array_equal(notifications.received[0], frame))


if __name__ == '__main__':
    unittest.main()
