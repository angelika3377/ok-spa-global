"""Ordering and per-step switches for the one-click daily routine.

The task keeps stable English config keys for compatibility.  A daily plan is
an ordered list of stable step ids; each id also has its own boolean switch.
Only the execution order changes here -- the individual runners still enforce
their own fail-closed confirmation rules.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DailyStep:
    id: str
    config_key: str
    group: str                 # estate | rewards | extras | training
    default_enabled: bool


DAILY_STEPS = (
    DailyStep("estate", "Run City Estate Income", "estate", True),
    DailyStep("roam", "Claim Roam Rewards", "rewards", True),
    DailyStep("pass", "Claim Pass Rewards", "rewards", True),
    DailyStep("plan", "Claim Stage Plan Rewards", "rewards", True),
    DailyStep("signin", "Claim Sign-in Rewards", "extras", False),
    DailyStep("mail", "Claim Mail Rewards", "extras", False),
    DailyStep("training", "Run Auto Training", "training", False),
)
STEP_BY_ID = {step.id: step for step in DAILY_STEPS}
# Keep the opt-in training step ahead of the daily claims, as it was when it
# ran as an embedded option.  It can still be moved anywhere on the page.
DEFAULT_PLAN_ORDER = ("training", "estate", "roam", "pass", "plan", "signin", "mail")
STEP_CONFIG_KEYS = tuple(step.config_key for step in DAILY_STEPS)

ORDER_KEY = "Daily Plan Order"
VERSION_KEY = "Daily Plan Version"
PLAN_VERSION = 2
_LEGACY_PLAN_ORDER = ("estate", "roam", "pass", "plan", "signin", "mail")
# Compatibility key from the original single-master implementation. It is read
# once during migration and is deliberately ignored after that: the six
# daily switches and the training switch are the only runtime authority.
LEGACY_MASTER_KEY = "Claim Daily Rewards"
PROGRESS_CURRENT_KEY = "Daily Plan Current"
PROGRESS_DONE_KEY = "Daily Plan Done"
PROGRESS_TOTAL_KEY = "Daily Plan Total"
PROGRESS_PREFIX = "Daily Plan State: "


def step_state_key(step_id: str) -> str:
    """Stable task-info key holding the last published state of one step."""
    return f"{PROGRESS_PREFIX}{step_id}"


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


def normalize_order(value) -> list[str]:
    """Use a valid saved order, otherwise fall back to the known default."""
    if validate_order(value) is None:
        return list(value)
    return list(DEFAULT_PLAN_ORDER)


def migrate_plan(config) -> bool:
    """Upgrade legacy switches and insert the new training step into old plans.

    Keeping this explicit avoids a surprising upgrade: a user who had turned
    the old master off should not silently start claiming rewards again.
    A saved six-step order keeps that exact order with training in its former
    embedded position at the front.  The compatibility flag is re-armed
    afterwards and ignored, so visible switch changes never get overridden.
    """
    try:
        version = int(config.get(VERSION_KEY, 0))
    except (TypeError, ValueError):
        version = 0
    if version >= PLAN_VERSION:
        return False
    if not bool(config.get(LEGACY_MASTER_KEY, True)):
        for step in DAILY_STEPS:
            # The legacy master only governed the original six steps. Training
            # remains independently opt-in even when upgrading an old off plan.
            if step.id in _LEGACY_PLAN_ORDER and step.group != "estate":
                config[step.config_key] = False
    saved_order = config.get(ORDER_KEY)
    if (isinstance(saved_order, (list, tuple))
            and len(saved_order) == len(_LEGACY_PLAN_ORDER)
            and all(isinstance(item, str) for item in saved_order)
            and set(saved_order) == set(_LEGACY_PLAN_ORDER)):
        config[ORDER_KEY] = ["training", *saved_order]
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
        if groups and step.group != "estate" and groups[-1][0] == step.group:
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
