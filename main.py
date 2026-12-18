import logging

import ok
import pyappify
from src.config import config
from src.dev_update_source import install_dev_update_source
from src.mcp_task_guard import install_mcp_task_guard
from src.shortcut_policy import disable_auto_shortcuts
from src.screenshot_privacy import install_screenshot_privacy
from src.startup_policy import disable_auto_start_game
from src.update_mirror import install_update_mirror, install_update_mirror_ui
from src.update_source_ui import install_update_source_ui
from src.update_versions import install_update_versions
from src.wgc_compat import install_wgc_compat


def prepare_portable_runtime():
    """Promote the bundled launcher after updating an older portable install.

    Older pyappify updaters only replace files inside data/apps/<name>/.  The
    launcher shipped by pyappify 1.0.29 is copied up to the app directory on
    the next start.  Never pass guessed hashes for launchers from other apps.
    """
    if not pyappify.is_package_install():
        return
    try:
        pyappify.install_portable_launcher()
    except (OSError, RuntimeError, ValueError) as error:
        logging.warning('Could not add the portable launcher; the CMD still works. %s', error)


if __name__ == '__main__':
    config = config
    prepare_portable_runtime()
    # Must run before OK(config) reads windows_graphics_available() to choose
    # the default capture methods.  This only widens the probe on Win10 2004+.
    install_wgc_compat()
    ok = ok.OK(config)
    # Mask saved/outgoing image copies by default; recognition still uses the
    # untouched live frames.  Install before tasks or MCP services can save.
    install_screenshot_privacy(ok)
    disable_auto_shortcuts(ok)
    disable_auto_start_game(ok)
    install_mcp_task_guard()
    install_update_mirror()
    install_update_versions()
    install_dev_update_source(config.get('mirrorchyan_rid'))
    install_update_source_ui()
    install_update_mirror_ui()
    from src.task_ui_i18n import install_task_ui_i18n
    from src.template_groups_ui import install_template_groups
    from src.ui_polish import install_ui_polish
    install_task_ui_i18n()
    install_template_groups()
    install_ui_polish()
    ok.start()
