"""Coffee Workshop automation (ported from silverpalace-auto's coffee.py)."""
from __future__ import annotations

from ok import Logger

from src.activity_nav import NavigationError, ensure_ready
from src.coffee.adapter import CoffeeSession
from src.coffee.engine import CoffeeEngine, CoffeeExit
from src.diagnostic_log import record_diagnostic
from src.tasks.MyBaseTask import MyBaseTask
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard
from src.task_control import is_task_cancel

logger = Logger.get_logger(__name__)


class AutoCoffeeTask(ForegroundGuard, MyBaseTask):
    """One foreground-only Coffee Workshop session in the selected mode."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("coffee")
        self.name = "Coffee Workshop"
        self.description = (
            "Automatically serves customers in Coffee Workshop (Simplified Chinese UI, "
            "16:9 at 1920x1080 reference). Daily finishes every unstarred Daily Service "
            "level; Fast repeats the quick Daily clear; Peak repeats the full Peak "
            "Service shift. Never buys or refills stamina: an insufficient-stamina "
            "prompt is cancelled and the task stops."
        )
        self.default_config.update({
            "Mode": "Daily",
        })
        self.config_description.update({
            "Mode": "Coffee Workshop mode: Daily = finish unstarred Daily Service levels; "
                    "Fast = quick clear of Daily Service; Peak = complete Peak Service shifts.",
        })
        self.config_type.update({
            "Mode": {
                "options": ["Daily", "Fast", "Peak"],
            },
        })

    def validate_config(self, key, value):
        if key == "Mode":
            if value not in ("Daily", "Fast", "Peak"):
                return "Mode must be Daily, Fast, or Peak."
        return None

    def run(self):
        mode = self.config.get("Mode", "Daily")
        error = self.validate_config("Mode", mode)
        if error:
            self.info_set("Task Result", error)
            self.log_warning(error, notify=True)
            record_diagnostic(self, "task_outcome", outcome="invalid_config", result=False, error=error)
            return False
        session = CoffeeSession(self)
        try:
            ensure_ready("coffee", session)
            CoffeeEngine(session).run(mode)
        except NavigationError as exc:
            message = str(exc)
            self.info_set("Task Result", message)
            self.log_warning(message, notify=True)
            record_diagnostic(
                self, "task_outcome", outcome="navigation_failed", result=False, error=message,
            )
            return False
        except CoffeeExit as exc:
            message = str(exc)
            self.info_set("Task Result", message)
            self.log_warning(message, notify=True)
            record_diagnostic(
                self, "task_outcome", outcome="coffee_exit", result=False, error=message,
            )
            return False
        except Exception as exc:
            if is_task_cancel(exc):
                raise
            logger.exception(exc)
            message = (f"Coffee Workshop stopped after {type(exc).__name__}; "
                       "check the game screen before retrying.")
            self.info_set("Task Result", message)
            self.log_warning(message, notify=True)
            record_diagnostic(
                self, "task_outcome", outcome="unexpected_error", result=False,
                error_type=type(exc).__name__, error=str(exc),
            )
            return False
        finally:
            close_session = getattr(session, "close", None)
            if callable(close_session):
                close_session()
        message = "Coffee Workshop run finished."
        self.info_set("Task Result", message)
        self.log_info(message, notify=True)
        record_diagnostic(self, "task_outcome", outcome="finished", result=True, mode=mode)
        return True
