"""Keep Windows' own Acrylic visible instead of ok-script's painted Mica.

ok-script 3.0.27/3.0.28 sets the DWM backdrop of a kit window to
``DWMSBT_TRANSIENTWINDOW`` (Acrylic) for the Acrylic choice, but then
``KitWindow.paintEvent`` repaints everything below the title bar with a copy of
Mica sampled from the desktop wallpaper (``ok.ui.qt.kit.mica.paint_mica``)
under the Mica tint.  Only the title bar keeps the native material, so the
Acrylic setting looks the same as Mica.

DWM already draws the Acrylic backdrop behind the whole extended frame; that
repaint is the only thing covering the frame.  Turning it off lets the kit's
frame tint sit on real Acrylic (title bar, run bar, sidebar and the content
layer's rounded corner), while Mica and None keep their native DWM backdrops.

The page area itself is still covered by ``ContentLayer``: with a backdrop it
paints an opaque sheet (``theme.background("layer")``), so the material only
shows in the frame around it.  For Acrylic the sheet is skipped as well, so the
whole window (frame and pages) shares one native Acrylic backdrop.
"""

from __future__ import annotations

import sys


DEFAULT_WINDOW_MATERIAL = "acrylic"


def install_default_window_material(material: str = DEFAULT_WINDOW_MATERIAL) -> None:
    """Make Acrylic ok-spa's default without overriding an explicit choice.

    ok-script reads its module-level ``DEFAULT_BACKDROP`` when
    ``configs/ui_config.json`` has no valid ``backdrop``.  Keep that fallback on
    Acrylic even if a framework update changes it, and update the live config
    when it was built from the default.  Saved Mica/None choices (including
    legacy MicaEnabled=false) stay untouched.  The preference is not written
    back as if the user had selected it.
    """
    from ok.ui.qt.common import config as ui_config_module

    if material not in ui_config_module.BACKDROPS:
        raise ValueError(f"Unsupported window material: {material!r}")
    ui_config_module.DEFAULT_BACKDROP = material
    current = ui_config_module.cfg
    data = current._read()
    saved = str(data.get("backdrop", "")).lower()
    if saved in ui_config_module.BACKDROPS:
        return
    legacy_on = data.get("mica", (data.get("MainWindow") or {}).get("MicaEnabled", True))
    if not legacy_on or current.backdrop == material:
        return
    current.backdrop = material
    current.theme_changed.emit()


def install_native_acrylic() -> bool:
    """Stop ok-script painting Mica over the window's Acrylic backdrop.

    Returns True once the kit window leaves its body to DWM.  Safe to call
    repeatedly; a no-op on other platforms and on ok-script versions that no
    longer ship the painted-Mica workaround.
    """
    if sys.platform != "win32":
        return False
    from ok.ui.qt.kit.window import KitWindow

    if getattr(KitWindow, "_ok_spa_native_acrylic", False):
        return True
    if not hasattr(KitWindow, "_draws_mica"):
        return False

    def _draws_mica(self):
        return False

    KitWindow._draws_mica = _draws_mica
    KitWindow._ok_spa_native_acrylic = True
    _install_transparent_content_layer()
    return True


def _install_transparent_content_layer() -> bool:
    """Let the native Acrylic backdrop show behind the page area as well.

    The kit paints an opaque sheet on ``ContentLayer`` whenever a backdrop is
    on, leaving only the frame around it translucent.  In Acrylic mode skip
    that sheet; Mica and None keep painting exactly as before.
    """
    from ok.ui.qt.kit.theme import Backdrop, theme
    from ok.ui.qt.kit.window import ContentLayer

    if getattr(ContentLayer, "_ok_spa_transparent_acrylic", False):
        return True
    if not hasattr(ContentLayer, "paintEvent"):
        return False

    original = ContentLayer.__dict__["paintEvent"]
    ContentLayer._ok_spa_original_paint_event = original

    def paintEvent(self, event):
        if theme.backdrop() == Backdrop.ACRYLIC:
            return
        return ContentLayer._ok_spa_original_paint_event(self, event)

    ContentLayer.paintEvent = paintEvent
    ContentLayer._ok_spa_transparent_acrylic = True
    return True
