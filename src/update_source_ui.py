"""Keep MirrorChyan-only controls out of the GitHub update view.

The built-in About card always shows its CD-KEY field, even when another
update source is selected.  The app and the source checkout both use that
card, so hide the MirrorChyan-only controls whenever GitHub is selected while
preserving any already-saved CD-KEY for the next switch back.
"""
from __future__ import annotations

from ok import Logger

logger = Logger.get_logger(__name__)

_installed = False


def install_update_source_ui():
    """Patch the built-in update-source card once; safe to call repeatedly."""
    global _installed
    if _installed:
        return True
    try:
        from ok.ui.qt.about import MirrorChyan as mirror_ui
    except Exception as error:
        logger.debug(f'update-source card unavailable; source-specific controls not installed: {error}')
        return False

    card_type = mirror_ui.MirrorChyanCard
    original_show_source_hint = card_type._show_source_hint

    def show_controls_for_selected_source(self):
        mirrorchyan_selected = self.selected_source() == mirror_ui.MIRRORCHYAN
        for widget in (self.cdk_edit, self.save_button, self.buy_button):
            widget.setVisible(mirrorchyan_selected)
        if mirrorchyan_selected:
            original_show_source_hint(self)
        else:
            # A saved MirrorChyan CD-KEY is not relevant while GitHub is active.
            # Hide the message without deleting the saved value.
            self._set_status('')

    card_type._show_source_hint = show_controls_for_selected_source
    _installed = True
    logger.info('installed source-specific update controls on the About page')
    return True
