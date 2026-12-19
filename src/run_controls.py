"""Keep ok-script's configurable start/pause key and add a separate stop key."""

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication

from src.run_coordinator import stop_executor


def stop_tasks(executor, controller):
    """Explicit stop hotkey action; delegates to the run coordinator."""
    if executor is None:
        return False
    coordinator = getattr(executor, "_run_coordinator", None)
    if coordinator is not None and getattr(coordinator, "executor", None) is executor:
        return coordinator.stop(controller)
    # Executors not yet attached to a coordinator (unit tests, early startup):
    # keep the same ownership rules and stop sequence.
    focus_controller = getattr(executor, "_focus_pause_controller", None)
    if focus_controller is not None:
        focus_controller.cancel_auto_resume()
    return stop_executor(executor, controller)


class StopHotkey(QAbstractNativeEventFilter):
    HOTKEY_ID = 0x5341
    WM_HOTKEY = 0x0312
    MODIFIERS = 0x4000 | 0x0002 | 0x0001  # MOD_NOREPEAT | MOD_CONTROL | MOD_ALT
    VK_F8 = 0x77

    def install(self):
        app = QCoreApplication.instance()
        if not ctypes.windll.user32.RegisterHotKey(None, self.HOTKEY_ID, self.MODIFIERS, self.VK_F8):
            return False
        app.installNativeEventFilter(self)
        app.aboutToQuit.connect(self.release)
        return True

    def release(self):
        QCoreApplication.instance().removeNativeEventFilter(self)
        ctypes.windll.user32.UnregisterHotKey(None, self.HOTKEY_ID)

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == self.WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                from ok import og
                stop_tasks(og.executor, og.app.start_controller)
                return True, 0
        return False, 0
