"""Ordering and per-step switches for the one-click daily routine.

The task keeps stable English config keys for compatibility.  A daily plan is
an ordered list of stable step ids; each id also has its own boolean switch.
Only the execution order changes here -- the individual runners still enforce
their own fail-closed confirmation rules.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DailyGroup:
    """Execution metadata shared by adjacent steps of one runner."""

    id: str
    module: str
    label: str


DAILY_GROUPS = (
    DailyGroup("estate", "city_estate", "City Estate"),
    DailyGroup("rewards", "daily_rewards", "Daily rewards"),
    DailyGroup("extras", "daily_extras", "Daily extras"),
    DailyGroup("menu", "menu_rewards", "Menu rewards"),
    DailyGroup("gifts", "partner_gifts", "Partner gifts"),
    DailyGroup("training", "auto_training", "Auto Training"),
    DailyGroup("coffee", "coffeehouse", "Coffeehouse"),
)
GROUP_BY_ID = {group.id: group for group in DAILY_GROUPS}


@dataclass(frozen=True)
class DailyStep:
    """One switch/step; UI text lives beside the execution metadata."""

    id: str
    config_key: str
    group: str                 # estate | rewards | extras | training | gifts | coffee
    default_enabled: bool
    title_zh: str
    help_zh: str
    title_en: str
    help_en: str


DAILY_STEPS = (
    DailyStep(
        "estate", "Run City Estate Income", "estate", True,
        "城市地产收益",
        "核对普通收益并领取，确认收款后返回主界面。",
        "City Estate income",
        "Check and claim ordinary income, verify the receipt, then return home.",
    ),
    DailyStep(
        "roam", "Claim Roam Rewards", "rewards", True,
        "城中漫游奖励",
        "领取已完成任务和 20–100 活跃度的免费奖励。",
        "Roam rewards",
        "Claim completed-task rewards and the free 20–100 activity tiers. Never spends Vitality.",
    ),
    DailyStep(
        "pass", "Claim Pass Rewards", "rewards", True,
        "侦探行令 · 纪事与行录",
        "只领取带红点的奖励，不购买等级或通行证。",
        "Truthfinder's Warrant rewards",
        "Claim red-dotted rewards only; never buy levels or passes.",
    ),
    DailyStep(
        "plan", "Claim Stage Plan Rewards", "rewards", True,
        "阶段计划奖励",
        "领取带红点的阶段奖励。",
        "Phase Plan rewards",
        "Claim the red-dotted stage rewards.",
    ),
    DailyStep(
        "signin", "Claim Sign-in Rewards", "extras", False,
        "开幕签到",
        "实验性 OCR：仅认单张“待领取”卡片；请先校准后再启用。",
        "Opening sign-in",
        "Experimental OCR: one confirmed claimable card only; calibrate before using.",
    ),
    DailyStep(
        "mail", "Claim Mail Rewards", "extras", False,
        "邮件一键领取",
        "实验性 OCR：仅认单个“领取全部 / 一键领取”按钮，不处理单封附件；请先校准。",
        "Mail claim-all",
        "Experimental OCR: one Claim All button only; no single attachments. Calibrate first.",
    ),
    DailyStep(
        "training", "Run Auto Training", "training", False,
        "自动历练",
        "选择副本、模式与倍率后执行；会真实消耗体力并按计划领取奖励，只读预览开启时跳过。",
        "Auto Training",
        "Travel to the gauntlet chosen below, fight and claim its rewards with Vitality. Skipped in read-only preview.",
    ),
    DailyStep(
        "gifts", "Send Partner Gifts", "gifts", False,
        "同谋赠礼",
        "按顺序核对默契等级和今日余量，只赠送背包中的礼物，优先使用蓝礼。实验性功能，未配置收礼人或只读时跳过。",
        "Partner gifts",
        "Give gifts from your bag to the partners you choose, blue ones first, within the daily limits. Never buys. Experimental. Skipped in read-only mode or without partners.",
    ),
    DailyStep(
        "standard", "Run Coffeehouse Standard Service", "coffee", False,
        "咖啡工坊 · 日常营业（英文客户端）",
        "游玩尚无咖啡豆的已开放关卡并领取奖励，会消耗空闲行程，从不补充。使用手动任务“Coffeehouse - Standard Service (EN)”的设置；只读预览开启时跳过。",
        "Coffeehouse: Standard Service",
        "Play the open stages without coffee beans and claim their rewards with Free Time. Never refills it. "
        "Uses the settings of the task Coffeehouse - Standard Service (EN). Skipped in read-only preview.",
    ),
    DailyStep(
        "peak", "Run Coffeehouse Peak Service", "coffee", False,
        "咖啡工坊 · 峰值营业（英文客户端）",
        "游玩峰值营业并领取宝箱，会消耗空闲行程，从不补充。使用手动任务“Coffeehouse - Peak Service (EN)”的设置；只读预览开启时跳过。",
        "Coffeehouse: Peak Service",
        "Play Peak Service and claim its chests with Free Time. Never refills it. "
        "Uses the settings of the task Coffeehouse - Peak Service (EN). Skipped in read-only preview.",
    ),
    DailyStep(
        "reputation", "Claim Reputation Rewards", "menu", False,
        "声望奖励（英文客户端）",
        "实验性：在主菜单的 Vestigia 页面领取已达到声望等级的免费奖励。尚未实机测试。",
        "Reputation rewards (Vestigia)",
        "Claim the free rewards of the Reputation levels you reached. English client. "
        "Built from guide screenshots, not yet tried live.",
    ),
    DailyStep(
        "achievements", "Claim Achievement Rewards", "menu", False,
        "成就奖励（英文客户端）",
        "实验性：打开成就页面，仅点击一次“Claim All”。尚未实机测试。",
        "Achievement rewards",
        "Open Achievements and press Claim All once. English client. "
        "Built from guide screenshots, not yet tried live.",
    ),
)
STEP_BY_ID = {step.id: step for step in DAILY_STEPS}
# Keep the opt-in training step ahead of the daily claims, as it was when it
# ran as an embedded option.  It can still be moved anywhere on the page.
# Coffee comes before the Roam rewards: spending Free Time is one of their daily tasks.
DEFAULT_PLAN_ORDER = ("training", "standard", "peak", "estate", "roam", "pass", "plan", "signin", "mail", "gifts",
                      "reputation", "achievements")
STEP_CONFIG_KEYS = tuple(step.config_key for step in DAILY_STEPS)


def step_text(step_id: str) -> tuple[str, str, str, str]:
    """Return (Chinese title, Chinese help, English title, English help)."""
    step = STEP_BY_ID[step_id]
    return step.title_zh, step.help_zh, step.title_en, step.help_en


ORDER_KEY = "Daily Plan Order"
VERSION_KEY = "Daily Plan Version"
PLAN_VERSION = 3
_LEGACY_PLAN_ORDER = ("estate", "roam", "pass", "plan", "signin", "mail")
# Steps a saved order may lack because it is older than they are.
_ADDED_STEPS = ("training", "standard", "peak", "gifts", "reputation", "achievements")
# Compatibility key from the original single-master implementation. It is read
# once during migration and is deliberately ignored after that: the
# individual step switches are the only runtime authority.
LEGACY_MASTER_KEY = "Claim Daily Rewards"
PROGRESS_CURRENT_KEY = "Daily Plan Current"
PROGRESS_DONE_KEY = "Daily Plan Done"
PROGRESS_TOTAL_KEY = "Daily Plan Total"
PROGRESS_PREFIX = "Daily Plan State: "
RESULT_REASON_PREFIX = "Daily Plan Reason: "


def step_state_key(step_id: str) -> str:
    """Stable task-info key holding the last published state of one step."""
    return f"{PROGRESS_PREFIX}{step_id}"


def step_reason_key(step_id: str) -> str:
    """Stable task-info key holding the failure/skip explanation for one step."""
    return f"{RESULT_REASON_PREFIX}{step_id}"


def validate_order(value) -> str | None:
    """Return a diagnostic, or None when ``value`` lists every step once."""
    if not isinstance(value, (list, tuple)):
        return f"{ORDER_KEY} must be a list of daily step ids."
    if any(not isinstance(item, str) for item in value):
        return f"{ORDER_KEY} must contain only daily step ids."
    duplicates = sorted({item for item in value if value.count(item) > 1})
    if duplicates:
        return f"{ORDER_KEY} contains duplicate steps: {', '.join(duplicates)}."
    unknown = sorted(set(value).difference(STEP_BY_ID))
    if unknown:
        return f"{ORDER_KEY} contains unknown steps: {', '.join(unknown)}."
    missing = [item for item in DEFAULT_PLAN_ORDER if item not in value]
    if missing:
        return f"{ORDER_KEY} is missing steps: {', '.join(missing)}."
    return None


def complete_order(value):
    """Add steps that are newer than a saved order; every saved step keeps its place."""
    if not isinstance(value, (list, tuple)) or any(not isinstance(item, str) for item in value):
        return value
    missing = [item for item in DEFAULT_PLAN_ORDER if item not in value]
    if not missing or not set(missing) <= set(_ADDED_STEPS):
        return value
    order = list(value)
    for item in missing:   # right after the step that precedes it in the default order
        if item in ("gifts", "reputation", "achievements"):
            order.append(item)
            continue
        place = DEFAULT_PLAN_ORDER.index(item)
        order.insert(order.index(DEFAULT_PLAN_ORDER[place - 1]) + 1 if place else 0, item)
    return order


def normalize_order(value) -> list[str]:
    """Use a valid saved order, otherwise fall back to the known default."""
    value = complete_order(value)
    if validate_order(value) is None:
        return list(value)
    return list(DEFAULT_PLAN_ORDER)


def migrate_plan(config) -> bool:
    """Upgrade legacy switches and insert steps that are newer than a saved plan.

    Keeping this explicit avoids a surprising upgrade: a user who had turned
    the old master off should not silently start claiming rewards again.
    A saved six-step order keeps that exact order with training in its former
    embedded position at the front.  The compatibility flag is re-armed
    afterwards and ignored, so visible switch changes never get overridden.
    """
    saved_order = config.get(ORDER_KEY)
    completed = complete_order(saved_order)
    changed = completed != saved_order
    if changed:
        config[ORDER_KEY] = completed
    try:
        version = int(config.get(VERSION_KEY, 0))
    except (TypeError, ValueError):
        version = 0
    if version >= PLAN_VERSION:
        return changed
    if version < 2 and not bool(config.get(LEGACY_MASTER_KEY, True)):
        for step in DAILY_STEPS:
            # The legacy master only governed the original six steps. Training
            # remains independently opt-in even when upgrading an old off plan.
            if step.id in _LEGACY_PLAN_ORDER and step.group != "estate":
                config[step.config_key] = False
    config[LEGACY_MASTER_KEY] = True
    config[VERSION_KEY] = PLAN_VERSION
    return True


def plan_order(config) -> list[str]:
    """Return the configured step order, migrating older configs first."""
    migrate_plan(config)
    return normalize_order(config.get(ORDER_KEY, DEFAULT_PLAN_ORDER))


def enabled_steps(config) -> list[DailyStep]:
    """Return enabled steps in their configured execution order."""
    migrate_plan(config)
    order = normalize_order(config.get(ORDER_KEY, DEFAULT_PLAN_ORDER))
    return [
        STEP_BY_ID[step_id]
        for step_id in order
        if bool(config.get(STEP_BY_ID[step_id].config_key,
                          STEP_BY_ID[step_id].default_enabled))
    ]


def execution_groups(steps: list[DailyStep]) -> list[tuple[str, tuple[str, ...]]]:
    """Coalesce adjacent reward/extra steps while preserving the exact order."""
    groups: list[tuple[str, tuple[str, ...]]] = []
    for step in steps:
        if groups and step.group not in ("estate", "coffee") and groups[-1][0] == step.group:
            kind, members = groups[-1]
            groups[-1] = (kind, (*members, step.id))
        else:
            groups.append((step.group, (step.id,)))
    return groups


def coerce_order(value) -> list[str]:
    """Return a mutable valid order for UI interactions."""
    return normalize_order(value)


def move_step(order, step_id: str, target_id: str) -> list[str]:
    """Move ``step_id`` into ``target_id``'s position in the saved order."""
    order = normalize_order(order)
    if step_id not in order or target_id not in order or step_id == target_id:
        return order
    target = order.index(target_id)
    order.remove(step_id)
    order.insert(target, step_id)
    return order


def place_step(order, step_id: str, target_id: str, before: bool) -> list[str]:
    """Place a dragged step immediately before or after ``target_id``."""
    order = normalize_order(order)
    if step_id not in order or target_id not in order or step_id == target_id:
        return order
    order.remove(step_id)
    target = order.index(target_id)
    order.insert(target if before else target + 1, step_id)
    return order


def shift_step(order, step_id: str, offset: int) -> list[str]:
    """Move one row by one position for keyboard/button reordering."""
    order = normalize_order(order)
    if step_id not in order:
        return order
    source = order.index(step_id)
    target = max(0, min(len(order) - 1, source + int(offset)))
    if source == target:
        return order
    order[source], order[target] = order[target], order[source]
    return order
