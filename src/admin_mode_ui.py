"""Title-bar indicator for Windows administrator mode and one-click relaunch.

Input injection, screen capture and window focus work most reliably when
ok-spa runs with normal user privileges.  On machines configured with UAC,
some users still need to run the app elevated; the status is therefore shown
in the title bar in both states.  A non-elevated process offers an in-app
restart that asks Windows (UAC) to elevate the same command.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from typing import Callable, Sequence

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from ok import Logger
from ok.ui.qt.kit.buttons import Button
from ok.ui.qt.kit.feedback import Pill, show_toast
from ok.util.process import is_admin
from src.task_ui_i18n import uses_simplified_chinese_ui

logger = Logger.get_logger(__name__)

IS_WINDOWS = os.name == "nt"

_SW_SHOWNORMAL = 1
# ShellExecuteW reports errors as legacy SE_* values (<= 32). 5 and 1223 are
# the usual results when the user dismisses the UAC prompt.
_CANCEL_CODES = frozenset((5, 1223))

_COPY = {
    "zh": {
        "admin_status": "管理员模式",
        "admin_tip": "ok-spa 当前以管理员身份运行。",
        "standard_status": "未以管理员运行",
        "standard_tip": "ok-spa 当前未以管理员身份运行。推荐点击右侧按钮以管理员身份重启。",
        "restart": "以管理员重启",
        "restart_tip": "以管理员身份重新启动 ok-spa；Windows 将显示用户账户控制确认。",
        "restarting": "正在请求…",
        "restarting_tip": "正在等待 Windows 用户账户控制授权…",
        "error_title": "无法以管理员身份重启",
        "error_code": "Windows 未能以管理员身份启动 ok-spa（错误代码 {code}）。请关闭本窗口后，右键 ok-spa 选择“以管理员身份运行”。",
        "error_generic": "无法请求管理员权限。请关闭本窗口后，右键 ok-spa 选择“以管理员身份运行”。",
    },
    "en": {
        "admin_status": "Administrator mode",
        "admin_tip": "ok-spa is running as administrator.",
        "standard_status": "Not running as administrator",
        "standard_tip": "ok-spa is running without administrator rights. Use the button to restart it as administrator.",
        "restart": "Restart as administrator",
        "restart_tip": "Restart ok-spa as administrator. Windows will ask for confirmation.",
        "restarting": "Requesting…",
        "restarting_tip": "Waiting for Windows User Account Control approval…",
        "error_title": "Administrator restart failed",
        "error_code": "Windows could not start ok-spa as administrator (error code {code}). Close this window, then right-click ok-spa and choose “Run as administrator”.",
        "error_generic": "Could not request administrator rights. Close this window, then right-click ok-spa and choose “Run as administrator”.",
    },
}


def _copy() -> dict[str, str]:
    """Return UI copy for the configured interface language."""
    return _COPY["zh" if uses_simplified_chinese_ui() else "en"]


def elevated_launch_command(
    executable: str | None = None,
    original_argv: Sequence[str] | None = None,
) -> tuple[str, str]:
    """Return the executable and quoted arguments that re-run this process.

    ``sys.orig_argv`` keeps interpreter options that are absent from
    ``sys.argv``.  This is the same command convention the pyappify updater
    uses when it relaunches a running app.
    """
    executable = str(sys.executable if executable is None else executable)
    original = list(getattr(sys, "orig_argv", ()) if original_argv is None else original_argv)
    if not original:
        original = [executable, *sys.argv]
    return executable, subprocess.list2cmdline(original[1:])


def request_elevation(executable: str, parameters: str, working_directory: str) -> int:
    """Ask Windows to launch ``executable`` elevated and return ShellExecuteW's result."""
    if not IS_WINDOWS:
        return 0
    shell_execute = ctypes.WinDLL("shell32", use_last_error=True).ShellExecuteW
    shell_execute.argtypes = [
        ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
        ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int,
    ]
    shell_execute.restype = ctypes.c_void_p
    result = shell_execute(
        None, "runas", executable, parameters or None, working_directory or None, _SW_SHOWNORMAL,
    )
    return int(result or 0)


def _launch_elevated_copy() -> int:
    executable, parameters = elevated_launch_command()
    return request_elevation(executable, parameters, os.getcwd())


def _quit_application() -> None:
    from ok import og

    og.app.quit()


class AdminModeStatus(QWidget):
    """Title-bar pill showing elevation, plus an elevate-and-restart action."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        elevated: bool | None = None,
        launcher: Callable[[], int] | None = None,
        quit_application: Callable[[], None] | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("adminModeStatus")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._copy = _copy()
        self._is_elevated = bool(is_admin() if elevated is None else elevated)
        self._launcher = launcher or _launch_elevated_copy
        self._quit_application = quit_application or _quit_application
        self._restarting = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.indicator = Pill(
            self._copy["admin_status" if self._is_elevated else "standard_status"],
            "success" if self._is_elevated else "warning",
        )
        self.indicator.setObjectName("adminModeIndicator")
        self.indicator.setToolTip(
            self._copy["admin_tip" if self._is_elevated else "standard_tip"],
        )
        self.indicator.setAccessibleName(self.indicator.text())
        self.indicator.setAccessibleDescription(self.indicator.toolTip())
        layout.addWidget(self.indicator, 0, Qt.AlignmentFlag.AlignVCenter)

        self.restart_button = Button(
            self._copy["restart"], "refresh", variant="tonal", size="small",
        )
        self.restart_button.setObjectName("restartAsAdminButton")
        self.restart_button.setToolTip(self._copy["restart_tip"])
        self.restart_button.setAccessibleName(self._copy["restart"])
        self.restart_button.setAccessibleDescription(self._copy["restart_tip"])
        self.restart_button.clicked.connect(self._request_restart)
        self.restart_button.setVisible(not self._is_elevated)
        layout.addWidget(self.restart_button, 0, Qt.AlignmentFlag.AlignVCenter)

    @property
    def is_elevated(self) -> bool:
        return self._is_elevated

    def _restore_restart_button(self) -> None:
        self.restart_button.setText(self._copy["restart"])
        self.restart_button.setToolTip(self._copy["restart_tip"])
        self.restart_button.setAccessibleName(self._copy["restart"])
        self.restart_button.setAccessibleDescription(self._copy["restart_tip"])
        self.restart_button.setEnabled(True)

    def _request_restart(self) -> None:
        if self._restarting or self._is_elevated:
            return
        self._restarting = True
        self.restart_button.setText(self._copy["restarting"])
        self.restart_button.setToolTip(self._copy["restarting_tip"])
        self.restart_button.setAccessibleName(self._copy["restarting"])
        self.restart_button.setAccessibleDescription(self._copy["restarting_tip"])
        self.restart_button.setEnabled(False)
        # Let the disabled/requesting state paint before UAC blocks this thread.
        QTimer.singleShot(0, self._launch_elevated)

    def _launch_elevated(self) -> None:
        try:
            result = int(self._launcher())
        except Exception:
            logger.exception("Could not request an elevated ok-spa process")
            self._restart_failed(None)
            return
        if result in _CANCEL_CODES:
            self._restarting = False
            self._restore_restart_button()
            return
        if result > 32:
            logger.info("Requested an elevated ok-spa process; closing this instance.")
            try:
                self._quit_application()
            except Exception:
                logger.exception("Could not close ok-spa after launching its elevated process")
                self._restart_failed(None)
            return
        self._restarting = False
        self._restore_restart_button()
        logger.error(f"ShellExecuteW(runas) failed with code {result}")
        self._restart_failed(result)

    def _restart_failed(self, code: int | None) -> None:
        self._restarting = False
        self._restore_restart_button()
        message = (
            self._copy["error_generic"] if code is None
            else self._copy["error_code"].format(code=code)
        )
        show_toast(
            self, message, self._copy["error_title"], "danger", duration=8000,
        )


def install_admin_mode(window) -> AdminModeStatus | None:
    """Install the elevation status in ``window``'s title bar, once.

    Returns ``None`` outside Windows or when the window has no kit title bar.
    """
    if not IS_WINDOWS:
        return None
    find_child = getattr(window, "findChild", None)
    if find_child is None:
        return None
    existing = find_child(AdminModeStatus, "adminModeStatus")
    if existing is not None:
        return existing
    title_bar = getattr(window, "title_bar", None)
    content = getattr(title_bar, "content", None)
    if content is None:
        return None
    status = AdminModeStatus(title_bar)
    content.addWidget(status, 0, Qt.AlignmentFlag.AlignVCenter)
    return status
