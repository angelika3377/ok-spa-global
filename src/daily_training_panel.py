"""Training selection controls embedded in the Daily Tasks detail panel."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFormLayout, QWidget

from ok.ui.qt.kit import ComboBox, Label, NumberBox
from src import training_options
from src.task_ui_i18n import display_text
from src.ui_text import tr as _tr


_MODE_OPTIONS = (
    (training_options.TRAINING_MODE_UNTIL_EMPTY, "刷到体力不足", "Until stamina runs out"),
    (training_options.TRAINING_MODE_FIXED, "固定轮数", "Fixed number of runs"),
)


def _sync_enabled(widget, enabled: bool) -> None:
    enabled = bool(enabled)
    if widget.isEnabled() != enabled:
        widget.setEnabled(enabled)


def _sync_visible(widget, visible: bool) -> None:
    visible = bool(visible)
    if widget.isHidden() == visible:
        widget.setVisible(visible)


class DailyTrainingOptions(QWidget):
    """Edit the existing AutoDailyTask training keys, without touching the game.

    The task remains the sole authority for validation and execution.  This
    panel only mirrors its values and reports edits so the page can refresh
    its Start gating and lock state.
    """

    value_changed = Signal()

    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.setObjectName("dailyTrainingOptions")
        self._config = config if config is not None else {}
        self._loading = False
        self._editing = False
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        form = QFormLayout(self)
        form.setContentsMargins(0, 8, 0, 8)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.form = form

        self.category_combo = ComboBox(parent=self)
        self.category_combo.setObjectName("trainingDungeonCategory")
        self.category_combo.setAccessibleName(_tr("历练副本分类", "Training dungeon category"))
        for value in training_options.TRAINING_DUNGEON_CATEGORIES:
            self.category_combo.addItem(display_text(value), value)
        self.category_combo.currentIndexChanged.connect(self._on_category_changed)
        form.addRow(_tr("副本分类", "Category"), self.category_combo)

        self.dungeon_combo = ComboBox(parent=self)
        self.dungeon_combo.setObjectName("trainingDungeon")
        self.dungeon_combo.setAccessibleName(_tr("具体副本", "Training dungeon"))
        self.dungeon_combo.currentIndexChanged.connect(self._on_dungeon_changed)
        form.addRow(_tr("具体副本", "Dungeon"), self.dungeon_combo)

        self.mode_combo = ComboBox(parent=self)
        self.mode_combo.setObjectName("trainingMode")
        self.mode_combo.setAccessibleName(_tr("历练模式", "Training mode"))
        for value, zh, en in _MODE_OPTIONS:
            self.mode_combo.addItem(_tr(zh, en), value)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        form.addRow(_tr("历练模式", "Mode"), self.mode_combo)

        self.runs_input = NumberBox(
            training_options.TRAINING_RUNS_DEFAULT,
            training_options.TRAINING_RUNS_MIN,
            training_options.TRAINING_RUNS_MAX,
            1, 0, self,
        )
        self.runs_input.setObjectName("trainingRuns")
        self.runs_input.setAccessibleName(_tr("目标完成轮数", "Runs to complete"))
        self.runs_input.valueChanged.connect(self._on_runs_changed)
        form.addRow(_tr("目标轮数", "Runs"), self.runs_input)

        self.multiplier_combo = ComboBox(parent=self)
        self.multiplier_combo.setObjectName("trainingMultiplier")
        self.multiplier_combo.setAccessibleName(_tr("领奖倍率", "Claim multiplier"))
        multiplier_labels = {
            "Auto": ("自动", "Auto"),
            "1x": ("单倍", "1×"),
            "2x": ("双倍", "2×"),
        }
        for value in training_options.TRAINING_CLAIM_MULTIPLIERS:
            zh, en = multiplier_labels[value]
            self.multiplier_combo.addItem(_tr(zh, en), value)
        self.multiplier_combo.currentIndexChanged.connect(self._on_multiplier_changed)
        form.addRow(_tr("领奖倍率", "Rewards"), self.multiplier_combo)

        self.timeout_input = NumberBox(
            int(training_options.TRAINING_COMBAT_TIMEOUT_DEFAULT),
            training_options.TRAINING_COMBAT_TIMEOUT_MIN,
            training_options.TRAINING_COMBAT_TIMEOUT_MAX,
            30, 0, self,
        )
        self.timeout_input.setObjectName("trainingTimeout")
        self.timeout_input.setAccessibleName(_tr("单场战斗超时（秒）", "Combat timeout in seconds"))
        self.timeout_input.valueChanged.connect(self._on_timeout_changed)
        form.addRow(_tr("战斗超时（秒）", "Combat timeout (s)"), self.timeout_input)

        self.note = Label(
            _tr("实际运行将按所选副本、模式和倍率消耗体力并领取奖励；只读预览不执行历练。",
                "A real run uses stamina and claims rewards for the selected dungeon, mode and multiplier; Read-only preview skips training."),
            "secondary", self, word_wrap=True,
        )
        form.addRow("", self.note)

    def set_config(self, config) -> None:
        self._config = config if config is not None else {}
        self.reload()

    def set_editing_enabled(self, enabled: bool, reason: str = "") -> None:
        enabled = bool(enabled)
        tooltip = "" if enabled else reason
        if self._editing == enabled and self.toolTip() == tooltip:
            return
        self._editing = enabled
        self.setToolTip(tooltip)
        self.reload()

    def reload(self) -> None:
        if self._loading:
            return
        self._loading = True
        try:
            config = self._config
            category = config.get(training_options.TRAINING_DUNGEON_CATEGORY,
                                  training_options.NOT_SELECTED)
            if category not in training_options.TRAINING_DUNGEON_CATEGORIES:
                category = training_options.NOT_SELECTED
            category_index = max(0, self.category_combo.findData(category))
            if self.category_combo.currentIndex() != category_index:
                self.category_combo.setCurrentIndex(category_index)

            supported = category in training_options.SUPPORTED_CATEGORIES
            dungeons = ((training_options.CHOOSE, *training_options.dungeons_in(category))
                        if supported else (training_options.CHOOSE,))
            desired_dungeons = list(dungeons)
            current_dungeons = [
                self.dungeon_combo.itemData(index)
                for index in range(self.dungeon_combo.count())
            ]
            # Reload also runs after every field edit.  Rebuilding an unchanged
            # combo would close its popup and make the form flicker.
            if current_dungeons != desired_dungeons:
                self.dungeon_combo.clear()
                for value in desired_dungeons:
                    self.dungeon_combo.addItem(display_text(value), value)
            selected_dungeon = config.get(category, training_options.CHOOSE) if supported else training_options.CHOOSE
            dungeon_index = max(0, self.dungeon_combo.findData(str(selected_dungeon)))
            if self.dungeon_combo.currentIndex() != dungeon_index:
                self.dungeon_combo.setCurrentIndex(dungeon_index)

            mode = config.get("Training Mode", training_options.TRAINING_DEFAULTS["Training Mode"])
            mode_index = max(0, self.mode_combo.findData(mode))
            if self.mode_combo.currentIndex() != mode_index:
                self.mode_combo.setCurrentIndex(mode_index)
            multiplier = config.get(
                "Training Claim Multiplier",
                training_options.TRAINING_DEFAULTS["Training Claim Multiplier"],
            )
            multiplier_index = max(0, self.multiplier_combo.findData(multiplier))
            if self.multiplier_combo.currentIndex() != multiplier_index:
                self.multiplier_combo.setCurrentIndex(multiplier_index)
            runs = int(config.get(
                "Training Runs", training_options.TRAINING_DEFAULTS["Training Runs"]))
            if int(self.runs_input.value()) != runs:
                self.runs_input.setValue(runs)
            timeout = int(float(config.get(
                "Training Combat Timeout (s)",
                training_options.TRAINING_DEFAULTS["Training Combat Timeout (s)"],
            )))
            if int(self.timeout_input.value()) != timeout:
                self.timeout_input.setValue(timeout)

            _sync_enabled(self.category_combo, self._editing)
            _sync_enabled(self.dungeon_combo, self._editing and supported)
            _sync_enabled(self.mode_combo, self._editing)
            fixed = mode == training_options.TRAINING_MODE_FIXED
            _sync_visible(self.runs_input, fixed)
            runs_label = self.form.labelForField(self.runs_input)
            if runs_label is not None:
                _sync_visible(runs_label, fixed)
            _sync_enabled(self.runs_input, self._editing and fixed)
            _sync_enabled(self.multiplier_combo, self._editing)
            _sync_enabled(self.timeout_input, self._editing)
            self.note.setText(_tr(
                "实际运行将按所选副本、模式和倍率消耗体力并领取奖励；只读预览不执行历练。",
                "A real run uses stamina and claims rewards for the selected dungeon, "
                "mode and multiplier; Read-only preview skips training.",
            ))
        finally:
            self._loading = False

    def _commit(self, key: str, value) -> None:
        if self._loading or not self._editing:
            return
        if key in self._config and self._config[key] == value:
            return
        self._config[key] = value
        self.reload()
        self.value_changed.emit()

    def _on_category_changed(self, _index: int) -> None:
        self._commit(training_options.TRAINING_DUNGEON_CATEGORY,
                     str(self.category_combo.currentData()))

    def _on_dungeon_changed(self, _index: int) -> None:
        category = self.category_combo.currentData()
        if category in training_options.SUPPORTED_CATEGORIES:
            self._commit(category, str(self.dungeon_combo.currentData()))

    def _on_mode_changed(self, _index: int) -> None:
        value = self.mode_combo.currentData()
        if value is not None:
            self._commit("Training Mode", str(value))

    def _on_runs_changed(self, value) -> None:
        self._commit("Training Runs", int(value))

    def _on_multiplier_changed(self, _index: int) -> None:
        value = self.multiplier_combo.currentData()
        if value is not None:
            self._commit("Training Claim Multiplier", str(value))

    def _on_timeout_changed(self, value) -> None:
        self._commit("Training Combat Timeout (s)", float(value))
