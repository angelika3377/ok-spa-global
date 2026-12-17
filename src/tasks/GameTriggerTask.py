from ok import Logger, TriggerTask, communicate
from src.diagnostic_log import record_diagnostic
from src.tasks.robust_feature import RobustFeatureMixin
from src.task_diagnostics import TaskDiagnosticsMixin
from src.task_ui_i18n import LocalizedTaskMixin


logger = Logger.get_logger(__name__)


class GameTriggerTask(TaskDiagnosticsMixin, RobustFeatureMixin, LocalizedTaskMixin, TriggerTask):
    """Trigger task whose on/off switch never brings the game forward."""

    def enable(self):
        # ok-script's BaseTask.enable() calls interaction.on_run() before
        # queueing the task. A trigger switch only starts background polling,
        # so keep the rest of TriggerTask.enable() and omit that focus call.
        was_enabled = bool(self._enabled)
        if not self._enabled:
            self._enabled = True
            self.info_clear()
            self.ensure_capture()
            self.executor.enqueue_onetime_task(self)
            logger.info(f'enabled task {self}')
        communicate.task.emit(self)
        self.config['_enabled'] = True
        record_diagnostic(
            self, 'task_enabled', was_enabled=was_enabled,
            enabled=bool(self._enabled), trigger=True,
        )
