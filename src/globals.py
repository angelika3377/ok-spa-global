from PySide6.QtCore import QObject, QTimer

from ok import Logger

logger = Logger.get_logger(__name__)


class Globals(QObject):

    def __init__(self, exit_event):
        super().__init__()
        from ok import og
        from src.game_focus import install_task_focus
        from src.quick_launch import install_game_launch
        from src.resolution import install_resolution_check

        install_game_launch(og.app.start_controller)
        install_resolution_check(og.app.start_controller)
        install_task_focus(og.app.start_controller)

    def on_show_main_window(self, window):
        from src.admin_mode_ui import install_admin_mode
        from src.app_icon import apply_icon
        from src.run_controls import StopHotkey
        from src.run_state_notify import install_run_toggle_notifications

        apply_icon(window)
        install_admin_mode(window)
        install_run_toggle_notifications(window)
        if not hasattr(self, 'connection_timer'):
            from ok import og
            from src.connection import ConnectionMonitor

            self.connection = ConnectionMonitor(og.executor, og.app.start_controller)
            self.connection_timer = QTimer(self)
            self.connection_timer.timeout.connect(self.connection.tick)
            self.connection_timer.start(2000)
        if not hasattr(self, 'auto_start_timer'):
            from ok import og
            from src.auto_start import AutoStartMonitor

            self.auto_start = AutoStartMonitor(og.executor, og.app.start_controller)
            self.auto_start_timer = QTimer(self)
            self.auto_start_timer.timeout.connect(self.auto_start.tick)
            self.auto_start_timer.start(1000)
        if not hasattr(self, 'focus_pause_timer'):
            from ok import og
            from src.focus_pause import FocusPauseController

            if og.executor is not None:
                self.focus_pause = FocusPauseController(og.executor, og.app.start_controller)
                self.focus_pause_timer = QTimer(self)
                self.focus_pause_timer.timeout.connect(self.focus_pause.tick)
                self.focus_pause_timer.start(100)
        if not hasattr(self, 'stop_hotkey'):
            self.stop_hotkey = StopHotkey()
            if not self.stop_hotkey.install():
                logger.error('Could not register Ctrl+Alt+F8; check for a global hotkey conflict.')
        if window.tasks_page is not None:
            from ok.ui.qt.tasks.tasks_page import KIND_ALL
            from src.trigger_branches import TriggerBranches

            page = window.tasks_page
            window.trigger_branches = TriggerBranches(page)
            # The framework remembers the last filter tab, but every launch should
            # start on All so trigger-only tasks are not hidden by an old selection.
            page.state["filter"] = KIND_ALL
            page.set_filter(KIND_ALL)
