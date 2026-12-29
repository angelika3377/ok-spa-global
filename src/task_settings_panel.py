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
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ok.ui.qt.kit import ComboBox, Label, NumberBox
from src.daily_training_panel import DailyTrainingOptions, _tr
from src.hover_help import HelpCue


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


def _region_fields(prompt_zh: str, prompt_en: str) -> tuple[dict, ...]:
    """Return four independently explained bounds for one prompt template."""
    return (
        _field(
            "Left", "识别区域左边界", "Search region left",
            tip_zh=f"识别{prompt_zh}图标时搜索区域的左边界（按游戏画面宽度取 0–1 比例）。",
            tip_en=f"Left edge of the search area for the {prompt_en} icon "
                   "(a 0–1 fraction of the game-frame width).",
        ),
        _field(
            "Top", "识别区域上边界", "Search region top",
            tip_zh=f"识别{prompt_zh}图标时搜索区域的上边界（按游戏画面高度取 0–1 比例）。",
            tip_en=f"Top edge of the search area for the {prompt_en} icon "
                   "(a 0–1 fraction of the game-frame height).",
        ),
        _field(
            "Right", "识别区域右边界", "Search region right",
            tip_zh=f"识别{prompt_zh}图标时搜索区域的右边界（按游戏画面宽度取 0–1 比例）。",
            tip_en=f"Right edge of the search area for the {prompt_en} icon "
                   "(a 0–1 fraction of the game-frame width).",
        ),
        _field(
            "Bottom", "识别区域下边界", "Search region bottom",
            tip_zh=f"识别{prompt_zh}图标时搜索区域的下边界（按游戏画面高度取 0–1 比例）。",
            tip_en=f"Bottom edge of the search area for the {prompt_en} icon "
                   "(a 0–1 fraction of the game-frame height).",
        ),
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
        "summary_zh": "在开启游戏内简化战斗与进攻辅助后，自动锁定目标、按住左键连击，并释放亮起的 E 与 Q。",
        "summary_en": "With in-game simplified combat and offensive assistance enabled, auto-lock a target, hold left click to attack and use E and Q when they are ready.",
        "fields": (
            _field(
                "Auto Lock", "自动锁定目标", "Auto-lock target", kind="bool",
                tip_zh="进入新战斗时自动锁定目标。",
                tip_en="Automatically locks a target when a new fight starts.",
            ),
            _field(
                "Lock Button", "锁定按键", "Lock button", kind="enum", options=_LOCK_BUTTON_OPTIONS,
                tip_zh="自动锁定时按下的鼠标按键。",
                tip_en="Mouse button used for automatic target locking.",
            ),
            _field(
                "Lock Threshold", "锁定识别阈值", "Lock match threshold",
                minimum=0.30, maximum=0.99,
                tip_zh="判定目标已经锁定的准星匹配阈值。",
                tip_en="Reticle match threshold for checking whether a target is locked.",
            ),
            _field(
                "Combat HUD Threshold", "战斗界面识别阈值", "Combat HUD threshold",
                minimum=0.30, maximum=0.99,
                tip_zh="识别战斗界面的图像匹配阈值。",
                tip_en="Image-match threshold for detecting the combat HUD.",
            ),
            _field(
                "HUD Loss Grace (s)", "战斗界面消失宽限（秒）", "Missing HUD grace (s)",
                minimum=0, maximum=10, step=0.05,
                tip_zh="战斗界面消失后，攻击按住状态继续保留的时长。",
                tip_en="How long an attack hold is kept after the combat HUD disappears.",
            ),
            _field(
                "Lock Session Gap (s)", "锁敌会话间隔（秒）", "Lock session gap (s)",
                minimum=0, maximum=60, step=0.5, decimals=1,
                tip_zh="没有战斗界面后，下一场战斗重新自动锁定的间隔时长。",
                tip_en="Delay without the combat HUD before auto-locking again in the next fight.",
            ),
            _field(
                "Auto Skill", "自动释放技能（E）", "Use E automatically", kind="bool",
                tip_zh="E 图标亮起时自动按下技能按键。",
                tip_en="Presses the skill key when the E icon is lit.",
            ),
            _field(
                "Skill Key", "技能按键", "Skill key", kind="text",
                tip_zh="游戏内技能使用的按键。",
                tip_en="The key the game uses for the skill.",
            ),
            _field(
                "Auto Ultimate", "自动释放绝技（Q）", "Use Q automatically", kind="bool",
                tip_zh="Q 图标发光时自动按下绝技按键。",
                tip_en="Presses the ultimate key when the Q icon glows.",
            ),
            _field(
                "Ultimate Key", "绝技按键", "Ultimate key", kind="text",
                tip_zh="游戏内绝技使用的按键。",
                tip_en="The key the game uses for the ultimate.",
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
                tip_en="Claims the chests after a won match for 5 Free Time each.",
            ),
            _field(
                "Sell Weaker Informants", "出售较弱的知情者", "Sell weaker Informants", kind="bool",
                tip_zh="仅英文客户端：槽位已满且商店中有明显更强的知情者时，出售一名较弱的。",
                tip_en="English client: with full slots, sells one for a clearly stronger offer.",
            ),
            _field(
                "Use Wax Seals", "使用火漆印章", "Buy and use Wax Seals", kind="bool",
                tip_zh="仅英文客户端：用秘密线索购买效果已知的火漆印章，并用在手牌上。",
                tip_en="English client: buys Wax Seals it knows with Insider Info and uses them on your cards.",
            ),
            _field(
                "Play at 2x Speed", "两倍速出牌", "Play cards at 2x speed", kind="bool",
                tip_zh="牌桌左上角显示 1.0x 时，点击一次切换到 2.0x。",
                tip_en="Switches the card table to double speed with its own button.",
            ),
        ),
        "note_zh": "每领取一次奖励消耗 5 行程。",
        "note_en": "Each chest costs 5 Free Time.",
    },
    "AutoCoffeeTask": {
        "summary_zh": "自动经营咖啡工坊，按所选模式完成营业、结算并领取奖励。",
        "summary_en": "Runs the Coffee Workshop automatically in the selected mode, settles sales, and claims rewards.",
        "fields": (
            _field(
                "Mode", "经营模式", "Shop mode", kind="enum", options=_COFFEE_MODE_OPTIONS,
                tip_zh="咖啡工坊的经营模式。",
                tip_en="Coffee Workshop operating mode.",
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
                tip_zh="识别画面中线索图案的图像匹配阈值。",
                tip_en="Image-match threshold for detecting clue icons in the frame.",
            ),
            _field(
                "Click Cooldown (s)", "点击冷却（秒）", "Click cooldown (s)",
                minimum=0, maximum=60, step=0.1, decimals=1,
                tip_zh="两次自动点击之间的最短间隔时长。",
                tip_en="Minimum interval between automatic clicks.",
            ),
            _field(
                "Clue Click Interval (s)", "线索点击间隔（秒）", "Interval between clues (s)",
                minimum=0, maximum=60, step=0.1, decimals=1,
                tip_zh="点击不同线索之间的间隔时长。",
                tip_en="Interval between clicks on different clues.",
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
                tip_zh="触发闪避时按下的按键。",
                tip_en="Key pressed to dodge.",
            ),
            _field(
                "Key Hold (s)", "按住时长（秒）", "Key hold (s)", minimum=0, maximum=1, step=0.01,
                tip_zh="每次按下闪避键后保持按住的时长。",
                tip_en="How long the dodge key is held each time it is pressed.",
            ),
            *_region_fields("「Shift + 闪避」提示", "“Shift + dodge” prompt"),
            _field(
                "Match Threshold", "闪避提示识别阈值", "Dodge prompt threshold",
                minimum=0.3, maximum=0.99,
                tip_zh="识别「Shift + 闪避」提示图标的图像匹配阈值。",
                tip_en="Image-match threshold for detecting the “Shift + dodge” prompt icon.",
            ),
            _field(
                "Press Cooldown (s)", "按键冷却（秒）", "Press cooldown (s)",
                minimum=0, maximum=10, step=0.1, decimals=1,
                tip_zh="两次自动按下闪避键之间的最短间隔时长。",
                tip_en="Minimum interval between automatic dodge-key presses.",
            ),
        ),
        "note_zh": "识别到闪避提示后自动按键；这是默认开启的常驻任务，不需要时请在任务列表关闭。",
        "note_en": "Presses the dodge key when the prompt appears. This is an always-on trigger enabled by default; switch it off in the task list when you do not need it.",
    },
    "AutoSkillDialTask": {
        "summary_zh": "出现馨西亚二世的技能表盘时，在指针经过黄色区域时按下技能键。",
        "summary_en": "Presses the skill key while the pointer of Cynthia II's timing dial is on the yellow zone.",
        "fields": (
            _field(
                "Skill Key", "技能按键", "Skill key", kind="text",
                tip_zh="表盘出现时按下的按键。",
                tip_en="Key pressed on the dial.",
            ),
            _field(
                "Input Delay (s)", "输入延迟（秒）", "Input delay (s)", minimum=0, maximum=0.2, step=0.01,
                tip_zh="从截取画面到游戏收到按键的时长。",
                tip_en="Time between the captured picture and the game receiving the key.",
            ),
            _field(
                "Press Cooldown (s)", "按键冷却（秒）", "Press cooldown (s)",
                minimum=0, maximum=10, step=0.1, decimals=1,
                tip_zh="两次自动按下技能键之间的最短间隔时长。",
                tip_en="Minimum interval between automatic skill-key presses.",
            ),
        ),
        "note_zh": "请自行释放技能；任务只负责表盘上的按键时机。",
        "note_en": "Start the skill yourself; the task only times the presses on the dial.",
    },
    "AutoFPromptTask": {
        "summary_zh": "敌人身上出现红圈 F 时按下 F，并自动完成圆盘中带 F 的 QTE。",
        "summary_en": "Presses F on the red finisher ring of a broken enemy and answers round QTE discs with an F.",
        "fields": (
            _field(
                "Finisher", "红圈 F 追击", "Finisher ring", kind="bool",
                tip_zh="敌人被打崩后出现红圈 F 时按一次 F，让位于化解和闪避。",
                tip_en="Presses F once on the red ring of a broken enemy; resolve and dodge come first.",
            ),
            _field(
                "Quick-Time Disc", "F 圆盘 QTE", "Quick-time disc", kind="bool",
                tip_zh="先按住 F；圆盘闪黄时改为连按。",
                tip_en="Holds F first and taps it when the disc flashes yellow.",
            ),
            _field(
                "Press Cooldown (s)", "追击冷却（秒）", "Finisher cooldown (s)",
                minimum=0, maximum=10, step=0.1, decimals=1,
                tip_zh="两次自动追击之间的最短间隔时长。",
                tip_en="Minimum interval between automatic finisher presses.",
            ),
        ),
        "note_zh": "只识别按键为 F 的提示；拾取、对话等普通 F 提示不会触发。",
        "note_en": "Only prompts that show F are recognised; ordinary F prompts such as pick up or talk are ignored.",
    },
    "AutoEstateTask": {
        "summary_zh": "从主界面进入城市地产收益，核对并领取收益后返回主界面。",
        "summary_en": "Opens City Trends > Estate from the main screen, checks and claims the income, then returns to the main screen.",
        "fields": (
            _field(
                "Read Only (No Claim)", "只读模式（不领取奖励）", "Read-only mode (do not claim)", kind="bool",
                tip_zh="只预览地产收益而不领取奖励。",
                tip_en="Preview estate income without claiming rewards.",
            ),
            _field(
                "Accept One Extra Column", "接受多出一列的凭证", "Accept one extra receipt column", kind="bool",
                tip_zh="接受某一列余额比预览多 1 的领取凭证。",
                tip_en="Accept a claim receipt with one balance column 1 higher than the preview.",
            ),
            _field(
                "OCR Threshold", "文字识别阈值", "OCR threshold", minimum=0.01, maximum=1,
                tip_zh="识别地产文字和数字的 OCR 置信度阈值。",
                tip_en="OCR confidence threshold for estate text and numbers.",
            ),
            _field(
                "Navigation Timeout (s)", "进入页面超时（秒）", "Navigation timeout (s)",
                minimum=3, maximum=120, step=1, decimals=1,
                tip_zh="到达地产页面的等待超时时间。",
                tip_en="Timeout for reaching the estate page.",
            ),
            _field(
                "Step Timeout (s)", "单步超时（秒）", "Step timeout (s)",
                minimum=2, maximum=120, step=1, decimals=1,
                tip_zh="单步页面切换或等待领取凭证的超时时间。",
                tip_en="Timeout for a page transition or waiting for the claim receipt.",
            ),
            _field(
                "Loading Timeout (s)", "加载超时（秒）", "Loading timeout (s)",
                minimum=5, maximum=300, step=1, decimals=1,
                tip_zh="等待加载画面、过场动画或页面切换的超时时间。",
                tip_en="Timeout for loading screens, cutscenes, or page transitions.",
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
                "Luna Grace after login", "登录后领取月卡奖励", "Luna’s Grace after login", kind="bool",
                tip_zh="登录后自动领取已生效的月卡奖励。",
                tip_en="Claim the active monthly pass reward after automatic login.",
            ),
            _field(
                "Match Threshold", "登录界面识别阈值", "Login screen threshold", minimum=0, maximum=1,
                tip_zh="识别登录界面的图像匹配阈值。",
                tip_en="Image-match threshold for detecting the login screen.",
            ),
            _field(
                "Click Cooldown (s)", "点击冷却（秒）", "Click cooldown (s)", kind="int",
                minimum=0, maximum=60, step=1, decimals=0,
                tip_zh="两次自动点击之间的最短间隔时长。",
                tip_en="Minimum interval between automatic clicks.",
            ),
        ),
        "note_zh": "只在前台游戏窗口识别并点击登录按钮；游戏不在前台时不会操作。",
        "note_en": "Only recognizes and clicks the login button while the game is in the foreground. It does nothing when the game is in the background.",
    },
    "AutoRedeemCodeTask": {
        "summary_zh": "从游戏内打开兑换码界面，自动输入并提交在线、内置和自定义兑换码。",
        "summary_en": "Opens the in-game redemption dialog and submits online, built-in, and custom codes.",
        "fields": (
            _field(
                "Fetch Online Codes", "联网获取兑换码", "Fetch online codes", kind="bool",
                tip_zh="联网获取在线兑换码列表。",
                tip_en="Fetch the online redemption code list.",
            ),
            _field(
                "Custom Codes", "补充兑换码", "Custom codes", kind="text",
                tip_zh="在线和内置列表之外需要额外兑换的兑换码。",
                tip_en="Extra redemption codes to use in addition to the online and built-in lists.",
            ),
        ),
        "note_zh": "需要简体中文界面、16:9 前台游戏窗口并手动启动。只有游戏明确显示可识别的成功提示时才记为成功，其余结果会如实报告；奖励通过游戏内邮件发放。",
        "note_en": "Requires the Simplified Chinese UI, a 16:9 foreground game window, and a manual start. A result is successful only when the game shows a recognized success message; other outcomes are reported as-is. Rewards arrive by in-game mail.",
    },
    "AutoResolveTask": {
        "summary_zh": "出现化解提示时自动点击，随后继续按住左键攻击。",
        "summary_en": "Clicks automatically when the resolve prompt appears, then resumes holding left click to attack.",
        "fields": (
            *_region_fields("「右键 + 化解」提示", "“Right-click + resolve” prompt"),
            _field(
                "Match Threshold", "化解提示识别阈值", "Resolve prompt threshold",
                minimum=0.3, maximum=0.99,
                tip_zh="识别「右键 + 化解」提示图标的图像匹配阈值。",
                tip_en="Image-match threshold for detecting the “Right-click + resolve” prompt icon.",
            ),
            _field(
                "Click Cooldown (s)", "点击冷却（秒）", "Click cooldown (s)",
                minimum=0, maximum=10, step=0.1, decimals=1,
                tip_zh="两次自动右键化解之间的最短间隔时长。",
                tip_en="Minimum interval between automatic right-click resolve actions.",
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
                tip_zh="跳过遇到的剧情。",
                tip_en="Skip story scenes encountered.",
            ),
            _field(
                "Pick Only Answer", "自动选择唯一选项", "Pick the only answer", kind="bool",
                tip_zh="对话只有一个选项时按 F 选择；有多个选项时由你选择。",
                tip_en="Press F only when a dialogue offers exactly one answer.",
            ),
            _field(
                "Match Threshold", "跳过按钮识别阈值", "Skip button threshold", minimum=0, maximum=1,
                tip_zh="识别跳过剧情按钮的图像匹配阈值。",
                tip_en="Image-match threshold for detecting the skip-story button.",
            ),
            _field(
                "Click Cooldown (s)", "点击冷却（秒）", "Click cooldown (s)",
                minimum=0, maximum=60, step=0.1, decimals=1,
                tip_zh="两次自动点击之间的最短间隔时长。",
                tip_en="Minimum interval between automatic clicks.",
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
                widget.setAccessibleName(self._label(spec))
                tip = self._help_text(spec)
                widget.toggled.connect(
                    lambda checked, key=key: self._commit(key, bool(checked))
                )
                row = QWidget(self)
                row.setObjectName(self._object_name(key) + "Row")
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.setSpacing(5)
                row_layout.addWidget(widget)
                cue = HelpCue(row)
                cue.setObjectName(self._object_name(key) + "Help")
                cue.setToolTip(tip)
                cue.setAccessibleName(tip)
                cue.setVisible(bool(tip))
                row_layout.addWidget(cue)
                row_layout.addStretch(1)
                cue.bind(row, widget)
                form.addRow(row)
            else:
                title = QLabel(self._label(spec), self)
                title.setObjectName(self._object_name(key) + "Label")
                tip = self._help_text(spec)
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
                widget.setAccessibleName(self._label(spec))
                title_row = QWidget(self)
                title_row.setObjectName(self._object_name(key) + "LabelRow")
                title_layout = QHBoxLayout(title_row)
                title_layout.setContentsMargins(0, 0, 0, 0)
                title_layout.setSpacing(5)
                title_layout.addWidget(title)
                cue = HelpCue(title_row)
                cue.setObjectName(self._object_name(key) + "Help")
                cue.setToolTip(tip)
                cue.setAccessibleName(tip)
                cue.setVisible(bool(tip))
                title_layout.addWidget(cue)
                title_layout.addStretch(1)
                cue.bind(title_row, title, widget)
                title.setBuddy(widget)
                form.addRow(title_row, widget)
            self.controls[key] = widget

        note = self._schema["note_zh"] if self._is_zh() else self._schema["note_en"]
        self.note_label = Label(note, "secondary", self, word_wrap=True)
        self.note_label.setObjectName("compactTaskSettingsNote")
        root.addWidget(self.note_label)
        self.note_label.hide()
        root.addStretch(1)

    @staticmethod
    def _object_name(key: str) -> str:
        return "taskSetting_" + "".join(char.lower() if char.isalnum() else "_" for char in key)

    @staticmethod
    def _is_zh() -> bool:
        return _tr("", "en") == ""

    def _label(self, spec: dict) -> str:
        return spec["zh"] if self._is_zh() else spec["en"]

    def _help_text(self, spec: dict) -> str:
        return spec["tip_zh"] if self._is_zh() else spec["tip_en"]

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
