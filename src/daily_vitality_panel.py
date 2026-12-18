"""English-client Gauntlet options shown with the Auto Training step."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFormLayout, QWidget

from ok.ui.qt.kit import ComboBox, Label
from src.daily_rewards_reader import GAUNTLET_CATEGORIES
from src.daily_training_panel import _tr


class DailyVitalityOptions(QWidget):
    """Edit the Vitality keys of AutoDailyTask; the task validates and runs them."""

    value_changed = Signal()

    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.setObjectName("dailyVitalityOptions")
        self._config = config if config is not None else {}
        self._loading = False
        self._editing = False
        form = QFormLayout(self)
        form.setContentsMargins(0, 8, 0, 8)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        self.target_combo = ComboBox(parent=self)
        self.target_combo.setObjectName("vitalityDestination")
        self.target_combo.setAccessibleName(_tr("体力目的地", "Gauntlet"))
        self.target_combo.addItem(_tr("关闭（使用中文客户端设置）", "Choose a gauntlet"), "Off")
        for category, names in GAUNTLET_CATEGORIES.items():
            for name in names:
                self.target_combo.addItem(f"{category} · {name}", name)
        self.target_combo.currentIndexChanged.connect(
            lambda _index: self._commit("Vitality Destination", self.target_combo.currentData()))
        form.addRow(_tr("体力目的地", "Gauntlet"), self.target_combo)

        self.mode_combo = ComboBox(parent=self)
        self.mode_combo.setObjectName("vitalityMode")
        self.mode_combo.setAccessibleName(_tr("体力模式", "Mode"))
        for value, zh, en in (
            ("Preview", "预览（不进入）", "Preview (stop before entering)"),
            ("Auto", "自动（优先双倍）", "Auto (x2, then x1)"),
            ("x1", "仅单倍", "x1 only"),
        ):
            self.mode_combo.addItem(_tr(zh, en), value)
        self.mode_combo.currentIndexChanged.connect(
            lambda _index: self._commit("Vitality Mode", self.mode_combo.currentData()))
        form.addRow(_tr("体力模式", "Mode"), self.mode_combo)

        form.addRow("", Label(
            _tr("仅限英文客户端。关闭只读预览后会真实消耗体力，每日最多 150，不会补充体力。",
                "Spends Vitality up to the 150 daily goal and never refills it. "
                "Auto Training switched off: no Vitality is spent."),
            "secondary", self, word_wrap=True))
        self.reload()

    def set_config(self, config) -> None:
        self._config = config if config is not None else {}
        self.reload()

    def set_editing_enabled(self, enabled: bool, reason: str = "") -> None:
        self._editing = bool(enabled)
        self.setToolTip("" if self._editing else reason)
        self.reload()

    def reload(self) -> None:
        self._loading = True
        try:
            for combo, key, default in (
                (self.target_combo, "Vitality Destination", "Off"),
                (self.mode_combo, "Vitality Mode", "Preview"),
            ):
                combo.setCurrentIndex(max(0, combo.findData(self._config.get(key, default))))
                combo.setEnabled(self._editing)
        finally:
            self._loading = False

    def _commit(self, key: str, value) -> None:
        if self._loading or not self._editing or value is None or self._config.get(key) == value:
            return
        self._config[key] = value
        self.value_changed.emit()
