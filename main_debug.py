import ok
from src.config import config
from src.shortcut_policy import disable_auto_shortcuts
from src.startup_policy import disable_auto_start_game

if __name__ == '__main__':
    config = config
    config['debug'] = True
    ok = ok.OK(config)
    disable_auto_shortcuts(ok)
    disable_auto_start_game(ok)
    from src.task_ui_i18n import install_task_ui_i18n
    from src.template_groups_ui import install_template_groups
    from src.ui_polish import install_ui_polish
    install_task_ui_i18n()
    install_template_groups()
    install_ui_polish()
    ok.start()
