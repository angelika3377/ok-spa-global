"""A readable changelog view for the About page.

PyAppify supplies release notes as plain strings.  The stock ok-script view
puts every string in one plain label, so long notes arrive with Markdown
markers and lose their hierarchy.  This adapter keeps the original text as
the widget's value and draws it as a themed list of notes instead.
"""
from __future__ import annotations

from dataclasses import dataclass
import html
import re

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ok import Logger
from ok.ui.qt.kit.icons import icon
from ok.ui.qt.kit.labels import Label
from ok.ui.qt.kit.theme import theme

from src.ui_patch_guard import UPDATE_CHANGELOG_UI_REQUIREMENTS, guard_ui_patch
from src.ui_text import tr, uses_simplified_chinese_ui


logger = Logger.get_logger(__name__)
_installed = False


@dataclass(frozen=True)
class ChangelogEntry:
    """One note, optionally with a short heading separated from its body."""

    title: str | None
    body: str


_BULLET = re.compile(r"^\s*(?:[•●▪◦‣∙·]|[-*–—](?=\s))\s*(.*)$")
_MARKDOWN_LEAD = re.compile(
    r"^\*\*(?P<title>[^*\n]{1,48})\*\*\s*(?:[：:]\s*)?(?P<body>\S.*)$"
)
_ZH_LEAD = re.compile(r"^(?P<title>[^：。！？!?；;\n]{1,28})：(?P<body>\S.*)$")
_EN_LEAD = re.compile(r"^(?P<title>[^:。！？!?；;\n]{1,28}):\s+(?P<body>\S.*)$")
_INLINE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|\[(?P<label>[^\]\n]+)\]\((?P<url>[^)\s]+)\)"
    r"|\*\*(?P<bold>[^*\n]+)\*\*"
)
_SAFE_LINK = re.compile(r"^(?:https?://|mailto:)", re.IGNORECASE)
_IMPORTANT_ALERT = re.compile(r"^\[!IMPORTANT\]$", re.IGNORECASE)


def _blockquote_line(line: str) -> tuple[bool, str]:
    """Return whether a line is quoted and its text without ``>`` markers."""

    content = line.lstrip()
    if not content.startswith(">"):
        return False, content.strip()
    while content.startswith(">"):
        content = content[1:].lstrip()
    return True, content.strip()


def _split_lead(note: str) -> ChangelogEntry:
    """Split a short ``标题：说明`` lead-in without guessing at prose."""

    match = _MARKDOWN_LEAD.match(note)
    if match is not None:
        title = match.group("title").strip().rstrip("：:")
        body = match.group("body").strip()
        if title and body:
            return ChangelogEntry(title, body)

    for pattern in (_ZH_LEAD, _EN_LEAD):
        match = pattern.match(note)
        if match is None:
            continue
        title = match.group("title").strip()
        body = match.group("body").strip()
        if not title or not body or len(title) > 28:
            continue
        if not any(char.isalnum() for char in title):
            continue
        if any(marker in title for marker in "*`[]<>"):
            continue
        if re.match(r"^(?:https?|ftp|mailto|www\.)", title, re.IGNORECASE):
            continue
        if title.isascii() and (len(title) > 24 or len(title.split()) > 4):
            continue
        return ChangelogEntry(title, body)

    return ChangelogEntry(None, note)


def parse_notes(text: str) -> list[ChangelogEntry]:
    """Turn PyAppify's notes into display entries, omitting fixed download guidance."""

    text = ("" if text is None else str(text)).replace("\r\n", "\n").replace("\r", "\n")
    groups: list[list[str]] = []
    current: list[str] | None = None
    skipping_important = False
    for raw_line in text.split("\n"):
        if not raw_line.strip():
            current = None
            skipping_important = False
            continue
        bullet = _BULLET.match(raw_line)
        if bullet is not None:
            content = bullet.group(1).strip()
            if content:
                quoted, quoted_text = _blockquote_line(content)
                if _IMPORTANT_ALERT.match(quoted_text):
                    current = None
                    skipping_important = True
                    continue
                if skipping_important:
                    if quoted:
                        # PyAppify joins every release-note line as a separate
                        # bullet, so the alert's quoted lines keep arriving as
                        # bullets until the next real note starts.
                        continue
                    skipping_important = False
                current = [content]
                groups.append(current)
            else:
                current = None
                skipping_important = False
            continue
        quoted, quoted_text = _blockquote_line(raw_line)
        if _IMPORTANT_ALERT.match(quoted_text):
            current = None
            skipping_important = True
            continue
        if skipping_important:
            if quoted:
                continue
            skipping_important = False
        if raw_line[:1].isspace() and current is not None:
            # PyAppify joins wrapped changelog lines with a space already;
            # accept the same indentation convention for other note sources.
            current.append(raw_line.strip())
            continue
        current = [raw_line.strip()]
        groups.append(current)
    return [_split_lead(" ".join(part for part in group if part)) for group in groups if group]


def format_inline(text: str, code_color: str) -> str:
    """Render a small, safe Markdown subset as Qt rich text."""

    parts: list[str] = []
    cursor = 0
    for match in _INLINE.finditer(text):
        parts.append(html.escape(text[cursor:match.start()], quote=False))
        if match.group("code") is not None:
            parts.append(
                '<span style="font-family: Consolas, monospace; color: '
                f'{code_color};">{html.escape(match.group("code"), quote=False)}</span>'
            )
        elif match.group("label") is not None:
            label = html.escape(match.group("label"), quote=False)
            url = match.group("url")
            if _SAFE_LINK.match(url):
                href = html.escape(url, quote=True)
                parts.append(f'<a href="{href}">{label}</a>')
            else:
                parts.append(html.escape(match.group(0), quote=False))
        else:
            parts.append(f'<b>{html.escape(match.group("bold"), quote=False)}</b>')
        cursor = match.end()
    parts.append(html.escape(text[cursor:], quote=False))
    return '<div style="line-height: 140%;">' + "".join(parts) + "</div>"


def _mix(left: QColor, right: QColor, amount: float) -> QColor:
    amount = max(0.0, min(1.0, amount))
    return QColor(
        round(left.red() * (1 - amount) + right.red() * amount),
        round(left.green() * (1 - amount) + right.green() * amount),
        round(left.blue() * (1 - amount) + right.blue() * amount),
    )


def _wrap_label(label: Label) -> None:
    label.setWordWrap(True)
    label.setMinimumWidth(0)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
    label.setOpenExternalLinks(True)
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    policy.setHeightForWidth(True)
    label.setSizePolicy(policy)


class _IconBadge(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)
        theme.changed.connect(self.update)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = theme.accent()
        background = QColor(accent)
        background.setAlphaF(0.18 if theme.is_dark() else 0.11)
        border = QColor(accent)
        border.setAlphaF(0.28 if theme.is_dark() else 0.18)
        painter.setPen(QPen(border, 1))
        painter.setBrush(background)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
        icon("history", accent, stroke_width=1.9).paint(painter, QRect(7, 7, 16, 16))


class _CountChip(Label):
    def __init__(self, parent=None):
        super().__init__("", "caption", parent)
        self.setObjectName("changelogCount")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(24)
        theme.changed.connect(self.update)

    def set_count(self, count: int) -> None:
        if uses_simplified_chinese_ui():
            text = f"{count} 项更新"
        else:
            text = f"{count} update" if count == 1 else f"{count} updates"
        self.setText(text)
        self.setFixedWidth(max(64, self.fontMetrics().horizontalAdvance(text) + 20))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(theme.accent())
        fill.setAlphaF(0.16 if theme.is_dark() else 0.085)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(self.rect()), 12, 12)
        painter.end()
        super().paintEvent(event)


class _GradientRule(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        theme.changed.connect(self.update)

    def paintEvent(self, _event):
        painter = QPainter(self)
        accent = theme.accent()
        border = theme.color("border")
        start = QColor(accent)
        start.setAlphaF(0.42 if theme.is_dark() else 0.34)
        middle = QColor(border)
        middle.setAlphaF(0.95)
        end = QColor(border)
        end.setAlphaF(0.0)
        gradient = QLinearGradient(0, 0, max(1, self.width()), 0)
        gradient.setColorAt(0.0, start)
        gradient.setColorAt(0.32, middle)
        gradient.setColorAt(1.0, end)
        painter.fillRect(self.rect(), gradient)


class _Dot(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(6, 6)
        theme.changed.connect(self.update)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dot = QColor(theme.accent())
        dot.setAlphaF(0.9 if theme.is_dark() else 0.8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(dot)
        painter.drawEllipse(QRectF(self.rect()))


class _NoteRow(QWidget):
    def __init__(self, entry: ChangelogEntry, parent=None):
        super().__init__(parent)
        self.entry = entry
        self._hint_width = 480
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        gutter = QWidget(self)
        gutter.setFixedWidth(30)
        gutter_layout = QVBoxLayout(gutter)
        gutter_layout.setContentsMargins(0, 6, 0, 0)
        gutter_layout.setSpacing(0)
        gutter_layout.addWidget(_Dot(gutter), 0, Qt.AlignmentFlag.AlignHCenter)
        gutter_layout.addStretch(1)
        layout.addWidget(gutter, 0, Qt.AlignmentFlag.AlignTop)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        self.title_label = None
        if entry.title:
            self.title_label = Label("", "strong", self)
            self.title_label.setObjectName("changelogNoteTitle")
            _wrap_label(self.title_label)
            text_layout.addWidget(self.title_label)
        self.body_label = Label("", "secondary" if entry.title else "body", self)
        self.body_label.setObjectName("changelogNoteBody")
        _wrap_label(self.body_label)
        text_layout.addWidget(self.body_label)
        layout.addLayout(text_layout, 1)
        self.apply_theme()

    def minimumSizeHint(self) -> QSize:
        """Word-wrapped labels report their height for the actual row width."""

        base = super().minimumSizeHint()
        width = self.width() if self.width() >= 240 else self._hint_width
        height = self.heightForWidth(width)
        return QSize(base.width(), height if height > 0 else base.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() >= 240 and event.size().width() != self._hint_width:
            self._hint_width = event.size().width()
            self.updateGeometry()

    def apply_theme(self) -> None:
        color = theme.palette().color(theme.palette().ColorRole.Link).name()
        if self.title_label is not None:
            self.title_label.setText(format_inline(self.entry.title, color))
        self.body_label.setText(format_inline(self.entry.body, color))

class ChangeLogView(QFrame):
    """Themed, wrapping changelog with the same text API as the stock label."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setObjectName("changelogPanel")
        self._plain_text = ""
        self._entries: list[ChangelogEntry] = []
        self._rows: list[_NoteRow] = []
        self._hint_width = 480

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(0)

        header = QWidget(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(10)
        header_layout.addWidget(_IconBadge(header), 0, Qt.AlignmentFlag.AlignVCenter)
        self.title_label = Label(tr("更新内容", "What's new"), "strong", header)
        self.title_label.setObjectName("changelogTitle")
        header_layout.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addStretch(1)
        self.count_label = _CountChip(header)
        header_layout.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header)
        layout.addSpacing(13)
        layout.addWidget(_GradientRule(self))
        layout.addSpacing(14)

        self._notes = QWidget(self)
        self._notes.setObjectName("changelogNotes")
        self._notes_layout = QVBoxLayout(self._notes)
        self._notes_layout.setContentsMargins(0, 0, 0, 0)
        self._notes_layout.setSpacing(11)
        layout.addWidget(self._notes)

        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        theme.changed.connect(self._theme_changed)
        self.setText(text)

    def _clear_rows(self) -> None:
        while self._notes_layout.count():
            widget = self._notes_layout.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._rows.clear()

    def _rebuild_rows(self) -> None:
        self._clear_rows()
        self._entries = parse_notes(self._plain_text)
        for entry in self._entries:
            row = _NoteRow(entry, self._notes)
            self._rows.append(row)
            self._notes_layout.addWidget(row)
        self._notes.setVisible(bool(self._entries))
        self.count_label.set_count(len(self._entries))

    def _theme_changed(self) -> None:
        for row in self._rows:
            row.apply_theme()
        self.update()

    def setText(self, text) -> None:
        self._plain_text = "" if text is None else str(text)
        self._rebuild_rows()

    def setPlainText(self, text) -> None:
        self.setText(text)

    def text(self) -> str:
        return self._plain_text

    def toPlainText(self) -> str:
        return self._plain_text

    def sizeHint(self) -> QSize:
        """Report the wrapped height, not QLabel's unwrapped natural height."""

        base = super().sizeHint()
        height = self.heightForWidth(self.width() if self.width() >= 240 else self._hint_width)
        return QSize(base.width(), height if height > 0 else base.height())

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        height = self.heightForWidth(self.width() if self.width() >= 240 else self._hint_width)
        return QSize(base.width(), height if height > 0 else base.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() >= 240 and event.size().width() != self._hint_width:
            self._hint_width = event.size().width()
            self.updateGeometry()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        base = theme.color("surface_alt")
        accent = theme.accent()
        dark = theme.is_dark()
        top = _mix(base, accent, 0.115 if dark else 0.07)
        bottom = _mix(base, theme.color("surface"), 0.0 if dark else 0.5)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0.0, top)
        gradient.setColorAt(0.55, base)
        gradient.setColorAt(1.0, bottom)
        border = _mix(theme.color("border"), accent, 0.30 if dark else 0.18)
        painter.setPen(QPen(border, 1))
        painter.setBrush(QBrush(gradient))
        painter.drawRoundedRect(rect, 12, 12)


def install_update_changelog_ui() -> bool:
    """Replace the stock plain changelog label once, after a contract check."""

    global _installed
    if _installed:
        return True
    if not guard_ui_patch("update changelog", UPDATE_CHANGELOG_UI_REQUIREMENTS):
        return False
    try:
        from ok.ui.qt.about import AboutTab as about_ui
        from ok.ui.qt.about import UpdateCard as update_card_ui
    except Exception as error:
        logger.debug(f"update changelog unavailable; keeping the stock view: {error}")
        return False

    update_card_ui.ChangeLogView = ChangeLogView
    about_ui.ChangeLogView = ChangeLogView
    _installed = True
    logger.info("installed themed changelog on the About page")
    return True
