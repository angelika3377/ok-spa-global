"""Project startup policy for ok-spa.

Opening the app must only restore its own window. Starting the game, the
child-session game instance and switching focus belong to explicit user
actions, so ignore the framework's automatic game launch when the project has
no task argument and make ok-script's child session opt-in.
"""

from ok.util.GlobalConfig import basic_options
from ok.util.config import Config


GAME_AUTOSTART_KEY = 'Auto Start Game When App Starts'

CHILD_SESSION_POLICY_CONFIG = 'child_session_policy'
CHILD_SESSION_MIGRATION_KEY = 'manual_start_applied'
CHILD_SESSION_AUTOSTART_KEY = 'auto_connect'


def disable_auto_start_game(app) -> None:
    """Persist the opt-out so an old config cannot auto-launch the game."""
    options = app.global_config.get_config(basic_options)
    options[GAME_AUTOSTART_KEY] = False


def prefer_manual_child_session_start() -> bool:
    """Make ok-script's child session opt-in, once.

    ok-script connects to the child session when the app launches if its saved
    ``auto_connect`` is on, and that is the shipped default. Turn it off on the
    first ok-spa start with this policy so existing installs stop signing in to
    the child desktop automatically. After that the framework's own "Start with
    ok-script" switch is authoritative: turning it back on is an explicit
    choice and is respected on later starts.

    Returns True when the saved ok-script preference was changed.
    """
    from ok.child_session import host

    policy = Config(CHILD_SESSION_POLICY_CONFIG, {CHILD_SESSION_MIGRATION_KEY: False})
    if policy.get(CHILD_SESSION_MIGRATION_KEY):
        return False
    settings = host.settings()
    changed = False
    if settings.get(CHILD_SESSION_AUTOSTART_KEY, True):
        settings[CHILD_SESSION_AUTOSTART_KEY] = False
        changed = True
    policy[CHILD_SESSION_MIGRATION_KEY] = True
    return changed
