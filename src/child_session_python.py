"""Pick a Python that can run ok-script's child-session agent and launch helper.

The source checkout may be started through ``tools/run_ok_spa.pyw`` with the
base Python interpreter while the project's dependencies live in ``.venv``.
ok-script derives the child-session agent interpreter from ``sys.executable``
alone (``ok.child_session.host._pythonw``), so the agent would be started with
a Python that cannot import ``win32api``/``win32con`` and crash immediately.
The helper ok-spa asks the agent to run has the same problem.

This module resolves the project's virtual-environment ``pythonw.exe`` and
teaches the framework to use it for every way it starts the agent (autostart
shortcut, one-shot SYSTEM task and the UAC helper).  Real virtual environments
and packaged builds keep ok-script's own choice.
"""

from __future__ import annotations

import os
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PROJECT_VENV_PYTHONW = os.path.join(_PROJECT_ROOT, '.venv', 'Scripts', 'pythonw.exe')


def project_venv_pythonw() -> str | None:
    """The project virtual environment's pythonw.exe, when it exists."""
    if os.path.isfile(_PROJECT_VENV_PYTHONW):
        return _PROJECT_VENV_PYTHONW
    return None


def pythonw_executable() -> str:
    """A pythonw.exe that can import ok-script's dependencies.

    Prefer the project's virtual environment; fall back to ok-script's own
    choice (``sys.executable`` or its pythonw.exe sibling) for packaged builds.
    """
    preferred = project_venv_pythonw()
    if preferred:
        return preferred
    executable = sys.executable
    folder, name = os.path.split(executable)
    if name.lower() == 'python.exe':
        candidate = os.path.join(folder, 'pythonw.exe')
        if os.path.isfile(candidate):
            return candidate
    return executable


def install_child_session_python_patch() -> None:
    """Make ok-script start child-session processes with the resolved pythonw."""
    from ok.child_session import host

    original = host._pythonw
    if getattr(original, '_ok_spa_venv_patch', False):
        return

    def _pythonw() -> str:
        preferred = project_venv_pythonw()
        if preferred:
            return preferred
        return original()

    _pythonw._ok_spa_venv_patch = True
    host._pythonw = _pythonw
