"""Runtime contracts for monkey patches applied to the pinned ok-script UI.

The UI integrations in this project replace or subclass classes from the
``ok`` package.  Those classes are not a public plugin API, so installing a
patch against an unexpected ok-script version can break startup in subtle
ways.  Each installer calls :func:`guard_ui_patch` first: the patch is only
applied when the installed version and the upstream attributes it relies on
are present.  Otherwise the stock ok-script UI is kept and the reason is
logged.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import importlib
import importlib.metadata

from ok import Logger


logger = Logger.get_logger(__name__)

# Keep this in sync with the exact pin in pyproject.toml.  The UI patches are
# written and tested against this build of ok-script.
SUPPORTED_OK_SCRIPT_VERSION = "3.0.31"

UI_POLISH_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.ui.qt.tasks.tasks_page": (
        "TaskIconTile",
        "TaskIconTile.__init__",
        "TaskIconTile.refresh",
        "TaskRow",
        "TaskRow.__init__",
        "TaskRow.refresh",
        "TaskDetail",
        "TaskDetail.__init__",
        "TaskDetail.refresh",
        "TaskDetail.show_task",
        "TaskDetail.reset_config",
        "TaskDetail._show_tab",
        "TasksPage",
        "TasksPage.__init__",
        "ROW_HEIGHT",
        "TRIGGER_LIST_MAX_HEIGHT",
    ),
    "ok.ui.qt.settings.config_section": (
        "ConfigSection",
        "ConfigSection.__init__",
        "ConfigSection.reset_clicked",
    ),
    "ok.ui.qt.settings.settings_page": (
        "ConfigSection",
        "SettingsPage",
        "SettingsPage.__init__",
        "SettingsPage._sync_anchor",
    ),
    "ok.ui.qt.settings.GlobalConfigTab": (
        "ConfigSection",
        "GlobalConfigTab",
        "GlobalConfigTab.__init__",
    ),
    "ok.ui.qt.tasks.config_editors": (
        "LineEditEditor",
        "LineEditEditor.__init__",
        "LineEditEditor.set_control",
    ),
}

TEMPLATE_GROUPS_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.ui.qt.tasks.TemplateTab": (
        "TemplateTab",
        "TemplateTab.__init__",
        "TemplateTab.init_ui",
        "TemplateTab._on_load_finished",
        "TemplateTab.apply_filter",
        "TemplateTab._update_selection_buttons",
        "TemplateTab.delete_image",
        "TemplateTab._add_image_to_coco",
    ),
}

RUN_BAR_PHASE_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.ui.qt.shell.run_bar": (
        "RunBar",
        "RunBar.refresh",
    ),
}

CHILD_START_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.core.start_controller": (
        "StartController.start", "StartController.do_start", "StartController._do_start",
        "StartController._start_child_session", "StartController._wait_until_device_ready",
        "StartController._cancel_requested", "StartController._cancelled", "StartController.cancel_start",
    ),
    "ok.device.DeviceManager": (
        "DeviceManager.child_session_client", "DeviceManager.uses_child_session", "DeviceManager.do_refresh",
    ),
    "ok.device.capture_methods.child_session": (
        "ChildSessionWindow.capture_target_signature", "ChildSessionWindow.exists",
        "ChildSessionWindow.bring_to_front", "ChildSessionWindow.is_child_session",
    ),
    "ok.child_session.client": ("AgentClient.try_call", "AgentClient.wait_until_reachable"),
    "ok.task.TaskExecutor": ("TaskExecutor.method", "TaskExecutor.interaction"),
}

CHILD_SESSION_CAPTURE_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.device.capture_methods.child_session": (
        "ChildSessionCaptureMethod.__init__",
        "ChildSessionCaptureMethod.do_get_frame",
        "ChildSessionCaptureMethod.close",
    ),
    "ok.child_session.client": (
        "AgentClient.frame", "AgentClient.close", "AgentClient.request",
        "AgentClient._connect", "AgentClient.agent_info",
    ),
}

CHILD_SESSION_METHODS_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.ui.qt.child_session.child_session_tab": (
        "ChildSessionTab",
        "ChildSessionTab.__init__",
        "ChildSessionTab._apply_status",
        "ChildSessionTab.enable_child_sessions",
        "ChildSessionTab._on_login_complete",
        "ChildSessionTab.stop_session",
    ),
    "ok.device.DeviceManager": (
        "DeviceManager",
        "DeviceManager.close",
    ),
}

UPDATE_SOURCE_UI_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.ui.qt.about.AboutTab": (
        "AboutTab",
        "AboutTab.__init__",
        "should_choose_source",
    ),
    "ok.ui.qt.about.MirrorChyan": (
        "MIRRORCHYAN",
        "MirrorChyanCard",
        "MirrorChyanCard.__init__",
        "MirrorChyanCard._show_source_hint",
        "MirrorChyanCard.selected_source",
        "should_choose_source",
    ),
}

UPDATE_MIRROR_UI_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.ui.qt.about.UpdateCard": (
        "UpdateCard",
        "UpdateCard.__init__",
    ),
}

UPDATE_CHANGELOG_UI_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "ok.ui.qt.about.UpdateCard": (
        "ChangeLogView",
        "ChangeLogView.__init__",
        "ChangeLogView.setPlainText",
        "ChangeLogView.toPlainText",
    ),
    "ok.ui.qt.about.AboutTab": (
        "ChangeLogView",
    ),
}


def installed_ok_script_version() -> str | None:
    """Return the installed ok-script distribution version, if known."""
    try:
        return importlib.metadata.version("ok-script")
    except importlib.metadata.PackageNotFoundError:
        return None


@dataclass(frozen=True)
class UiPatchCheck:
    feature: str
    supported_version: str
    installed_version: str | None
    missing: tuple[str, ...] = ()

    @property
    def version_matches(self) -> bool:
        return self.installed_version == self.supported_version

    @property
    def ok(self) -> bool:
        return self.version_matches and not self.missing

    def reason(self) -> str:
        parts: list[str] = []
        if not self.version_matches:
            installed = self.installed_version or "not installed / unknown"
            parts.append(
                f"installed ok-script {installed} does not match supported "
                f"{self.supported_version}"
            )
        if self.missing:
            parts.append("missing upstream API: " + ", ".join(self.missing))
        return "; ".join(parts)


def _attribute_missing(module, path: str) -> str | None:
    target = module
    for part in path.split("."):
        try:
            target = getattr(target, part)
        except AttributeError:
            return f"{module.__name__}.{path}"
        except Exception as exc:  # upstream descriptors may fail at import time
            return f"{module.__name__}.{path} ({type(exc).__name__})"
        if target is None:
            return f"{module.__name__}.{path}"
    return None


def check_ui_patch(
    feature: str,
    requirements: Mapping[str, Sequence[str]],
    *,
    version: str | None = None,
) -> UiPatchCheck:
    """Check the runtime version and required attributes without mutating UI."""
    installed = installed_ok_script_version() if version is None else version
    if installed != SUPPORTED_OK_SCRIPT_VERSION:
        # Do not import upstream modules when the version already mismatches:
        # imports may execute Qt-dependent code or fail for unrelated reasons.
        return UiPatchCheck(feature, SUPPORTED_OK_SCRIPT_VERSION, installed)

    missing: list[str] = []
    for module_name, attributes in requirements.items():
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:
            missing.append(f"{module_name} ({type(exc).__name__}: {exc})")
            continue
        for attribute in attributes:
            problem = _attribute_missing(module, attribute)
            if problem is not None:
                missing.append(problem)
    return UiPatchCheck(
        feature,
        SUPPORTED_OK_SCRIPT_VERSION,
        installed,
        tuple(missing),
    )


def guard_ui_patch(
    feature: str,
    requirements: Mapping[str, Sequence[str]],
) -> bool:
    """Return whether an upstream UI patch is safe to install, logging failures."""
    result = check_ui_patch(feature, requirements)
    if not result.ok:
        logger.error(
            f"Skipped {feature} because {result.reason()}. "
            "Keeping the stock ok-script UI."
        )
        return False
    return True
