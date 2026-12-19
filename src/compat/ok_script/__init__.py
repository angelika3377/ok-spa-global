"""Single startup boundary for ok-script and pyappify compatibility patches.

ok-script is pinned to 3.0.27b7 and some adapters necessarily touch private or
semi-private framework surfaces.  Keep those adapters in their focused modules,
but install them through :func:`install` so entry points do not grow their own
ordered copy of the compatibility list.

Framework surfaces covered by the installers behind this facade:

* WGC probe: ``ok.util.win32_window`` / ``ok.util.window`` and the
  ``ok.rotypes`` capture interfaces.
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
  ``settings_page``, ``GlobalConfigTab`` and ``config_editors``.

A future ok-script upgrade should start by checking this module and the tests
that exercise these installers, rather than searching the entry points.
"""

from __future__ import annotations

__all__ = ["install"]

_MODES = {"full", "minimal"}


def _install_wgc_probe():
    from src.wgc_compat import install_wgc_compat

    install_wgc_compat()


def _install_runtime_policies(app):
    from src.shortcut_policy import disable_auto_shortcuts
    from src.startup_policy import disable_auto_start_game

    disable_auto_shortcuts(app)
    disable_auto_start_game(app)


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
    from src.task_ui_i18n import install_task_ui_i18n
    from src.template_groups_ui import install_template_groups
    from src.ui_polish import install_ui_polish

    install_task_ui_i18n()
    install_template_groups()
    install_ui_polish()


def install(app=None, *, rid=None, mode="full"):
    """Install the compatibility adapters for this application entry point.

    With ``app=None`` this is the pre-construction phase: only the WGC probe
    patch runs, before ``ok.OK(config)`` chooses capture methods.

    With an initialized OK/App instance, ``mode="full"`` is the normal desktop
    launcher (privacy, policies, MCP guard, update adapters and UI), while
    ``mode="minimal"`` keeps the debug and compatibility launchers' smaller set
    (shortcut/auto-start policies and UI).  Installers are idempotent, so
    repeated calls are harmless.
    """
    if app is None:
        _install_wgc_probe()
        return

    if mode not in _MODES:
        raise ValueError(f"unknown ok-script compatibility mode: {mode!r}")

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
