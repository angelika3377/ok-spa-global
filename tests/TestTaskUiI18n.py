import re
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import polib
from PySide6.QtCore import QCoreApplication, QLocale

import src.task_ui_i18n as task_ui_i18n
from src.task_ui_i18n import localize_task_text
from src.tasks.AutoBattleTask import AutoBattleTask
from src.tasks.AutoCardGameTask import AutoCardGameTask
from src.tasks.AutoCoffeeTask import AutoCoffeeTask
from src.tasks.AutoCollectCluesTask import AutoCollectCluesTask
from src.tasks.AutoDailyTask import AutoDailyTask
from src.tasks.AutoDodgeTask import AutoDodgeTask
from src.tasks.AutoEstateTask import AutoEstateTask
from src.tasks.AutoFPromptTask import AutoFPromptTask
from src.tasks.AutoLoginTask import AutoLoginTask
from src.tasks.AutoRedeemCodeTask import AutoRedeemCodeTask
from src.tasks.AutoResolveTask import AutoResolveTask
from src.tasks.AutoSkillDialTask import AutoSkillDialTask
from src.tasks.AutoSkipStoryTask import AutoSkipStoryTask
from src.tasks.AutoTrainingTask import AutoTrainingTask


ROOT = Path(__file__).resolve().parent.parent
TASKS = (
    AutoBattleTask,
    AutoCardGameTask,
    AutoCoffeeTask,
    AutoCollectCluesTask,
    AutoDailyTask,
    AutoDodgeTask,
    AutoEstateTask,
    AutoFPromptTask,
    AutoLoginTask,
    AutoRedeemCodeTask,
    AutoResolveTask,
    AutoSkillDialTask,
    AutoSkipStoryTask,
    AutoTrainingTask,
)


class TestTaskUiI18n(unittest.TestCase):
    def test_simplified_chinese_locale_detection(self):
        self.assertTrue(task_ui_i18n._uses_simplified_chinese(QLocale("zh_CN")))
        self.assertTrue(task_ui_i18n._uses_simplified_chinese(QLocale("zh_SG")))
        self.assertFalse(task_ui_i18n._uses_simplified_chinese(QLocale("zh_TW")))
        self.assertFalse(task_ui_i18n._uses_simplified_chinese(QLocale("zh_HK")))
        self.assertFalse(task_ui_i18n._uses_simplified_chinese(QLocale("en_US")))
        self.assertFalse(task_ui_i18n._uses_simplified_chinese(None))

    def test_translation_memories_match_their_catalogs(self):
        for locale in ("zh_CN", "en_US"):
            with self.subTest(locale=locale):
                po = ROOT / "i18n" / locale / "LC_MESSAGES" / "ok.po"
                mo = po.with_suffix(".mo")
                catalog = polib.pofile(str(po))
                self.assertEqual(mo.read_bytes(), catalog.to_binary())
                self.assertTrue(all(entry.msgstr for entry in catalog))

    def test_every_task_exposes_translated_metadata_labels_and_help(self):
        for task_class in TASKS:
            with self.subTest(task=task_class.__name__):
                task = task_class(Mock(), None)
                visible = [task.name, task.description]
                visible.extend(
                    key for key in task.default_config if not key.startswith("_")
                )
                visible.extend(task.config_description.values())
                for type_info in task.config_type.values():
                    visible.extend(type_info.get("options", ()))
                for source in visible:
                    with self.subTest(source=source):
                        translated = localize_task_text(source)
                        # Dungeon option values are Simplified Chinese game names
                        # because the live UI is Simplified Chinese. Their
                        # correct Chinese display text is intentionally
                        # unchanged; sentinel ASCII/translated labels still have
                        # to differ, and every visible string must be Chinese.
                        if not all("\u4e00" <= char <= "\u9fff" for char in source):
                            self.assertNotEqual(translated, source)
                        self.assertRegex(translated, r"[\u4e00-\u9fff]")

    def test_static_labels_and_dynamic_notifications(self):
        cases = {
            "Task Result": "任务结果",
            "Warning": "警告",
            "Error": "错误",
            "Log": "日志",
            "Waiting for Combat HUD": "等待战斗界面",
            "Resolve prompt icon detected; right-clicked to counter.":
                "检测到化解提示图标，已右键化解。",
            "Card Game run finished (all_cleared).": "红藤卡牌运行结束（全部通关）。",
            "Card Game stopped after an unexpected RuntimeError; check the game screen before retrying.":
                "红藤卡牌因意外错误 RuntimeError 停止；请检查游戏画面后重试。",
            "Coffee Workshop stopped after ValueError; check the game screen before retrying.":
                "咖啡工坊因意外错误 ValueError 停止；请检查游戏画面后重试。",
            "Dodge prompt icon detected; pressed shift to dodge.":
                "检测到闪避提示图标，已按下 shift 闪避。",
            "Clue at (960, 540) detected (confidence 0.91); clicked it to collect the clue.":
                "在 (960, 540) 检测到线索（置信度 0.91），已点击收集。",
            "Login screen detected (confidence 0.91); clicked the screen to enter the game.":
                "检测到登录界面（置信度 0.91），已点击屏幕进入游戏。",
            "Story dialogue subtitle detected (confidence 0.87); sent Space to advance the dialogue.":
                "检测到剧情对话字幕（置信度 0.87），已发送空格键推进对话。",
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(localize_task_text(source), expected)

    def test_estate_report_lines_are_translated_without_changing_values(self):
        source = (
            "Daily Automation · completed\n"
            "City Estate: verified.\n"
            "City Estate · foreground game window\n"
            "Read-only preview: ordinary income is claimable; ordinary income 1,000 / 2,000 "
            "(100 / 200/min), balance 5,000 / 6,000. Nothing was submitted.\n"
            "Ordinary income 1,000 / 2,000 cleared; balance 5,000 / 6,000 -> "
            "6,000 / 8,000, matching the preview; cooldown 05:30.\n"
            "Returned to the main screen."
        )
        expected_lines = (
            "一键日常 · 已完成",
            "城市地产：已核验。",
            "城市地产 · 前台游戏窗口",
            "只读预览：可领取普通收益；普通收益 1,000 / 2,000（100 / 200/分钟），"
            "余额 5,000 / 6,000。未提交领取。",
            "普通收益 1,000 / 2,000 已到账；余额 5,000 / 6,000 → 6,000 / 8,000，"
            "与预览一致；冷却 05:30。",
            "已返回主界面。",
        )
        self.assertEqual(localize_task_text(source).splitlines(), list(expected_lines))
        self.assertEqual(localize_task_text("Unknown technical text"), "Unknown technical text")
        self.assertEqual(localize_task_text(source + "\n"), localize_task_text(source) + "\n")

    def test_daily_step_results_line_names_every_step_and_keeps_its_state(self):
        source = (
            "Step results: City Estate income=completed; Roam rewards=failed; "
            "Truthfinder's Warrant rewards=completed; Phase Plan rewards=blocked; "
            "Opening sign-in=skipped; Mail claim-all=stopped; Auto Training=partial."
        )
        self.assertEqual(
            localize_task_text(source),
            "步骤结果：城市地产收益=已完成；城中漫游奖励=失败；"
            "侦探行令 · 纪事与行录=已完成；阶段计划奖励=已阻止；"
            "开幕签到=已跳过；邮件一键领取=已停止；自动历练=部分完成。",
        )
        # Unknown titles or states are passed through unchanged.
        self.assertEqual(
            localize_task_text("Step results: New step=mystery; Roam rewards=mystery."),
            "步骤结果：New step=mystery；城中漫游奖励=mystery。",
        )

    def test_real_task_validation_returns_chinese_only_at_display_boundary(self):
        cases = (
            (AutoBattleTask, "Combat HUD Threshold", True,
             "战斗界面阈值必须是 0.30 到 0.99 之间的数字。"),
            (AutoBattleTask, "Lock Button", "bad",
             "锁定按键必须是鼠标左键、中键或右键。"),
            (AutoDodgeTask, "Left", 0.8, "左边界必须小于右边界。"),
            (AutoDodgeTask, "Press Cooldown (s)", -1,
             "触发冷却必须在 0 到 10 秒之间。"),
            (AutoDodgeTask, "Dodge Key", "not a supported key",
             "闪避按键必须是单个字符或受支持的按键名（例如 shift）。"),
            (AutoSkipStoryTask, "Skip Story", 1, "跳过剧情必须是 true 或 false。"),
            (AutoEstateTask, "Step Timeout (s)", 1,
             "每步超时（秒）必须在 2 到 120 秒之间。"),
            (AutoCoffeeTask, "Mode", "Turbo", "模式必须是日常、速刷或峰值。"),
            (AutoCardGameTask, "Claim Rewards", 1, "领取奖励必须是 true 或 false。"),
            (AutoRedeemCodeTask, "Fetch Online Codes", 1,
             "联网获取兑换码必须是 true 或 false。"),
            (AutoRedeemCodeTask, "Custom Codes", 123, "补充兑换码必须是一行文本。"),
            (AutoRedeemCodeTask, "Custom Codes", "bad-code",
             "补充兑换码包含不支持的条目（bad-code）。每个兑换码必须为 4–32 位大写字母或数字。"),
        )
        with patch.object(task_ui_i18n, "uses_simplified_chinese_ui", return_value=True):
            for task_class, key, value, expected in cases:
                with self.subTest(task=task_class.__name__, key=key):
                    task = task_class(Mock(), None)
                    valid, message = task.validate(key, value)
                    self.assertFalse(valid)
                    self.assertEqual(message, expected)
                    self.assertRegex(task.validate_config(key, value), r"[A-Za-z]")
        with patch.object(task_ui_i18n, "uses_simplified_chinese_ui", return_value=False):
            task = AutoBattleTask(Mock(), None)
            self.assertEqual(
                task.validate("Combat HUD Threshold", True),
                (False, "Combat HUD Threshold must be a number between 0.30 and 0.99."),
            )

    def test_installed_qt_translator_localizes_app_context_only(self):
        self.assertIsNotNone(QCoreApplication.instance() or QCoreApplication([]))
        translator = task_ui_i18n.install_task_ui_i18n()
        self.assertIs(task_ui_i18n.install_task_ui_i18n(), translator)
        with patch.object(task_ui_i18n, "uses_simplified_chinese_ui", return_value=True):
            self.assertEqual(QCoreApplication.translate("app", "Task Result"), "任务结果")
            self.assertEqual(QCoreApplication.translate("app", "Waiting for Combat HUD"), "等待战斗界面")
            self.assertEqual(QCoreApplication.translate("app", "left"), "左键")
            self.assertEqual(QCoreApplication.translate("app", "Daily"), "日常")
            self.assertEqual(
                QCoreApplication.translate("app", "Daily Automation · completed"),
                "一键日常 · 已完成",
            )
            self.assertEqual(
                QCoreApplication.translate("not_app", "Task Result"), "Task Result"
            )
        with patch.object(task_ui_i18n, "uses_simplified_chinese_ui", return_value=False):
            self.assertEqual(QCoreApplication.translate("app", "Task Result"), "Task Result")

    def test_unsupported_system_language_shows_english_game_names(self):
        from ok.ui.qt.common.config import cfg
        from src import training_options

        self.assertIsNotNone(QCoreApplication.instance() or QCoreApplication([]))
        task_ui_i18n.install_task_ui_i18n()
        chinese = re.compile("[\u4e00-\u9fff]")
        for locale in ("pl_PL", "en_US"):
            with patch.object(cfg, "language", Mock(value=QLocale(locale))):
                for source, expected in (
                        (training_options.NOT_SELECTED, "Not selected"),
                        ("手法积累", "Method Mastery"), ("督察的管制", "Superintendence"),
                        ("Claim Stage Plan Rewards", "Claim Phase Plan Rewards"),
                        ("侦探行令 page was not confirmed.",
                         "Truthfinder's Warrant page was not confirmed.")):
                    self.assertEqual(QCoreApplication.translate("app", source), expected)
                for task_class in TASKS:
                    task = task_class(Mock(), None)
                    shown = [task.name, task.description, *task.default_config,
                             *task.config_description.values()]
                    for info in task.config_type.values():
                        shown.extend(info.get("options", ()))
                    for source in shown:
                        if not source.startswith("_"):
                            self.assertNotRegex(task_ui_i18n.display_text(source), chinese)
        with patch.object(cfg, "language", Mock(value=QLocale("zh_TW"))):
            self.assertEqual(task_ui_i18n.display_text("手法积累"), "手法积累")

    def test_english_names_match_the_english_client_reader(self):
        from src.daily_rewards_reader import GAUNTLET_CATEGORIES
        from src.training_reader import TRAINING_GROUPS

        english = {task_ui_i18n.english_task_text(group):
                   tuple(map(task_ui_i18n.english_task_text, names))
                   for group, names in TRAINING_GROUPS.items() if group != "重案回顾"}
        self.assertEqual(english, GAUNTLET_CATEGORIES)

    def test_training_panel_stores_chinese_values_behind_english_names(self):
        from PySide6.QtWidgets import QApplication
        from ok.ui.qt.common.config import cfg
        from src import training_options
        from src.daily_training_panel import DailyTrainingOptions

        self.assertIsNotNone(QApplication.instance() or QApplication([]))
        with patch.object(cfg, "language", Mock(value=QLocale("pl_PL"))):
            config = {}
            panel = DailyTrainingOptions(config)
            panel.set_editing_enabled(True)
            panel.category_combo.setCurrentIndex(panel.category_combo.findText("Method Mastery"))
            panel.dungeon_combo.setCurrentIndex(panel.dungeon_combo.findText("Hero's Path"))
            self.assertEqual(panel.category_combo.currentText(), "Method Mastery")
            self.assertEqual(training_options.selected(config), "英雄的道路")


if __name__ == "__main__":
    unittest.main()
