"""Compatibility debug launcher for the desktop UI."""

import warnings

from ok import OK
from src.config import config
from src.shortcut_policy import disable_auto_shortcuts
from src.startup_policy import disable_auto_start_game
from src.task_ui_i18n import install_task_ui_i18n
from src.template_groups_ui import install_template_groups
from src.ui_polish import install_ui_polish


if __name__ == "__main__":
    warnings.warn(
        'ok-script 3 removed the web frontend; launching the desktop UI. Use main_debug.py instead.',
        FutureWarning,
    )
    config['debug'] = True
    app = OK(config)
    disable_auto_shortcuts(app)
    disable_auto_start_game(app)
    install_task_ui_i18n()
    install_template_groups()
    install_ui_polish()
    app.start()
