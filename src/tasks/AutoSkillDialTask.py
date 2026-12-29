import time

from ok import Logger
from ok.task.task import VALID_NAMED_KEYS
from src.combat_input import combat_input
from src.dial_vision import read_dial
from src.diagnostic_log import record_diagnostic
from src.task_diagnostics import record_poll
from src.task_icons import task_icon
from src.tasks.GameTriggerTask import GameTriggerTask
from src.tasks.foreground import ForegroundGuard
from src.tasks.fresh_frame import FreshFrameMixin

logger = Logger.get_logger(__name__)

# Measured on recordings: the pointer makes one turn per second.
_TURN_SPEED = 360.0
# Two readings must show the pointer moving before a key is pressed, so a still
# picture that happens to look like the dial is never answered.
_MIN_GAP = 0.02
_MAX_GAP = 0.6
_MIN_SPEED = 40.0
# Wait for the right moment inside one run only when it is this close.  Earlier
# than that the loop stays free for the parry and dodge prompts.
_MAX_WAIT = 0.15
# Do not press during the last part of the zone: the key would land too late.
_END_MARGIN = 12.0


class AutoSkillDialTask(FreshFrameMixin, ForegroundGuard, GameTriggerTask):
    """Trigger task: press E while the skill dial's pointer is on the yellow arc."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("dial")
        self.name = "Auto Skill Dial"
        self.description = (
            "Press the skill key at the right moment when Cynthia II's timing dial is shown. "
            "Start her skill yourself or let Auto Battle do it; the task then presses the key "
            "while the pointer is on the yellow part of the dial."
        )
        self.trigger_branch = "Combat Assist"
        self.trigger_interval = 0.03
        self._last_press_at = 0.0
        self._previous = None
        self.default_config.update({
            "_enabled": True,
            "Skill Key": "e",
            "Input Delay (s)": 0.05,
            "Press Cooldown (s)": 0.4,
        })
        self.config_description.update({
            "Skill Key": "Key to press on the dial (default: e).",
            "Input Delay (s)": "Time between the captured picture and the game receiving the key. "
                               "Raise it when presses land late.",
            "Press Cooldown (s)": "Minimum seconds between two automatic key presses.",
        })

    def validate_config(self, key, value):
        if key == "Skill Key":
            if not isinstance(value, str) or not value.strip():
                return "Skill Key must be a non-empty key name."
            normalized = value.strip().lower()
            if len(normalized) != 1 and normalized not in VALID_NAMED_KEYS:
                return "Skill Key must be a single character or a supported key name (e.g. e)."
            return None
        if key == "Input Delay (s)":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 0.2:
                return "Input Delay must be between 0 and 0.2 seconds."
            return None
        if key == "Press Cooldown (s)":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 10:
                return "Press Cooldown must be between 0 and 10 seconds."
            return None
        return None

    def _pointer_speed(self, dial, seen_at):
        """Degrees per second since the previous reading, or None if not moving on."""
        previous, self._previous = self._previous, (dial, seen_at)
        if previous is None:
            return None
        last, last_at = previous
        gap = seen_at - last_at
        if dial.full != last.full or not _MIN_GAP <= gap <= _MAX_GAP:
            return None
        advance = last.degrees_to(dial.pointer)
        expected = _TURN_SPEED * gap
        if advance > expected * 1.3 + 15 or advance < _MIN_SPEED * gap:
            return None
        # Capture jitter matters less than the known speed; only a clearly
        # slower pointer (slow motion) uses its own measured speed.
        return _TURN_SPEED if advance > expected * 0.7 - 5 else advance / gap

    def _wait_before_press(self, dial, speed, seen_at):
        """Seconds until the press, or None to look again on a later frame."""
        if dial.full:
            return 0.0
        moved = speed * (time.monotonic() - seen_at + float(self.config.get("Input Delay (s)", 0.05)))
        into_zone = (dial.pointer + moved - dial.zone_start) % 360
        half = dial.zone_length / 2
        if into_zone < half:
            return (half - into_zone) / speed if (half - into_zone) / speed <= _MAX_WAIT else None
        if into_zone <= dial.zone_length - _END_MARGIN:
            return 0.0
        wait = (360 + half - into_zone) / speed
        return wait if wait <= _MAX_WAIT else None

    def run(self):
        if not combat_input.can_drive(self):
            return False
        if time.monotonic() - self._last_press_at < float(self.config.get("Press Cooldown (s)", 0.4)):
            return False
        if not self._is_foreground():
            self._previous = None
            record_poll(self, "not_foreground")
            return False
        frame = self.frame
        seen_at = time.monotonic()
        dial = read_dial(frame)
        if dial is None:
            record_poll(self, "no_dial", interval=2.0)
            return False
        combat_input.mark_dial()
        speed = self._pointer_speed(dial, seen_at)
        if speed is None:
            return False
        wait = self._wait_before_press(dial, speed, seen_at)
        if wait is None:
            return False
        if wait > 0:
            time.sleep(wait)
        if not self.enabled or not self._is_foreground():
            record_poll(self, "focus_lost_after_match")
            return False
        key = str(self.config.get("Skill Key", "e")).strip()
        # The held attack stays down: releasing and pressing it again would be
        # an extra attack input in the middle of the bounce.
        self.send_key(key, down_time=0.05)
        self._last_press_at = time.monotonic()
        self._previous = None
        self.log_info(f"Skill dial: pressed {key} on the yellow zone.")
        record_diagnostic(
            self, "acted", prompt="skill_dial", action="send_key", key=key,
            pointer=round(dial.pointer, 1), zone_start=dial.zone_start,
            zone_length=dial.zone_length, full=dial.full,
            speed=round(speed, 1), wait=round(wait, 3),
        )
        return True
