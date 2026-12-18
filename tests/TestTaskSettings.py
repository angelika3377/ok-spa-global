"""Tests for the compact task-oriented settings shown under Run -> Tasks."""
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestTaskSettingsPanel(unittest.TestCase):
    def test_every_public_default_setting_is_represented(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        import importlib
        from unittest.mock import Mock
        from PySide6.QtWidgets import QApplication
        from src.task_settings_panel import TASK_SETTINGS

        app = QApplication.instance() or QApplication([])
        for name, schema in TASK_SETTINGS.items():
            task_class = getattr(importlib.import_module('src.tasks.' + name), name)
            task = task_class(Mock(), None)
            public_keys = {key for key in task.default_config if not key.startswith('_')}
            panel_keys = {field['key'] for field in schema['fields']}
            self.assertEqual(panel_keys, public_keys, name)

        from src.daily_training_panel import DailyTrainingOptions
        from src.tasks.AutoTrainingTask import AutoTrainingTask

        training = AutoTrainingTask(Mock(), None)
        public_keys = {key for key in training.default_config if not key.startswith('_')}
        options = DailyTrainingOptions(training.default_config)
        visible_keys = {
            'Training Dungeon Category', 'Training Mode', 'Training Runs',
            'Training Claim Multiplier', 'Training Combat Timeout (s)',
        }
        # One key per dungeon category stores the selected dungeon when that
        # category is chosen; DailyTrainingOptions edits exactly these keys.
        from src import training_options
        self.assertEqual(
            public_keys,
            visible_keys | set(training_options.SUPPORTED_CATEGORIES),
        )
        self.assertEqual(options.category_combo.count(), len(training_options.TRAINING_DUNGEON_CATEGORIES))

    def test_builtin_tasks_use_compact_settings_from_run_tasks(self):
        script = textwrap.dedent(
            r"""
            import os
            from types import SimpleNamespace
            from PySide6.QtCore import QCoreApplication, Qt
            from PySide6.QtWidgets import QApplication

            os.environ['QT_QPA_PLATFORM'] = 'offscreen'
            app = QApplication.instance() or QApplication([])
            from ok import og
            from ok.ui.qt.common.config import Language, cfg
            from ok.ui.qt.tasks import tasks_page
            from src.task_ui_i18n import _uses_simplified_chinese
            from src.task_settings_panel import (
                TASK_SETTINGS, CompactTaskSettings, TrainingTaskSettings,
                TRAINING_SUMMARY_ZH, TRAINING_SUMMARY_EN, create_task_settings_panel,
            )
            from src import training_options

            cfg.language = Language.CHINESE_SIMPLIFIED
            QCoreApplication.translate = staticmethod(lambda context, text, *args: text)
            og.app = SimpleNamespace(tr=lambda text: text)
            og.executor = SimpleNamespace(
                waiting_for_task=lambda task: None,
                global_config=SimpleNamespace(get_all_visible_configs=lambda: []),
            )
            import src.ui_polish as polish
            polish.install_ui_polish()
            assert tasks_page.TaskDetail is polish._task_detail_class()[0]

            class Config(dict):
                def __init__(self, values):
                    super().__init__(values)
                    self.defaults = dict(values)

                def has_user_config(self):
                    return True

                def get_default(self, key):
                    return self.defaults[key]

                def reset_to_default(self):
                    self.clear()
                    self.update(self.defaults)

            def make_task(name, defaults=None):
                Task = type(name, (), {})
                task = Task()
                values = defaults or {}
                task.name = name
                task.description = 'Long raw technical description that should not replace the task summary.'
                task.default_config = dict(values)
                task.config = Config(values)
                task.config_type = {}
                task.config_description = {}
                task.enabled = False
                task.running = False
                task.paused = False
                task.info = {}
                task.is_custom = False
                task.show_create_shortcut = False
                task.validate_config = lambda key, value: None
                return task

            def defaults_for(schema):
                result = {}
                for spec in schema['fields']:
                    key, kind = spec['key'], spec['kind']
                    if kind == 'bool':
                        result[key] = True
                    elif kind == 'enum':
                        result[key] = spec['options'][0][0]
                    elif kind == 'text':
                        result[key] = 'shift'
                    else:
                        value = (spec['minimum'] + spec['maximum']) / 2
                        result[key] = int(value) if kind == 'int' else value
                result.update({'Left': .1, 'Top': .1, 'Right': .9, 'Bottom': .9})
                return result

            # All nine direct Run -> Tasks built-ins use the compact task panel,
            # not the generic technical ConfigForm.
            assert set(TASK_SETTINGS) == {
                'AutoBattleTask', 'AutoCardGameTask', 'AutoCoffeeTask',
                'AutoCollectCluesTask', 'AutoDodgeTask', 'AutoEstateTask',
                'AutoLoginTask', 'AutoResolveTask', 'AutoSkipStoryTask',
            }
            for name, schema in TASK_SETTINGS.items():
                assert schema['summary_zh'] and schema['summary_en']
                for spec in schema['fields']:
                    assert spec['zh'] and spec['en'] != spec['key'], (name, spec['key'])
                    assert bool(spec['tip_zh']) == bool(spec['tip_en']), (name, spec['key'])
                task = make_task(name, defaults_for(schema))
                panel = create_task_settings_panel(task)
                assert type(panel) is CompactTaskSettings, name
                # The kit QSS only makes a scroll-area widget named
                # scrollContents transparent instead of the dark default fill.
                assert panel.objectName() == 'scrollContents', name
                assert panel.summary == schema['summary_zh']
                assert list(panel.controls) == [spec['key'] for spec in schema['fields']]
                for spec in schema['fields']:
                    key, widget = spec['key'], panel.controls[spec['key']]
                    original = task.config[key]
                    changes = []
                    record_change = lambda: changes.append(True)
                    panel.value_changed.connect(record_change)
                    if spec['kind'] == 'bool':
                        widget.setChecked(not original)
                        expected = not original
                    elif spec['kind'] == 'enum':
                        widget.setCurrentIndex((widget.currentIndex() + 1) % widget.count())
                        expected = widget.currentData()
                    elif spec['kind'] == 'text':
                        widget.setText('ctrl')
                        widget.editingFinished.emit()
                        expected = 'ctrl'
                    else:
                        expected = spec['minimum'] if original != spec['minimum'] else spec['minimum'] + spec['step']
                        widget.setValue(expected)
                    assert task.config[key] == expected, (name, key, task.config[key], expected)
                    assert changes, (
                        name, key, 'editing must notify the reset button',
                        original, task.config[key], expected, widget.value(),
                    )
                    panel.value_changed.disconnect()
                    panel.update_config()
                    task.config.reset_to_default()

            # Editing refreshes the Reset button; confirming restores both the
            # config and every compact control. Cancelling keeps the edit.
            battle = make_task('AutoBattleTask', defaults_for(TASK_SETTINGS['AutoBattleTask']))
            detail = tasks_page.TaskDetail()
            detail.show_task(battle, False)
            panel = detail.task_settings
            assert type(panel) is CompactTaskSettings
            assert panel.parent() is detail.form_scroll.viewport()
            assert panel.objectName() == 'scrollContents'
            assert detail.form is None
            assert detail.description_label.text() == TASK_SETTINGS['AutoBattleTask']['summary_zh']
            assert not detail.description_label.isHidden()
            assert detail.reset_button.isHidden()
            lock = panel.controls['Auto Lock']
            lock.setChecked(False)
            assert battle.config['Auto Lock'] is False
            assert not detail.reset_button.isHidden(), 'compact edits must expose Reset'
            old_confirm = polish._confirm_dialog
            polish._confirm_dialog = lambda *args: False
            detail.reset_config()
            assert battle.config['Auto Lock'] is False
            polish._confirm_dialog = lambda *args: True
            try:
                detail.reset_config()
            finally:
                polish._confirm_dialog = old_confirm
            assert battle.config['Auto Lock'] is True
            assert panel.controls['Auto Lock'].isChecked()
            assert detail.reset_button.isHidden()

            # Invalid keyboard names are rejected through the task itself.
            dodge = make_task('AutoDodgeTask', defaults_for(TASK_SETTINGS['AutoDodgeTask']))
            dodge.validate_config = lambda key, value: 'Unsupported key' if value == 'bad' else None
            dodge_panel = create_task_settings_panel(dodge)
            key_edit = dodge_panel.controls['Dodge Key']
            key_edit.setText('bad')
            key_edit.editingFinished.emit()
            assert dodge.config['Dodge Key'] == 'shift'
            assert key_edit.text() == 'shift'
            key_edit.setText('ctrl')
            key_edit.editingFinished.emit()
            assert dodge.config['Dodge Key'] == 'ctrl'

            # Clearing the selected task must not keep a deleted old panel alive;
            # reopening and falling back to a custom task both keep working.
            detail.show_task(None, False)
            assert detail.task_settings is None and detail.form is None
            detail.show_task(battle, False)
            assert type(detail.task_settings) is CompactTaskSettings
            custom = make_task('DemoTask', {'count': 1})
            detail.show_task(custom, False)
            assert detail.task_settings is None and detail.form is not None

            # AutoTrainingTask uses the exact same training control as Daily
            # Tasks, enabled for editing here and reloadable after Reset.
            category = training_options.TRAINING_DUNGEON_CATEGORIES[1]
            assert category in training_options.SUPPORTED_CATEGORIES
            dungeon = training_options.dungeons_in(category)[0]
            train_defaults = {
                training_options.TRAINING_DUNGEON_CATEGORY: category,
                category: dungeon,
                'Training Mode': 'Fixed Number of Runs',
                'Training Runs': 4,
                'Training Claim Multiplier': '2x',
                'Training Combat Timeout (s)': 300.0,
            }
            training = make_task('AutoTrainingTask', train_defaults)
            detail.show_task(training, False)
            settings = detail.task_settings
            assert type(settings) is TrainingTaskSettings
            assert settings.parent() is detail.form_scroll.viewport()
            assert settings.objectName() == 'scrollContents'
            assert detail.form is None
            assert detail.description_label.text() == TRAINING_SUMMARY_ZH
            options = settings.options
            assert options.runs_input.isEnabled() and options.mode_combo.isEnabled()
            assert options.category_combo.currentText() == category
            assert options.dungeon_combo.currentText() == dungeon
            assert options.mode_combo.currentData() == 'Fixed Number of Runs'
            assert options.runs_input.value() == 4
            assert options.multiplier_combo.currentData() == '2x'
            changes = []
            record_change = lambda: changes.append(True)
            settings.value_changed.connect(record_change)
            options.runs_input.setValue(7)
            assert training.config['Training Runs'] == 7 and changes
            assert detail.reset_button.isVisible() or not detail.reset_button.isHidden()
            training.config.reset_to_default()
            settings.update_config()
            assert options.runs_input.value() == 4
            settings.value_changed.disconnect()

            # English UI gets English labels, summaries and prompts rather than
            # config keys or Chinese descriptions.
            cfg.language = Language.ENGLISH
            english = create_task_settings_panel(
                make_task('AutoCoffeeTask', defaults_for(TASK_SETTINGS['AutoCoffeeTask']))
            )
            assert english.summary == TASK_SETTINGS['AutoCoffeeTask']['summary_en']
            assert english.note_label.text() == TASK_SETTINGS['AutoCoffeeTask']['note_en']
            assert english.controls['Mode'].itemText(0) == 'Daily'
            assert english.controls['Mode'].accessibleName() == 'Shop mode'
            training_panel = create_task_settings_panel(training)
            assert training_panel.summary == TRAINING_SUMMARY_EN
            assert training_panel.options.mode_combo.itemText(0) == 'Until stamina runs out'
            print('TASK_SETTINGS_OK')
            """
        )
        env = os.environ.copy()
        env['QT_QPA_PLATFORM'] = 'offscreen'
        env['PYTHONIOENCODING'] = 'utf-8'
        result = subprocess.run(
            [sys.executable, '-c', script],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=90,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + '\n' + result.stderr)
        self.assertIn('TASK_SETTINGS_OK', result.stdout)


if __name__ == '__main__':
    unittest.main()
