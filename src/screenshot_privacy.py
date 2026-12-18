"""Privacy mosaic for saved screenshots and outgoing notification images.

The live capture frame is never modified: recognition keeps working on the raw
pixels.  Only copies written by ok-script's Screenshot service (auto saves,
click screenshots, the UI capture button, MCP observations) and copies handed
to notification providers are mosaicked.  Template capture is intentionally
left untouched because a mosaic there would corrupt the stored matching asset;
the settings help text tells users not to share unmasked template captures.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from ok.util.config import ConfigOption

from src.screenshot_diagnostic import mask_private, parse_region

MASK_ENABLED_KEY = 'Mask Private Info in Screenshots'
MASK_REGIONS_KEY = 'Screenshot Privacy Regions'

# Stable preset names live in screenshot_diagnostic.MASK_PRESETS; these labels
# are what the Settings UI shows and persists.  The dictionary order is the
# checkbox order in the UI.
PRIVACY_REGION_LABELS = {
    'topbar': 'Top bar (nickname / currency)',
    'uid': 'UID / watermark',
    'chat': 'Chat panel',
    'minimap': 'Minimap',
}
DEFAULT_PRIVACY_PRESETS = ('topbar', 'uid', 'chat')
DEFAULT_PRIVACY_LABELS = [PRIVACY_REGION_LABELS[name] for name in DEFAULT_PRIVACY_PRESETS]

privacy_mask_option = ConfigOption(
    'Screenshot Privacy',
    {
        MASK_ENABLED_KEY: True,
        MASK_REGIONS_KEY: list(DEFAULT_PRIVACY_LABELS),
    },
    description=(
        'Mosaic private areas in screenshots saved by ok-script and images sent by '
        'notifications. Game recognition still uses the original image. Template '
        'captures, logs, and reports are not masked; do not share unmasked '
        'template-capture images.'
    ),
    config_type={
        MASK_ENABLED_KEY: {},
        MASK_REGIONS_KEY: {
            'type': 'multi_selection',
            'options': list(PRIVACY_REGION_LABELS.values()),
        },
    },
    config_description={
        MASK_ENABLED_KEY: (
            'Masks private areas in auto-saved, click, manual, and MCP screenshots '
            'and in images sent by notifications. Game recognition still uses the '
            'original image. Template captures, logs, and reports are not masked; '
            'do not share unmasked template-capture images.'
        ),
        MASK_REGIONS_KEY: (
            'Choose regions to mosaic: the top bar (nickname / currency), UID / '
            'watermark in the lower-right corner, chat panel in the lower-left '
            'corner, and minimap in the upper-left corner. The top bar, UID, and '
            'chat panel are masked by default; the minimap is not.'
        ),
    },
)

# Defaults used only when the saved settings are unavailable/corrupt: keep the
# mask on so a configuration error does not silently publish private pixels.
_FALLBACK_CONFIG = {
    MASK_ENABLED_KEY: True,
    MASK_REGIONS_KEY: list(DEFAULT_PRIVACY_LABELS),
}

_installed_global_config = None


def _label_to_preset(label):
    if label in PRIVACY_REGION_LABELS:
        return label
    for preset, text in PRIVACY_REGION_LABELS.items():
        if label == text:
            return preset
        if label in (text.lower(), text.casefold()):
            return preset
    return None


def privacy_regions(config=None):
    """Return absolute-independent mask tuples for the given settings mapping."""
    if config is None:
        return tuple(parse_region(name) for name in DEFAULT_PRIVACY_PRESETS)
    if not bool(config.get(MASK_ENABLED_KEY, True)):
        return ()
    raw = config.get(MASK_REGIONS_KEY, DEFAULT_PRIVACY_LABELS)
    if isinstance(raw, str):
        raw = [raw]
    if raw is None:
        raw = DEFAULT_PRIVACY_LABELS
    presets = [_label_to_preset(item) for item in raw]
    presets = [name for name in presets if name]
    if raw and not presets:
        # Unknown/corrupt saved values: fail closed with the privacy defaults.
        presets = list(DEFAULT_PRIVACY_PRESETS)
    return tuple(parse_region(name) for name in presets)


def mask_frame(image, config=None):
    """Return a masked copy of a BGR/RGB ndarray or PIL image; never mutate input.

    With privacy disabled (or no region selected) the original object is
    returned as-is, which is safe because callers never modify it in place.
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
        # pixels; convert to a real colour array before mosaicking.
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
