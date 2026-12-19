"""Integrate the update source controls into the app update card.

Update sources are automatic: a saved MirrorChyan CD-KEY selects MirrorChyan,
otherwise GitHub is used (through the optional custom mirror when configured).
There is no manual source picker.  Keep the built-in CD-KEY validation and
MirrorChyan query controls visible inside the app update section instead of a
separate source section.
"""
from __future__ import annotations

from ok import Logger

from src.ui_patch_guard import UPDATE_SOURCE_UI_REQUIREMENTS, guard_ui_patch

logger = Logger.get_logger(__name__)

_installed = False


def install_update_source_ui():
    """Patch the built-in update-source card once; safe to call repeatedly."""
    global _installed
    if _installed:
        return True
    if not guard_ui_patch("update-source controls", UPDATE_SOURCE_UI_REQUIREMENTS):
        return False
    try:
        from ok.ui.qt.about import AboutTab as about_ui
        from ok.ui.qt.about import MirrorChyan as mirror_ui
    except Exception as error:
        logger.debug(f'update-source card unavailable; source-specific controls not installed: {error}')
        return False

    card_type = mirror_ui.MirrorChyanCard
    original_show_source_hint = card_type._show_source_hint
    original_about_init = about_ui.AboutTab.__init__

    def show_source_controls(self):
        for widget in (self.cdk_edit, self.save_button, self.buy_button):
            widget.setVisible(True)
        original_show_source_hint(self)

    def merge_source_card(tab):
        update_card = getattr(tab, 'update_card', None)
        source_card = getattr(tab, 'mirrorchyan_card', None)
        update_layout = update_card.layout() if update_card is not None else None
        if source_card is None or update_layout is None:
            return False
        section = next(
            (item for item in getattr(tab, 'sections', ())
             if getattr(item, 'widget', None) is source_card),
            None,
        )
        if section is not None:
            tab.vBoxLayout.removeWidget(section)
            tab.sections.remove(section)
            section.hide()
            section.deleteLater()
        source_layout = source_card.layout()
        if source_layout is not None and source_layout.count():
            # The source picker is no longer needed.  Keep its widgets alive
            # because the upstream card's validation/refresh methods use them.
            picker_item = source_layout.itemAt(0)
            picker_layout = picker_item.layout()
            if picker_layout is not None:
                while picker_layout.count():
                    widget = picker_layout.takeAt(0).widget()
                    if widget is not None:
                        widget.hide()
                source_layout.removeItem(picker_item)
        source_card.setParent(update_card)
        # [version controls, CD-KEY controls, custom GitHub mirror, changelog].
        update_layout.insertWidget(1, source_card)
        source_card.show()
        return True

    def init_with_merged_source(self, *args, **kwargs):
        original_about_init(self, *args, **kwargs)
        try:
            merge_source_card(self)
        except Exception as error:
            logger.error(f'could not merge update source controls into app update: {error}')

    def automatic_source(info):
        return False

    card_type._show_source_hint = show_source_controls
    mirror_ui.should_choose_source = automatic_source
    about_ui.should_choose_source = automatic_source
    about_ui.AboutTab.__init__ = init_with_merged_source
    _installed = True
    logger.info('merged automatic update source controls into the app update card')
    return True
