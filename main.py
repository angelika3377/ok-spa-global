import logging

import ok
import pyappify
from src.compat.ok_script import install as install_ok_compat
from src.config import config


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
    install_ok_compat()
    ok = ok.OK(config)
    # Mask saved/outgoing image copies by default; recognition still uses the
    # untouched live frames.  The facade preserves the startup order for
    # privacy, policies, MCP, update adapters and UI replacements.
    install_ok_compat(ok, rid=config.get('mirrorchyan_rid'))
    ok.start()
