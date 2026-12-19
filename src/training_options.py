"""Two-level training dungeon picker shared by Daily and Auto Training.

ok-script natively supports a parent drop-down whose selected value reveals
child rows through ``config_type[parent]['sub_configs']``.  The parent picks
the game's training category or stays at ``NOT_SELECTED``; only the matching
category row is shown, and its value is the dungeon the runner selects in the
game's own training list.  ``NOT_SELECTED`` is the default and refuses to run
so the user always makes an explicit choice.

The child config keys are the Simplified Chinese category names because they
are also the labels shown above each dungeon drop-down.  Dungeon values stay
Chinese for the same reason: they are OCR targets on the Simplified Chinese
game UI.  Weekly ``重案回顾`` dungeons use a separate party flow and are not
offered.
"""
from src.training_reader import TRAINING_DUNGEON_OPTIONS, TRAINING_GROUPS

TRAINING_DUNGEON_CATEGORY = "Training Dungeon Category"
CHOOSE = "请选择副本"
NOT_SELECTED = "暂未选择"

TRAINING_MODE_UNTIL_EMPTY = "Until Stamina Runs Out"
TRAINING_MODE_FIXED = "Fixed Number of Runs"
TRAINING_MODES = (TRAINING_MODE_UNTIL_EMPTY, TRAINING_MODE_FIXED)
TRAINING_CLAIM_MULTIPLIERS = ("Auto", "1x", "2x")
TRAINING_RUNS_DEFAULT = 3
TRAINING_RUNS_MIN = 1
TRAINING_RUNS_MAX = 99
TRAINING_COMBAT_TIMEOUT_DEFAULT = 300.0
TRAINING_COMBAT_TIMEOUT_MIN = 30
TRAINING_COMBAT_TIMEOUT_MAX = 900
TRAINING_DEFAULTS = {
    "Training Mode": TRAINING_MODE_UNTIL_EMPTY,
    "Training Runs": TRAINING_RUNS_DEFAULT,
    "Training Claim Multiplier": "Auto",
    "Training Combat Timeout (s)": TRAINING_COMBAT_TIMEOUT_DEFAULT,
}

# Only categories whose dungeons can reuse the ordinary detail -> combat ->
# receipt flow are selectable.  ``重案回顾`` is excluded as a whole.
SUPPORTED_CATEGORIES = tuple(
    group for group, names in TRAINING_GROUPS.items()
    if names and all(name in TRAINING_DUNGEON_OPTIONS for name in names)
)
TRAINING_DUNGEON_CATEGORIES = (NOT_SELECTED,) + SUPPORTED_CATEGORIES
# The parent row first, then every child row that can appear beneath it.
SELECTION_KEYS = (TRAINING_DUNGEON_CATEGORY,) + SUPPORTED_CATEGORIES

CATEGORY_HELP = (
    "暂未选择 does not run. Pick a category to show that category's dungeon list below, "
    "then pick the dungeon to clear automatically. The task opens the training list from "
    "the main menu and selects the matching category tab and dungeon card itself; it "
    "never chooses a weekly boss or buys stamina."
)
DUNGEON_HELP = (
    "Choose the dungeon to clear automatically in this category. The task selects this "
    "card in the game's training list and takes the highest unlocked difficulty. Use "
    "Training Mode below to run until stamina is insufficient or for a fixed number of "
    "completed runs, and Training Claim Multiplier to choose single or doubled rewards. "
    "It never buys stamina or changes your team."
)


def dungeons_in(group):
    """Return the supported dungeons of one training category, in game order."""
    return tuple(name for name in TRAINING_GROUPS[group]
                 if name in TRAINING_DUNGEON_OPTIONS)


def configure(task):
    """Install the category -> dungeon rows on an ok-script task instance."""
    task.default_config[TRAINING_DUNGEON_CATEGORY] = NOT_SELECTED
    task.config_type[TRAINING_DUNGEON_CATEGORY] = {
        "type": "drop_down",
        "options": list(TRAINING_DUNGEON_CATEGORIES),
        "sub_configs": {group: [group] for group in SUPPORTED_CATEGORIES},
    }
    task.config_description[TRAINING_DUNGEON_CATEGORY] = CATEGORY_HELP
    for group in SUPPORTED_CATEGORIES:
        task.default_config[group] = CHOOSE
        task.config_type[group] = {
            "type": "drop_down",
            "options": [CHOOSE, *dungeons_in(group)],
        }
        task.config_description[group] = DUNGEON_HELP


def selected(config):
    """Return the chosen dungeon, or None when nothing is selected yet.

    Only the active category row is read.  A missing or unrecognised value is
    never replaced with a different dungeon, so callers must refuse to run
    instead of silently falling back to a game-side selection.
    """
    category = config.get(TRAINING_DUNGEON_CATEGORY, NOT_SELECTED)
    if category == NOT_SELECTED:
        return None
    if not isinstance(category, str) or category not in SUPPORTED_CATEGORIES:
        return None
    value = config.get(category)
    if isinstance(value, str) and value in dungeons_in(category):
        return value
    return None


def validation_error(key, value):
    """Return an error message for an invalid picker value, else None."""
    if key == TRAINING_DUNGEON_CATEGORY:
        if value not in TRAINING_DUNGEON_CATEGORIES:
            return ("Training Dungeon Category must be 暂未选择 or a supported "
                    "dungeon category.")
        return None
    if key in SUPPORTED_CATEGORIES:
        if value not in (CHOOSE, *dungeons_in(key)):
            return "Training dungeon must be 请选择副本 or a dungeon from its category."
        return None
    return None
