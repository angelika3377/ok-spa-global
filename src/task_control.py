"""Framework cancellation signals which must never be treated as retryable errors."""
from __future__ import annotations

from ok.task.exceptions import FinishedException, TaskDisabledException


def is_task_cancel(error):
    """True when ok-script is unwinding this task because it was stopped/finished."""
    return isinstance(error, (TaskDisabledException, FinishedException))


def task_is_disabled(task):
    """Only an explicit False means disabled (tests often use truthy mock objects)."""
    return getattr(task, "enabled", True) is False


def task_stopped(task):
    """Whether ok-script's stop/disable signals forbid any further input from ``task``."""
    return bool(task.exit_is_set()) or task_is_disabled(task)
