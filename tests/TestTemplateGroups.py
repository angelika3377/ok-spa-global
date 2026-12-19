import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.template_groups import (
    GROUPS_FILE,
    MAX_GROUP_NAME_LENGTH,
    TemplateGroupBook,
    TemplateGroupError,
    groups_path_for_coco,
    validate_group_name,
)


class TestTemplateGroups(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.folder = Path(self._temp.name)
        self.coco = self.folder / 'coco_annotations.json'
        self.path = self.folder / GROUPS_FILE
        self.book = TemplateGroupBook.for_coco(self.coco)

    def test_missing_sidecar_starts_empty_and_does_not_touch_coco(self):
        self.coco.write_text('{"images": [{"file_name": "1.png"}]}', encoding='utf-8')
        self.assertEqual(self.book.groups(), [])
        self.assertIsNone(self.book.group_of('1.png'))
        self.assertFalse(self.path.exists())
        self.assertEqual(self.coco.read_text(encoding='utf-8'), '{"images": [{"file_name": "1.png"}]}')

    def test_create_group_trims_name_and_persists_json(self):
        name = self.book.create_group('  16:9 战斗  ')
        self.assertEqual(name, '16:9 战斗')
        self.assertEqual(self.book.groups(), ['16:9 战斗'])
        saved = json.loads(self.path.read_text(encoding='utf-8'))
        self.assertEqual(saved, {'version': 1, 'groups': {'16:9 战斗': []}})
        reloaded = TemplateGroupBook.for_coco(self.coco)
        self.assertEqual(reloaded.groups(), ['16:9 战斗'])

    def test_rejects_invalid_and_case_insensitive_duplicate_names(self):
        self.book.create_group('Combat')
        for invalid in ('', '   ', 'a' * (MAX_GROUP_NAME_LENGTH + 1), 'bad\nname', 'bad\x00name'):
            with self.subTest(invalid=invalid), self.assertRaises(TemplateGroupError):
                validate_group_name(invalid)
        for duplicate in ('combat', ' Combat ', 'COMBAT'):
            with self.subTest(duplicate=duplicate), self.assertRaises(TemplateGroupError):
                self.book.create_group(duplicate)
        self.book.create_group('a' * MAX_GROUP_NAME_LENGTH)
        self.assertEqual(len(self.book.groups()), 2)

    def test_assign_moves_instead_of_duplicating_and_tracks_basenames(self):
        self.book.create_group('A')
        self.book.create_group('B')
        self.book.assign(r'C:\captures\1.png', 'A')
        self.book.assign('2.PNG', 'A')
        self.assertEqual(self.book.members('A'), ['1.png', '2.PNG'])
        self.book.assign('C:\\elsewhere\\1.PNG', 'B')
        self.assertEqual(self.book.members('A'), ['2.PNG'])
        self.assertEqual(self.book.members('B'), ['1.PNG'])
        self.assertEqual(self.book.group_of('1.png'), 'B')
        self.book.assign('2.png', None)
        self.assertIsNone(self.book.group_of('2.PNG'))
        self.assertNotIn('2.PNG', self.book.members('A'))
        with self.assertRaises(TemplateGroupError):
            self.book.assign('3.png', 'missing')
        self.assertEqual(TemplateGroupBook.for_coco(self.coco).members('B'), ['1.PNG'])

    def _assert_image_index(self, book=None):
        book = self.book if book is None else book
        expected = {}
        for name in book.groups():
            for image in book.members(name):
                expected[image.casefold()] = name
        self.assertEqual(book._by_image, expected)
        for key, name in expected.items():
            self.assertEqual(book.group_of(key), name)

    def test_group_of_uses_reverse_index_instead_of_scanning_every_group(self):
        self.book.create_group('A')
        self.book.assign('1.png', 'A')

        class NoScan(dict):
            def __iter__(self):
                raise AssertionError('group_of scanned the group mapping')

            def items(self):
                raise AssertionError('group_of scanned the group mapping')

            def values(self):
                raise AssertionError('group_of scanned the group mapping')

        self.book._groups = NoScan(self.book._groups)
        self.assertEqual(self.book.group_of(r'C:\captures\1.PNG'), 'A')
        self.assertIsNone(self.book.group_of('2.png'))

    def test_reverse_index_stays_in_sync_across_mutations_and_reload(self):
        self.book.create_group('A')
        self.book.create_group('B')
        for index in range(120):
            self.book.assign(f'img{index}.png', 'A' if index % 2 else 'B')
        self._assert_image_index()
        self.assertEqual(self.book.group_of(r'Z:\captures\IMG119.PNG'), 'A')

        self.book.assign('IMG118.PNG', 'A')
        self.assertEqual(self.book.group_of('img118.png'), 'A')
        self.assertNotIn('IMG118.PNG', self.book.members('B'))
        self._assert_image_index()

        self.book.rename_group('a', 'Renamed')
        self.assertEqual(self.book.group_of('IMG119.PNG'), 'Renamed')
        self._assert_image_index()

        self.book.prune([f'img{index}.png' for index in range(100)])
        self.assertIsNone(self.book.group_of('img119.png'))
        self._assert_image_index()

        self.book.delete_group('B')
        self.assertIsNone(self.book.group_of('img0.png'))
        self._assert_image_index()

        self.book.unassign('img1.png')
        self.assertIsNone(self.book.group_of('IMG1.PNG'))
        self._assert_image_index()
        self._assert_image_index(TemplateGroupBook.for_coco(self.coco))

    def test_load_keeps_first_group_when_sidecar_lists_an_image_twice(self):
        self.path.write_text(json.dumps({
            'version': 1,
            'groups': {
                'First': ['1.png', '2.png'],
                'Second': ['1.PNG', '3.png'],
            },
        }), encoding='utf-8')
        loaded = TemplateGroupBook.for_coco(self.coco)
        self.assertEqual(loaded.members('First'), ['1.png', '2.png'])
        self.assertEqual(loaded.members('Second'), ['3.png'])
        self.assertEqual(loaded.group_of('1.png'), 'First')
        self._assert_image_index(loaded)

    def test_rename_and_delete_keep_templates_and_other_groups(self):
        self.book.create_group('Old')
        self.book.create_group('Other')
        self.book.assign('1.png', 'Old')
        self.book.assign('2.png', 'Other')
        self.assertEqual(self.book.rename_group('old', ' New '), 'New')
        self.assertEqual(self.book.groups(), ['New', 'Other'])
        self.assertEqual(self.book.members('New'), ['1.png'])
        with self.assertRaises(TemplateGroupError):
            self.book.rename_group('New', 'other')
        self.book.delete_group('new')
        self.assertEqual(self.book.groups(), ['Other'])
        self.assertIsNone(self.book.group_of('1.png'))
        self.assertEqual(self.book.members('Other'), ['2.png'])
        reloaded = TemplateGroupBook.for_coco(self.coco)
        self.assertEqual(reloaded.groups(), ['Other'])
        self.assertEqual(reloaded.members('Other'), ['2.png'])

    def test_prune_drops_deleted_files_and_malformed_sidecar_is_ignored(self):
        self.book.create_group('Keep')
        self.book.assign('1.png', 'Keep')
        self.book.assign('GONE.png', 'Keep')
        self.book.assign(r'D:\x\2.png', 'Keep')
        self.book.prune(['1.PNG', 'unrelated.png'])
        self.assertEqual(self.book.members('Keep'), ['1.png'])
        self.assertEqual(TemplateGroupBook.for_coco(self.coco).members('Keep'), ['1.png'])
        self.path.write_text('{broken', encoding='utf-8')
        self.assertEqual(TemplateGroupBook.for_coco(self.coco).groups(), [])
        self.path.write_text('{"version": 1, "groups": {"Good": ["1.png", 4, "1.PNG"], "bad\\u0000": []}}', encoding='utf-8')
        loaded = TemplateGroupBook.for_coco(self.coco)
        self.assertEqual(loaded.groups(), ['Good'])
        self.assertEqual(loaded.members('Good'), ['1.png'])

    def test_sidecar_lives_beside_coco_and_install_patches_lazy_tab_class(self):
        self.assertEqual(groups_path_for_coco(self.coco), self.path)
        import importlib

        module = importlib.import_module('ok.ui.qt.tasks.TemplateTab')
        from src.template_groups_ui import GroupedTemplateTab, install_template_groups

        original = module.TemplateTab
        try:
            if original is GroupedTemplateTab:
                Base = GroupedTemplateTab.__bases__[0]
            else:
                Base = original
            self.assertIs(install_template_groups(), GroupedTemplateTab)
            self.assertIs(module.TemplateTab, GroupedTemplateTab)
            self.assertTrue(issubclass(GroupedTemplateTab, Base))
        finally:
            module.TemplateTab = original


class TestTemplateGroupLocalization(unittest.TestCase):
    @staticmethod
    def _tr_sources():
        source = Path(__file__).resolve().parents[1] / 'src' / 'template_groups_ui.py'
        tree = ast.parse(source.read_text(encoding='utf-8'))
        sources = set()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == 'tr'
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == 'self'
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                sources.add(node.args[0].value)
        return sources

    def test_every_qt_source_string_has_a_simplified_chinese_translation(self):
        from src.template_groups_ui import _GROUP_ERROR_TEMPLATES, _ZH_CN

        sources = self._tr_sources()
        self.assertIn('New Group', sources)
        self.assertEqual(set(), sources - set(_ZH_CN))
        self.assertEqual(set(), set(_GROUP_ERROR_TEMPLATES.values()) - set(_ZH_CN))
        for source, translated in _ZH_CN.items():
            with self.subTest(source=source):
                self.assertTrue(translated.strip())
                self.assertNotEqual(source, translated)
                self.assertEqual(source.count('{}'), translated.count('{}'))

    def test_validation_errors_carry_codes_and_details_for_translation(self):
        for value, code, params in (
            (123, 'name_not_text', ()),
            ('   ', 'empty_name', ()),
            ('a' * (MAX_GROUP_NAME_LENGTH + 1), 'name_too_long', (MAX_GROUP_NAME_LENGTH,)),
            ('bad\nname', 'control_chars', ()),
        ):
            with self.subTest(code=code), self.assertRaises(TemplateGroupError) as caught:
                validate_group_name(value)
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(caught.exception.params, params)
        with tempfile.TemporaryDirectory() as folder:
            book = TemplateGroupBook.for_coco(Path(folder) / 'coco_annotations.json')
            book.create_group('Combat')
            for call, code, params in (
                (lambda: book.create_group('combat'), 'duplicate_group', ('Combat',)),
                (lambda: book.assign('1.png', 'missing'), 'unknown_group', ('missing',)),
                (lambda: book.assign('', 'Combat'), 'empty_image_name', ()),
            ):
                with self.subTest(code=code), self.assertRaises(TemplateGroupError) as caught:
                    call()
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(caught.exception.params, params)

    def test_group_error_text_is_localized_and_keeps_english_diagnostics(self):
        from src.template_groups_ui import _group_error_text

        translate_zh = lambda source: {
            'Group name cannot exceed {} characters.': '分组名称不能超过 {} 个字符。',
            'Group already exists: {}': '分组已存在：{}',
        }.get(source, source)
        translate_en = lambda source: source
        too_long = TemplateGroupError('Group name cannot exceed 40 characters.', 'name_too_long', 40)
        duplicate = TemplateGroupError("Group already exists: Combat", 'duplicate_group', 'Combat')
        self.assertEqual(_group_error_text(translate_zh, too_long), '分组名称不能超过 40 个字符。')
        self.assertEqual(_group_error_text(translate_zh, duplicate), '分组已存在：Combat')
        self.assertEqual(_group_error_text(translate_en, too_long), str(too_long))
        self.assertEqual(_group_error_text(translate_zh, OSError('disk full')), 'disk full')

    def test_translator_only_handles_project_contexts_in_simplified_chinese(self):
        from ok.ui.qt.common.config import Language, cfg
        from src.template_groups_ui import _GroupUiTranslator

        translator = _GroupUiTranslator()
        original = cfg.language
        try:
            cfg.language = Language.CHINESE_SIMPLIFIED
            self.assertEqual(translator.translate('GroupedTemplateTab', 'Group'), '分组')
            self.assertEqual(translator.translate('_GroupNameDialog', 'Delete'), '删除')
            self.assertEqual(translator.translate('_MoveToGroupDialog', 'Move'), '移动')
            self.assertEqual(translator.translate('GroupedTemplateTab', 'No templates yet', None, -1), '暂无模板')
            self.assertIsNone(translator.translate('TemplateTab', 'Group'))
            self.assertIsNone(translator.translate('GroupedTemplateTab', 'not a project string'))
            cfg.language = Language.ENGLISH
            self.assertIsNone(translator.translate('GroupedTemplateTab', 'Group'))
            cfg.language = Language.CHINESE_TRADITIONAL
            self.assertIsNone(translator.translate('GroupedTemplateTab', 'Group'))
            cfg.language = Language.CHINESE_SIMPLIFIED
            self.assertFalse(translator.isEmpty())
        finally:
            cfg.language = original

    def test_installed_translator_localizes_self_tr_in_a_qt_application(self):
        root = Path(__file__).resolve().parents[1]
        script = '\n'.join(
            [
                'import json',
                'from PySide6.QtCore import QObject',
                'from PySide6.QtWidgets import QApplication',
                'from ok.ui.qt.common.config import Language, cfg',
                'from ok.ui.qt.util.app import install_translator',
                'from src.template_groups_ui import _ensure_ui_translator',
                'app = QApplication([])',
                'cfg.language = Language.CHINESE_SIMPLIFIED',
                '_ensure_ui_translator()',
                'install_translator(app)',
                'class GroupedTemplateTab(QObject):',
                '    pass',
                'class _GroupNameDialog(QObject):',
                '    pass',
                'class _MoveToGroupDialog(QObject):',
                '    pass',
                'class OtherTab(QObject):',
                '    pass',
                'print("ZH=" + json.dumps([GroupedTemplateTab().tr("Group"), _GroupNameDialog().tr("Delete"), _MoveToGroupDialog().tr("Move"), OtherTab().tr("Group")], ensure_ascii=False))',
                'cfg.language = Language.ENGLISH',
                'install_translator(app)',
                'print("EN=" + json.dumps([GroupedTemplateTab().tr("Group")], ensure_ascii=False))',
                'cfg.language = Language.CHINESE_SIMPLIFIED',
                'install_translator(app)',
                'print("ZH2=" + json.dumps([GroupedTemplateTab().tr("New Group")], ensure_ascii=False))',
            ]
        )
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen')
        result = subprocess.run(
            [sys.executable, '-c', script],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding='utf-8',
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertIn('ZH=' + json.dumps(['分组', '删除', '移动', 'Group'], ensure_ascii=False), lines)
        self.assertIn('EN=' + json.dumps(['Group'], ensure_ascii=False), lines)
        self.assertIn('ZH2=' + json.dumps(['新建分组'], ensure_ascii=False), lines)

    def test_template_toolbar_keeps_group_controls_on_the_header_row(self):
        script = '\n'.join(
            [
                'import tempfile',
                'from pathlib import Path',
                'from PySide6.QtWidgets import QApplication',
                'app = QApplication([])',
                'from ok.ui.qt.common.config import Language, cfg',
                'cfg.language = Language.CHINESE_SIMPLIFIED',
                'from src.template_groups_ui import GroupedTemplateTab',
                'with tempfile.TemporaryDirectory() as folder:',
                '    GroupedTemplateTab._coco_path = classmethod(lambda cls: str(Path(folder) / "coco.json"))',
                '    tab = GroupedTemplateTab({})',
                '    root = tab.layout()',
                '    toolbar = root.itemAt(0).layout()',
                '    assert sum(1 for i in range(root.count()) if root.itemAt(i).layout() is toolbar) == 1',
                '    assert toolbar.indexOf(tab._group_tools) == 1',
                '    assert toolbar.indexOf(tab.search_box) > toolbar.indexOf(tab._group_tools)',
                '    assert tab._group_tools.layout().count() == 4',
                '    menu_actions = [action for action in tab.manage_groups_menu.actions() if not action.isSeparator()]',
                '    assert [action.text() for action in menu_actions] == ["新建分组", "重命名分组", "删除分组"]',
                '    assert all(not action.icon().isNull() for action in menu_actions)',
                '    buttons = [tab.manage_groups_btn, tab.assign_group_btn, tab.delete_btn, tab.markup_btn, tab.save_btn, tab.screenshot_btn]',
                '    for button in buttons:',
                '        assert button.toolTip() and button.accessibleName()',
                '    assert tab.manage_groups_btn.text() == ""',
                '    tab.resize(1100, 700)',
                '    tab.show()',
                '    app.processEvents()',
                '    assert 128 <= tab.search_box.width() <= 260',
                '    assert tab._group_tools.width() >= tab._group_tools.sizeHint().width()',
                '    assert tab.assign_group_btn.text() == "移动所选"',
                '    assert tab.manage_groups_btn.width() == 30 and tab.manage_groups_btn.height() == 30',
                '    tab.setMinimumSize(600, 600)',
                '    tab.resize(820, 700)',
                '    for _ in range(5):',
                '        app.processEvents()',
                '    assert tab._toolbar_compact',
                '    assert all(button.text() == "" for button in buttons[2:])',
                '    assert tab.manage_groups_btn.width() == 30 and tab.manage_groups_btn.height() == 30',
                '    assert tab.assign_group_btn.text() == "移动所选" and tab.assign_group_btn.height() == 30',
                '    assert all(button.width() == 36 and button.height() == 36 for button in buttons[2:])',
                'print("TEMPLATE_TOOLBAR_OK")',
            ]
        )
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONIOENCODING='utf-8')
        result = subprocess.run(
            [sys.executable, '-c', script],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + '\n' + result.stderr)
        self.assertIn('TEMPLATE_TOOLBAR_OK', result.stdout)


if __name__ == '__main__':
    unittest.main()
