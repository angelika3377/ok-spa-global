"""Show the child-session launch stage in ok-script's run bar.

The child-session launch helper runs in another process, so the launcher stages
it drives (waiting for the official launcher, updating it, clicking Start,
waiting for the game process) never reach the run bar through ok-script's
``starting_emulator`` events.  The host mirrors the helper's status file into
:func:`set_starting_phase`, and the wrapped ``RunBar.refresh`` appends that
stage to the "Launching ..." message while a start is in progress.
"""
from __future__ import annotations

import threading

from ok import Logger

from src.ui_patch_guard import RUN_BAR_PHASE_REQUIREMENTS, guard_ui_patch

logger = Logger.get_logger(__name__)

_lock = threading.Lock()
_phase = ""


def set_starting_phase(text: str | None) -> None:
    """Publish the current launch stage; an empty value clears it."""
    global _phase
    with _lock:
        _phase = str(text or "").strip()


def starting_phase() -> str:
    with _lock:
        return _phase


def compose_starting_message(message: str, phase: str) -> str:
    """Append *phase* to ok-script's own run bar message without repeating it."""
    message = message or ""
    phase = phase or ""
    if not phase or phase in message:
        return message
    if not message:
        return phase
    return f"{message} · {phase}"


def install_run_bar_phase(run_bar_module=None):
    """Wrap ``RunBar.refresh`` to show the published launch stage (idempotent)."""
    if not guard_ui_patch("run bar launch stage", RUN_BAR_PHASE_REQUIREMENTS):
        return None
    if run_bar_module is None:
        import ok.ui.qt.shell.run_bar as run_bar_module
    run_bar = run_bar_module.RunBar
    if getattr(run_bar, "_ok_spa_launch_phase_installed", False):
        return run_bar
    original_refresh = run_bar.refresh

    def refresh(self, *args, **kwargs):
        original_refresh(self, *args, **kwargs)
        try:
            if not getattr(self, "_starting", False):
                return
            label = getattr(self, "message_label", None)
            if label is None:
                return
            phase = starting_phase()
            if not phase:
                return
            text = compose_starting_message(label.text(), phase)
            if text:
                label.setText(text)
        except Exception as exc:
            logger.debug(f"failed to show the launch stage in the run bar: {exc}")

    run_bar.refresh = refresh
    run_bar._ok_spa_launch_phase_installed = True
    return run_bar
