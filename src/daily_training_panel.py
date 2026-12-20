"""Training selection controls embedded in the Daily Tasks detail panel."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QWidget

from ok.ui.qt.kit import ComboBox, Label, NumberBox
from src import training_options
from src.hover_help import HelpCue, merge_help
from src.task_ui_i18n import display_text
from src.ui_text import tr as _tr


_MODE_OPTIONS = (
    (training_options.TRAINING_MODE_UNTIL_EMPTY, "刷到体力不足", "Until stamina runs out"),
    (training_options.TRAINING_MODE_FIXED, "固定轮数", "Fixed number of runs"),
)

_FIELD_HELP = {
    "trainingDungeonCategory": (
        "要挑战的历练副本分类。",
        "Training dungeon category.",
    ),
    "trainingDungeon": (
        "当前分类中要挑战的具体副本。",
        "Dungeon to clear in the selected category.",
    ),
    "trainingMode": (
        "历练的结束方式：刷到体力不足，或完成固定轮数。",
        "How training ends: until stamina runs out or after a fixed number of runs.",
    ),
    "trainingRuns": (
        "固定轮数模式下要完成的历练轮数。",
        "Number of runs to complete in Fixed number of runs mode.",
    ),
    "trainingMultiplier": (
        "领取历练奖励时的倍率：自动、单倍或双倍。",
        "Reward claim multiplier: Auto, 1×, or 2×.",
    ),
    "trainingTimeout": (
        "单场战斗的超时时间（秒）。",
        "Timeout for one battle, in seconds.",
    ),
}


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
        self._lock_reason = ""
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        form = QFormLayout(self)
        form.setContentsMargins(0, 8, 0, 8)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.form = form
        self._note_text = _tr(
            "实际运行将按所选副本、模式和倍率消耗体力并领取奖励；只读预览不执行历练。",
            "A real run uses stamina and claims rewards for the selected dungeon, "
            "mode and multiplier; Read-only preview skips training.",
        )
        self._help_tips: list[tuple[HelpCue, str]] = []
        self._row_titles: dict[QWidget, QWidget] = {}

        self.category_combo = ComboBox(parent=self)
        self.category_combo.setObjectName("trainingDungeonCategory")
        self.category_combo.setAccessibleName(_tr("历练副本分类", "Training dungeon category"))
        for value in training_options.TRAINING_DUNGEON_CATEGORIES:
            self.category_combo.addItem(display_text(value), value)
        self.category_combo.currentIndexChanged.connect(self._on_category_changed)
        self._add_help_row(form, _tr("副本分类", "Category"), self.category_combo)

        self.dungeon_combo = ComboBox(parent=self)
        self.dungeon_combo.setObjectName("trainingDungeon")
        self.dungeon_combo.setAccessibleName(_tr("具体副本", "Training dungeon"))
        self.dungeon_combo.currentIndexChanged.connect(self._on_dungeon_changed)
        self._add_help_row(form, _tr("具体副本", "Dungeon"), self.dungeon_combo)

        self.mode_combo = ComboBox(parent=self)
        self.mode_combo.setObjectName("trainingMode")
        self.mode_combo.setAccessibleName(_tr("历练模式", "Training mode"))
        for value, zh, en in _MODE_OPTIONS:
            self.mode_combo.addItem(_tr(zh, en), value)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self._add_help_row(form, _tr("历练模式", "Mode"), self.mode_combo)

        self.runs_input = NumberBox(
            training_options.TRAINING_RUNS_DEFAULT,
            training_options.TRAINING_RUNS_MIN,
            training_options.TRAINING_RUNS_MAX,
            1, 0, self,
        )
        self.runs_input.setObjectName("trainingRuns")
        self.runs_input.setAccessibleName(_tr("目标完成轮数", "Runs to complete"))
        self.runs_input.valueChanged.connect(self._on_runs_changed)
        self._add_help_row(form, _tr("目标轮数", "Runs"), self.runs_input)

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
        self._add_help_row(form, _tr("领奖倍率", "Rewards"), self.multiplier_combo)

        self.timeout_input = NumberBox(
            int(training_options.TRAINING_COMBAT_TIMEOUT_DEFAULT),
            training_options.TRAINING_COMBAT_TIMEOUT_MIN,
            training_options.TRAINING_COMBAT_TIMEOUT_MAX,
            30, 0, self,
        )
        self.timeout_input.setObjectName("trainingTimeout")
        self.timeout_input.setAccessibleName(_tr("单场战斗超时（秒）", "Combat timeout in seconds"))
        self.timeout_input.valueChanged.connect(self._on_timeout_changed)
        self._add_help_row(form, _tr("战斗超时（秒）", "Combat timeout (s)"), self.timeout_input)

        self.note = Label(
            self._note_text,
            "secondary", self, word_wrap=True,
        )
        form.addRow("", self.note)
        self.note.hide()

    def _add_help_row(self, form: QFormLayout, title: str, widget: QWidget) -> None:
        """Put a question-mark icon beside a field label; only it opens help."""
        title_row = QWidget(self)
        title_row.setObjectName((widget.objectName() or "trainingField") + "TitleRow")
        title_line = QHBoxLayout(title_row)
        title_line.setContentsMargins(0, 0, 0, 0)
        title_line.setSpacing(5)
        label = QLabel(title, title_row)
        label.setBuddy(widget)
        cue = HelpCue(title_row)
        cue.setObjectName((widget.objectName() or "trainingField") + "Help")
        field_zh, field_en = _FIELD_HELP[widget.objectName()]
        tip = _tr(field_zh, field_en)
        cue.setToolTip(tip)
        cue.setAccessibleName(tip)
        cue.bind(title_row, label, widget)
        title_line.addWidget(label)
        title_line.addWidget(cue)
        title_line.addStretch(1)
        form.addRow(title_row, widget)
        self._row_titles[widget] = title_row
        self._help_tips.append((cue, tip))

    def _sync_help_tips(self) -> None:
        for cue, field_tip in self._help_tips:
            tip = merge_help(field_tip, self._lock_reason)
            cue.setToolTip(tip)
            cue.setAccessibleName(tip)

    def set_config(self, config) -> None:
        self._config = config if config is not None else {}
        self.reload()

    def set_editing_enabled(self, enabled: bool, reason: str = "") -> None:
        enabled = bool(enabled)
        lock_reason = "" if enabled else str(reason or "")
        if self._editing == enabled and self._lock_reason == lock_reason:
            return
        self._editing = enabled
        self._lock_reason = lock_reason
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
            _sync_visible(self._row_titles[self.runs_input], fixed)
            _sync_enabled(self.runs_input, self._editing and fixed)
            _sync_enabled(self.multiplier_combo, self._editing)
            _sync_enabled(self.timeout_input, self._editing)
            self.note.setText(self._note_text)
            self._sync_help_tips()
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
