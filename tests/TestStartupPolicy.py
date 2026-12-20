import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ok.child_session import host
from ok.util.config import Config

from src.startup_policy import (
    CHILD_SESSION_AUTOSTART_KEY,
    CHILD_SESSION_MIGRATION_KEY,
    CHILD_SESSION_POLICY_CONFIG,
    GAME_AUTOSTART_KEY,
    disable_auto_start_game,
    prefer_manual_child_session_start,
)


class TestStartupPolicy(unittest.TestCase):
    def test_app_open_never_auto_starts_game(self):
        with tempfile.TemporaryDirectory() as folder:
            options = Config('Basic Options', {GAME_AUTOSTART_KEY: True}, folder=folder)
            app = SimpleNamespace(
                global_config=SimpleNamespace(get_config=lambda option: options)
            )

            disable_auto_start_game(app)

            self.assertFalse(options[GAME_AUTOSTART_KEY])
            saved = json.loads((Path(folder) / 'Basic Options.json').read_text(encoding='utf-8'))
            self.assertFalse(saved[GAME_AUTOSTART_KEY])


class TestChildSessionStartupPolicy(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        original_folder = Config.config_folder
        self.addCleanup(setattr, Config, 'config_folder', original_folder)
        Config.config_folder = self._temp.name
        self.addCleanup(self._reset_host_settings)
        self._reset_host_settings()

    @staticmethod
    def _reset_host_settings():
        # The framework caches its Config object; dropping it simulates an app restart.
        host._settings = None

    def _folder(self) -> Path:
        return Path(self._temp.name)

    def _save_child_session(self, **values):
        settings = host.settings()
        settings.update(values)
        settings.save_file()
        self._reset_host_settings()

    def _saved_child_session(self) -> dict:
        return json.loads((self._folder() / 'child_session.json').read_text(encoding='utf-8'))

    def _saved_policy(self) -> dict:
        return json.loads((self._folder() / f'{CHILD_SESSION_POLICY_CONFIG}.json').read_text(encoding='utf-8'))

    def test_first_start_turns_off_saved_child_session_auto_start(self):
        self._save_child_session(**{CHILD_SESSION_AUTOSTART_KEY: True})

        changed = prefer_manual_child_session_start()

        self.assertTrue(changed)
        self.assertFalse(host.settings()[CHILD_SESSION_AUTOSTART_KEY])
        self.assertFalse(self._saved_child_session()[CHILD_SESSION_AUTOSTART_KEY])
        self.assertTrue(self._saved_policy()[CHILD_SESSION_MIGRATION_KEY])

    def test_fresh_install_defaults_to_manual_child_session_start(self):
        self.assertFalse((self._folder() / 'child_session.json').exists())

        changed = prefer_manual_child_session_start()

        self.assertTrue(changed)
        self.assertFalse(host.settings()[CHILD_SESSION_AUTOSTART_KEY])
        self.assertFalse(self._saved_child_session()[CHILD_SESSION_AUTOSTART_KEY])
        self._reset_host_settings()
        self.assertFalse(prefer_manual_child_session_start())
        self.assertFalse(self._saved_child_session()[CHILD_SESSION_AUTOSTART_KEY])

    def test_already_manual_child_session_stays_unchanged(self):
        self._save_child_session(**{CHILD_SESSION_AUTOSTART_KEY: False})

        changed = prefer_manual_child_session_start()

        self.assertFalse(changed)
        self.assertFalse(self._saved_child_session()[CHILD_SESSION_AUTOSTART_KEY])
        self.assertTrue(self._saved_policy()[CHILD_SESSION_MIGRATION_KEY])

    def test_explicit_restart_opt_in_is_respected(self):
        prefer_manual_child_session_start()
        self._save_child_session(**{CHILD_SESSION_AUTOSTART_KEY: True})

        changed = prefer_manual_child_session_start()

        self.assertFalse(changed)
        self.assertTrue(host.settings()[CHILD_SESSION_AUTOSTART_KEY])
        self.assertTrue(self._saved_child_session()[CHILD_SESSION_AUTOSTART_KEY])


if __name__ == '__main__':
    unittest.main()
