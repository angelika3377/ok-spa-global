from ok import BaseTask
from src.tasks.robust_feature import RobustFeatureMixin
from src.task_diagnostics import TaskDiagnosticsMixin
from src.task_ui_i18n import LocalizedTaskMixin


class MyBaseTask(TaskDiagnosticsMixin, RobustFeatureMixin, LocalizedTaskMixin, BaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

