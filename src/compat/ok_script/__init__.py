"""Single startup boundary for ok-script and pyappify compatibility patches.

ok-script is pinned to 3.0.31 and some adapters necessarily touch private or
semi-private framework surfaces.  Keep those adapters in their focused modules,
but install them through :func:`install` so entry points do not grow their own
ordered copy of the compatibility list.

Framework surfaces covered by the installers behind this facade:

* WGC probe: ``ok.util.win32_window`` / ``ok.util.window`` and the
  ``ok.rotypes`` capture interfaces.
* Config guard: ``ok.util.file.read_json_file`` / ``write_json_file`` and
  the aliases already imported into ``ok.*`` modules.
* Capture health: ``ok.device.capture_methods.base.BaseCaptureMethod.get_frame``
  (passive counters only, read by the log exporter).
* Capture fallback: the same ``BaseCaptureMethod.get_frame`` also watches for
  runs of black frames and switches to the next configured backend through
  ``DeviceManager.set_capture`` (ok-script only falls back when the first frame
  never arrives, so a backend that returns black frames looks healthy; see
  ``src.capture_fallback``).
* Child session: ``ok.device.capture_methods.child_session.ChildSessionCaptureMethod``
  uses a dedicated agent connection for WGC frames.
* Child-session input safety: ``ok.child_session.host.agent_script`` routes
  every agent entrypoint to the generated guarded wrapper, and
  ``ChildSessionInteraction._call`` re-raises refused inputs instead of
  swallowing them (see ``src.child_session_safety``).
* Screenshot privacy: ``ok.core.screenshot.Screenshot.to_pil_image`` and
  ``ok.notification.manager.NotificationManager._send``.
* Error capture: ``ok.task.TaskExecutor.error_screenshot_name``,
  ``ok.core.screenshot.Screenshot.add_task`` / ``_cleanup_folders`` and
  ``ok.util.log_export.build_log_archive``.
* MCP guard: ``ok.task.TaskExecutor.TaskExecutor.acquire_exclusive``,
  ``_prepare_task_for_run`` and its ``_exclusive_owner`` / ``_job_queue`` /
  ``_wake_executor`` state.
* Update adapters: ``pyappify.package_update._open``,
  ``pyappify.package_range.RemoteFile._open``, ``pyappify.versions`` and
  ``ok.ui.qt.about.UpdateCard`` / ``MirrorChyan`` / ``AboutTab``.
* UI adapters: ``ok.ui.qt.tasks.tasks_page`` widget classes,
  ``ok.ui.qt.tasks.TemplateTab``, ``ok.ui.qt.settings.config_section``,
  ``settings_page``, ``GlobalConfigTab``, ``config_editors`` and
  ``ok.ui.qt.shell.run_bar.RunBar.refresh`` (shows the child-session launch
  stage published by ``src.child_session_launch``) and
  ``ok.ui.qt.child_session.child_session_tab.ChildSessionTab`` /
  ``ok.device.DeviceManager.close`` (selects the ChildSession capture and
  interaction while the child session is in use, see ``src.child_session_methods``).
* Child-session launch: ``ok.core.start_controller.StartController._start_child_session``
  and ``StartController.start`` in ``child_start`` (wait for the official launcher and verify login
  before completing a task start, rejecting duplicate starts during that wait),
  ``ok.child_session.host._pythonw`` (uses the project ``.venv`` pythonw when
  the host runs under the base interpreter), ``ok.child_session.launcher.launch_agent_in_session``
  (waits for the user's desktop shell in the child session and drops stale
  SYSTEM-owned agents before delegating) and the agent's ``launch`` command
  used by ``src.child_session_launch``.

A future ok-script upgrade should start by checking this module and the tests
that exercise these installers, rather than searching the entry points.
"""

from __future__ import annotations

__all__ = ["install"]

_MODES = {"full", "minimal"}


def _install_wgc_probe():
    from src.wgc_compat import install_wgc_compat

    install_wgc_compat()


def _install_foundations():
    from src.config_guard import install_config_guard
    from src.capture_fallback import install_capture_fallback
    from src.capture_health import install_capture_health
    from src.child_session_capture import install_child_session_capture

    install_config_guard()
    install_capture_health()
    install_capture_fallback()
    install_child_session_capture()


def _install_runtime_policies(app):
    from src.child_session_safety import install_child_session_safety
    from src.child_session_launch import install_child_session_game_launch
    from src.child_session_launch_guard import install_child_session_launch_guard
    from src.child_session_python import install_child_session_python_patch
    from src.shortcut_policy import disable_auto_shortcuts
    from src.startup_policy import disable_auto_start_game, prefer_manual_child_session_start

    install_child_session_python_patch()
    install_child_session_safety()
    install_child_session_launch_guard()
    disable_auto_shortcuts(app)
    disable_auto_start_game(app)
    prefer_manual_child_session_start()
    install_child_session_game_launch(app)


def _install_privacy(app):
    from src.screenshot_privacy import install_screenshot_privacy

    install_screenshot_privacy(app)


def _install_error_capture(app):
    from src.error_screenshots import install_error_screenshots
    from src.log_export import install_log_export

    install_error_screenshots(app)
    install_log_export()


def _install_mcp_guard():
    from src.mcp_task_guard import install_mcp_task_guard

    install_mcp_task_guard()


def _install_updates(rid):
    from src.update_mirror import install_update_mirror, install_update_mirror_ui
    from src.update_versions import install_update_versions
    from src.dev_update_source import install_dev_update_source
    from src.update_source_ui import install_update_source_ui
    from src.update_changelog_ui import install_update_changelog_ui

    install_update_mirror()
    install_update_versions()
    install_dev_update_source(rid)
    install_update_source_ui()
    install_update_mirror_ui()
    install_update_changelog_ui()


def _install_ui():
    from src.run_bar_phase import install_run_bar_phase
    from src.task_ui_i18n import install_task_ui_i18n
    from src.template_groups_ui import install_template_groups
    from src.ui_polish import install_ui_polish

    install_task_ui_i18n()
    install_template_groups()
    install_ui_polish()
    install_run_bar_phase()
    from src.child_session_methods import install_child_session_methods

    install_child_session_methods()


def install(app=None, *, rid=None, mode="full"):
    """Install the compatibility adapters for this application entry point.

    With ``app=None`` this is the pre-construction phase: the config I/O guard,
    the passive capture-health probe and the WGC probe patch run before
    ``ok.OK(config)`` reads config files or chooses capture methods.

    With an initialized OK/App instance, ``mode="full"`` is the normal desktop
    launcher (privacy, policies, MCP guard, update adapters and UI), while
    ``mode="minimal"`` keeps the debug and compatibility launchers' smaller set
    (shortcut/auto-start policies and UI).  Installers are idempotent, so
    repeated calls are harmless.
    """
    if app is None:
        _install_foundations()
        _install_wgc_probe()
        return

    if mode not in _MODES:
        raise ValueError(f"unknown ok-script compatibility mode: {mode!r}")

    # Idempotent safety net for callers that reach this facade only after
    # OK(config) was constructed.
    _install_foundations()

    # Preserve the established ordering: image privacy is installed before
    # tasks or MCP services can save anything; MCP is guarded before update and
    # UI adapters run.
    if mode == "full":
        _install_privacy(app)
    _install_error_capture(app)
    _install_runtime_policies(app)
    if mode == "full":
        _install_mcp_guard()
        _install_updates(rid)
    _install_ui()
