"""Nest existing task rows inside the main Tasks page's Triggers section."""

from PySide6.QtCore import QObject, QSize, Qt
from PySide6.QtWidgets import QToolButton, QVBoxLayout, QWidget

from ok.ui.qt.kit.icons import icon as kit_icon
from ok.ui.qt.kit.theme import theme
from ok.ui.qt.tasks.tasks_page import _app_tr, communicate


class TriggerBranches(QObject):
    def __init__(self, page):
        super().__init__(page)
        self.section = page.trigger_section
        self.branches = {}
        # TasksPage has already connected its native row rebuild to this signal.
        communicate.task_list_updated.connect(self.refresh)
        self.refresh()

    def refresh(self):
        layout = self.section.rows_layout
        groups = {}
        for row in self.section.rows:
            if name := getattr(row.task, 'trigger_branch', None):
                groups.setdefault(name, []).append(row)

        for name in self.branches.keys() - groups.keys():
            branch = self.branches.pop(name)
            layout.removeWidget(branch)
            branch.hide()
            branch.deleteLater()

        for name, rows in groups.items():
            branch = self.branches.get(name)
            if branch is None:
                branch = self.branches[name] = TriggerBranch(_app_tr(name))
                layout.insertWidget(layout.indexOf(rows[0]), branch)
            for row in rows:
                branch.rows.addWidget(row)


class TriggerBranch(QWidget):
    def __init__(self, title):
        super().__init__()
        self._expanded = True
        self.header = QToolButton()
        self.header.setObjectName("triggerBranchHeader")
        self.header.setText(title)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setArrowType(Qt.ArrowType.NoArrow)
        self.header.setIconSize(QSize(16, 16))
        self.header.setAutoRaise(True)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setAccessibleName(title)
        self.header.setCheckable(True)
        self.header.setChecked(True)

        self.body = QWidget()
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(14, 0, 0, 0)
        self.rows.setSpacing(2)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.header, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.body)
        self.header.toggled.connect(self.set_expanded)
        theme.changed.connect(self._sync_style)
        self._sync_style()
        self.set_expanded(True)

    def _sync_style(self):
        """Use the same muted text and hover treatment as the app's other links."""
        secondary = theme.color("text_secondary").name()
        text = theme.color("text").name()
        hover = theme.color("control_hover").name()
        pressed = theme.color("control_pressed").name()
        self.header.setStyleSheet(
            "QToolButton#triggerBranchHeader {"
            " background: transparent; border: 0; border-radius: 8px;"
            " padding: 5px 9px 5px 6px;"
            f" color: {secondary}; font-weight: 600; }}"
            "QToolButton#triggerBranchHeader:hover {"
            f" background: {hover}; color: {text}; }}"
            "QToolButton#triggerBranchHeader:pressed {"
            f" background: {pressed}; color: {text}; }}"
        )
        self._sync_chevron()

    def _sync_chevron(self):
        name = "chevron-down" if self._expanded else "chevron-right"
        self.header.setIcon(kit_icon(name, "text_secondary"))

    def set_expanded(self, expanded):
        expanded = bool(expanded)
        self._expanded = expanded
        if self.header.isChecked() != expanded:
            self.header.blockSignals(True)
            self.header.setChecked(expanded)
            self.header.blockSignals(False)
        self.header.setProperty("expanded", expanded)
        self._sync_chevron()
        self.body.setVisible(expanded)
