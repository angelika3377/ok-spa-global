"""Do not let an MCP debug run preempt user-started automation.

ok-script's executor gives MCP runs exclusive ownership so their probes do not
race with game input.  Acquiring that ownership normally stops one-time tasks
and temporarily pauses trigger tasks.  That is safe for the framework's
generic probe workflow, but this project must not cancel a task or repeatedly
stop and resume automatic combat just because a developer connected MCP.

Keep MCP usable while the executor is idle, and when the same MCP owner already
holds the executor.  While any scheduled task (one-time or trigger) is enabled
or running, reject the new MCP run before it can stop the task or emit an
exclusive state.  Also skip the normal foreground preparation inside MCP jobs:
reading/probing the UI must never bring the game window to the front.

The installed ok-script version is pinned by the project, and the regression
tests exercise this against its real TaskExecutor acquisition path.
"""

from __future__ import annotations

from ok import Logger

from src.mcp_context import MCP_PREFIX, is_mcp_execution

logger = Logger.get_logger(__name__)

_GUARD_MARKER = "_ok_spa_guards_active_automation"
_PREPARE_MARKER = "_ok_spa_mcp_does_not_focus_game"
_BUSY_REASON = "an active automatic task; turn it off before using MCP"


def _has_active_scheduled_task(executor):
    return any(
        getattr(task, "enabled", False) or getattr(task, "running", False)
        for task in (*executor.onetime_tasks, *executor.trigger_tasks)
    )


def install_mcp_task_guard():
    """Make MCP yield to active automation and avoid focus; idempotent."""
    from ok.task.TaskExecutor import TaskExecutor, communicate
    from ok.task.exceptions import ExecutorBusyException

    original = TaskExecutor.acquire_exclusive
    if getattr(original, _GUARD_MARKER, False):
        return

    def acquire_exclusive(executor, owner):
        if owner is None:
            raise ValueError("owner is required")
        if not isinstance(owner, str) or not owner.startswith(MCP_PREFIX):
            return original(executor, owner)

        # Keep the check and ownership transition atomic with respect to the
        # executor itself.  MCP's TaskRunner acquires ownership *before* it
        # submits the job that would run a probe.
        with executor.lock:
            if executor._exclusive_owner == owner:
                return False
            if executor._exclusive_owner is not None:
                raise ExecutorBusyException(executor._exclusive_owner)
            if _has_active_scheduled_task(executor):
                logger.warning("refused MCP execution while automation is active")
                raise ExecutorBusyException(_BUSY_REASON)
            executor._exclusive_owner = owner
            stale_jobs = [
                job for job in executor._job_queue if job.owner != owner
            ]
            executor._job_queue = [
                job for job in executor._job_queue if job.owner == owner
            ]

        logger.info(f"executor held exclusively by {owner}")
        for job in stale_jobs:
            job.future.cancel()
        job = executor.current_job
        if job is not None and job.owner != owner:
            job._cancel_requested.set()
        executor._wake_executor()
        communicate.executor_exclusive.emit(owner)
        return True

    setattr(acquire_exclusive, _GUARD_MARKER, True)
    TaskExecutor.acquire_exclusive = acquire_exclusive

    original_prepare = TaskExecutor._prepare_task_for_run
    if not getattr(original_prepare, _PREPARE_MARKER, False):
        def _prepare_task_for_run(executor, is_trigger_task):
            if not is_trigger_task and is_mcp_execution(executor):
                # Pynput/PyDirect's interaction.on_run() brings the game window
                # to the foreground.  MCP screenshots and code probes are
                # observers; only an explicit user/task action may change focus.
                return None
            return original_prepare(executor, is_trigger_task)

        setattr(_prepare_task_for_run, _PREPARE_MARKER, True)
        TaskExecutor._prepare_task_for_run = _prepare_task_for_run

    logger.info("installed MCP isolation from active automation and focus changes")
