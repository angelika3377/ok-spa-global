import time

from ok import Logger
from src.battle_vision import find_combat_hud, find_dodge_prompt, find_resolve_prompt
from src.combat_input import combat_input, host_key_down
from src.diagnostic_log import record_diagnostic
from src.f_prompt_vision import client_frame, find_finisher, find_qte, qte_is_yellow, reference_frame
from src.task_diagnostics import record_poll
from src.task_icons import task_icon
from src.tasks.GameTriggerTask import GameTriggerTask
from src.tasks.foreground import ForegroundGuard
from src.tasks.fresh_frame import FreshFrameMixin

logger = Logger.get_logger(__name__)

_KEY = "f"  # the prompts are recognised by the F drawn on them
_KEY_VK = 0x46
# A prompt must be seen twice within this time before F is pressed.
_CONFIRM_SECONDS = 0.6
_QTE_HOLD = 2.2      # hold F at most this long, then tap instead
_QTE_GONE = 0.4      # fire can hide the disc briefly; it is over after this long
_QTE_LIMIT = 12.0    # then the disc is left to the player
_QTE_TAP = 0.06
_QTE_TAP_GAP = 0.04


class AutoFPromptTask(FreshFrameMixin, ForegroundGuard, GameTriggerTask):
    """Trigger task: answer the finisher ring on broken enemies and the F QTE disc."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("finisher")
        self.name = "Auto F Prompts"
        self.description = (
            "Press F when the red finisher ring appears on a broken enemy, and hold or tap F "
            "when a round quick-time disc with an F appears. Ordinary F prompts such as picking "
            "up items or talking are left alone."
        )
        self.trigger_branch = "Combat Assist"
        self.trigger_interval = 0.1
        self._finisher_seen_at = None
        self._qte_seen_at = None
        self._last_press_at = 0.0
        self._abandoned_at = None
        self.default_config.update({
            "_enabled": True,
            "Finisher": True,
            "Quick-Time Disc": True,
            "Press Cooldown (s)": 1.0,
        })
        self.config_description.update({
            "Finisher": "Press F once when the red ring with an F appears on a broken enemy.",
            "Quick-Time Disc": "Hold F on the round disc, or tap it when the disc flashes yellow.",
            "Press Cooldown (s)": "Minimum seconds between two finisher presses.",
        })

    def validate_config(self, key, value):
        if key in ("Finisher", "Quick-Time Disc"):
            return None if isinstance(value, bool) else f"{key} must be true or false."
        if key == "Press Cooldown (s)":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 10:
                return "Press Cooldown must be between 0 and 10 seconds."
        return None

    def _forget(self):
        self._finisher_seen_at = self._qte_seen_at = None

    def run(self):
        if not combat_input.can_drive(self):
            self._forget()
            return False
        if not self._is_foreground():
            self._forget()
            record_poll(self, "not_foreground")
            return False
        raw = client_frame(self.frame)
        frame = reference_frame(raw)
        if frame is None:
            self._forget()
            record_poll(self, "no_frame", interval=2.0)
            return False
        if self.config.get("Quick-Time Disc", True) and self._check_qte(frame):
            return True
        if self.config.get("Finisher", True) and self._check_finisher(raw, frame):
            return True
        record_poll(self, "no_prompt", interval=2.0)
        return False

    @staticmethod
    def _confirmed(seen_at, now):
        return seen_at is not None and now - seen_at <= _CONFIRM_SECONDS

    # ---- finisher ----

    def _check_finisher(self, raw, frame):
        now = time.monotonic()
        if now - self._last_press_at < float(self.config.get("Press Cooldown (s)", 1.0)):
            return False
        spot = find_finisher(frame)
        previous, self._finisher_seen_at = self._finisher_seen_at, now if spot else None
        if spot is None or not self._confirmed(previous, now):
            return False
        if find_combat_hud(raw) is None:
            record_poll(self, "finisher_without_combat")
            return False
        if find_dodge_prompt(raw) or find_resolve_prompt(raw):
            record_poll(self, "finisher_yields_to_prompt")
            return False
        if host_key_down(_KEY_VK) or not self.enabled or not self._is_foreground():
            return False
        with combat_input.prompt_response():
            self.send_key(_KEY, down_time=0.05, after_sleep=0.05)
        self._last_press_at = time.monotonic()
        self._finisher_seen_at = None
        self.log_info("Finisher prompt: pressed F.")
        record_diagnostic(self, "acted", prompt="finisher", action="send_key", key=_KEY, at=spot)
        return True

    # ---- quick-time disc ----

    def _check_qte(self, frame):
        spot = find_qte(frame)
        now = time.monotonic()
        if self._abandoned_at is not None:
            # A disc that did not end is the player's until it has disappeared.
            if spot:
                self._abandoned_at = now
            elif now - self._abandoned_at > _QTE_GONE:
                self._abandoned_at = None
            return False
        previous, self._qte_seen_at = self._qte_seen_at, now if spot else None
        if spot is None or not self._confirmed(previous, now):
            return False
        if host_key_down(_KEY_VK):  # the player is already answering it
            return False
        self._forget()
        with combat_input.prompt_response():
            outcome, taps = self._play_qte()
        if outcome == "gave_up":
            self._abandoned_at = time.monotonic()
            self.log_info("The F quick-time disc did not end; please press F yourself.")
        elif outcome == "done":
            self.log_info("Answered the F quick-time disc.")
        record_diagnostic(self, "acted", prompt="qte", action="send_key", key=_KEY,
                          outcome=outcome, taps=taps, at=spot)
        return True

    def _play_qte(self):
        """Hold F until the disc is gone; tap instead once it flashes yellow."""
        began = seen_at = time.monotonic()
        yellow = False

        def look():
            nonlocal seen_at, yellow
            frame = reference_frame(self.frame)
            spot = find_qte(frame) if frame is not None else None
            if spot:
                seen_at = time.monotonic()
                yellow = yellow or qte_is_yellow(frame, spot)
            return time.monotonic() - seen_at > _QTE_GONE

        def allowed():
            return self.enabled and self._is_foreground()

        if not allowed():
            return "stopped", 0
        gone = False
        self.send_key_down(_KEY)
        try:
            while not gone and not yellow and time.monotonic() - began < _QTE_HOLD:
                if not allowed():
                    return "stopped", 0
                gone = look()
        finally:
            self.send_key_up(_KEY)
        taps = 0
        while not gone:
            if not allowed():
                return "stopped", taps
            if time.monotonic() - began > _QTE_LIMIT:
                return "gave_up", taps
            if host_key_down(_KEY_VK):
                return "player", taps
            self.send_key(_KEY, down_time=_QTE_TAP)
            taps += 1
            time.sleep(_QTE_TAP_GAP)
            gone = look()
        return "done", taps
