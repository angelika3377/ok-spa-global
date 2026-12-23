import time

from ok import Logger
from ok.task.task import VALID_NAMED_KEYS
from src.battle_vision import (
    DEFAULT_PROMPT_REGION,
    find_dodge_prompt,
    prompt_region_from_config,
)
from src.combat_input import combat_input
from src.diagnostic_log import record_diagnostic
from src.task_diagnostics import describe_box, record_poll
from src.tasks.GameTriggerTask import GameTriggerTask
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard
from src.tasks.fresh_frame import FreshFrameMixin

logger = Logger.get_logger(__name__)


class AutoDodgeTask(FreshFrameMixin, ForegroundGuard, GameTriggerTask):
    """Trigger task: press Shift when the central Shift + 闪避 icon is visible."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("dodge")
        self.name = "Auto Dodge"
        self.description = (
            "Press Shift automatically when the Shift keycap + '闪避' icon prompt appears. "
            "The prompt is recognised by its icon inside the central region, not by OCR, "
            "and the held light attack is chained back after the dodge key press."
        )
        self.trigger_branch = "Combat Assist"
        # Prompts can be visible only briefly: poll at 25 Hz; the old 0.12 s
        # interval added up to ~120 ms of avoidable detection lag.
        self.trigger_interval = 0.04
        self._last_press_at = 0.0
        self.default_config.update({
            "_enabled": True,
            "Dodge Key": "shift",
            "Key Hold (s)": 0.05,
            "Left": DEFAULT_PROMPT_REGION[0],
            "Top": DEFAULT_PROMPT_REGION[1],
            "Right": DEFAULT_PROMPT_REGION[2],
            "Bottom": DEFAULT_PROMPT_REGION[3],
            "Match Threshold": 0.60,
            "Press Cooldown (s)": 0.8,
        })
        self.config_description.update({
            "Dodge Key": "Key to press when the dodge prompt appears (default: shift).",
            "Key Hold (s)": "How long to hold the key down, in seconds.",
            "Left": "Relative X (0-1) of the prompt search region's top-left corner.",
            "Top": "Relative Y (0-1) of the prompt search region's top-left corner.",
            "Right": "Relative X (0-1) of the prompt search region's bottom-right corner.",
            "Bottom": "Relative Y (0-1) of the prompt search region's bottom-right corner.",
            "Match Threshold": "Minimum icon match score (0.3-0.99; default 0.60).",
            "Press Cooldown (s)": "Minimum seconds between two automatic key presses.",
        })

    def validate_config(self, key, value):
        if key in ("Left", "Top", "Right", "Bottom"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return f"{key} must be a number between 0 and 1."
            if not 0 <= value <= 1:
                return f"{key} must be between 0 and 1."
            current = self.config if getattr(self, "config", None) is not None else self.default_config
            if key in ("Left", "Right"):
                left = value if key == "Left" else current.get("Left", DEFAULT_PROMPT_REGION[0])
                right = value if key == "Right" else current.get("Right", DEFAULT_PROMPT_REGION[2])
                if left >= right:
                    return "Left must be smaller than Right."
            if key in ("Top", "Bottom"):
                top = value if key == "Top" else current.get("Top", DEFAULT_PROMPT_REGION[1])
                bottom = value if key == "Bottom" else current.get("Bottom", DEFAULT_PROMPT_REGION[3])
                if top >= bottom:
                    return "Top must be smaller than Bottom."
            return None
        if key == "Match Threshold":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Match Threshold must be a number between 0.3 and 0.99."
            if not 0.3 <= value <= 0.99:
                return "Match Threshold must be between 0.3 and 0.99."
            return None
        if key == "Press Cooldown (s)":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Press Cooldown must be a number between 0 and 10 seconds."
            if not 0 <= value <= 10:
                return "Press Cooldown must be between 0 and 10 seconds."
            return None
        if key == "Key Hold (s)":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Key Hold must be a number between 0 and 1 seconds."
            if not 0 <= value <= 1:
                return "Key Hold must be between 0 and 1 seconds."
            return None
        if key == "Dodge Key":
            if not isinstance(value, str) or not value.strip():
                return "Dodge Key must be a non-empty key name."
            normalized = value.strip().lower()
            if len(normalized) != 1 and normalized not in VALID_NAMED_KEYS:
                return "Dodge Key must be a single character or a supported key name (e.g. shift)."
            return None
        return None

    def run(self):
        if not combat_input.can_drive(self):
            # The one-shot training flow answers this prompt itself.
            return False
        # Avoid repeated Shift presses while the prompt is still fading out after a dodge.
        cooldown = float(self.config.get("Press Cooldown (s)", 0.8))
        now = time.monotonic()
        if now - self._last_press_at < cooldown:
            record_poll(
                self, "cooldown",
                remaining=round(cooldown - (now - self._last_press_at), 3),
            )
            return False
        # Foreground-only input: skip when the game is not the active window.
        if not self._is_foreground():
            record_poll(self, "not_foreground")
            return False

        frame = getattr(self, "frame", None)
        if frame is None:
            record_poll(self, "no_frame")
            return False
        region = prompt_region_from_config(self.config)
        threshold = float(self.config.get("Match Threshold", 0.60))
        match = find_dodge_prompt(frame, threshold=threshold, region=region)
        if match is None:
            record_poll(
                self, "no_prompt", interval=1.0,
                threshold=threshold, region=region,
            )
            return False

        record_diagnostic(
            self, "match", prompt="dodge",
            threshold=threshold, region=region, box=describe_box(match),
        )
        logger.info(
            f"Dodge prompt icon detected: conf={match.confidence:.2f} "
            f"at ({match.x}, {match.y}) size={match.width}x{match.height}"
        )
        if not self._is_foreground():  # 检测期间切到其他窗口则丢弃结果，也不计入冷却。
            record_poll(
                self, "focus_lost_after_match", prompt="dodge",
                box=describe_box(match),
            )
            return False
        key = str(self.config.get("Dodge Key", "shift")).strip()
        hold = float(self.config.get("Key Hold (s)", 0.05))
        with combat_input.prompt_response():
            self.send_key(key, down_time=hold, after_sleep=0.05)
            self._last_press_at = time.monotonic()
            self.info_set("Last Prompt", "闪避")
            self.log_info(f"Dodge prompt icon detected; pressed {key} to dodge.", notify=True)
        record_diagnostic(
            self, "acted", prompt="dodge", action="send_key",
            key=key, hold=hold, box=describe_box(match), after_sleep=0.05,
        )
        return True
