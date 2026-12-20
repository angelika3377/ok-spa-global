"""Isolated checks for the theme-aware hover-help card and its controller."""
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestHoverHelp(unittest.TestCase):
    def test_hover_card_behaviour_and_scrolling(self):
        script = textwrap.dedent(
            r"""
            import os
            os.environ['QT_QPA_PLATFORM'] = 'offscreen'

            from PySide6.QtCore import (
                QCoreApplication, QEvent, QEventLoop, QPoint, QPointF, QRect,
                Qt, QTimer,
            )
            from PySide6.QtGui import (
                QCursor, QFocusEvent, QMouseEvent, QWheelEvent,
            )
            from PySide6.QtWidgets import (
                QApplication, QLabel, QPushButton, QWidget,
            )

            app = QApplication([])
            from ok.ui.qt.kit import theme
            from src.hover_help import (
                HoverTipPopup, install_hover_help, merge_help,
            )

            assert merge_help(' Title ', '', None, 'Body', 'Title') == (
                'Title\n\nBody'
            )

            def wait(ms):
                loop = QEventLoop()
                QTimer.singleShot(ms, loop.quit)
                loop.exec()
                app.processEvents()

            def send(widget, event):
                return QCoreApplication.sendEvent(widget, event)

            def mouse(kind, widget, position, button, buttons):
                local = QPointF(position)
                global_position = widget.mapToGlobal(local.toPoint()).toPointF()
                return send(widget, QMouseEvent(
                    kind, local, global_position, button, buttons,
                    Qt.KeyboardModifier.NoModifier,
                ))

            host = QWidget()
            host.setGeometry(20, 20, 620, 520)
            row = QWidget(host)
            row.setGeometry(40, 80, 240, 32)
            row.setToolTip(
                'Shared setting\n\n' + '\n\n'.join(
                    f'Explains option detail {number}: this paragraph keeps '
                    'the help copy long enough to need card scrolling.'
                    for number in range(1, 19)
                )
            )
            label = QLabel('Shared setting', row)
            label.setGeometry(0, 0, 240, 32)
            focus = QPushButton('Focusable setting', host)
            focus.setGeometry(40, 150, 180, 32)
            focus.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            focus.setToolTip('Keyboard help')
            host.show()
            app.processEvents()

            controller = install_hover_help()
            assert controller is install_hover_help()
            controller.show_delay_ms = 30
            controller.hide_delay_ms = 25
            popup = controller.popup
            outside = host.mapToGlobal(QPoint(600, 490))
            label_point = label.mapToGlobal(QPoint(20, 16))

            # Descendants inherit the row's help without duplicating its text.
            QCursor.setPos(label_point)
            app.processEvents()
            send(label, QEvent(QEvent.Type.Enter))
            assert controller._pending_target is row
            # The platform's own ToolTip event confirms a pending card and
            # must not restart the show delay.
            send(label, QEvent(QEvent.Type.ToolTip))
            wait(60)
            assert controller.visible and controller._target is row
            assert controller.text.startswith('Shared setting\n\nExplains')
            assert popup.scrollable and popup._max_scroll > 0
            long_card_width = popup.width()
            assert popup.width() <= popup.MAX_WIDTH + 2 * popup.SHADOW_PAD
            assert popup.height() <= popup.MAX_HEIGHT + 2 * popup.SHADOW_PAD
            assert popup._bubble.left() == popup.SHADOW_PAD
            assert popup._bubble.top() >= popup.SHADOW_PAD

            # Card rendering is a rounded opaque surface, not a native yellow box.
            image = popup.grab().toImage()
            assert image.width() == popup.width() and image.height() == popup.height()
            assert image.pixelColor(0, 0).alpha() == 0
            assert image.pixelColor(popup.width() - 1, popup.height() - 1).alpha() == 0
            assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() == 255
            colors = {
                image.pixelColor(x, y).rgba()
                for x in range(30, image.width() - 30, 9)
                for y in range(30, image.height() - 30, 9)
            }
            assert len(colors) >= 3, 'card should paint surface, outline and copy'

            # Crossing onto the card keeps it open while leaving the anchor.
            QCursor.setPos(popup.geometry().center())
            app.processEvents()
            send(popup, QEvent(QEvent.Type.Enter))
            send(label, QEvent(QEvent.Type.Leave))
            wait(55)
            assert controller.visible, 'moving onto the card must not dismiss it'

            center = QPointF(popup.rect().center())
            wheel = QWheelEvent(
                center,
                QPointF(popup.mapToGlobal(popup.rect().center())),
                QPoint(),
                QPoint(0, -120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            assert send(popup, wheel)
            assert abs(popup._scroll - 60.0) < 0.01, popup._scroll

            # The painted thumb is interactive: drag it down to the end.
            track, thumb = popup._scrollbar_rects()
            grab_point = QPointF(thumb.center().x(), thumb.center().y() + 1)
            assert send(popup, QMouseEvent(
                QEvent.Type.MouseButtonPress, grab_point,
                popup.mapToGlobal(grab_point.toPoint()).toPointF(),
                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            ))
            assert popup._drag_offset is not None
            end_point = QPointF(grab_point.x(), track.bottom())
            assert send(popup, QMouseEvent(
                QEvent.Type.MouseMove, end_point,
                popup.mapToGlobal(end_point.toPoint()).toPointF(),
                Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            ))
            assert abs(popup._scroll - popup._max_scroll) < 0.01
            assert controller.visible
            assert send(popup, QMouseEvent(
                QEvent.Type.MouseButtonRelease, end_point,
                popup.mapToGlobal(end_point.toPoint()).toPointF(),
                Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            ))
            assert popup._drag_offset is None

            # The title above is only a heading when copy has paragraphs.
            body_block = popup._doc.begin().next()
            assert body_block.blockFormat().lineHeight() == 160

            QCursor.setPos(outside)
            app.processEvents()
            send(popup, QEvent(QEvent.Type.Leave))
            wait(50)
            assert not controller.visible, 'leaving both anchor and card hides it'

            # Keyboard focus opens immediately and stays open away from pointer.
            send(focus, QFocusEvent(QEvent.Type.FocusIn))
            assert controller.visible and controller.text == 'Keyboard help'
            assert controller._keyboard_visible
            QCursor.setPos(outside)
            app.processEvents()
            wait(45)
            assert controller.visible
            send(focus, QFocusEvent(QEvent.Type.FocusOut))
            assert not controller.visible

            # A click elsewhere, a hidden anchor, and theme changes dismiss it.
            QCursor.setPos(label_point)
            app.processEvents()
            send(label, QEvent(QEvent.Type.Enter))
            wait(60)
            assert controller.visible
            send(host, QMouseEvent(
                QEvent.Type.MouseButtonPress, QPointF(590, 480),
                host.mapToGlobal(QPoint(590, 480)).toPointF(),
                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            ))
            assert not controller.visible

            send(focus, QFocusEvent(QEvent.Type.FocusIn))
            assert controller.visible
            focus.hide()
            app.processEvents()
            assert not controller.visible
            focus.show()
            app.processEvents()
            send(focus, QFocusEvent(QEvent.Type.FocusIn))
            assert controller.visible
            theme.changed.emit()
            assert not controller.visible

            # Standalone placement, rich copy and theme repaint.
            short = HoverTipPopup()
            screen = app.primaryScreen().availableGeometry()
            near_bottom = QRect(screen.center().x() - 30, screen.bottom() - 40, 60, 22)
            short.show_help('A short tip', near_bottom)
            app.processEvents()
            assert short._placed_above, 'near the screen bottom the card still opens above'
            assert short._shape_path().boundingRect() == short._bubble, (
                'the whole card is a rounded surface without an arrow'
            )
            assert short.width() < long_card_width, (short.size(), long_card_width)
            bottom_in_global = short._final_pos.y() + short._bubble.bottom()
            gap = near_bottom.top() - bottom_in_global
            assert abs(gap - short.TIP_OFFSET) <= 0.5, (gap, short.TIP_OFFSET)
            bubble_left = short._final_pos.x() + short._bubble.left()
            assert abs(
                bubble_left + short._bubble.width() / 2.0
                - (near_bottom.x() + near_bottom.width() / 2.0)
            ) <= 0.5
            assert short._bubble.width() >= short.MIN_CARD_WIDTH
            assert short._bubble.width() <= short.MAX_WIDTH
            short.hide_popup()

            near_top = QRect(screen.center().x() - 30, screen.top() + 20, 60, 22)
            short.show_help('A short tip', near_top)
            app.processEvents()
            assert not short._placed_above, 'near the screen top the card flips below'
            assert short._shape_path().boundingRect() == short._bubble
            top_in_global = short._final_pos.y() + short._bubble.top()
            # QRect.bottom() is inclusive; the anchor's bottom edge is +1.
            gap = top_in_global - (near_top.bottom() + 1)
            assert abs(gap - short.TIP_OFFSET) <= 0.5, (gap, short.TIP_OFFSET)
            bubble_left = short._final_pos.x() + short._bubble.left()
            assert abs(
                bubble_left + short._bubble.width() / 2.0
                - (near_top.x() + near_top.width() / 2.0)
            ) <= 0.5
            short.hide_popup()

            # In the middle of the screen the card opens above its trigger and
            # centers horizontally on it, without a pointer triangle.
            near_middle = QRect(
                screen.center().x() - 30, screen.center().y() - 11, 60, 22,
            )
            short.show_help('A short tip', near_middle)
            app.processEvents()
            assert short._placed_above
            bottom_in_global = short._final_pos.y() + short._bubble.bottom()
            gap = near_middle.top() - bottom_in_global
            assert abs(gap - short.TIP_OFFSET) <= 0.5, (gap, short.TIP_OFFSET)
            bubble_left = short._final_pos.x() + short._bubble.left()
            assert abs(
                bubble_left + short._bubble.width() / 2.0
                - (near_middle.x() + near_middle.width() / 2.0)
            ) <= 0.5
            assert short._shape_path().boundingRect() == short._bubble
            short.hide_popup()

            # A trigger at the right edge keeps the whole bubble on screen.
            near_right = QRect(screen.right() - 20, screen.center().y() - 11, 16, 22)
            short.show_help('A short tip', near_right)
            app.processEvents()
            assert short._placed_above
            bubble_left = short._final_pos.x() + short._bubble.left()
            bubble_right = bubble_left + short._bubble.width()
            assert bubble_left <= near_right.left()
            assert bubble_right <= screen.right() + 1
            assert abs(bubble_right - (screen.right() + 1 - short.SCREEN_MARGIN)) <= 0.5
            assert short._shape_path().boundingRect() == short._bubble
            short.hide_popup()

            # Centering changes only x; an above card near the top keeps its
            # original vertical position, and a long card centers as well.
            near_top_left = QRect(screen.left() + 150, screen.top() + 20, 16, 22)
            short.show_help('A short tip', near_top_left)
            app.processEvents()
            assert not short._placed_above
            bubble_left = short._final_pos.x() + short._bubble.left()
            assert abs(
                bubble_left + short._bubble.width() / 2.0
                - (near_top_left.x() + near_top_left.width() / 2.0)
            ) <= 0.5
            top_in_global = short._final_pos.y() + short._bubble.top()
            gap = top_in_global - (near_top_left.bottom() + 1)
            assert abs(gap - short.TIP_OFFSET) <= 0.5
            short.hide_popup()

            near_middle = QRect(
                screen.center().x() - 30, screen.center().y() - 11, 60, 22,
            )
            short.show_help('A much longer tip that keeps this help card wide ' * 4, near_middle)
            app.processEvents()
            assert short._placed_above
            bubble_left = short._final_pos.x() + short._bubble.left()
            assert abs(
                bubble_left + short._bubble.width() / 2.0
                - (near_middle.x() + near_middle.width() / 2.0)
            ) <= 0.5
            bottom_in_global = short._final_pos.y() + short._bubble.bottom()
            gap = near_middle.top() - bottom_in_global
            assert abs(gap - short.TIP_OFFSET) <= 0.5
            short.hide_popup()

            rich_html = (
                '<h3>Section title</h3><p>Lead <b>copy</b> for the setting.</p>'
                '<ul><li>First point</li><li>Second point</li></ul>'
            )
            rich = HoverTipPopup()
            rich.show_help(rich_html, QRect(screen.center().x(), screen.center().y(), 80, 24))
            app.processEvents()
            assert rich._rich and rich._doc is not None
            assert 'Section title' in rich._doc.toPlainText()
            assert 'Second point' in rich._doc.toPlainText()
            assert not rich.grab().isNull()
            rich.hide_popup()

            # Long rich copy stays within the safe card bounds and scrolls.
            long_rich = '<p>' + ('Long rich explanation. ' * 120) + '</p>'
            rich.show_help(long_rich, QRect(screen.center().x(), screen.center().y(), 80, 24))
            app.processEvents()
            assert rich.scrollable
            assert rich.width() <= rich.MAX_WIDTH + 2 * rich.SHADOW_PAD
            assert rich.height() <= rich.MAX_HEIGHT + 2 * rich.SHADOW_PAD
            rich.hide_popup()
            print('HOVER_HELP_OK')
            """
        )
        env = os.environ.copy()
        env['QT_QPA_PLATFORM'] = 'offscreen'
        env['PYTHONIOENCODING'] = 'utf-8'
        result = subprocess.run(
            [sys.executable, '-c', script],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=90,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + '\n' + result.stderr)
        self.assertIn('HOVER_HELP_OK', result.stdout)


if __name__ == '__main__':
    unittest.main()
