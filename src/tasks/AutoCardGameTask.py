"""Redvine card-game automation, ported from silverpalace-auto (MIT)."""
from __future__ import annotations

from ok import Logger

from src.activity_nav import NavigationError, ensure_ready
from src.cardgame.adapter import CardSession
from src.cardgame.runner import CardGameExit, CardGameRunner
from src.diagnostic_log import record_diagnostic
from src.tasks.MyBaseTask import MyBaseTask
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard
from src.task_control import is_task_cancel

logger = Logger.get_logger(__name__)


class AutoCardGameTask(ForegroundGuard, MyBaseTask):
    """Play/advance the Redvine card campaign with optional in-game rewards."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("cardgame")
        self.name = "Redvine Card Game"
        self.description = (
            "Automatically plays the Redvine card campaign: recognises your own hand, "
            "chooses plays and discards, shops, retries losses and advances characters "
            "and difficulties until all are cleared. Foreground only; Simplified Chinese "
            "UI with a 16:9 game client. Reward claims cost 5 travel passes each and "
            "are opt-in. Stamina or travel-pass refill/supplement prompts are always "
            "cancelled and stop the task; never selects End of Redvine."
        )
        self.default_config.update({
            "Claim Rewards": False,
            "Sell Weaker Informants": True,
            "Use Wax Seals": True,
            "Play at 2x Speed": True,
        })
        self.config_description.update({
            "Claim Rewards": (
                "After a win, click 结算 → 继续 → 领取奖励 instead of 跳过. Each claim costs "
                "5 travel passes; disabled by default, so rewards are skipped and no travel "
                "passes are spent. Any stamina or travel-pass refill/supplement prompt, or "
                "purchase prompt, is always cancelled."
            ),
            "Sell Weaker Informants": (
                "English client: with full slots, sell a held Informant when an offer is clearly "
                "stronger. Fated and unknown Informants are never sold."
            ),
            "Use Wax Seals": (
                "English client: buy Wax Seals whose effect is known, with Insider Info only, and use "
                "them on cards in your hand. Seals that destroy cards or change their suit are not bought."
            ),
            "Play at 2x Speed": (
                "Click the speed button of the table once when it shows 1.0x. The game keeps the "
                "speed; turning this off does not switch it back."
            ),
        })

    def validate_config(self, key, value):
        if key in ("Claim Rewards", "Sell Weaker Informants", "Use Wax Seals", "Play at 2x Speed") and not isinstance(value, bool):
            return f"{key} must be true or false."
        return None

    def run(self):
        rewards = bool(self.config.get("Claim Rewards", False))
        session = CardSession(self)
        try:
            ensure_ready("vine", session)
            status = CardGameRunner(
                session, rewards=rewards, mode="campaign",
                use_seals=bool(self.config.get("Use Wax Seals", True)),
                sell_informants=bool(self.config.get("Sell Weaker Informants", True)),
                double_speed=bool(self.config.get("Play at 2x Speed", True)),
            ).run()
        except NavigationError as exc:
            message = str(exc)
            self.info_set("Task Result", message)
            self.log_warning(message, notify=True)
            record_diagnostic(
                self, "task_outcome", outcome="navigation_failed", result=False, error=message,
            )
            return False
        except CardGameExit as exc:
            message = str(exc)
            self.info_set("Task Result", message)
            self.log_warning(message, notify=True)
            record_diagnostic(
                self, "task_outcome", outcome="card_game_exit", result=False, error=message,
            )
            return False
        except SystemExit as exc:
            # recog.templates() uses SystemExit for missing/unreadable card files.
            message = str(exc) or "Card Game template files are missing or unusable."
            self.info_set("Task Result", message)
            self.log_warning(message, notify=True)
            record_diagnostic(
                self, "task_outcome", outcome="missing_templates", result=False, error=message,
            )
            return False
        except Exception as exc:
            if is_task_cancel(exc):
                raise
            logger.exception(exc)
            message = (
                f"Card Game stopped after an unexpected {type(exc).__name__}; "
                "check the game screen before retrying."
            )
            self.info_set("Task Result", message)
            self.log_warning(message, notify=True)
            record_diagnostic(
                self, "task_outcome", outcome="unexpected_error", result=False,
                error_type=type(exc).__name__, error=str(exc),
            )
            return False
        if status == "all_cleared":
            message = "Card Game campaign finished: all characters are cleared."
        else:
            message = f"Card Game run finished ({status})."
        self.info_set("Task Result", message)
        self.log_info(message, notify=True)
        record_diagnostic(
            self, "task_outcome", outcome=str(status), result=True, rewards=rewards,
        )
        return True
