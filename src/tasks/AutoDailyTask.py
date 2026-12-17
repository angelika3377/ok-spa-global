"""One-click daily routine built on the locally supported, fail-closed tasks.

City Estate runs first with its fail-closed claim guard.  When it returns to the
main screen, each enabled reward page runs: 城中漫游 task rows and activity
tiers, the 侦探行令 one-click reward, and red-dotted 阶段计划 stage rewards.
Every reward page has its own switch in the task settings so only the selected
ones are opened.  Coffee and the card game remain separate tasks because the
local adapters expect their gameplay screen to be open already.
"""
from datetime import datetime
from pathlib import Path
import time
import uuid

from ok import Logger

from src.action_gateway import ActionGateway
from src.action_journal import ActionJournal
from src.daily import ModuleResult, build_report, report_filename, write_report
from src.daily_extras import DailyExtrasRunner
from src.daily_rewards import (DEFAULT_DAILY_GUARD_PATH, DailyRewardsRunner,
                               TaskRewardsSession, report_text)
from src.diagnostic_log import record_diagnostic
from src.event_log import record_event
from src.tasks.AutoEstateTask import AutoEstateTask
from src.daily_rewards_reader import VITALITY_TARGETS

logger = Logger.get_logger(__name__)

DAILY_REPORTS_DIR = Path("reports") / "daily"

#: (runner section key, task setting) for the reward pages added to Daily Automation.
REWARD_SECTIONS = (
    ("roam", "Claim Roam Rewards"),
    ("pass", "Claim Pass Rewards"),
    ("plan", "Claim Stage Plan Rewards"),
)
EXTRA_SECTIONS = (
    ("signin", "Claim Sign-in Rewards"),
    ("mail", "Claim Mail Rewards"),
)


class AutoDailyTask(AutoEstateTask):
    """Run the daily routine from the HUD and finish only after returning home."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Daily Automation"
        self.description = (
            "One-click daily routine. Currently runs the fully navigable City Estate "
            "ordinary-income module, then, when Claim Daily Rewards is on, claims the free "
            "rewards on the reward pages you enable (城中漫游, 侦探行令 and 阶段计划 each have "
            "their own switch). Optional OCR-based sign-in and mailbox claim-all modules "
            "can be enabled separately; they are off by default pending live calibration. "
            "All claim actions share the fail-closed guard and succeed only after returning "
            "to the main screen with no unresolved claim. "
            "Rewards are only clicked when the page state is confirmed twice; it never "
            "buys levels, unlocks passes or confirms purchase dialogs. "
            "Foreground, Simplified Chinese UI and 16:9 only."
        )
        self.default_config.update({
            "Vitality Destination": "Off",
            "Vitality Mode": "Preview",
            "Vitality Goal": 150,
            "Loading Timeout (s)": 180,
            "Battle Timeout (s)": 300,
            "Navigation Timeout (s)": 90.0,
            "Step Timeout (s)": 30.0,
            "Claim Daily Rewards": True,
            "Claim Roam Rewards": True,
            "Claim Pass Rewards": True,
            "Claim Stage Plan Rewards": True,
            "Claim Sign-in Rewards": False,
            "Claim Mail Rewards": False,
        })
        self.config_description.update({
            "Vitality Destination": "Choose a Daily Routine activity. Requires Claim Roam Rewards. Off skips training.",
            "Vitality Mode": "Preview stops before entry. Auto spends 60 or 30 per claim. x1 spends 30. Requires Auto Battle. Never refills.",
            "Vitality Goal": "Daily total including progress already shown in City Roaming. Stops short if less than 30 remains.",
            "Loading Timeout (s)": "Wait for travel, combat loading or return to the world.",
            "Battle Timeout (s)": "Maximum fight duration after combat is detected.",
            "Claim Daily Rewards": "Master switch for the free daily rewards on 城中漫游, "
                                   "侦探行令 and 阶段计划. Also requires Read Only (No Claim) "
                                   "to be off. Each page can be turned off separately below.",
            "Claim Roam Rewards": "After City Estate, claim the free 城中漫游 rewards: finished "
                                  "task rows and red-dotted 20–100 activity tiers. Also requires "
                                  "Read Only (No Claim) and Claim Daily Rewards to be on.",
            "Claim Pass Rewards": "After City Estate, claim the 侦探行令 纪事 / 行录 rewards only "
                                  "while their red dot is shown. Also requires Read Only (No Claim) "
                                  "and Claim Daily Rewards to be on. Never buys levels or "
                                  "unlocks passes.",
            "Claim Stage Plan Rewards": "After City Estate, claim the red-dotted 阶段计划 stage "
                                        "rewards. Also requires Read Only (No Claim) and Claim "
                                        "Daily Rewards to be on.",
            "Claim Sign-in Rewards": "Opt-in OCR module: after the template reward pages, open "
                                      "the events hub and claim 开幕签到 only when exactly one "
                                      "待领取 card and its 领取 button are confirmed twice. "
                                      "Unknown layouts stop without input. Requires Read Only "
                                      "(No Claim) and Claim Daily Rewards to be on.",
            "Claim Mail Rewards": "Opt-in OCR module: after the template reward pages, claim "
                                  "via the single visible 领取全部 / 一键领取 button. Single "
                                  "attachments are left alone; never selects, deletes, or reads "
                                  "mail content. Requires Read Only (No Claim) and Claim Daily "
                                  "Rewards to be on.",
        })
        self.config_type["Vitality Destination"] = {"options": ["Off", *VITALITY_TARGETS]}
        self.config_type["Vitality Mode"] = {"options": ["Preview", "Auto", "x1"]}
        self._last_estate_run = None

    def validate_config(self, key, value):
        if key == "Vitality Mode":
            return None if value in ("Preview", "Auto", "x1") else "Unknown Vitality mode."
        if key == "Vitality Goal":
            return None if value in (30, 60, 90, 120, 150) else "Choose 30, 60, 90, 120 or 150."
        if key in ("Loading Timeout (s)", "Battle Timeout (s)"):
            return None if isinstance(value, (int, float)) and 30 <= value <= 900 else "Choose 30 to 900 seconds."
        if key == "Vitality Destination":
            return None if value in ("Off", *VITALITY_TARGETS) else "Unknown Vitality destination."
        if key == "Claim Daily Rewards" or key in {
                name for _, name in (*REWARD_SECTIONS, *EXTRA_SECTIONS)}:
            if not isinstance(value, bool):
                return f"{key} must be true or false."
            return None
        return super().validate_config(key, value)

    def _report(self, run):
        """Capture the estate result; the daily task publishes one final report."""
        self._last_estate_run = run
        return run.report()

    def _wall_now(self):
        return datetime.now().astimezone()

    def _reports_dir(self):
        return DAILY_REPORTS_DIR

    def _module_result(self, estate_ok):
        run = self._last_estate_run
        if run is None:
            # AutoEstateTask returns before creating a run only for a pending guard.
            guard_path = self._guard.path if self._guard is not None else "configs/estate-guard.json"
            return ModuleResult(
                module="city_estate",
                status="blocked",
                success=False,
                outcome="blocked_unverified_pending",
                guard_pending=True,
                report=(
                    "Blocked: a previous City Estate income click has not been verified. "
                    "No input was sent. Check the in-game balance, then delete "
                    f"{guard_path} to unlock."
                ),
            )

        guard_pending = bool(self._guard.pending())
        if not (run.succeeded and estate_ok):
            status = "failed"
        elif not run.home:
            status = "partial"
        elif guard_pending:
            status = "partial"
        else:
            status = "completed"

        notes = list(run.notes)
        if guard_pending and run.succeeded:
            notes.append(
                "The claim guard is still pending. The next daily run will be blocked "
                "until the balance is checked and the guard file is removed."
            )
        report = run.report()
        if guard_pending and run.succeeded:
            report += ("\nThe claim guard is still pending; the next daily run will be blocked "
                       "until the guard file is removed after a balance check.")
        return ModuleResult(
            module="city_estate",
            status=status,
            success=status == "completed",
            outcome=run.outcome or ("return_unconfirmed" if not run.home else "unknown"),
            returned_home=bool(run.home),
            claim_confirmed=bool(run.confirmed),
            guard_pending=guard_pending,
            notes=notes,
            report=report,
        )

    def _reward_sections(self):
        """Section keys whose task setting is on, in canonical runner order."""
        if not bool(self.config.get("Claim Daily Rewards", True)):
            return []
        return [section for section, setting in REWARD_SECTIONS
                if bool(self.config.get(setting, True))]

    def _extra_sections(self):
        """Opt-in OCR modules enabled in the task settings, in canonical order."""
        if not bool(self.config.get("Claim Daily Rewards", True)):
            return []
        return [section for section, setting in EXTRA_SECTIONS
                if bool(self.config.get(setting, False))]

    def _rewards_skip_reason(self, estate):
        if not bool(self.config.get("Claim Daily Rewards", True)):
            return "Daily rewards are disabled in the task settings."
        if not self._reward_sections() and not self._extra_sections():
            return "All reward pages are disabled in the task settings."
        if bool(self.config.get("Read Only (No Claim)", True)):
            return "Daily rewards were skipped because Read Only (No Claim) is on."
        if estate.status == "blocked" or estate.guard_pending:
            return "Daily rewards were skipped because City Estate has a pending claim guard."
        if not estate.returned_home:
            return "Daily rewards were skipped because City Estate did not confirm the main screen."
        return None

    def _run_rewards(self):
        gateway = self._make_rewards_gateway()
        runner = DailyRewardsRunner(TaskRewardsSession(self),
                                    sections=self._reward_sections(),
                                    gateway=gateway)
        runner.vitality_target = self.config.get("Vitality Destination", "Off")
        runner.vitality_mode = self.config.get("Vitality Mode", "Preview")
        runner.vitality_goal = int(self.config.get("Vitality Goal", 150))
        runner.minimum_wait = float(self.config.get("Step Timeout (s)", 30))
        runner.loading_timeout = float(self.config.get("Loading Timeout (s)", 180))
        runner.battle_timeout = float(self.config.get("Battle Timeout (s)", 300))
        report = runner.run()
        guard_pending = bool(getattr(report, "guard_pending", False))
        if guard_pending:
            status = "blocked"
        else:
            status = "failed" if report.outcome in ("failed", "stopped") else report.outcome
        summary = "; ".join(f"{name}={value}" for name, value in report.sections.items()) or "none"
        return ModuleResult(
            module="daily_rewards",
            status=status,
            success=status == "completed",
            outcome=summary,
            returned_home=bool(report.returned_home),
            claim_confirmed=bool(report.claim_confirmed),
            guard_pending=guard_pending,
            notes=list(report.notes),
            report=report_text(report),
        )

    def _run_extras(self):
        gateway = self._make_rewards_gateway()
        runner = DailyExtrasRunner(TaskRewardsSession(self),
                                   sections=self._extra_sections(),
                                   gateway=gateway)
        report = runner.run()
        guard_pending = bool(getattr(report, "guard_pending", False))
        if guard_pending:
            status = "blocked"
        else:
            status = "failed" if report.outcome in ("failed", "stopped") else report.outcome
        summary = "; ".join(f"{name}={value}" for name, value in report.sections.items()) or "none"
        return ModuleResult(
            module="daily_extras",
            status=status,
            success=status == "completed",
            outcome=summary,
            returned_home=bool(report.returned_home),
            claim_confirmed=bool(report.claim_confirmed),
            guard_pending=guard_pending,
            notes=list(report.notes),
            report=report_text(report),
        )

    def _rewards_guard_path(self):
        guard = getattr(self, "_guard", None)
        if guard is not None:
            return guard.path.parent / "daily-guard.json"
        return DEFAULT_DAILY_GUARD_PATH

    def _runtime_guard_check(self):
        """Shared read-only input guard (stop / foreground / keys held)."""
        from src.input_guard import GuardDecision
        probe = getattr(type(self), "_input_guard_check", None)
        if probe is None:
            return GuardDecision.allow()
        return probe(self)

    def _make_rewards_gateway(self):
        return ActionGateway(ActionJournal(self._rewards_guard_path()),
                             runtime_check=self._runtime_guard_check)

    def run(self):
        started_at = self._wall_now()
        started_clock = time.monotonic()
        self._last_estate_run = None
        estate_ok = super().run()
        result = self._module_result(bool(estate_ok))
        results = [result]
        skip_reason = self._rewards_skip_reason(result)
        extra_skip = None
        rewards_result = None
        if skip_reason is None:
            if self._reward_sections():
                try:
                    rewards_result = self._run_rewards()
                except Exception as error:  # the rewards runner already fails closed
                    logger.exception(error)
                    rewards_result = ModuleResult(
                        module="daily_rewards",
                        status="failed",
                        success=False,
                        outcome="error",
                        report=f"Daily rewards stopped after {type(error).__name__}. No retry was made.",
                    )
                results.append(rewards_result)
            if self._extra_sections():
                if rewards_result is not None and rewards_result.status != "completed":
                    extra_skip = ("Daily extras were skipped because the template reward pages "
                                  f"ended as {rewards_result.status}.")
                elif rewards_result is not None and rewards_result.guard_pending:
                    extra_skip = "Daily extras were skipped because an earlier claim is pending."
                else:
                    try:
                        results.append(self._run_extras())
                    except Exception as error:
                        logger.exception(error)
                        results.append(ModuleResult(
                            module="daily_extras",
                            status="failed",
                            success=False,
                            outcome="error",
                            report=(f"Daily extras stopped after {type(error).__name__}. "
                                    "No retry was made."),
                        ))
        finished_at = self._wall_now()
        run_id = uuid.uuid4().hex[:8]
        parts = [
            f"Daily Automation · {{status}}",
            f"City Estate: {result.outcome}.",
            result.report,
        ]
        for extra in results[1:]:
            parts.append(extra.report or f"Daily rewards: {extra.outcome}.")
        if skip_reason is not None:
            parts.append(skip_reason)
        if extra_skip is not None:
            parts.append(extra_skip)
        report = build_report(
            run_id=run_id,
            started_at=started_at,
            finished_at=finished_at,
            duration_seconds=time.monotonic() - started_clock,
            results=results,
            message="\n".join(parts),
        )
        status = report["status"]
        message = f"Daily Automation · {status}\n" + "\n".join(parts[1:])
        report["message"] = message
        # Keep the task return value tied to the aggregate report, not just one click.
        success = bool(report["success"])
        self.info_set("Task Result", message)
        if success:
            self.log_info(message, notify=True)
        else:
            self.log_warning(message, notify=True)
        record_event(type(self).__name__, f"daily_{report['status']}")
        record_diagnostic(
            self, "task_outcome", outcome=report["status"], result=success,
            module_outcome="; ".join(
                f"{item.module}:{item.outcome or 'unknown'}" for item in results
            ),
        )
        try:
            target = self._reports_dir() / report_filename(started_at, run_id)
            report["report_file"] = str(target)
            written = write_report(report, self._reports_dir(), filename=target.name)
            logger.info(f"Daily report saved: {written}")
        except (OSError, ValueError) as error:
            # Reporting must not turn an already-verified game action into a retry.
            self.log_warning(f"Daily report was not saved ({type(error).__name__}).", notify=False)
        return success
