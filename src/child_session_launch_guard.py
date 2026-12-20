"""Hold the child-session agent launch until the user's desktop shell exists.

ok-script's SYSTEM helper launches the agent into the new child session as soon
as the RDP view reports a login.  On a freshly created child session that can
be before the user's shell (explorer.exe) has started: WTSQueryUserToken then
still hands out the SYSTEM logon token, so the agent ends up running as SYSTEM
inside the child session.  It writes its state file to SYSTEM's LOCALAPPDATA
(``C:\\Windows\\system32\\config\\systemprofile\\...``), which the host running
as the logged-in user never reads; the agent stays unreachable and the child
session page never leaves "Starting".

The wrapper below waits for the logged-in user's explorer.exe inside the
target session before delegating to ok-script's launcher, and removes agent
processes left behind by an earlier launch that ended up running as SYSTEM:
they hold the per-session single-instance mutex and would make the correctly
launched agent exit at once.
"""

from __future__ import annotations

import os
import time

from ok.util.logger import Logger

logger = Logger.get_logger(__name__)

SYSTEM_OWNER = 'nt authority\\system'
SHELL_PROCESS_NAME = 'explorer.exe'
SHELL_READY_TIMEOUT = 60.0
SHELL_POLL_INTERVAL = 0.25
# Give the rest of the logon (profile, startup apps) a moment once explorer shows up.
SHELL_SETTLE_SECONDS = 0.5


def _process_session(pid: int):
    from ok.child_session import win_api

    try:
        return win_api.process_session_id(int(pid))
    except Exception:
        return None


def _process_owner(proc) -> str:
    try:
        return (proc.username() or '').lower()
    except Exception:
        return ''


def interactive_shell_pids(session_id: int) -> list[int]:
    """Pids of ``explorer.exe`` running as a real user inside ``session_id``."""
    import psutil

    found: list[int] = []
    for proc in psutil.process_iter(['pid', 'name']):
        try:
            if (proc.info.get('name') or '').lower() != SHELL_PROCESS_NAME:
                continue
            if _process_session(proc.info['pid']) != session_id:
                continue
            owner = _process_owner(proc)
            if not owner or owner == SYSTEM_OWNER:
                continue
            found.append(int(proc.info['pid']))
        except Exception:
            continue
    return found


def wait_for_interactive_shell(
    session_id: int,
    timeout: float = SHELL_READY_TIMEOUT,
    poll: float = SHELL_POLL_INTERVAL,
    settle: float = SHELL_SETTLE_SECONDS,
    *,
    sleep=time.sleep,
    clock=time.monotonic,
    shell_pids=interactive_shell_pids,
) -> bool:
    """Wait until the logged-in user's desktop shell is running in the session."""
    deadline = clock() + max(0.0, timeout)
    while True:
        try:
            ready = bool(shell_pids(session_id))
        except Exception as exc:
            logger.warning(f'could not inspect the child session shell: {exc}')
            ready = False
        if ready:
            if settle > 0:
                sleep(settle)
            return True
        if clock() >= deadline:
            return False
        sleep(poll)


def _is_agent_command(cmdline, project_dir: str) -> bool:
    if not cmdline:
        return False
    joined = ' '.join(str(part) for part in cmdline).lower().replace('/', '\\')
    project = os.path.abspath(project_dir).lower().rstrip('\\')
    return (
        'agent.py' in joined
        and 'child_session' in joined
        and '--project' in joined
        and project in joined
    )


def system_agent_pids(session_id: int, project_dir: str) -> list[int]:
    """Agent processes for this project that run as SYSTEM inside ``session_id``."""
    import psutil

    found: list[int] = []
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            if not _is_agent_command(proc.info.get('cmdline') or [], project_dir):
                continue
            if _process_session(proc.info['pid']) != session_id:
                continue
            if _process_owner(proc) != SYSTEM_OWNER:
                continue
            found.append(int(proc.info['pid']))
        except Exception:
            continue
    return found


def terminate_system_agents(session_id: int, project_dir: str) -> int:
    """Kill SYSTEM-owned agents of this project in the session; return how many."""
    try:
        pids = system_agent_pids(session_id, project_dir)
    except Exception as exc:
        logger.warning(f'could not look for stale child-session agents: {exc}')
        return 0
    if not pids:
        return 0
    try:
        from ok.child_session import launcher

        launcher._try_enable_privilege('SeDebugPrivilege')
    except Exception:
        pass
    import psutil

    killed = []
    for pid in pids:
        try:
            proc = psutil.Process(pid)
            proc.kill()
            killed.append(proc)
        except Exception as exc:
            logger.warning(f'could not stop stale child-session agent pid {pid}: {exc}')
    if killed:
        try:
            psutil.wait_procs(killed, timeout=3)
        except Exception:
            pass
        logger.info(
            f'stopped {len(killed)} child-session agent process(es) left running as SYSTEM '
            f'in session {session_id}: {[proc.pid for proc in killed]}'
        )
    return len(killed)


def launch_agent_when_shell_ready(original, session_id: int, project_dir: str, elevate: bool = True):
    """Wait for the user shell, clear stale SYSTEM agents, then launch as ok-script does."""
    if wait_for_interactive_shell(session_id):
        logger.info(f'child session {session_id} desktop shell is ready')
    else:
        logger.warning(
            f'child session {session_id} desktop shell did not appear within '
            f'{SHELL_READY_TIMEOUT:.0f}s; launching the agent anyway'
        )
    terminate_system_agents(session_id, project_dir)
    return original(session_id, project_dir, elevate=elevate)


def install_child_session_launch_guard() -> None:
    """Make ok-script wait for the child session's user shell before launching the agent."""
    from ok.child_session import launcher

    original = launcher.launch_agent_in_session
    if getattr(original, '_ok_spa_shell_ready_patch', False):
        return

    def launch_agent_in_session(session_id: int, project_dir: str, elevate: bool = True):
        return launch_agent_when_shell_ready(original, session_id, project_dir, elevate=elevate)

    launch_agent_in_session._ok_spa_shell_ready_patch = True
    launcher.launch_agent_in_session = launch_agent_in_session
