"""Do not let an MCP debug run preempt a user-started one-time task.

ok-script's executor gives MCP runs exclusive ownership so their probes do not
race with game input.  Acquiring that ownership normally stops one-time tasks
and leaves them disabled.  That is safe for the framework's generic probe
workflow, but a background agent must not cancel a daily run in progress.

Keep MCP usable while the executor is idle, while only trigger tasks are
running, and when the same MCP owner already holds the executor.  Otherwise
reject the new MCP run before it can stop the task or emit an exclusive state.
The installed ok-script version is pinned by the project, and the regression
tests exercise this against its real TaskExecutor acquisition path.
"""

from __future__ import annotations

from ok import Logger

logger = Logger.get_logger(__name__)

_GUARD_MARKER = "_ok_spa_guards_one_time_tasks"
_MCP_OWNER_PREFIX = "mcp:"
_BUSY_REASON = "an active one-time task; wait for it to finish"


def _has_active_one_time_task(executor):
    return any(
        getattr(task, "enabled", False) or getattr(task, "running", False)
        for task in executor.onetime_tasks
    )


def install_mcp_task_guard():
    """Make MCP acquisitions yield to active one-time tasks; idempotent."""
    from ok.task.TaskExecutor import TaskExecutor, communicate
    from ok.task.exceptions import ExecutorBusyException

    original = TaskExecutor.acquire_exclusive
    if getattr(original, _GUARD_MARKER, False):
        return

    def acquire_exclusive(executor, owner):
        if owner is None:
            raise ValueError("owner is required")
        if not isinstance(owner, str) or not owner.startswith(_MCP_OWNER_PREFIX):
            return original(executor, owner)

        # Keep the check and ownership transition atomic with respect to the
        # executor itself.  MCP's TaskRunner acquires ownership *before* it
        # submits the job that would run a probe.
        with executor.lock:
            if executor._exclusive_owner == owner:
                return False
            if executor._exclusive_owner is not None:
                raise ExecutorBusyException(executor._exclusive_owner)
            if _has_active_one_time_task(executor):
                logger.warning("refused MCP execution while a one-time task is active")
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
    logger.info("installed MCP guard for active one-time tasks")
