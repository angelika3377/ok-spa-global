"""Compatibility launcher for the desktop UI; ok-script 3 removed the web UI."""

import warnings

from ok import OK
from src.compat.ok_script import install as install_ok_compat
from src.config import config


if __name__ == '__main__':
    warnings.warn(
        'ok-script 3 removed the web frontend; launching the desktop UI. Use main.py instead.',
        FutureWarning,
    )
    install_ok_compat()
    app = OK(config)
    install_ok_compat(app, mode='minimal')
    app.start()
