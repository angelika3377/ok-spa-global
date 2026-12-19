"""Focused settings for built-in tasks opened from Run -> Tasks.

The daily task page proved that a short, task-oriented form is easier to use
than exposing every raw config key and its technical description.  These
panels mirror the same task config dictionaries; they do not add a second
source of settings or perform any game actions themselves.
"""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ok.ui.qt.kit import ComboBox, Label, NumberBox
from src.daily_training_panel import DailyTrainingOptions, _tr


def _field(
    key: str,
    zh: str,
    en: str,
    *,
    kind: str = "number",
    tip_zh: str = "",
    tip_en: str = "",
    options: tuple[tuple[object, str, str], ...] = (),
    minimum: float = 0,
    maximum: float = 1,
    step: float = 0.01,
    decimals: int = 2,
) -> dict:
    return {
        "key": key,
        "zh": zh,
        "en": en,
        "kind": kind,
        "tip_zh": tip_zh,
        "tip_en": tip_en,
        "options": options,
        "minimum": minimum,
        "maximum": maximum,
        "step": step,
        "decimals": decimals,
    }


def _region_fields() -> tuple[dict, ...]:
    help_zh = "相对游戏画面的比例（0–1），需满足左 < 右、上 < 下。"
    help_en = "Fraction of the game frame (0–1); left must be below right, and top below bottom."
    return (
        _field("Left", "识别区域左边界", "Search region left", tip_zh=help_zh, tip_en=help_en),
        _field("Top", "识别区域上边界", "Search region top", tip_zh=help_zh, tip_en=help_en),
        _field("Right", "识别区域右边界", "Search region right", tip_zh=help_zh, tip_en=help_en),
        _field("Bottom", "识别区域下边界", "Search region bottom", tip_zh=help_zh, tip_en=help_en),
    )


_LOCK_BUTTON_OPTIONS = (
    ("left", "左键", "Left"),
    ("middle", "中键", "Middle"),
    ("right", "右键", "Right"),
)

_COFFEE_MODE_OPTIONS = (
    ("Daily", "日常模式", "Daily"),
    ("Fast", "快速模式", "Fast"),
    ("Peak", "高峰模式", "Peak"),
)


TASK_SETTINGS: dict[str, dict] = {
    "AutoBattleTask": {
        "summary_zh": "在开启游戏内简化战斗与进攻辅助后，自动锁定目标并按住左键连击。",
        "summary_en": "With in-game simplified combat and offensive assistance enabled, auto-lock a target and hold left click to attack.",
        "fields": (
            _field(
                "Auto Lock", "自动锁定目标", "Auto-lock target", kind="bool",
                tip_zh="进入新战斗时自动按下锁定按键；关闭后，仅在手动锁定目标后按住左键连击。",
                tip_en="Press the lock button automatically when a new fight starts. When off, hold left click only after you lock a target manually.",
            ),
            _field(
                "Lock Button", "锁定按键", "Lock button", kind="enum", options=_LOCK_BUTTON_OPTIONS,
                tip_zh="进入战斗时用于尝试锁定目标的鼠标按键。",
                tip_en="Mouse button used once to try to lock a target when combat starts.",
            ),
            _field(
                "Lock Threshold", "锁定识别阈值", "Lock match threshold",
                minimum=0.30, maximum=0.99,
                tip_zh="判定目标已经锁定的准星匹配阈值（0.30–0.99，默认 0.72）。",
                tip_en="Reticle match score needed to skip the automatic lock click (0.30–0.99; default 0.72).",
            ),
            _field(
                "Combat HUD Threshold", "战斗界面识别阈值", "Combat HUD threshold",
                minimum=0.30, maximum=0.99,
                tip_zh="识别到战斗界面后才会开始或保持攻击（0.30–0.99，默认 0.55）。",
                tip_en="Match score required to start or keep attacking (0.30–0.99; default 0.55).",
            ),
            _field(
                "HUD Loss Grace (s)", "战斗界面消失宽限（秒）", "Missing HUD grace (s)",
                minimum=0, maximum=10, step=0.05,
                tip_zh="战斗界面短暂消失时，攻击按住状态继续保留的时长（0–10 秒，默认 0.35）。",
                tip_en="How long an attack hold survives a missing combat HUD (0–10 seconds; default 0.35).",
            ),
            _field(
                "Lock Session Gap (s)", "锁敌会话间隔（秒）", "Lock session gap (s)",
                minimum=0, maximum=60, step=0.5, decimals=1,
                tip_zh="多久没有战斗界面后，下一场战斗重新自动锁定（0–60 秒，默认 5）。",
                tip_en="Seconds without a combat HUD before the next fight auto-locks again (0–60; default 5).",
            ),
        ),
        "note_zh": "自动锁定后按住左键连击；识别阈值等高级参数通常保持默认即可。",
        "note_en": "After locking, the task holds left click to attack. Advanced recognition values usually work best at their defaults.",
    },
    "AutoCardGameTask": {
        "summary_zh": "自动进行红藤卡牌战役：按当前手牌选择出牌与弃牌，通关并继续推进。",
        "summary_en": "Plays Scarlet Gambit, the Redvine card game, automatically: choose plays and discards from your hand and advance through cleared stages.",
        "fields": (
            _field(
                "Claim Rewards", "领取红藤卡牌奖励", "Claim Scarlet Gambit rewards", kind="bool",
                tip_zh="开启后每次领取奖励消耗 5 行程；默认关闭。",
                tip_en="Each chest costs 5 Free Time, up to 30 after a match. Off by default.",
            ),
        ),
        "note_zh": "每领取一次奖励消耗 5 行程。",
        "note_en": "Each chest costs 5 Free Time, up to 30 after a match.",
    },
    "AutoCoffeeTask": {
        "summary_zh": "自动经营咖啡工坊，按所选模式完成营业、结算并领取奖励。",
        "summary_en": "Runs the Coffee Workshop automatically in the selected mode, settles sales, and claims rewards.",
        "fields": (
            _field(
                "Mode", "经营模式", "Shop mode", kind="enum", options=_COFFEE_MODE_OPTIONS,
                tip_zh="选择咖啡工坊的经营模式，默认日常。",
                tip_en="Choose how the coffee shop runs. Daily is the default.",
            ),
        ),
        "note_zh": "启动后会实际营业、结算并领取奖励，但不会购买或补充体力。",
        "note_en": "Starting the task really runs the shop, settles sales, and claims rewards. It never buys or restores stamina.",
    },
    "AutoCollectCluesTask": {
        "summary_zh": "自动识别并点击画面中的线索，没有线索时按住 S 转动镜头继续寻找，最后结束观察。",
        "summary_en": "Clicks visible clues automatically, holds S to look around when none are visible, and finishes observation when done.",
        "fields": (
            _field(
                "Match Threshold", "线索识别阈值", "Clue match threshold", minimum=0, maximum=1,
                tip_zh="画面中线索图案的最低匹配分数（0–1）。",
                tip_en="Minimum match score for a clue shown in the frame (0–1).",
            ),
            _field(
                "Click Cooldown (s)", "点击冷却（秒）", "Click cooldown (s)",
                minimum=0, maximum=60, step=0.1, decimals=1,
                tip_zh="每次自动点击之间的最低间隔（0–60 秒）。",
                tip_en="Minimum time between automatic clicks (0–60 seconds).",
            ),
            _field(
                "Clue Click Interval (s)", "线索点击间隔（秒）", "Interval between clues (s)",
                minimum=0, maximum=60, step=0.1, decimals=1,
                tip_zh="点击一个线索后，至少等待这么久才点击下一个；最后的结束观察仍按点击冷却及时点击。",
                tip_en="Minimum wait after clicking a clue before the next clue. The final finish-observation click still follows only the click cooldown.",
            ),
        ),
        "note_zh": "运行时会点击画面中的线索；请保持游戏在前台，不要同时操作键鼠。",
        "note_en": "This task clicks clues in the game frame. Keep the game in front and do not use the mouse or keyboard at the same time.",
    },
    "AutoDodgeTask": {
        "summary_zh": "出现闪避提示时自动按下闪避键，随后继续按住左键攻击。",
        "summary_en": "Presses the dodge key automatically when the dodge prompt appears, then resumes holding left click to attack.",
        "fields": (
            _field(
                "Dodge Key", "闪避按键", "Dodge key", kind="text",
                tip_zh="出现闪避提示时按下的按键，可填单个字符或 shift、ctrl、alt 等支持的按键名。",
                tip_en="Key pressed for the dodge prompt. Use one character or a supported named key such as shift, ctrl, or alt.",
            ),
            _field(
                "Key Hold (s)", "按住时长（秒）", "Key hold (s)", minimum=0, maximum=1, step=0.01,
            ),
            *_region_fields(),
            _field(
                "Match Threshold", "闪避提示识别阈值", "Dodge prompt threshold",
                minimum=0.3, maximum=0.99,
            ),
            _field(
                "Press Cooldown (s)", "按键冷却（秒）", "Press cooldown (s)",
                minimum=0, maximum=10, step=0.1, decimals=1,
            ),
        ),
        "note_zh": "识别到闪避提示后自动按键；这是默认开启的常驻任务，不需要时请在任务列表关闭。",
        "note_en": "Presses the dodge key when the prompt appears. This is an always-on trigger enabled by default; switch it off in the task list when you do not need it.",
    },
    "AutoEstateTask": {
        "summary_zh": "从主界面进入城市地产收益，核对并领取收益后返回主界面。",
        "summary_en": "Opens City Trends > Estate from the main screen, checks and claims the income, then returns to the main screen.",
        "fields": (
            _field(
                "Read Only (No Claim)", "只读模式（不领取奖励）", "Read-only mode (do not claim)", kind="bool",
                tip_zh="默认开启，只预览地产收益，不点击领取。建议先用只读模式核对识别结果。",
                tip_en="On by default: preview estate income without claiming. Check recognition in read-only mode first.",
            ),
            _field(
                "Accept One Extra Column", "接受多出一列的凭证", "Accept one extra receipt column", kind="bool",
                tip_zh="领取凭证中有一列余额比预览多 1 时仍接受；仅在确认符合游戏规则时开启。",
                tip_en="Accept a receipt where one balance column is one higher than preview. Enable only after confirming the game rules.",
            ),
            _field(
                "OCR Threshold", "文字识别阈值", "OCR threshold", minimum=0.01, maximum=1,
                tip_zh="识别地产文字和数字所需的最低 OCR 置信度（0–1，默认 0.75）。",
                tip_en="Minimum OCR confidence for estate text and numbers (0–1; default 0.75).",
            ),
            _field(
                "Navigation Timeout (s)", "进入页面超时（秒）", "Navigation timeout (s)",
                minimum=3, maximum=120, step=1, decimals=1,
                tip_zh="开始后允许到达地产页面的时长（3–120 秒，默认 30）。",
                tip_en="Time allowed to reach the estate page at the start (3–120 seconds; default 30).",
            ),
            _field(
                "Step Timeout (s)", "单步超时（秒）", "Step timeout (s)",
                minimum=2, maximum=120, step=1, decimals=1,
                tip_zh="每次页面切换或等待领取凭证的时长（2–120 秒，默认 10）。",
                tip_en="Time allowed for each page transition or the claim receipt (2–120 seconds; default 10).",
            ),
        ),
        "note_zh": "只读模式默认开启，只预览不领取；关闭只读后才会实际领取城市地产收益。",
        "note_en": "Read-only is on by default and only previews income. Turn it off to actually claim estate rewards.",
    },
    "AutoLoginTask": {
        "summary_zh": "检测到游戏登录界面时自动点击屏幕。",
        "summary_en": "Automatically clicks the screen when the game login screen is detected.",
        "fields": (
            _field(
                "Match Threshold", "登录界面识别阈值", "Login screen threshold", minimum=0, maximum=1,
                tip_zh="判断登录界面是否出现的匹配阈值（0–1）。",
                tip_en="Match threshold for recognizing the login screen (0–1).",
            ),
            _field(
                "Click Cooldown (s)", "点击冷却（秒）", "Click cooldown (s)", kind="int",
                minimum=0, maximum=60, step=1, decimals=0,
                tip_zh="两次自动点击之间的最低间隔（0–60 秒，默认 1）。",
                tip_en="Minimum wait between automatic clicks (0–60 seconds; default 1).",
            ),
        ),
        "note_zh": "只在前台游戏窗口识别并点击登录按钮；游戏不在前台时不会操作。",
        "note_en": "Only recognizes and clicks the login button while the game is in the foreground. It does nothing when the game is in the background.",
    },
    "AutoResolveTask": {
        "summary_zh": "出现化解提示时自动点击，随后继续按住左键攻击。",
        "summary_en": "Clicks automatically when the resolve prompt appears, then resumes holding left click to attack.",
        "fields": (
            *_region_fields(),
            _field(
                "Match Threshold", "化解提示识别阈值", "Resolve prompt threshold",
                minimum=0.3, maximum=0.99,
            ),
            _field(
                "Click Cooldown (s)", "点击冷却（秒）", "Click cooldown (s)",
                minimum=0, maximum=10, step=0.1, decimals=1,
            ),
        ),
        "note_zh": "识别到需要化解的战斗提示后，在该区域内自动点击。",
        "note_en": "Automatically clicks inside the search region when a combat prompt requiring a resolve action appears.",
    },
    "AutoSkipStoryTask": {
        "summary_zh": "自动推进剧情对话；开启「跳过剧情」后改为跳过已遇到的剧情。",
        "summary_en": "Advances story dialogue automatically; enable “Skip story” to skip scenes you encounter instead.",
        "fields": (
            _field(
                "Skip Story", "跳过剧情", "Skip story", kind="bool",
                tip_zh="开启后会跳过遇到的剧情，包括第一次想看的段落；默认关闭，只推进对话。",
                tip_en="When enabled, skips story scenes you encounter, including ones you wanted to watch for the first time. Off by default so only dialogue is advanced.",
            ),
            _field(
                "Match Threshold", "跳过按钮识别阈值", "Skip button threshold", minimum=0, maximum=1,
                tip_zh="识别跳过剧情按钮所需的最低匹配分数（0–1）。",
                tip_en="Minimum match score for the skip-story button (0–1).",
            ),
            _field(
                "Click Cooldown (s)", "点击冷却（秒）", "Click cooldown (s)",
                minimum=0, maximum=60, step=0.1, decimals=1,
                tip_zh="两次自动点击之间的最低间隔（0–60 秒）。",
                tip_en="Minimum wait between automatic clicks (0–60 seconds).",
            ),
        ),
        "note_zh": "默认只推进对话。开启「跳过剧情」后会确认没有奖励、支付或消耗风险文案的跳过提示，并跳过遇到的剧情。",
        "note_en": "By default this task only advances dialogue. With “Skip story” enabled it confirms skip prompts without reward, payment, or consumption warnings and skips scenes you encounter.",
    },
}

TRAINING_SUMMARY_ZH = "选择并挑战历练副本，通关后领取计划中的奖励；启动前需选好副本分类和具体副本。"
TRAINING_SUMMARY_EN = "Selects and clears a training dungeon, then claims its planned rewards. Choose a category and a specific dungeon before starting."


class CompactTaskSettings(QWidget):
    """A compact, directly editable view over a built-in task's config."""

    value_changed = Signal()

    def __init__(self, task, schema: dict, parent=None):
        super().__init__(parent)
        # QScrollArea enables the widget background; the kit QSS makes only
        # scrollContents transparent inside a scroll area, like ConfigForm.
        self.setObjectName("scrollContents")
        self._task = task
        self._schema = schema
        self.summary = schema["summary_zh"] if self._is_zh() else schema["summary_en"]
        self._loading = True
        self.is_empty = False
        self.config_widgets: list[QWidget] = []
        self.controls: dict[str, QWidget] = {}
        self._build_ui()
        self._loading = False
        self.update_config()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        form = QFormLayout()
        form.setContentsMargins(6, 8, 6, 8)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        root.addLayout(form)
        self.form_layout = form

        for spec in self._schema["fields"]:
            key = spec["key"]
            kind = spec["kind"]
            if kind == "bool":
                widget = QCheckBox(self._label(spec), self)
                widget.setObjectName(self._object_name(key))
                self._set_tip(widget, spec)
                widget.toggled.connect(
                    lambda checked, key=key: self._commit(key, bool(checked))
                )
                form.addRow(widget)
            else:
                title = QLabel(self._label(spec), self)
                title.setObjectName(self._object_name(key) + "Label")
                self._set_tip(title, spec)
                if kind == "enum":
                    widget = ComboBox(parent=self)
                    for value, zh, en in spec["options"]:
                        widget.addItem(zh if self._is_zh() else en, value)
                    widget.currentIndexChanged.connect(
                        lambda _index, key=key, widget=widget: self._commit(
                            key, widget.currentData()
                        )
                    )
                elif kind == "text":
                    widget = QLineEdit(self)
                    widget.editingFinished.connect(
                        lambda key=key, widget=widget: self._commit_text(key, widget)
                    )
                else:
                    widget = NumberBox(
                        self._number(spec, spec["minimum"]),
                        spec["minimum"],
                        spec["maximum"],
                        spec["step"],
                        spec["decimals"],
                        self,
                    )
                    widget.valueChanged.connect(
                        lambda value, key=key, spec=spec: self._commit(
                            key, int(value) if spec["kind"] == "int" else float(value)
                        )
                    )
                widget.setObjectName(self._object_name(key))
                self._set_tip(widget, spec)
                widget.setAccessibleName(self._label(spec))
                title.setBuddy(widget)
                form.addRow(title, widget)
            self.controls[key] = widget

        note = self._schema["note_zh"] if self._is_zh() else self._schema["note_en"]
        self.note_label = Label(note, "secondary", self, word_wrap=True)
        self.note_label.setObjectName("compactTaskSettingsNote")
        root.addWidget(self.note_label)
        root.addStretch(1)

    @staticmethod
    def _object_name(key: str) -> str:
        return "taskSetting_" + "".join(char.lower() if char.isalnum() else "_" for char in key)

    @staticmethod
    def _is_zh() -> bool:
        return _tr("", "en") == ""

    def _label(self, spec: dict) -> str:
        return spec["zh"] if self._is_zh() else spec["en"]

    def _set_tip(self, widget: QWidget, spec: dict) -> None:
        tip = spec["tip_zh"] if self._is_zh() else spec["tip_en"]
        if tip:
            widget.setToolTip(tip)

    @staticmethod
    def _number(spec: dict, value) -> int | float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = spec["minimum"]
        if spec["kind"] == "int":
            return int(round(number))
        return number

    def _config_value(self, key: str, fallback=None):
        config = getattr(self._task, "config", {}) or {}
        if key in config:
            return config[key]
        defaults = getattr(self._task, "default_config", {}) or {}
        return defaults.get(key, fallback)

    def update_config(self) -> None:
        """Reload all controls from the task config after a Reset."""
        was_loading = self._loading
        self._loading = True
        try:
            for spec in self._schema["fields"]:
                key = spec["key"]
                widget = self.controls[key]
                value = self._config_value(key)
                blocker = QSignalBlocker(widget)
                try:
                    if spec["kind"] == "bool":
                        widget.setChecked(bool(value))
                    elif spec["kind"] == "enum":
                        index = widget.findData(value)
                        if index < 0:
                            widget.addItem(str(value), value)
                            index = widget.count() - 1
                        widget.setCurrentIndex(index)
                    elif spec["kind"] == "text":
                        widget.setText("" if value is None else str(value))
                    else:
                        widget.setValue(self._number(spec, value))
                finally:
                    del blocker
        finally:
            self._loading = was_loading

    def _commit(self, key: str, value) -> None:
        if self._loading:
            return
        config = self._task.config
        if key in config and config[key] == value:
            return
        config[key] = value
        self.value_changed.emit()

    def _commit_text(self, key: str, widget: QLineEdit) -> None:
        if self._loading:
            return
        candidate = widget.text().strip()
        validator = getattr(self._task, "validate_config", None)
        if not candidate or (callable(validator) and validator(key, candidate)):
            blocker = QSignalBlocker(widget)
            try:
                current = self._config_value(key, "")
                widget.setText("" if current is None else str(current))
            finally:
                del blocker
            return
        self._commit(key, candidate)


class TrainingTaskSettings(QWidget):
    """Adapter around the same compact training control used by Daily Tasks."""

    value_changed = Signal()

    def __init__(self, task, parent=None):
        super().__init__(parent)
        self.setObjectName("scrollContents")
        self._task = task
        self.summary = TRAINING_SUMMARY_ZH if _tr("", "en") == "" else TRAINING_SUMMARY_EN
        self.is_empty = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.options = DailyTrainingOptions(task.config, self)
        self.options.set_editing_enabled(True)
        self.options.value_changed.connect(self.value_changed.emit)
        layout.addWidget(self.options)
        layout.addStretch(1)
        self.config_widgets = [self.options]

    def update_config(self) -> None:
        self.options.set_config(self._task.config)


def create_task_settings_panel(task, parent=None) -> QWidget | None:
    """Return a focused editor for a known built-in task, or None to keep ConfigForm."""
    if task is None:
        return None
    class_name = type(task).__name__
    if class_name == "AutoTrainingTask":
        return TrainingTaskSettings(task, parent)
    schema = TASK_SETTINGS.get(class_name)
    if schema is None:
        return None
    return CompactTaskSettings(task, schema, parent)
