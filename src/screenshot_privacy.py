"""Privacy blackout for saved screenshots and outgoing notification images.

The live capture frame is never modified: recognition keeps working on the raw
pixels.  Only copies written by ok-script's Screenshot service (auto saves,
click screenshots, the UI capture button, MCP observations) and copies handed
to notification providers have their nickname, UID and chat areas painted solid
black.  Template
capture is intentionally left untouched because masking there would corrupt
the stored matching asset; the settings help text tells users not to share
unmasked template captures.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from ok.util.config import ConfigOption

from src.screenshot_diagnostic import mask_private, parse_region

MASK_ENABLED_KEY = 'Mask Private Info in Screenshots'
# This fork also hides the nickname / currency strip and the chat box.  The chat
# box surrounds the UID, so it covers the UID with a margin as well.
EXTRA_PRIVATE_REGIONS = (
    ('topbar', 0.60, 0.0, 1.0, 0.07),
    ('chat', 0.0, 0.68, 0.34, 1.0),
)

privacy_mask_option = ConfigOption(
    'Screenshot Privacy',
    {
        MASK_ENABLED_KEY: True,
    },
    description=(
        'Black out the nickname, UID and chat with solid black in screenshots saved by ok-script and '
        'images sent by notifications. Game recognition still uses the original '
        'image. Template captures, logs, and reports are not masked; do not share '
        'unmasked template-capture images.'
    ),
    config_type={
        MASK_ENABLED_KEY: {},
    },
    config_description={
        MASK_ENABLED_KEY: (
            'When enabled, the nickname, UID and chat in auto-saved, click, manual, and MCP screenshots '
            'and in images sent by notifications are covered with solid black. Game '
            'recognition still uses the original image. Template captures, logs, and '
            'reports are not masked; do not share unmasked template-capture images.'
        ),
    },
)

# Defaults used only when the saved settings are unavailable/corrupt: keep the
# mask on so a configuration error does not silently publish private pixels.
_FALLBACK_CONFIG = {
    MASK_ENABLED_KEY: True,
}

_installed_global_config = None


def privacy_regions(config=None):
    """Return the blackout regions unless privacy masking is disabled."""
    # Only an explicit boolean False disables masking; missing or corrupt
    # values fail closed so a settings error cannot publish private data.
    if config is not None and config.get(MASK_ENABLED_KEY, True) is False:
        return ()
    return (parse_region('uid'), *EXTRA_PRIVATE_REGIONS)


def mask_frame(image, config=None):
    """Return a masked copy of a BGR/RGB ndarray or PIL image; never mutate input.

    With privacy disabled the original object is returned as-is, which is safe
    because callers never modify it in place.
    """
    if image is None:
        return None
    regions = privacy_regions(config)
    if not regions:
        return image
    if isinstance(image, Image.Image):
        if image.mode in ('RGB', 'RGBA'):
            return Image.fromarray(mask_private(np.asarray(image), regions))
        # Palette/grayscale modes cannot be safely reconstructed from indexed
        # pixels; convert to a real colour array before masking.
        return Image.fromarray(mask_private(np.asarray(image.convert('RGB')), regions))
    return mask_private(image, regions)


def _installed_config():
    global_config = _installed_global_config
    if global_config is None:
        return _FALLBACK_CONFIG
    try:
        return global_config.get_config(privacy_mask_option)
    except Exception:
        return _FALLBACK_CONFIG


def install_screenshot_privacy(app, *, screenshot_cls=None, notification_cls=None):
    """Install default-on privacy masking after OK() has created its services.

    The wrappers read the live settings on every call, so toggling the global
    option takes effect for subsequent saves without restarting the activity.
    ``screenshot_cls`` / ``notification_cls`` are injectable for tests.
    """
    global _installed_global_config
    _installed_global_config = getattr(app, 'global_config', None)
    if screenshot_cls is None:
        from ok.core.screenshot import Screenshot
        screenshot_cls = Screenshot
    if notification_cls is None:
        from ok.notification.manager import NotificationManager
        notification_cls = NotificationManager

    original_to_pil = screenshot_cls.to_pil_image
    if not getattr(original_to_pil, '_ok_spa_privacy_wrapped', False):
        def to_pil_image_masked(self, frame, processor=None):
            image = original_to_pil(self, frame, processor)
            return mask_frame(image, _installed_config())

        to_pil_image_masked._ok_spa_privacy_wrapped = True
        screenshot_cls.to_pil_image = to_pil_image_masked

    original_send = notification_cls._send
    if not getattr(original_send, '_ok_spa_privacy_wrapped', False):
        def _send_masked(self, title, message, images):
            if images:
                config = _installed_config()
                if isinstance(images, (list, tuple)):
                    images = [mask_frame(frame, config) for frame in images]
                else:
                    images = mask_frame(images, config)
            return original_send(self, title, message, images)

        _send_masked._ok_spa_privacy_wrapped = True
        notification_cls._send = _send_masked
