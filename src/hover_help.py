"""Keep settings pages compact with explanations behind question-mark icons.

The text stays on the original labels so translations, tests, and any future
copy changes keep a single source. The installed controller draws the
theme-aware card only while the pointer is over a help icon in task settings or
global settings. Navigation entries and task-list rows keep their native Qt
tooltips; task and tab introductions remain ordinary visible caption text.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QParallelAnimationGroup,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    Qt as QtGui,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QWidget,
)

from ok.ui.qt.kit import theme
from ok.ui.qt.kit.icons import icon


def merge_help(*parts: object) -> str:
    """Join distinct help paragraphs without repeating an existing tooltip."""
    unique: list[str] = []
    for part in parts:
        text = str(part).strip() if part is not None else ""
        if text and text not in unique:
            unique.append(text)
    return "\n\n".join(unique)


def append_tooltip(widget, *parts: object) -> str:
    """Append help to a widget's existing tooltip, preserving its own text."""
    if widget is None:
        return ""
    text = merge_help(widget.toolTip(), *parts)
    if text and widget.toolTip() != text:
        widget.setToolTip(text)
    return text


def attach_hover_help(widgets: Iterable, *parts: object) -> str:
    """Attach the same merged help to every widget in a collection."""
    text = merge_help(*parts)
    if not text:
        return ""
    for widget in widgets:
        append_tooltip(widget, text)
    return text


def move_description_to_hover(row, *extra: object) -> str:
    """Hide a SettingRow description and put it behind a help icon by its title."""
    label = getattr(row, "description_label", None)
    description = label.text().strip() if label is not None else ""
    text = merge_help(description, *extra)
    if not text:
        return ""
    cue = getattr(row, "_ok_spa_help_cue", None)
    if cue is not None:
        cue.setToolTip(merge_help(cue.toolTip(), text))
        cue.setAccessibleName(cue.toolTip())
    else:
        title = getattr(row, "title_label", None)
        if title is not None:
            from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

            row_layout = row.layout()
            text_layout = (
                row_layout.itemAt(0).layout()
                if row_layout is not None and row_layout.count() > 0 else None
            )
            if isinstance(text_layout, QVBoxLayout):
                title_row = QWidget(row)
                title_row.setObjectName(title.objectName() or "settingTitleRow")
                title_line = QHBoxLayout(title_row)
                title_line.setContentsMargins(0, 0, 0, 0)
                title_line.setSpacing(5)
                cue = HelpCue(title_row)
                cue.setObjectName("settingHelpCue")
                cue.setToolTip(text)
                cue.setAccessibleName(text)
                text_layout.removeWidget(title)
                title_line.addWidget(title)
                title_line.addWidget(cue)
                title_line.addStretch(1)
                text_layout.insertWidget(0, title_row)
                cue.bind(title_row, title, getattr(row, "control", None))
                row._ok_spa_help_cue = cue
            else:
                # Unusual custom row without the kit's text column: keep its
                # explanation reachable through a normal tooltip fallback.
                append_tooltip(title, text)
    if description and label is not None:
        label.hide()
    return text


def _uses_native_tooltip(widget: QWidget) -> bool:
    """Whether the hover-card controller must leave this widget alone.

    Chrome uses Qt's own tooltips. ``_ok_no_hover_help`` marks a direct-action
    control that should stay silent on hover even when an ancestor happens to
    carry an informational tooltip.
    """
    from ok.ui.qt.kit.navigation import NavItem
    from ok.ui.qt.tasks.tasks_page import TaskRow

    current = widget
    while current is not None:
        if (
            isinstance(current, (NavItem, TaskRow))
            or getattr(current, "_ok_native_tooltip", False)
            or getattr(current, "_ok_no_hover_help", False)
        ):
            return True
        current = current.parentWidget()
    # Qt also sends Enter to the ancestor frame when the pointer moves onto
    # a child. A parent with an informational tooltip must not turn that into
    # a card while the pointer is actually over a silent direct-action child.
    try:
        child = widget.childAt(widget.mapFromGlobal(QCursor.pos()))
        while child is not None and child is not widget:
            if (
                getattr(child, "_ok_native_tooltip", False)
                or getattr(child, "_ok_no_hover_help", False)
            ):
                return True
            child = child.parentWidget()
    except (AttributeError, RuntimeError):
        pass
    return False


def _mix(first: QColor, second: QColor, amount: float) -> QColor:
    amount = max(0.0, min(1.0, amount))
    return QColor(
        round(first.red() + (second.red() - first.red()) * amount),
        round(first.green() + (second.green() - first.green()) * amount),
        round(first.blue() + (second.blue() - first.blue()) * amount),
        round(first.alpha() + (second.alpha() - first.alpha()) * amount),
    )


class HelpCue(QWidget):
    """Question-mark icon beside a setting label; it alone owns the help card.

    The icon accepts pointer hover (never keyboard focus), and owns the
    tooltip text consumed by the application-wide card controller. Its bound
    row, title, and control contain no tooltip of their own.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._targets: list[QWidget] = []
        self._hovered: set[int] = set()
        self.setFixedSize(15, 15)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        theme.changed.connect(self.update)

    def bind(self, *widgets) -> None:
        targets = [widget for widget in widgets if widget is not None]
        for widget in targets:
            widget.installEventFilter(self)
        self._targets = targets
        self._hovered.clear()
        self.update()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Enter:
            if watched in self._targets:
                self._hovered.add(id(watched))
                self.update()
        elif event.type() == QEvent.Type.Leave:
            self._hovered.discard(id(watched))
            self.update()
        return False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        active = bool(self._hovered)
        color = QColor(theme.accent() if active else theme.color("text_tertiary"))
        painter.setOpacity(0.96 if active else 0.62)
        icon("help", color, 1.45).paint(painter, self.rect())
        painter.end()


class HoverTipPopup(QWidget):
    """Frameless tooltip card with a heading, secondary copy, and overflow scroll.

    Like the MaaPetit help tooltip, it opens above its trigger and centers
    horizontally on it. The card itself is the whole surface: there is no
    pointer or triangle to misalign with the question mark.
    """

    MAX_WIDTH = 384
    MIN_CARD_WIDTH = 196
    MAX_HEIGHT = 336
    PAD_X = 12
    PAD_Y = 9
    RADIUS = 10
    TIP_OFFSET = 6
    SHADOW_PAD = 24
    SCREEN_MARGIN = 10
    TITLE_PX = 13
    BODY_PX = 12
    PARAGRAPH_GAP = 6

    def __init__(self):
        flags = (
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._doc: QTextDocument | None = None
        self._body = QRectF()
        self._bubble = QRectF()
        self._placed_above = False
        self._scroll = 0.0
        self._max_scroll = 0.0
        self._drag_offset: float | None = None
        self._rich = False
        self._final_pos = QPoint()
        self._group: QParallelAnimationGroup | None = None
        self._surface = QColor(255, 255, 255)
        self._outline = QColor(212, 212, 216)
        self._shadow = QGraphicsDropShadowEffect(self)
        self.setGraphicsEffect(self._shadow)
        self._apply_theme()

    def _apply_theme(self) -> None:
        surface = QColor(theme.color("surface_alt"))
        raised = QColor(theme.color("control_hover"))
        self._surface = _mix(surface, raised, 0.5)
        self._outline = QColor(theme.color("border_strong"))
        self._shadow.setBlurRadius(28)
        self._shadow.setOffset(0, 8)
        self._shadow.setColor(QColor(0, 0, 0, 168 if theme.is_dark() else 58))

    @staticmethod
    def _font(pixel_size: int, *, bold: bool = False) -> QFont:
        font = QFont(QApplication.font())
        font.setPixelSize(pixel_size)
        font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        return font

    @classmethod
    def _paragraphs(cls, text: str) -> list[str]:
        blocks = re.split(r"\n\s*\n", text.strip())
        return [re.sub(r"\s*\n\s*", " ", block.strip()) for block in blocks if block.strip()]

    def _preferred_width(self, text: str) -> int:
        if QtGui.mightBeRichText(text):
            document = QTextDocument(self)
            document.setDocumentMargin(0)
            document.setDefaultStyleSheet(f"* {{ color: {QColor(theme.color('text_secondary')).name()}; }}")
            document.setHtml(text)
            return math.ceil(max(0.0, document.idealWidth()))
        paragraphs = self._paragraphs(text)
        widest = 0.0
        for index, paragraph in enumerate(paragraphs):
            heading = index == 0 and len(paragraphs) > 1
            font = self._font(self.TITLE_PX, bold=heading) if heading else self._font(self.BODY_PX)
            widest = max(widest, QFontMetricsF(font).horizontalAdvance(paragraph))
        return math.ceil(widest)

    def _build_document(self, text: str, width: int) -> QTextDocument:
        document = QTextDocument(self)
        document.setDocumentMargin(0)
        self._rich = QtGui.mightBeRichText(text)
        if self._rich:
            document.setDefaultFont(self._font(self.BODY_PX))
            document.setDefaultStyleSheet(
                f"* {{ color: {QColor(theme.color('text_secondary')).name()}; }}"
            )
            document.setHtml(text)
            document.setTextWidth(width)
            return document
        primary = QColor(theme.color("text"))
        secondary = QColor(theme.color("text_secondary"))
        paragraphs = self._paragraphs(text)
        cursor = QTextCursor(document)
        for index, paragraph in enumerate(paragraphs):
            heading = index == 0 and len(paragraphs) > 1
            if index:
                block_format = QTextBlockFormat()
                block_format.setTopMargin(self.PARAGRAPH_GAP)
                block_format.setLineHeight(
                    160,
                    QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
                )
                cursor.insertBlock(block_format)
            char_format = QTextCharFormat()
            if heading:
                char_format.setFont(self._font(self.TITLE_PX, bold=True))
                char_format.setForeground(primary)
            else:
                char_format.setFont(self._font(self.BODY_PX))
                char_format.setForeground(secondary)
            cursor.insertText(paragraph, char_format)
        # Paragraph formats apply to existing blocks; configure them after the
        # text exists so the first block and inserted blocks share line metrics.
        block = document.begin()
        while block.isValid():
            block_cursor = QTextCursor(block)
            block_format = block_cursor.blockFormat()
            block_format.setLineHeight(
                160,
                QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
            )
            block_cursor.setBlockFormat(block_format)
            block = block.next()
        document.setTextWidth(width)
        return document

    def _shape_path(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(self._bubble, self.RADIUS, self.RADIUS)
        return path

    def _scrollbar_rects(self) -> tuple[QRectF, QRectF] | None:
        if self._max_scroll <= 0 or self._doc is None:
            return None
        doc_height = max(1.0, float(self._doc.size().height()))
        track = QRectF(
            self._bubble.right() - 7.0,
            self._body.top() + 1.0,
            3.0,
            max(1.0, self._body.height() - 2.0),
        )
        thumb_height = max(24.0, track.height() * min(1.0, self._body.height() / doc_height))
        travel = max(0.0, track.height() - thumb_height)
        thumb_y = track.top() + travel * (self._scroll / self._max_scroll)
        return track, QRectF(track.left(), thumb_y, track.width(), min(track.height(), thumb_height))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        shape = self._shape_path()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._surface)
        painter.drawPath(shape)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self._outline, 1.0))
        painter.drawPath(shape)
        if self._doc is not None:
            painter.save()
            painter.setClipRect(self._body)
            painter.translate(self._body.left(), self._body.top() - self._scroll)
            self._doc.drawContents(painter)
            painter.restore()
        scrollbar = self._scrollbar_rects()
        if scrollbar is not None:
            track, thumb = scrollbar
            track_color = QColor(self._outline)
            track_color.setAlpha(70)
            thumb_color = QColor(theme.color("text_tertiary"))
            thumb_color.setAlpha(165)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(track_color)
            painter.drawRoundedRect(track, 1.5, 1.5)
            painter.setBrush(thumb_color)
            painter.drawRoundedRect(thumb, 1.5, 1.5)
        painter.end()

    @property
    def scrollable(self) -> bool:
        return self._max_scroll > 0

    def scroll_by(self, angle_delta_y: float) -> bool:
        if self._max_scroll <= 0:
            return False
        new_scroll = max(0.0, min(self._max_scroll, self._scroll - angle_delta_y * 0.5))
        if abs(new_scroll - self._scroll) > 0.01:
            self._scroll = new_scroll
            self.update()
        return True

    def begin_drag(self, position: QPointF) -> bool:
        """Start dragging the scrollbar thumb, or recenter it on a track click."""
        scrollbar = self._scrollbar_rects()
        if scrollbar is None:
            return False
        track, thumb = scrollbar
        if not track.adjusted(-4.0, 0.0, 4.0, 0.0).contains(position):
            return False
        if thumb.contains(position):
            self._drag_offset = position.y() - thumb.top()
        else:
            # Clicking elsewhere on the track centers and starts dragging it.
            self._drag_offset = thumb.height() / 2.0
            self._drag_to(position)
        return True

    def drag_to(self, position: QPointF) -> None:
        if self._drag_offset is None or self._max_scroll <= 0:
            return
        scrollbar = self._scrollbar_rects()
        if scrollbar is None:
            return
        track, thumb = scrollbar
        travel = track.height() - thumb.height()
        if travel <= 0:
            return
        thumb_top = max(
            track.top(),
            min(track.bottom() - thumb.height(), position.y() - self._drag_offset),
        )
        self._scroll = (thumb_top - track.top()) / travel * self._max_scroll
        self.update()

    def end_drag(self) -> None:
        self._drag_offset = None

    def stop_animation(self) -> None:
        if self._group is not None:
            self._group.stop()
            self._group.deleteLater()
            self._group = None
        self.setWindowOpacity(1.0)

    def hide_popup(self) -> None:
        self.stop_animation()
        self._drag_offset = None
        self.hide()

    def show_help(
        self,
        text: str,
        anchor: QRect,
        *,
        owner: QWidget | None = None,
    ) -> None:
        """Place the card around ``anchor`` (global pixel rect) and show it."""
        text = text.strip()
        if not text:
            self.hide_popup()
            return
        self.stop_animation()
        self._apply_theme()
        anchor_rect = QRectF(anchor)
        screen = QGuiApplication.screenAt(anchor.center())
        if screen is None and owner is not None:
            screen = owner.screen()
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else anchor

        max_content = self.MAX_WIDTH - 2 * self.PAD_X
        min_content = self.MIN_CARD_WIDTH - 2 * self.PAD_X
        desired = self._preferred_width(text)
        content_width = max(min_content, min(max_content, desired))
        document = self._build_document(text, content_width)
        doc_height = max(1.0, float(document.size().height()))
        needed_bubble_h = doc_height + 2 * self.PAD_Y

        above_capacity = (
            anchor_rect.top()
            - self.TIP_OFFSET
            - (available.top() + self.SCREEN_MARGIN)
        )
        below_capacity = (
            available.bottom() + 1.0
            - self.SCREEN_MARGIN
            - (anchor_rect.bottom() + self.TIP_OFFSET)
        )
        # Match MaaPetit's help tooltip: open above the question mark. Flip
        # below only when there is not enough room above, then cap the card to
        # whichever side has more space (its long copy scrolls inside).
        if needed_bubble_h <= above_capacity:
            place_above = True
        elif needed_bubble_h <= below_capacity:
            place_above = False
        else:
            place_above = above_capacity >= below_capacity
        capacity = above_capacity if place_above else below_capacity
        max_bubble_h = max(40.0, min(float(self.MAX_HEIGHT), capacity))
        body_height = min(doc_height, max(1.0, max_bubble_h - 2 * self.PAD_Y))
        bubble_w = content_width + 2 * self.PAD_X
        bubble_h = body_height + 2 * self.PAD_Y
        outer_w = bubble_w + 2 * self.SHADOW_PAD
        outer_h = bubble_h + 2 * self.SHADOW_PAD

        if place_above:
            bubble_global_top = anchor_rect.top() - self.TIP_OFFSET - bubble_h
        else:
            bubble_global_top = anchor_rect.bottom() + self.TIP_OFFSET
        bubble_top = self.SHADOW_PAD
        outer_top = round(bubble_global_top - self.SHADOW_PAD)

        # Keep the question mark as the horizontal axis of the card while
        # preserving the vertical placement above (or below) it. Clamp only
        # near a screen edge so the whole card remains visible.
        ideal_left = anchor_rect.center().x() - bubble_w / 2.0
        min_left = available.left() + self.SCREEN_MARGIN
        max_left = available.right() + 1.0 - self.SCREEN_MARGIN - bubble_w
        bubble_left = round(max(min_left, min(max_left, ideal_left)))
        outer_left = bubble_left - self.SHADOW_PAD

        bubble = QRectF(self.SHADOW_PAD, bubble_top, bubble_w, bubble_h)
        body = QRectF(
            self.SHADOW_PAD + self.PAD_X,
            bubble_top + self.PAD_Y,
            content_width,
            body_height,
        )

        self._doc = document
        self._bubble = bubble
        self._body = body
        self._placed_above = place_above
        self._scroll = 0.0
        self._max_scroll = max(0.0, math.ceil(doc_height - body_height))
        self._drag_offset = None
        self._final_pos = QPoint(outer_left, outer_top)
        final_geometry = QRect(self._final_pos, QSize(outer_w, math.ceil(outer_h)))
        self.setGeometry(final_geometry)

        animated = QGuiApplication.platformName() != "offscreen"
        if animated:
            self.setWindowOpacity(0.0)
            self.move(self._final_pos + QPoint(0, 4 if place_above else -4))
            self.show()
            self.raise_()
            group = QParallelAnimationGroup(self)
            opacity = QPropertyAnimation(self, b"windowOpacity")
            opacity.setDuration(130)
            opacity.setStartValue(0.0)
            opacity.setEndValue(1.0)
            opacity.setEasingCurve(QEasingCurve.Type.OutCubic)
            slide = QPropertyAnimation(self, b"pos")
            slide.setDuration(130)
            slide.setStartValue(self._final_pos + QPoint(0, 4 if place_above else -4))
            slide.setEndValue(self._final_pos)
            slide.setEasingCurve(QEasingCurve.Type.OutCubic)
            group.addAnimation(opacity)
            group.addAnimation(slide)
            group.finished.connect(self._animation_finished)
            self._group = group
            group.start()
        else:
            self.show()
            self.raise_()
            self.update()

    def _animation_finished(self) -> None:
        if self._group is not None:
            self._group.deleteLater()
            self._group = None
        self.setWindowOpacity(1.0)
        self.move(self._final_pos)
        self.update()


class HoverHelpController(QObject):
    """Application-wide event filter that renders hover help with HoverTipPopup."""

    SHOW_DELAY_MS = 300
    HIDE_DELAY_MS = 90

    def __init__(self, app: QApplication):
        super().__init__(app)
        self._app = app
        self.popup = HoverTipPopup()
        self.show_delay_ms = self.SHOW_DELAY_MS
        self.hide_delay_ms = self.HIDE_DELAY_MS
        self._active_text = ""
        self._target: QWidget | None = None
        self._pending_target: QWidget | None = None
        self._pending_text = ""
        self._keyboard_visible = False
        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.timeout.connect(self._show_pending)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._hide_due)
        theme.changed.connect(self.dismiss)
        app.installEventFilter(self)

    @property
    def visible(self) -> bool:
        return self.popup.isVisible()

    @property
    def text(self) -> str:
        return self._active_text

    def _alive(self, widget: QWidget | None) -> bool:
        if widget is None:
            return False
        try:
            widget.toolTip()
            return True
        except RuntimeError:
            return False

    def _resolve(self, widget) -> tuple[QWidget, str] | None:
        if _uses_native_tooltip(widget):
            return None
        current = widget
        while current is not None and current is not self.popup:
            try:
                text = current.toolTip().strip()
                if text:
                    return current, text
                current = current.parentWidget()
            except (AttributeError, RuntimeError):
                return None
        return None

    def _start_show(self, target: QWidget, text: str, *, keyboard: bool) -> None:
        self._stop_timers()
        self._show_timer.stop()
        if self.popup.isVisible() and text == self._active_text and (
            self._target is target or not keyboard
        ):
            self._keyboard_visible = keyboard or self._keyboard_visible
            return
        self.popup.hide_popup()
        self._active_text = ""
        self._pending_target = target
        self._pending_text = text
        self._keyboard_visible = keyboard
        if keyboard or self.show_delay_ms <= 0:
            self._show_pending()
        else:
            self._show_timer.start(self.show_delay_ms)

    def _show_pending(self) -> None:
        target = self._pending_target
        if not self._alive(target) or not target.isVisible():
            return
        text = target.toolTip().strip() or self._pending_text
        if not text:
            return
        anchor = QRect(target.mapToGlobal(QPoint(0, 0)), target.size())
        self._active_text = text
        self._target = target
        self._pending_target = None
        self.popup.show_help(text, anchor, owner=target)

    def _stop_timers(self) -> None:
        self._show_timer.stop()
        self._hide_timer.stop()

    def dismiss(self) -> None:
        """Hide immediately and forget pending hover/keyboard state."""
        self._stop_timers()
        self._pending_target = None
        self._pending_text = ""
        self._target = None
        self._active_text = ""
        self._keyboard_visible = False
        self.popup.hide_popup()

    def _pointer_over_target(self) -> bool:
        target = self._target
        if not self._alive(target):
            return False
        local = target.mapFromGlobal(QCursor.pos())
        return target.rect().contains(local)

    def _pointer_over_popup(self) -> bool:
        if not self.popup.isVisible():
            return False
        local = self.popup.mapFromGlobal(QCursor.pos())
        return self.popup.rect().contains(local)

    def _hide_due(self) -> None:
        if self.popup.isVisible():
            if self._keyboard_visible and self._alive(self._target) and self._target.hasFocus():
                return
            # The card is interactive (wheel/drag scrollbar), so crossing from
            # its anchor into the card keeps it open instead of dismissing it.
            if self._pointer_over_target() or self._pointer_over_popup():
                return
            self.dismiss()
        elif self._pending_target is not None:
            target = self._pending_target
            if self._alive(target):
                local = target.mapFromGlobal(QCursor.pos())
                if target.rect().contains(local):
                    return
            self._pending_target = None
            self._pending_text = ""
            self._show_timer.stop()

    def _on_enter(self, widget: QWidget) -> None:
        resolved = self._resolve(widget)
        if resolved is None:
            if self.popup.isVisible():
                self._hide_timer.start(self.hide_delay_ms)
            return
        target, text = resolved
        self._hide_timer.stop()
        if self.popup.isVisible() and target is self._target and text == self._active_text:
            self._keyboard_visible = False
            return
        if (
            not self.popup.isVisible()
            and target is self._pending_target
            and text == self._pending_text
        ):
            # A platform QEvent.ToolTip may arrive while our own delay is
            # still pending. It confirms the hover but must not restart it.
            return
        self._start_show(target, text, keyboard=False)

    def _on_leave(self, widget: QWidget) -> None:
        target = self._target if self.popup.isVisible() else self._pending_target
        if self._alive(target) and (
            widget is target
            or widget.isAncestorOf(target)
            or target.isAncestorOf(widget)
        ):
            self._hide_timer.start(self.hide_delay_ms)

    def _focus_in(self, widget: QWidget) -> None:
        resolved = self._resolve(widget)
        if resolved is None:
            return
        target, text = resolved
        if not target.focusPolicy() & Qt.FocusPolicy.TabFocus:
            return
        self._start_show(target, text, keyboard=True)

    def _focus_out(self, widget: QWidget) -> None:
        target = self._target if self.popup.isVisible() else self._pending_target
        if self._alive(target) and (
            widget is target
            or widget.isAncestorOf(target)
            or target.isAncestorOf(widget)
        ):
            if self._keyboard_visible:
                self.dismiss()

    def eventFilter(self, watched, event):
        try:
            event_type = event.type()
            if watched is self.popup:
                if event_type == QEvent.Type.Enter:
                    self._hide_timer.stop()
                elif event_type == QEvent.Type.Leave:
                    if self.popup.isVisible():
                        self._hide_timer.start(self.hide_delay_ms)
                elif event_type == QEvent.Type.Wheel:
                    delta = getattr(event, "angleDelta", lambda: None)()
                    self.popup.scroll_by(delta.y() if delta is not None else 0.0)
                    return True
                elif event_type == QEvent.Type.MouseButtonPress:
                    # Clicks on the card must not fall through to the settings
                    # beneath it, and must not dismiss while selecting/scrolling.
                    position = getattr(event, "position", None)
                    if position is not None:
                        self.popup.begin_drag(position())
                    return True
                elif event_type == QEvent.Type.MouseMove:
                    if self.popup._drag_offset is not None:
                        position = getattr(event, "position", None)
                        if position is not None:
                            self.popup.drag_to(position())
                    return True
                elif event_type in (
                    QEvent.Type.MouseButtonRelease,
                    QEvent.Type.MouseButtonDblClick,
                ):
                    self.popup.end_drag()
                    return True
                return False
            if event_type == QEvent.Type.ApplicationDeactivate:
                if self.popup.isVisible() or self._pending_target is not None:
                    self.dismiss()
                return False
            if not isinstance(watched, QWidget):
                return False
            if event_type == QEvent.Type.ToolTip:
                resolved = self._resolve(watched)
                if resolved is not None:
                    self._on_enter(watched)
                    return True
            elif event_type == QEvent.Type.Enter:
                self._on_enter(watched)
            elif event_type == QEvent.Type.Leave:
                self._on_leave(watched)
            elif event_type == QEvent.Type.FocusIn:
                self._focus_in(watched)
            elif event_type == QEvent.Type.FocusOut:
                self._focus_out(watched)
            elif event_type == QEvent.Type.Hide:
                target = self._target if self.popup.isVisible() else self._pending_target
                if self._alive(target) and (
                    watched is target
                    or watched.isAncestorOf(target)
                    or target.isAncestorOf(watched)
                ):
                    self.dismiss()
            elif event_type == QEvent.Type.Wheel:
                if self.popup.isVisible():
                    delta = getattr(event, "angleDelta", lambda: None)()
                    if delta is not None and self.popup.scroll_by(delta.y()):
                        return True
                    self.dismiss()
                elif self._pending_target is not None:
                    self.dismiss()
            elif event_type == QEvent.Type.MouseButtonPress:
                if self.popup.isVisible() or self._pending_target is not None:
                    self.dismiss()
            elif event_type in (
                QEvent.Type.KeyPress,
                QEvent.Type.WindowDeactivate,
            ):
                if self.popup.isVisible() or self._pending_target is not None:
                    self.dismiss()
        except RuntimeError:
            return False
        return False


def install_hover_help() -> HoverHelpController | None:
    """Install the single app-wide hover-card controller, if a GUI exists."""
    app = QApplication.instance()
    if app is None:
        return None
    controller = getattr(app, "_ok_spa_hover_help", None)
    if controller is not None:
        try:
            controller.visible  # A deleted Qt child raises RuntimeError.
            return controller
        except RuntimeError:
            pass
    controller = HoverHelpController(app)
    app._ok_spa_hover_help = controller
    return controller
