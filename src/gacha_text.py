"""English copy for the text that the gacha logic modules produce in Chinese.

``gacha_insights``, ``gacha_odds``, ``gacha_analysis``, ``gacha_store`` and
``silver_gacha_api`` return ready-made Simplified Chinese sentences and use the
Chinese pool names as keys. They stay as they are in the official ok-spa, so
later updates merge cleanly; the page passes their text through ``localize``
just before showing it. The Simplified Chinese UI gets the text unchanged.
"""
from __future__ import annotations

from dataclasses import replace
import re

from src.ui_text import uses_simplified_chinese_ui

# Names used by the English client itself.
POOL_NAMES = {
    "限时剧目": "Limited-Time Repertoire",
    "限时独白": "Limited-Time Monologue",
    "固定剧目": "Standard Repertoire",
    "固定独白": "Standard Monologue",
    "首演剧目": "Debut Performance",
}

RATING_NAMES = {
    "万里挑一至臻欧皇": "One in a million",
    "万里挑一至尊欧皇": "Supremely blessed",
    "万里挑一欧皇": "Blessed",
    "至臻欧皇": "Extremely lucky",
    "至尊欧皇": "Very lucky",
    "尊贵欧皇": "Lucky",
    "薛定谔的欧皇": "Slightly lucky",
    "欧非守恒": "Balanced",
    "薛定谔的非酋": "Slightly unlucky",
    "绝世非酋": "Unlucky",
    "万里挑一非酋": "Very unlucky",
    "万里挑一绝世非酋": "Extremely unlucky",
}

_EXACT = {
    **POOL_NAMES,
    **RATING_NAMES,
    "五星": "5★", "四星": "4★", "三星": "3★", "其他": "Other", "其他卡池": "Other pool",
    "未知卡池": "Unknown pool", "未知物品": "Unknown item", "日期未知": "Unknown date",
    # Rating and rhythm
    "生涯评级": "Career rating", "区间评级": "Rating for this range",
    "手气待揭晓": "Rating pending", "出货后解锁娱乐评级": "Unlocks after your first 5★",
    "按平均 UP 间隔评级": "Rated by the average UP interval",
    "按截止最后一个最高稀有度的抽数评级": "Rated by the pulls up to your last 5★",
    "非 UP 五星，不重置 UP 保底": "Off-rate 5★; it does not reset UP pity",
    "首次出货只知道已导入的抽数下限": "First known 5★; the real interval may be longer",
    "再抽到一次同稀有度，就能统计本区间的出货间隔。":
        "One more 5★ is needed to show intervals for this range.",
    # Forecast
    "已导入记录超过保底抽数，请先核对记录。": "The records exceed the pity limit. Check them first.",
    "暂未确认这个卡池适用的保底规则。": "The pity rule of this pool is not known yet.",
    "已导入记录的保底抽数无效，请核对记录。": "The pity count in the records is invalid. Check them.",
    "请输入有效的已垫抽数。": "Enter a valid number of pulls.",
    "第 66 抽起递增 · 逐抽概率为拟合值": "Rises from pull 66 · per-pull rates are fitted",
    "首演剧目 · 基础概率估算": "Debut Performance · base-rate estimate",
    # Sync
    "仅支持在 Windows 上读取《白银之城》登录态。": "The Silver Palace login can only be read on Windows.",
    "找不到 .kv_mk.bin，请先启动《白银之城》并登录一次。":
        "The saved login key was not found. Start Silver Palace and sign in once.",
    "读取本地登录态失败（可能登录数据损坏或已过期）。":
        "The saved login could not be read (damaged or expired).",
    "未找到《白银之城》客户端或游戏登录数据。请先启动游戏并登录一次。":
        "Silver Palace or its saved login was not found. Start the game and sign in once.",
    "本地没有 HeSDK 登录会话，请先启动游戏并登录一次。":
        "There is no saved login. Start the game and sign in once.",
    "本地登录会话缺少令牌，请重新启动游戏登录。": "The saved login is incomplete. Restart the game and sign in.",
    "本地登录数据里缺少角色/区服信息，请进入游戏后再试。":
        "The saved login has no character or server. Enter the game, then try again.",
    "无法确定国际服所在大区（asia/na/eu/hmt），请先进入游戏一次或在游戏内打开一次「破幕记录」后重试。":
        "The server region (asia/na/eu/hmt) is unknown. Enter the game or open the pull history in it once, "
        "then try again.",
    "无法连接 HeSDK 登录服务，请检查网络连接。": "The login service could not be reached. Check your connection.",
    "登录态验证失败，请重新启动游戏并登录后再试。": "The login was rejected. Restart the game, sign in and try again.",
    "无法解密 HeSDK 登录响应，请稍后重试。": "The login reply could not be read. Try again later.",
    "HeSDK 未返回 ticket，请重新登录游戏后再试。": "The login service sent no ticket. Sign in to the game again.",
    "无法连接破幕记录服务，请检查网络连接。": "The pull history service could not be reached. Check your connection.",
    "破幕记录服务返回错误，请重新启动游戏登录后再试。":
        "The pull history service returned an error. Restart the game, sign in and try again.",
    "获取破幕记录令牌失败，请在游戏内打开一次「破幕记录」后重试。":
        "Access to the pull history failed. Open the pull history in the game once, then try again.",
    "同步已取消。": "Sync cancelled.",
    "拉取破幕记录失败，请检查网络连接。": "The pull history could not be downloaded. Check your connection.",
    "破幕记录服务繁忙，请稍后再试。": "The pull history service is busy. Try again later.",
    "破幕记录读取失败，请稍后重试。": "The pull history could not be read. Try again later.",
    "记录分页格式异常，请稍后重试。": "A page of the history has an unexpected format. Try again later.",
    "官方记录星级异常，请稍后重试。": "The history contains an unknown rarity. Try again later.",
    "破幕记录分页意外中断，请稍后重试。": "The history ended unexpectedly. Try again later.",
    "破幕记录分页游标重复，请稍后重试。": "The history repeated a page. Try again later.",
    "破幕记录页数异常，请稍后重试。": "The history has too many pages. Try again later.",
    "官方记录时间顺序异常，请稍后重试。": "The history is out of order. Try again later.",
    "官方服务跳转到未知地址，已停止同步。": "The service redirected to an unknown address, so the sync was stopped.",
    # Import and local files
    "UP 标记只能是 0 或 1。": "The UP flag must be 0 or 1.",
    "UP 标记无法识别。": "The UP flag is not recognized.",
    "时间戳无效。": "Invalid timestamp.",
    "缺少抽卡时间。": "A pull time is missing.",
    "抽卡时间格式无法识别。": "A pull time has an unknown format.",
    "稀有度必须是 3、4 或 5。": "The rarity must be 3, 4 or 5.",
    "稀有度无法识别。": "The rarity is not recognized.",
    "记录等级超出范围。": "The record level is out of range.",
    "记录等级无法识别。": "The record level is not recognized.",
    "稀有度与记录等级不一致。": "The rarity does not match the record level.",
    "UP 标记与记录等级不一致。": "The UP flag does not match the record level.",
    "缺少稀有度或记录等级。": "The rarity or record level is missing.",
    "该卡池不应出现 UP 标记。": "This pool cannot have an UP flag.",
    "UID 格式无效。": "Invalid UID.",
    "记录列表格式无效。": "The record list is invalid.",
    "记录 UID 与账号不一致。": "A record belongs to another account.",
    "导入文件没有 UID，无法确定账号。": "The file has no UID, so the account is unknown.",
    "文件内容不是有效的抽卡记录。": "The file is not a valid pull history.",
    "导入文件没有可用的账号记录。": "The file has no usable account records.",
    "导入文件里没有记录列表。": "The file has no record list.",
    "导入文件里存在多个不一致的记录列表。": "The file has several record lists that do not match.",
    "白银之城区段格式无效。": "The Silver Palace section is invalid.",
    "导入文件里没有抽卡记录。": "The file has no pull records.",
    "本机抽卡记录文件已损坏，未覆盖原文件。": "The local record file is damaged. It was not overwritten.",
    "读取本机抽卡记录失败，原文件未改动。请检查文件权限或是否被占用。":
        "The local records could not be read; the file was not changed. Check its permissions or if it is in use.",
    "本机抽卡记录内容异常，未覆盖原文件。": "The local records are invalid. The file was not overwritten.",
    "本机抽卡记录版本无法识别，未覆盖原文件。": "The local record version is unknown. The file was not overwritten.",
    "本机抽卡记录内容与账号不匹配。": "The local records belong to another account.",
    "保存本机抽卡记录失败，请检查写入权限。": "The records could not be saved. Check write permissions.",
    "导出抽卡记录失败，请检查写入权限。": "The export failed. Check write permissions.",
    "删除本机抽卡记录失败，请检查文件占用与权限。":
        "The records could not be deleted. Check if the file is in use and its permissions.",
}

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _month(value: str) -> str:
    return _MONTHS[int(value) - 1]


# Sentences with values. Each pattern matches the whole text.
_PATTERNS = tuple((re.compile(pattern), build) for pattern, build in (
    (r"(\d{4}) 年 (\d\d) 月", lambda m: f"{_month(m[2])} {m[1]}"),
    (r"(\d{4}) 年 (\d\d)–(\d\d) 月", lambda m: f"{_month(m[2])}–{_month(m[3])} {m[1]}"),
    (r"(\d{4}) 年 (\d\d) 月 – (\d{4}) 年 (\d\d) 月", lambda m: f"{_month(m[2])} {m[1]} – {_month(m[4])} {m[3]}"),
    (r"合计 (\d+) 抽   ·   (.+) × (\d+)", lambda m: f"{m[1]} pulls   ·   {localize(m[2])} × {m[3]}"),
    (r"(\S+) 至 (\S+) 的记录", lambda m: f"Records from {m[1]} to {m[2]}"),
    (r"([≥>]?\d+(?:–\d+)?) 抽", lambda m: f"{m[1]} pulls"),
    (r"第 (\d+) 抽", lambda m: f"pull {m[1]}"),
    (r"(\+\d+) 抽", lambda m: m[1]),
    (r"(\d+) 次", lambda m: f"× {m[1]}"),
    (r"(\d+) 抽内", lambda m: f"in {m[1]}"),
    (r"还需 ([\d.]+) 抽", lambda m: f"{m[1]} pulls"),
    (r"最迟 (\d+) 抽出 UP", lambda m: f"UP within {m[1]} pulls at the latest"),
    (r"距硬保底 (\d+) 抽", lambda m: f"{m[1]} pulls to hard pity"),
    (r"距上次(UP|五星)的抽数", lambda m: f"Pulls since the last {localize(m[1])}"),
    (r"(UP|五星)期望", lambda m: f"Expected pulls to {localize(m[1])}"),
    (r"下一抽 (UP|五星)", lambda m: f"{localize(m[1])} on the next pull"),
    (r"下一次 (UP|五星) 落点", lambda m: f"Where the next {localize(m[1])} lands"),
    (r"提前出货  ·  (\d+) / (\d+) 次", lambda m: f"Early drops  ·  {m[1]} / {m[2]}"),
    (r"以完整间隔中 (\d+) 抽内出货为准，仅供娱乐",
     lambda m: f"Early means within {m[1]} pulls, counting complete intervals only. For fun."),
    (r"首演已记录 (\d+) 抽，保底已达成，不再预测后续。",
     lambda m: f"{m[1]} Debut pulls recorded and the guarantee is used up, so there is no forecast."),
    (r"不支持的国际服大区：(.*)", lambda m: f"Unsupported server region: {m[1]}"),
    (r"读不到启动器的 DeviceUDID（注册表 (.*)）。",
     lambda m: f"The launcher's device ID was not found (registry: {m[1]})."),
    (r"HeSDK 返回异常（HTTP (\d+)），请稍后重试。",
     lambda m: f"The login service sent an unexpected reply (HTTP {m[1]}). Try again later."),
    (r"破幕记录接口返回异常（HTTP (\d+)），请稍后重试。",
     lambda m: f"The pull history service sent an unexpected reply (HTTP {m[1]}). Try again later."),
    (r"正在读取「(.+)」破幕记录…", lambda m: f"Reading {localize(m[1])}…"),
    (r"正在读取「(.+)」破幕记录 · 第 (\d+) 页", lambda m: f"Reading {localize(m[1])} · page {m[2]}"),
    (r"本机抽卡记录内容异常，未覆盖原文件：(.*)",
     lambda m: f"The local records are invalid. The file was not overwritten: {localize(m[1])}"),
    (r"记录数量超过 (\d+) 条上限。", lambda m: f"There are more than {m[1]} records."),
    (r"第 (\d+) 条记录(.+)。", lambda m: f"Record {m[1]}: {_RECORD_ERRORS.get(m[2], m[2])}."),
))
_RECORD_ERRORS = {
    "不是对象": "not a JSON object", "缺少物品名称": "the item name is missing", "物品名称过长": "the item name is too long",
    "缺少卡池": "the pool is missing", "卡池编号过长": "the pool ID is too long", "卡池名称过长": "the pool name is too long",
    "顺序无法识别": "the order is not recognized", "物品类型过长": "the item type is too long",
}


def localize(text) -> str:
    """Return ``text`` for the current UI language; unknown text is unchanged."""
    text = str(text if text is not None else "")
    if not text or text.isascii() or uses_simplified_chinese_ui():
        return text
    exact = _EXACT.get(text)
    if exact is not None:
        return exact
    for pattern, build in _PATTERNS:
        match = pattern.fullmatch(text)
        if match is not None:
            return build(match)
    return text


def localize_header(header):
    """Localize a ``gacha_insights.MonthHeader``."""
    return replace(header, title=localize(header.title), span=localize(header.span), tooltip=localize(header.tooltip))


def localize_row(row):
    """Localize a ``gacha_insights.HistoryRow``; item names stay as recorded."""
    if uses_simplified_chinese_ui():
        return row
    detail = " · ".join(
        re.sub(r"^距上次同稀有度 (\d+) 抽$", r"\1 pulls since the last one of this rarity", localize(part))
        for part in row.detail.split(" · "))
    return replace(row, label=localize(row.label), result_text=localize(row.result_text), detail=detail,
                   stamp_title=localize(row.stamp_title))


def localize_meter(meter):
    """Localize a ``gacha_insights.LuckMeter``; the view translates the badge."""
    return replace(meter, label=localize(meter.label), tooltip=localize(meter.tooltip))


def forecast_help(rule, *, target_is_up: bool, auto_pity: int, manual_pity: int | None, chinese: str) -> str:
    """English version of ``gacha_odds.odds_tooltip``; ``chinese`` is its result."""
    if uses_simplified_chinese_ui():
        return chinese
    if rule is None:
        return localize(chinese)
    target = "UP" if target_is_up else "5★"

    def pct(value: float) -> str:
        return f"{value * 100:.1f}%"

    if manual_pity is None:
        state = f"Based on your records: {auto_pity} pulls since the last {target}."
    else:
        state = "Based on the number of pulls you entered."
    if rule.has_estimate:
        rates = (f"According to the 19 December notice, the base {target} rate is {pct(rule.base)}. It rises from pull 66, "
                 f"reaches {pct(rule.peak)} on pull {rule.hard - 1}, and pull {rule.hard} is a guaranteed {target}."
                 + (" An off-rate 5★ does not reset the UP count." if target_is_up else "")
                 + f" The rates in between are not published; the curve is fitted to the consolidated rate of "
                   f"{pct(rule.consolidated)} and is only a reference.")
    else:
        rates = (f"Community estimate (unofficial): base 5★ rate {pct(rule.base)}, hard pity on pull {rule.hard}. "
                 f"There is no forecast after {rule.hard} pulls.")
    return " ".join((
        state, rates,
        f"With more than 600 pulls in one pool and complete {target} intervals, the model can be fitted to your records; "
        "the dashed line is the original model.",
        f"The per-pull curve assumes you have no {target} yet; the cumulative curve is the chance of at least one by that pull.",
        "The number in the ring is where the chance reaches 50%. The expected value is the average number of pulls to the first drop.",
    ))
