"""Chinese display text for task details, notifications and validation.

Tasks keep stable English keys and diagnostic messages for configs, reports and
tests.  ok-script's Qt views already pass those strings through its ``app``
translation context; this module supplies the project's missing catalog and
the sentences that contain runtime values.  Nothing here changes task state or
the language of a saved report.
"""

from __future__ import annotations

import gettext
import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLocale, QTranslator

from src.daily_plan import DAILY_STEPS
from src.ui_text import uses_simplified_chinese as _uses_simplified_chinese
from src.ui_text import uses_simplified_chinese_ui

_I18N_PATH = Path(__file__).resolve().parent.parent / "i18n"
_CATALOG_PATH = _I18N_PATH / "zh_CN" / "LC_MESSAGES" / "ok.mo"
_EN_CATALOG_PATH = _I18N_PATH / "en_US" / "LC_MESSAGES" / "ok.mo"

# Chinese game terms inside otherwise English sentences, for interfaces that
# are not Chinese.  Longer terms come first.  Stored values stay Chinese.
_EN_TERMS = {
    "无法启动《白银之城》：没有找到官方启动器 Launcher.exe。请在 设置 → Game Launch → Game Path "
    "填写官方启动器 Launcher.exe 或其安装目录。":
        "Could not start Silver Palace: the official Launcher.exe was not found. Set it, or its "
        "install folder, in Settings → Game Launch → Game Path.",
    "无法启动《白银之城》：设置中的 Game Path 无效：":
        "Could not start Silver Palace: the Game Path setting is invalid: ",
    "。请填写官方启动器 Launcher.exe 或其安装目录。":
        ". Enter the official Launcher.exe or its install folder.",
    "漫游 → 历练": "Detective's Gauntlets",
    "当前可领取": "claimable now",
    "请选择副本": "Choose a gauntlet",
    "暂未选择": "Not selected",
    "城中漫游": "City Roaming",
    "侦探行令": "Truthfinder's Warrant",
    "阶段计划": "Phase Plan",
    "待办事项": "Agenda",
    "开幕签到": "opening sign-in",
    "领取全部": "Claim All",
    "一键领取": "Claim All",
    "一键收取": "Claim All",
    "领取奖励": "Claim Rewards",
    "待领取": "claimable",
    "已获得": "Obtained",
    "历练": "Detective's Gauntlets",
    "纪事": "Journal Records",
    "行录": "reward track",
    "行程": "card-game runs",
    "邮件": "mail",
    "领取": "Claim",
    "结算": "Settle",
    "继续": "Continue",
    "跳过": "Skip",
    "闪避": "Dodge",
    "化解": "Resolve",
}

# Terms used in sentences assembled by validators.  The PO catalog remains the
# first source; this is also a fallback for a source checkout without a build.
_FIELD_ZH = {
    "Auto Lock": "自动锁定",
    "Lock Button": "锁定按键",
    "Auto Skill": "自动释放技能",
    "Auto Ultimate": "自动释放绝技",
    "Click Cooldown": "点击冷却",
    "Match Threshold": "匹配阈值",
    "OCR Threshold": "OCR 阈值",
    "Lock Threshold": "锁定阈值",
    "Combat HUD Threshold": "战斗界面阈值",
    "HUD Loss Grace": "战斗界面消失宽限",
    "Lock Session Gap": "锁定会话间隔",
    "Navigation Timeout (s)": "导航超时（秒）",
    "Step Timeout (s)": "每步超时（秒）",
    "Loading Timeout (s)": "加载超时（秒）",
    "Press Cooldown": "按键冷却",
    "Key Hold": "按键持续时间",
    "Left": "左边界",
    "Right": "右边界",
    "Top": "上边界",
    "Bottom": "下边界",
    "Read Only (No Claim)": "只读预览（不领取）",
    "Accept One Extra Column": "接受多一栏收益",
    "Claim Rewards": "领取奖励",
    "Sell Weaker Informants": "出售较弱的知情者",
    "Use Wax Seals": "使用火漆印章",
    "Play at 2x Speed": "两倍速出牌",
    "Custom Codes": "补充兑换码",
    "Fetch Online Codes": "联网获取兑换码",
    "Mode": "模式",
    "Skip Story": "跳过剧情",
}

_PAGE_ZH = {
    "HOME": "主界面",
    "MENU": "主菜单",
    "CITY": "城市",
    "ESTATE": "地产",
    "UNKNOWN": "未知",
}

_DAILY_STATUS_ZH = {
    "completed": "已完成",
    "partial": "部分完成",
    "blocked": "已阻止",
    "failed": "失败",
}

_OUTCOME_ZH = {
    "verified": "已核验",
    "returned": "已返回",
    "read_only": "只读预览",
    "skipped": "已跳过，未领取",
    "not_ready": "未就绪",
    "incomplete": "读数不完整",
    "blocked": "已阻止",
    "timeout": "导航超时",
    "unconfirmed": "回执未确认",
    "assist_unconfirmed": "协助奖励未确认",
    "state_conflict": "页面状态矛盾",
    "no_button": "未找到唯一按钮",
    "aborted": "已中止",
    "error": "运行异常",
    "confirmation_failed": "操作前确认失败",
    "reader_error": "画面读取失败",
    "not_foreground": "游戏不在前台",
    "send_error": "输入调用异常",
    "stopped": "已停止",
    "return_unconfirmed": "未能确认返回主界面",
    "unknown": "未知",
}

_CARD_STATUS_ZH = {
    "single_done": "单次推关完成",
    "pilot": "托管运行结束",
    "all_cleared": "全部通关",
}

_DAILY_STEP_ZH = {step.title_en: step.title_zh for step in DAILY_STEPS}
_DAILY_STEP_STATE_ZH = {
    **_DAILY_STATUS_ZH,
    "stopped": "已停止",
    "skipped": "已跳过",
    "off": "未启用",
    "pending": "待执行",
    "running": "运行中",
    "not_applicable": "不适用",
}


@lru_cache(maxsize=4)
def _load_translation(path: Path, mtime_ns: int, size: int):
    del mtime_ns, size  # cache-key components only
    with path.open("rb") as stream:
        return gettext.GNUTranslations(stream)


def _translation(path: Path | None = None):
    path = path or _CATALOG_PATH
    try:
        stat = path.stat()
    except OSError:
        return None
    try:
        return _load_translation(path, stat.st_mtime_ns, stat.st_size)
    except (OSError, EOFError):
        return None


def _catalog_text(text: str) -> str:
    translation = _translation()
    if translation is None:
        return text
    return translation.gettext(text)


def _field_zh(text: str) -> str:
    translated = _catalog_text(text)
    if translated != text:
        return translated
    return _FIELD_ZH.get(text, text)


# Numbers in the estate/player reports use comma-grouped integers or "?", and
# two columns are represented as e.g. "12,300 / 4,500".
_PAIR = r"[0-9?,]+(?: / [0-9?,]+)?"
_DESC = (
    r"ordinary income (?P<amount>" + _PAIR + r") "
    r"\((?P<rate>" + _PAIR + r")/min\), balance (?P<balance>" + _PAIR + r")"
)


def _estate_desc(match: re.Match) -> str:
    return f"普通收益 {match['amount']}（{match['rate']}/分钟），余额 {match['balance']}"


_RULES = []


def _rule(pattern: str, render):
    _RULES.append((re.compile(pattern), render))


def _format(fmt: str):
    return lambda match: fmt.format(**match.groupdict())


# Config validators produce field names and ranges dynamically.  Complete
# catalog sentences take precedence, so these cover newly added or changed
# options without duplicating each static translation here.
_rule(
    r"(?P<field>.+?) must be a number between (?P<low>-?\d+(?:\.\d+)?) and "
    r"(?P<high>-?\d+(?:\.\d+)?)(?P<seconds> seconds)?\.",
    lambda m: f"{_field_zh(m['field'])}必须是 {m['low']} 到 {m['high']}"
    f"{' 秒' if m['seconds'] else ' '}之间的数字。",
)
_rule(
    r"(?P<field>.+?) must be between (?P<low>-?\d+(?:\.\d+)?) and "
    r"(?P<high>-?\d+(?:\.\d+)?)(?P<seconds> seconds)?\.",
    lambda m: f"{_field_zh(m['field'])}必须在 {m['low']} 到 {m['high']}"
    f"{' 秒' if m['seconds'] else ' '}之间。",
)
_rule(
    r"(?P<field>.+?) must be true or false\.",
    lambda m: f"{_field_zh(m['field'])}必须是 true 或 false。",
)
_rule(
    r"Custom Codes contains an unsupported entry \((?P<sample>[^)]*)\)\. "
    r"Use 4–32 uppercase letters or digits per code\.",
    _format(
        "补充兑换码包含不支持的条目（{sample}）。"
        "每个兑换码必须为 4–32 位大写字母或数字。"
    ),
)

# Task result/notification sentences with runtime values.
_rule(
    r"Card Game stopped after an unexpected (?P<error>[A-Za-z_][A-Za-z0-9_]*); "
    r"check the game screen before retrying\.",
    _format("红藤卡牌因意外错误 {error} 停止；请检查游戏画面后重试。"),
)
_rule(
    r"Card Game run finished \((?P<status>[^)]+)\)\.",
    lambda m: f"红藤卡牌运行结束（{_CARD_STATUS_ZH.get(m['status'], m['status'])}）。",
)
_rule(
    r"Coffee Workshop stopped after (?P<error>[A-Za-z_][A-Za-z0-9_]*); "
    r"check the game screen before retrying\.",
    _format("咖啡工坊因意外错误 {error} 停止；请检查游戏画面后重试。"),
)
_rule(
    r"Story skip confirmation button detected \(confidence (?P<confidence>\d+\.\d+)\); "
    r"clicked it to confirm skipping the story\.",
    _format("检测到剧情跳过确认按钮（置信度 {confidence}），已点击确认跳过剧情。"),
)
_rule(
    r"Story Skip button detected \(confidence (?P<confidence>\d+\.\d+)\); "
    r"clicked it to skip the story\.",
    _format("检测到剧情跳过按钮（置信度 {confidence}），已点击跳过剧情。"),
)
_rule(
    r"Story dialogue advance prompt detected \(confidence (?P<confidence>\d+\.\d+)\); "
    r"clicked it to advance the dialogue\.",
    _format("检测到剧情对话推进提示（置信度 {confidence}），已点击推进对话。"),
)
_rule(
    r"Story dialogue subtitle detected \(confidence (?P<confidence>\d+\.\d+)\); "
    r"sent Space to advance the dialogue\.",
    _format("检测到剧情对话字幕（置信度 {confidence}），已发送空格键推进对话。"),
)
_rule(
    r"Clue at \((?P<x>-?\d+), (?P<y>-?\d+)\) detected "
    r"\(confidence (?P<confidence>\d+\.\d+)\); clicked it to collect the clue\.",
    _format("在 ({x}, {y}) 检测到线索（置信度 {confidence}），已点击收集。"),
)
_rule(
    r"Login screen detected \(confidence (?P<confidence>\d+\.\d+)\); "
    r"clicked the screen to enter the game\.",
    _format("检测到登录界面（置信度 {confidence}），已点击屏幕进入游戏。"),
)
_rule(
    r"Dodge prompt icon detected; pressed (?P<key>.+) to dodge\.",
    _format("检测到闪避提示图标，已按下 {key} 闪避。"),
)
_rule(
    r"Skill dial: pressed (?P<key>.+) on the yellow zone\.",
    _format("技能表盘：已在黄色区域按下 {key}。"),
)
_rule(r"Finisher prompt: pressed F\.", _format("追击提示：已按下 F。"))
_rule(r"Answered the F quick-time disc\.", _format("已完成 F 圆盘 QTE。"))
_rule(
    r"The F quick-time disc did not end; please press F yourself\.",
    _format("F 圆盘 QTE 一直没有结束，请自己按 F。"),
)

# One-click daily and the City Estate status report.  Lines are translated
# independently because a report joins many status sentences with newlines.
_rule(
    r"Daily Automation · (?P<status>[a-z_]+)",
    lambda m: f"一键日常 · {_DAILY_STATUS_ZH.get(m['status'], m['status'])}",
)
_rule(
    r"Step results: (?P<items>.+)\.",
    lambda m: "步骤结果：" + "；".join(
        _daily_step_result_zh(item) for item in m["items"].split("; ")
    ) + "。",
)
_rule(
    r"City Estate: (?P<outcome>[a-z_]+)\.",
    lambda m: f"城市地产：{_OUTCOME_ZH.get(m['outcome'], m['outcome'])}。",
)
_rule(
    r"City Estate · (?P<scope>.+)",
    lambda m: f"城市地产 · {m['scope'].replace('foreground game window', '前台游戏窗口')}",
)
_rule(
    r"'(?P<label>.+)' was not a unique target on the (?P<page>\S+) page; no click was sent\.",
    lambda m: f"在{_PAGE_ZH.get(m['page'], m['page'])}页面上无法唯一定位“{m['label']}”；未发送点击。",
)
_rule(
    r"The estate page showed conflicting claim labels; no click was sent\.",
    _format("地产页面显示了相互矛盾的领取标签；未发送点击。"),
)
_rule(
    r"Read-only preview: ordinary income is on cooldown (?P<clock>\d+:\d+); "
    r"(?P<desc>" + _DESC + r")\.",
    lambda m: f"只读预览：普通收益冷却中（{m['clock']}）；{_estate_desc(m)}。",
)
_rule(
    r"Ordinary income is on cooldown (?P<clock>\d+:\d+); skipped without claiming\."
    r"(?: (?P<desc>" + _DESC + r")\.)?",
    lambda m: f"普通收益冷却中（{m['clock']}）；已跳过，未领取。"
    + (f"{_estate_desc(m)}。" if m["desc"] is not None else ""),
)
_rule(
    r"Ordinary income is not ready or its income/rate reading is incomplete; no claim\."
    r"(?: (?P<desc>" + _DESC + r")\.)?",
    lambda m: "普通收益尚未就绪，或收益/速率读数不完整；未领取。"
    + (f"{_estate_desc(m)}。" if m["desc"] is not None else ""),
)
_rule(
    r"The pre-claim balance was incomplete; no claim\."
    r"(?: (?P<desc>" + _DESC + r")\.)?",
    lambda m: "领取前余额读数不完整；未领取。"
    + (f"{_estate_desc(m)}。" if m["desc"] is not None else ""),
)
_rule(
    r"Read-only preview: ordinary income is claimable; (?P<desc>" + _DESC
    + r")\. Nothing was submitted\.",
    lambda m: f"只读预览：可领取普通收益；{_estate_desc(m)}。未提交领取。",
)
_rule(
    r"Receipt not confirmed before the timeout\. Stopped; no retry was made\.",
    _format("超时前未能确认回执。已停止，未重试。"),
)
_rule(
    r"Ordinary-income receipt was verified, but returning to the main screen was not confirmed\.",
    _format("普通收益回执已核验，但未能确认返回主界面。"),
)
_rule(
    r"Could not confirm return to the main screen\.",
    _format("无法确认已返回主界面。"),
)
_rule(
    r"Timed out before confirming the (?P<page>\S+) page; stopped\.",
    lambda m: f"确认{_PAGE_ZH.get(m['page'], m['page'])}页面超时；已停止。",
)
_rule(
    r"No readable (?P<page>\S+) page for (?P<seconds>[0-9.]+)s while waiting for loading "
    r"or a page transition\.",
    lambda m: f"等待加载或页面切换时，连续 {m['seconds']} 秒未能识别{_PAGE_ZH.get(m['page'], m['page'])}页面。",
)
_rule(
    r"'当前可领取' was not a unique target inside its button region; no click was sent\.",
    _format("无法在「当前可领取」按钮区域内唯一定位该按钮；未发送点击。"),
)
_rule(
    r"Ordinary income (?P<amount>" + _PAIR + r") cleared; balance (?P<old>" + _PAIR
    + r") -> (?P<new>" + _PAIR + r"), matching the preview; cooldown (?P<clock>\d+:\d+)\.",
    _format("普通收益 {amount} 已到账；余额 {old} → {new}，与预览一致；冷却 {clock}。"),
)
_rule(
    r"Ordinary income (?P<amount>" + _PAIR + r") cleared; balance (?P<old>" + _PAIR
    + r") -> (?P<new>" + _PAIR + r") \(change (?P<change>" + _PAIR
    + r")\): one column is \+1, accepted by config; cooldown (?P<clock>\d+:\d+)\.",
    _format("普通收益 {amount} 已到账；余额 {old} → {new}（变化 {change}）：其中一栏多 +1，配置接受；冷却 {clock}。"),
)
_rule(
    r"Receipt differs from the preview by one extra in one column \((?P<change>" + _PAIR
    + r")\)\. It was not accepted as verified; stopped and no retry was made\.",
    _format("回执与预览相比，其中一栏多出 1（{change}）。未将其视为已核验；已停止，未重试。"),
)
_rule(r"Assistance is complete; opening its report\.", _format("协助已完成；正在打开协助报告。"))
_rule(
    r"Assistance rewards collected and Quick Assist pressed\.",
    _format("已领取协助奖励并点击「一键协助」。"),
)
_rule(
    r"Assistance rewards were not confirmed \((?P<step>report not opened|Quick Assist)"
    r"; page (?P<page>[A-Z_]+)\)\. Check them in the game\.",
    _format("协助奖励未确认（{step}；页面 {page}）。请在游戏内核对。"),
)
_rule(r"Returned to the main screen\.", _format("已返回主界面。"))
_rule(
    r"Receipt verified; main screen return was not confirmed\.",
    _format("回执已核验，但未能确认返回主界面。"),
)
_rule(r"Main screen return was not confirmed\.", _format("未能确认返回主界面。"))
_rule(
    r"Could not recheck the click on a fresh frame \((?P<reason>.+)\); no input was sent\.",
    _format("无法在新画面上重新核对点击（{reason}）；未发送输入。"),
)
_rule(
    r"The page changed before the action was confirmed; no input was sent\.",
    _format("确认操作前页面已变化；未发送输入。"),
)
_rule(
    r"'(?P<target>.+)' was not unique on the fresh frame; no click was sent\.",
    _format("新画面上无法唯一定位“{target}”；未发送点击。"),
)
_rule(
    r"The income state changed before the claim click could be confirmed; nothing was submitted\.",
    _format("确认领取点击前收益状态已变化；未提交领取。"),
)
_rule(
    r"The game window was not in the foreground; no input was sent\.",
    _format("游戏窗口不在前台；未发送输入。"),
)
_rule(
    r"The input call raised (?P<error>[^;]+); stopped without retrying\. Check the "
    r"in-game balance before the next run\.",
    _format("输入调用抛出异常（{error}）；已停止，未重试。下次运行前请检查游戏内余额。"),
)
_rule(
    r"The task was stopped before an action could be confirmed\.",
    _format("操作确认前任务已停止。"),
)
_rule(
    r"City Estate ended without a result; no claim was confirmed\.",
    _format("城市地产未产生运行结果；未确认领取。"),
)
_rule(
    r"The captured client area is not 16:9; this calibrated estate reader stopped without input\.",
    _format("捕获的游戏客户区不是 16:9；已校准的地产读取器已停止，未发送输入。"),
)
_rule(
    r"Could not read a frame cleanly; stopped without input \((?P<reason>.+)\)\.",
    _format("无法完整读取画面（{reason}）；已停止，未发送输入。"),
)
_rule(
    r"Stopped after (?P<error>[A-Za-z_][A-Za-z0-9_]*)\. No retry was made; check the "
    r"in-game balance if a claim click may already have been sent\.",
    _format("因 {error} 停止，未重试；如果领取点击可能已经发送，请检查游戏内余额。"),
)


def _daily_step_result_zh(item: str) -> str:
    title, separator, state = item.rpartition("=")
    if not separator:
        return item
    return f"{_DAILY_STEP_ZH.get(title, title)}={_DAILY_STEP_STATE_ZH.get(state, state)}"


def _localize_line(line: str) -> str:
    if not line:
        return line
    translated = _catalog_text(line)
    if translated != line:
        return translated
    for pattern, render in _RULES:
        match = pattern.fullmatch(line)
        if match is not None:
            return render(match)
    return line


def localize_task_text(text: str) -> str:
    """Return the Simplified Chinese display form of one task-facing string.

    Static entries come from the project PO/MO catalog; sentences containing
    timestamps, coordinates, counts or statuses are rendered by the rules
    above.  Unknown text (including paths and technical error names) is kept
    verbatim rather than partially rewritten.
    """
    if not isinstance(text, str) or not text:
        return text
    translated = _catalog_text(text)
    if translated != text:
        return translated
    lines = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        lines.append(_localize_line(body) + ending)
    return "".join(lines)


def english_task_text(text: str) -> str:
    """Return the English display form of one task-facing string.

    The framework only loads a catalog for the exact system language, so a
    Polish or German Windows would show the raw Chinese option names.
    """
    if not isinstance(text, str) or not text:
        return text
    translation = _translation(_EN_CATALOG_PATH)
    if translation is not None:
        text = translation.gettext(text)
    if re.search("[\u4e00-\u9fff]", text):
        for chinese, english in _EN_TERMS.items():
            text = text.replace(chinese, english)
    return text


def display_text(text: str) -> str:
    """Translate one task string for the configured interface language."""
    from ok.ui.qt.common.config import cfg

    if uses_simplified_chinese_ui():
        return localize_task_text(text)
    if cfg.language.value.language() == QLocale.Language.Chinese:
        return text
    return english_task_text(text)


class _TaskUiTranslator(QTranslator):
    """Use the project catalog for Qt's ok-script ``app`` text context."""

    def translate(self, context, sourceText, disambiguation=None, n=-1):
        if context != "app":
            return None
        translated = display_text(sourceText)
        return translated if translated != sourceText else None

    def isEmpty(self) -> bool:
        return False


_ui_translator: _TaskUiTranslator | None = None
_ui_translator_app = None


def install_task_ui_i18n():
    """Install the task UI translator once, when a QApplication exists."""
    global _ui_translator, _ui_translator_app
    app = QCoreApplication.instance()
    if app is None:
        return None
    if _ui_translator is not None and _ui_translator_app is app:
        return _ui_translator
    translator = _TaskUiTranslator(app)
    app.installTranslator(translator)
    _ui_translator = translator
    _ui_translator_app = app
    return translator


class LocalizedTaskMixin:
    """Translate a rejected task setting at the Qt-facing validate boundary."""

    def validate(self, key, value):
        valid, message = super().validate(key, value)
        if not valid and isinstance(message, str):
            message = display_text(message)
        return valid, message
