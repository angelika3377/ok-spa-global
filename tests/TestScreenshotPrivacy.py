"""Offline tests for default-on screenshot privacy masking."""
from types import SimpleNamespace
import unittest

import numpy as np
from PIL import Image

from src.screenshot_privacy import (
    DEFAULT_PRIVACY_LABELS,
    MASK_ENABLED_KEY,
    MASK_REGIONS_KEY,
    PRIVACY_REGION_LABELS,
    install_screenshot_privacy,
    mask_frame,
    privacy_mask_option,
)


def _noise(width=320, height=180):
    return np.random.default_rng(7).integers(0, 256, (height, width, 3), dtype=np.uint8)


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
    def test_option_defaults_are_enabled_and_documented(self):
        self.assertTrue(privacy_mask_option.default_config[MASK_ENABLED_KEY])
        self.assertEqual(privacy_mask_option.default_config[MASK_REGIONS_KEY], DEFAULT_PRIVACY_LABELS)
        self.assertIn(MASK_ENABLED_KEY, privacy_mask_option.config_description)
        self.assertIn('Game recognition still uses the original image.', privacy_mask_option.config_description[MASK_ENABLED_KEY])
        self.assertIn('Template captures, logs, and reports are not masked', privacy_mask_option.description)

    def test_default_mask_covers_private_regions_and_keeps_input_unmodified(self):
        frame = _noise()
        original = frame.copy()
        masked = mask_frame(frame)
        self.assertIsNot(masked, frame)
        self.assertTrue(np.array_equal(frame, original))
        changed = np.any(masked != frame, axis=2)
        self.assertTrue(changed.any())

        height, width = changed.shape
        # UID: bottom-right; top bar: top-right; chat: bottom-left.
        uid = (slice(round(.95 * height), height), slice(round(.84 * width), width))
        topbar = (slice(0, round(.07 * height)), slice(round(.60 * width), width))
        chat = (slice(round(.68 * height), height), slice(0, round(.34 * width)))
        for area in (uid, topbar, chat):
            self.assertTrue(changed[area].any(), area)
        outside = changed.copy()
        for area in (uid, topbar, chat):
            outside[area] = False
        self.assertFalse(outside.any(), 'default mask changed pixels outside its three regions')
        # The minimap is opt-in and stays untouched by default.
        self.assertFalse(changed[:round(.36 * height), :round(.20 * width)].any())

    def test_region_selection_and_disable(self):
        frame = _noise()
        chat_only = {
            MASK_ENABLED_KEY: True,
            MASK_REGIONS_KEY: [PRIVACY_REGION_LABELS['chat']],
        }
        masked = mask_frame(frame, chat_only)
        changed = np.any(masked != frame, axis=2)
        height, width = changed.shape
        self.assertTrue(changed[round(.68 * height):, :round(.34 * width)].any())
        self.assertFalse(changed[:height // 2, width // 2:].any())
        self.assertFalse(changed[round(.95 * height):, round(.84 * width):].any())

        disabled = {MASK_ENABLED_KEY: False, MASK_REGIONS_KEY: [PRIVACY_REGION_LABELS['uid']]}
        self.assertIs(mask_frame(frame, disabled), frame)
        selected_nothing = {MASK_ENABLED_KEY: True, MASK_REGIONS_KEY: []}
        self.assertIs(mask_frame(frame, selected_nothing), frame)
        # Corrupt/unknown selection fails closed to the default private areas.
        corrupt = {MASK_ENABLED_KEY: True, MASK_REGIONS_KEY: ['not-a-region']}
        self.assertTrue(np.array_equal(mask_frame(frame, corrupt), mask_frame(frame)))

    def test_pil_and_numpy_types_are_preserved(self):
        rgb = _noise()
        image = Image.fromarray(rgb)
        masked_image = mask_frame(image)
        self.assertIsInstance(masked_image, Image.Image)
        self.assertEqual(masked_image.mode, 'RGB')
        self.assertTrue(np.array_equal(np.asarray(image), rgb), 'PIL input was mutated')
        self.assertFalse(np.array_equal(np.asarray(masked_image), rgb))
        self.assertTrue(np.array_equal(mask_frame(rgb), mask_frame(image)))


class TestPrivacyInstall(unittest.TestCase):
    def test_screenshot_and_notification_wrappers_follow_live_setting(self):
        config = {
            MASK_ENABLED_KEY: True,
            MASK_REGIONS_KEY: [PRIVACY_REGION_LABELS['uid']],
        }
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
