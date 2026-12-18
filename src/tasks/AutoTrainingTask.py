"""Standalone, opt-in Auto Training task.

The two-level picker chooses a category and an ordinary dungeon.  The task
then opens the game's training list itself, selects that category tab and
card, travels to the entrance, takes the highest unlocked difficulty, fights,
and claims the planned single or doubled reward.  暂未选择 is the default and
refuses to run.  It never buys stamina, changes the team or enters a weekly
boss party flow.
"""
from datetime import datetime
from pathlib import Path
import time
import uuid

from src.event_log import record_event
from src.diagnostic_log import record_diagnostic
from src.daily import ModuleResult, build_report, report_filename, write_report
from src.daily_rewards_reader import VITALITY_TARGETS
from src.task_ui_i18n import english_task_text, uses_simplified_chinese_ui
from src.training import TrainingReport, training_report_text
from src import training_options
from src.tasks.AutoDailyTask import AutoDailyTask


TRAINING_REPORTS_DIR = Path("reports") / "training"


class AutoTrainingTask(AutoDailyTask):
    """Select and clear the chosen training dungeon with a fail-closed claim guard."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # AutoDailyTask hides itself because the dedicated Daily Tasks page is
        # its visible entry. This standalone task is the manual Auto Training
        # entry and must remain visible in the task list.
        self.visible = True
        self.name = "Auto Training"
        self.description = (
            "Automatically select and clear a training dungeon and claim its rewards. Pick a "
            "category under Training Dungeon Category and then a dungeon in the second-level "
            "list; 暂未选择 is the default and does not run. The task opens 待办事项 → 漫游 → "
            "历练, selects the matching category tab and dungeon card, travels to the entrance, "
            "chooses the highest unlocked difficulty, fights and claims the planned reward. "
            "Weekly bosses with a separate party flow are not supported. Choose a fixed number "
            "of completed battles, or keep running while you have enough stamina for the next "
            "battle; a doubled claim still counts as one run. Each charge and receipt is "
            "verified before continuing. "
            "It never buys stamina or changes your team. "
            "Foreground, Simplified Chinese UI and 16:9 only."
        )
        keys = (*training_options.SELECTION_KEYS, "Training Mode", "Training Runs",
                "Training Claim Multiplier", "Training Combat Timeout (s)")
        # The standalone task should not show the daily switches or City Estate
        # options inherited from its runner helper parent.
        self.default_config = {key: self.default_config[key] for key in keys}
        self.config_description = {key: self.config_description[key] for key in keys}
        # AutoDailyTask hides embedded training controls in favor of this
        # standalone task. Re-expose the training-only schema here without
        # changing the shared parent instance's validation metadata.
        inherited_types = self.config_type
        self.config_type = {}
        for key in (*training_options.SELECTION_KEYS, "Training Mode",
                    "Training Claim Multiplier"):
            entry = dict(inherited_types[key])
            entry.pop("hidden", None)
            self.config_type[key] = entry

    def _configure_gauntlet(self, runner):
        """Translate this task's own settings for the English-client gauntlet."""
        runner.vitality_mode = {"1x": "x1", "2x": "x2"}.get(
            self.config.get("Training Claim Multiplier", "Auto"), "Auto")
        if self.config.get("Training Mode") == "Fixed Number of Runs":
            runner.vitality_runs = int(self.config.get("Training Runs", 3))
        runner.battle_timeout = float(self.config.get("Training Combat Timeout (s)", 300.0))

    def _run_training(self):
        dungeon = training_options.selected(self.config)
        if dungeon is None or uses_simplified_chinese_ui():
            return super()._run_training()
        # The picker stores the Chinese name; its catalog entry is the English
        # card title that the English client's reader looks for.
        target = english_task_text(dungeon)
        if target not in VITALITY_TARGETS:
            return TrainingReport(outcome="not_applicable", reason=(
                f"{target} is not supported on the English client.")), None
        return None, self._run_gauntlet(target)

    def _reports_dir(self):
        return TRAINING_REPORTS_DIR

    def run(self):
        started_at = datetime.now().astimezone()
        started_clock = time.monotonic()
        try:
            report, outcome = self._run_training()
            if outcome is None:
                # ModuleResult's aggregate statuses are completed/blocked/
                # partial/failed.  A task opened on the wrong page is a
                # non-success, not an exception and not a successful claim.
                outcome = ModuleResult(
                    module="auto_training", status="failed", success=False,
                    outcome="not_applicable", returned_home=True,
                    report=training_report_text(report),
                )
        except Exception as error:
            report = None
            outcome = ModuleResult(
                module="auto_training", status="failed", success=False, outcome="error",
                report=(f"Auto Training stopped after {type(error).__name__}. "
                        "No retry was made."),
            )
        text = outcome.report or (training_report_text(report) if report is not None else "")
        finished_at = datetime.now().astimezone()
        payload = build_report(
            run_id=uuid.uuid4().hex[:8], started_at=started_at, finished_at=finished_at,
            duration_seconds=time.monotonic() - started_clock, results=[outcome],
            message=f"Auto Training · {outcome.status}\n{text}",
            task_name="AutoTrainingTask",
        )
        success = bool(payload["success"])
        message = payload["message"]
        self.info_set("Task Result", message)
        if success:
            self.log_info(message, notify=True)
        else:
            self.log_warning(message, notify=True)
        record_event(type(self).__name__, f"training_{payload['status']}")
        record_diagnostic(self, "task_outcome", outcome=outcome.outcome, result=success,
                          guard_pending=bool(outcome.guard_pending))
        try:
            target = self._reports_dir() / report_filename(started_at, payload["run_id"])
            payload["report_file"] = str(target)
            write_report(payload, self._reports_dir(), filename=target.name)
        except (OSError, ValueError):
            self.log_warning("Auto Training report was not saved.", notify=False)
        return success
