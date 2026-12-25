"""Foreground-only, one-pass check/claim of City Estate ordinary income."""
from ok import Logger
from ok.task.exceptions import TaskDisabledException

from src.estate import (ASSIST, ESTATE, INCOME, ONE_KEY, UNKNOWN, EstateAction, EstateRun)
from src.estate_reader import REF_HEIGHT, REF_WIDTH, EstateReader
from src.input_timing import KEY_HOLD_SECONDS
from src.diagnostic_log import record_diagnostic
from src.event_log import record_event
from src.runtime_clock import active_monotonic
from src.tasks.MyBaseTask import MyBaseTask
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard
from src.task_control import is_task_cancel, task_is_disabled

logger = Logger.get_logger(__name__)

# The rest of the app is 16:10 capable; this calibrated panel reader is 16:9 only.
FATAL_READER_REASONS = {"aspect", "capture"}


class AutoEstateTask(ForegroundGuard, MyBaseTask):
    """Navigate to City Estate, read ordinary income once, and return to HUD."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("estate")
        self.name = "City Estate Income"
        self.description = (
            "From the main screen, open City Trends > Estate, check ordinary income once, "
            "optionally claim it, verify the receipt, collect finished assistance "
            "(Quick Assist), and return to the main screen. "
            "This task requires the foreground game window at 16:9."
        )
        self.default_config.update({
            "Read Only (No Claim)": True,
            "Accept One Extra Column": False,
            "OCR Threshold": 0.75,
            "Navigation Timeout (s)": 30.0,
            "Step Timeout (s)": 10.0,
            "Loading Timeout (s)": 60.0,
        })
        self.config_description.update({
            "Read Only (No Claim)": "Preview the estate income without clicking '当前可领取'. "
                                    "Keep this on until the reader has been checked on the live game.",
            "Accept One Extra Column": "Accept a receipt where one balance column increases by "
                                       "one more than its preview. Only enable after checking the game rules.",
            "OCR Threshold": "Minimum OCR confidence (0-1) for estate text and numbers.",
            "Navigation Timeout (s)": "Seconds allowed for reaching the estate page at the start.",
            "Step Timeout (s)": "Seconds allowed for each page transition or for the claim receipt.",
            "Loading Timeout (s)": "Seconds allowed for loading screens, animations and page "
                                   "transitions to finish. Waiting time pauses the Navigation and "
                                   "Step Timeout clocks.",
        })
        self._reader = None

    def validate_config(self, key, value):
        if key in ("Read Only (No Claim)", "Accept One Extra Column"):
            if not isinstance(value, bool):
                return f"{key} must be true or false."
            return None
        if key == "OCR Threshold":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "OCR Threshold must be a number between 0 and 1."
            if not 0 < value <= 1:
                return "OCR Threshold must be between 0 and 1."
            return None
        if key in ("Navigation Timeout (s)", "Step Timeout (s)"):
            low = 3 if key.startswith("Navigation") else 2
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not low <= value <= 120):
                return f"{key} must be between {low} and 120 seconds."
            return None
        if key == "Loading Timeout (s)":
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not 5 <= value <= 300):
                return "Loading Timeout (s) must be between 5 and 300 seconds."
            return None
        return None

    def _now(self):
        return active_monotonic(self)

    def _observe(self):
        return self._reader.read()

    def _is_stopped(self):
        return bool(self.exit_is_set()) or task_is_disabled(self)

    def _wait_foreground(self, timeout):
        deadline = self._now() + timeout
        while not self._is_foreground():
            if self._is_stopped():
                return False
            if self._now() >= deadline:
                return False
            self.sleep(0.2)
        return True

    def _send(self, action):
        if action.kind == "key":
            self.send_key(action.target.lower(), down_time=KEY_HOLD_SECONDS, after_sleep=0.35)
        else:
            x, y = action.point
            self.click_relative(x / REF_WIDTH, y / REF_HEIGHT, after_sleep=0.35)

    def _wait_released(self, timeout):
        """Let the player release a held button; the frame is rechecked afterwards."""
        deadline = self._now() + timeout
        while (self._input_guard_check().code == "user_busy"
               and not self._is_stopped() and self._now() < deadline):
            self.sleep(0.1)

    def _execute(self, action, run):
        """Recheck the action on a brand-new frame, then (and only then) input."""
        self._wait_released(run.step_timeout)
        if action.kind == "click" and action.target == INCOME:
            action = self._confirm_income_click(run)
            if action is None:
                # Either stopped, or a new stable pair of frames is needed first.
                return not run.finished
            fresh = None
        else:
            fresh = self._observe()
            # One unreadable frame (the panel is animated) is not another page. Look
            # again; a recognized different page still stops without input.
            retry_until = self._now() + min(5.0, run.step_timeout)
            while (fresh.view.page == UNKNOWN and fresh.reason not in FATAL_READER_REASONS
                   and not fresh.reason.startswith("reader_error")
                   and not self._is_stopped() and self._now() < retry_until):
                record_diagnostic(self, "estate_recheck", reason=fresh.reason)
                self.sleep(0.15)
                fresh = self._observe()
            if fresh.reason in FATAL_READER_REASONS or fresh.reason.startswith("reader_error"):
                run.abort("reader_error", f"Could not recheck the click on a fresh frame ({fresh.reason}); "
                          "no input was sent.")
                return False
            if action.recovery and run.assist_pending and fresh.view.page != UNKNOWN:
                return True  # the popup closed by itself; keep reading
            if (action.target in (ASSIST, ONE_KEY)
                    and (fresh.view.page != action.source or fresh.buttons.get(action.target) is None)):
                # The page moved on or is still changing. The run decides from new frames
                # whether to click again; nothing is clicked here.
                return True
            if not action.recovery and fresh.view.page != action.source:
                run.abort("confirmation_failed", "The page changed before the action was confirmed; "
                          "no input was sent.")
                return False

        if action.kind == "click":
            if fresh is not None:
                point = fresh.buttons.get(action.target)
                if point is None:
                    run.abort("confirmation_failed", f"'{action.target}' was not unique on the fresh "
                              "frame; no click was sent.")
                    return False
            else:
                point = action.point
            action = EstateAction("click", action.target, point, action.source)

        if not self._wait_foreground(run.step_timeout):
            if self._is_stopped():
                run.abort("stopped", "The task was stopped before an action could be confirmed.")
            else:
                run.abort("not_foreground",
                          "The game window was not in the foreground; no input was sent.")
            return False
        decision = self._input_guard_check()
        if not decision.ok:
            code = {"stopped": "stopped", "not_foreground": "not_foreground"}.get(decision.code, "input_guard")
            run.abort(code, decision.detail)
            return False
        try:
            self._send(action)
        except Exception as error:
            if is_task_cancel(error):
                raise
            run.abort("send_error", f"The input call raised {type(error).__name__}; stopped without "
                      "retrying. Check the in-game balance before the next run.")
            return False
        return True

    def _confirm_income_click(self, run):
        """Confirm the claim on fresh frames, tolerating brief OCR/panel noise."""
        attempts = 0
        # The income animation can hide the panel for a few seconds.
        deadline = self._now() + min(5.0, max(0.0, float(run.step_timeout)))
        while True:
            if self._is_stopped():
                run.abort("stopped", "The task was stopped before an action could be confirmed.")
                return None
            attempts += 1
            fresh = self._observe()
            if fresh.reason in FATAL_READER_REASONS or fresh.reason.startswith("reader_error"):
                run.abort("reader_error", f"Could not recheck the click on a fresh frame ({fresh.reason}); "
                          "no input was sent.")
                return None
            view = fresh.view
            if view.page != ESTATE:
                if view.page != UNKNOWN:
                    run.abort("confirmation_failed", "The page changed before the action was confirmed; "
                              "no input was sent.")
                    return None
                problem = "the estate page was not readable on the fresh frame"
            elif view.conflict or view.cooldown is not None or not view.available:
                run.abort("confirmation_failed", "The income is no longer claimable on the fresh frame; "
                          "no click was sent.")
                return None
            elif not view.ready or None in view.balance:
                problem = "the income reading was incomplete on the fresh frame"
            elif fresh.buttons.get(INCOME) is None:
                problem = f"'{INCOME}' was not unique on the fresh frame"
            elif not run.accept_fresh_claim(view):
                if run.resample_before_click(self._now()):
                    return None
                run.abort("confirmation_failed", "The income rate changed before the claim click could "
                          "be confirmed; nothing was submitted.")
                return None
            else:
                return EstateAction("click", INCOME, fresh.buttons[INCOME], ESTATE)

            record_diagnostic(self, "estate_recheck", reason=fresh.reason or problem)
            if attempts >= 40 or self._now() >= deadline:
                run.abort("confirmation_failed", f"Could not reconfirm the claim on a fresh frame "
                          f"({problem}); no input was sent.")
                return None
            self.sleep(0.15)

    def _report(self, run):
        report = run.report()
        self.info_set("Task Result", report)
        self.log_info(report, notify=run.outcome != "stopped")
        record_event(type(self).__name__, f"outcome_{run.outcome or 'unknown'}")
        record_diagnostic(
            self, "task_outcome", outcome=run.outcome or "unknown", result=bool(run.succeeded),
        )
        return report

    def run(self):
        self._reader = EstateReader(self, float(self.config.get("OCR Threshold", 0.75)))
        run = EstateRun(
            self._now(),
            navigate_timeout=float(self.config.get("Navigation Timeout (s)", 30.0)),
            step_timeout=float(self.config.get("Step Timeout (s)", 10.0)),
            loading_timeout=float(self.config.get("Loading Timeout (s)", 60.0)),
            read_only=bool(self.config.get("Read Only (No Claim)", True)),
            accept_one_extra=bool(self.config.get("Accept One Extra Column", False)),
        )
        try:
            while not run.finished:
                if self._is_stopped():
                    run.abort("stopped", "The task was stopped before an action could be confirmed.")
                    break
                reading = self._observe()
                if reading.reason:
                    record_diagnostic(self, "estate_read", reason=reading.reason)
                if reading.reason in FATAL_READER_REASONS or reading.reason.startswith("reader_error"):
                    message = ("The captured client area is not 16:9; this calibrated estate reader "
                               "stopped without input." if reading.reason == "aspect" else
                               "Could not read a frame cleanly; stopped without input "
                               f"({reading.reason}).")
                    run.abort("reader_error", message)
                    break
                action = run.tick(reading, self._now())
                if action is not None:
                    if not self._execute(action, run):
                        break
                    if action.kind == "click" and action.target != INCOME:
                        # Foreground waits and OCR rechecks precede the actual click.
                        run.deadline = self._now() + run.step_timeout
                else:
                    self.sleep(0.15)
        except Exception as error:
            if is_task_cancel(error):
                run.abort("stopped", "The task was stopped before an action could be confirmed.")
            else:
                logger.exception(error)
                run.abort("error", f"Stopped after {type(error).__name__}. No retry was made; "
                          "check the in-game balance if a claim click may already have been sent.")
        # The stop button may be pressed after the last game action succeeded
        # but before this final report.  Do not announce that result as a
        # success or let the daily runner start its next module.
        if run.outcome != "stopped" and self._is_stopped():
            run.abort("stopped", "The task was stopped before the final report.")
        self._report(run)
        if run.outcome == "stopped":
            raise TaskDisabledException()
        return self.succeeded(run)

    @staticmethod
    def succeeded(run):
        return run.succeeded
