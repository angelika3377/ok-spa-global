import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestUpdateChangelogUi(unittest.TestCase):
    def test_notes_are_readable_wrapped_and_installed_in_both_about_views(self):
        # Keep Qt isolated from tests that need their own QApplication.
        script = textwrap.dedent(r'''
            from pathlib import Path
            from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QVBoxLayout, QWidget
            from ok.ui.qt.about import AboutTab as about_ui
            from ok.ui.qt.about import UpdateCard as update_card_ui
            from ok.ui.qt.kit import theme
            from ok.ui.qt.kit.theme import Theme
            import src.update_changelog_ui as changelog_ui

            app = QApplication([])

            raw = "\n".join([
                "• **新增：**支持自定义 GitHub 镜像站。",
                "• **优化：**配置 CDK 后优先使用 Mirror酱；否则使用自定义镜像或 GitHub。",
                "- Fixed `ValueError` when a note contains **bold** and [a link](https://example.com/releases)。",
                "Plain line without a heading.",
                "",
                "**重点：** 一条跨行的说明",
                "  继续说明的内容。",
                "• https://example.com/releases",
            ])
            entries = changelog_ui.parse_notes(raw)
            assert [entry.title for entry in entries] == [
                "新增", "优化", None, None, "重点", None,
            ], entries
            assert entries[1].body == "配置 CDK 后优先使用 Mirror酱；否则使用自定义镜像或 GitHub。"
            assert entries[2].body.startswith("Fixed `ValueError`")
            assert entries[4].body == "一条跨行的说明 继续说明的内容。"
            assert entries[5].title is None and entries[5].body == "https://example.com/releases"
            assert changelog_ui.parse_notes("") == []
            assert changelog_ui.parse_notes(None) == []

            # The release workflow puts fixed download guidance in a GitHub
            # [!IMPORTANT] quote. UpdateCard turns every source line into a
            # bullet, so the marker and all of its quoted lines must be
            # omitted together without hiding the real notes that follow.
            important = "\n".join([
                "• > [!IMPORTANT]",
                "• > **下载指引**：Windows 用户请下载全量包。",
                "• > **`*-update.json`** 仅用于客户端自动更新。",
                "• > **自动更新**：补丁包仅供客户端使用。",
                "• > 交流 QQ 群：**230128311**",
                "• **Mirror 酱更新源**：可在应用更新中选择下载源。",
                "• **截图隐私遮罩**：可在设置中开关或调整区域。",
            ])
            important_entries = changelog_ui.parse_notes(important)
            assert [entry.title for entry in important_entries] == ["Mirror 酱更新源", "截图隐私遮罩"]
            assert all("下载指引" not in entry.body and "QQ 群" not in entry.body
                       for entry in important_entries)

            raw_important = "\n".join([
                "> [!IMPORTANT]",
                "> **下载指引**：Windows 用户请下载全量包。",
                "> 交流 QQ 群：**230128311**",
                "",
                "• **新增：**真正需要展示的更新。",
            ])
            raw_important_entries = changelog_ui.parse_notes(raw_important)
            assert len(raw_important_entries) == 1
            assert raw_important_entries[0].title == "新增"
            assert raw_important_entries[0].body == "真正需要展示的更新。"

            # Only the exact IMPORTANT alert marker starts the excluded block;
            # ordinary quotes, other alerts and inline mentions stay visible.
            ordinary_quotes = "\n".join([
                "• > [!NOTE]",
                "• > 普通提示",
                "• 修复了 [!IMPORTANT] 标记的显示问题",
            ])
            ordinary_entries = changelog_ui.parse_notes(ordinary_quotes)
            assert len(ordinary_entries) == 3
            assert ordinary_entries[0].body == "> [!NOTE]"
            assert ordinary_entries[1].body == "> 普通提示"
            assert ordinary_entries[2].body == "修复了 [!IMPORTANT] 标记的显示问题"

            rendered = changelog_ui.format_inline(
                "Use <script> & **bold** `x < y` "
                "[docs](https://example.com/a?b=1&c=2) [bad](javascript:alert(1))",
                "#123456",
            )
            assert "&lt;script&gt;" in rendered and "&amp;" in rendered
            assert "<b>bold</b>" in rendered
            assert "color: #123456;" in rendered and "x &lt; y" in rendered
            assert '<a href="https://example.com/a?b=1&amp;c=2">docs</a>' in rendered
            assert 'href="javascript' not in rendered
            assert "[bad](javascript:alert(1))" in rendered

            # The raw value stays available to callers, while the display has
            # no leftover Markdown bullet/bold/code markers.
            view = changelog_ui.ChangeLogView(raw)
            assert view.text() == raw and view.toPlainText() == raw
            assert len(view._rows) == len(entries)
            assert view._rows[0].title_label.text().startswith("<div ")
            assert "<b>bold</b>" in view._rows[2].body_label.text()
            assert "`ValueError`" not in view._rows[2].body_label.text()
            assert str(len(entries)) in view.count_label.text()
            assert view.count_label.objectName() == "changelogCount"
            assert not view._notes.isHidden()
            view.setText("")
            assert view.toPlainText() == "" and len(view._rows) == 0
            assert view._notes.isHidden()
            view.setText("• 新内容")
            assert len(view._rows) == 1 and not view._notes.isHidden()
            view.deleteLater()

            assert changelog_ui.install_update_changelog_ui() is True
            assert changelog_ui.install_update_changelog_ui() is True
            assert update_card_ui.ChangeLogView is changelog_ui.ChangeLogView
            assert about_ui.ChangeLogView is changelog_ui.ChangeLogView

            class FakePyAppify:
                def get_version_list(self, **kwargs):
                    return []

            card = update_card_ui.UpdateCard("1.0.0", FakePyAppify())
            try:
                assert isinstance(card.notes_edit, changelog_ui.ChangeLogView)
                card.notes_edit.setPlainText(raw)
                assert card.notes_edit.toPlainText() == raw
                assert len(card.notes_edit._rows) == len(entries)
            finally:
                card.deleteLater()

            # Reproduce the About page's scroll area: the wrapped height must
            # determine the content height at both normal and narrow widths.
            notes = "\n".join([
                "• **新增：**" + "支持自定义 GitHub 镜像站，可在应用更新中填写镜像地址。" * 2,
                "• **优化：**" + "更新源选择逻辑，配置 Mirror酱 CDK 后优先使用 Mirror酱。" * 3,
                "• **修复：**" + "较长更新说明在窄窗口中不会自动换行、部分 Markdown 标记直接显示的问题。" * 2,
                "• Fixed a `ValueError` when the notes contain a [download link](https://example.com/releases) and **bold** text. " * 2,
                "• 普通的一行说明没有标题，也应该有舒服的段间距和清晰的圆点。",
            ])
            theme.set_theme(Theme.LIGHT)
            window = QWidget()
            window.resize(640, 420)
            outer = QVBoxLayout(window)
            outer.setContentsMargins(20, 20, 20, 20)
            scroll = QScrollArea(window)
            scroll.setWidgetResizable(True)
            outer.addWidget(scroll)
            contents = QWidget()
            layout = QVBoxLayout(contents)
            layout.setContentsMargins(16, 16, 16, 16)
            layout.setSpacing(12)
            layout.addWidget(QLabel("应用更新"))
            view = changelog_ui.ChangeLogView(notes, contents)
            layout.addWidget(view)
            tail = QLabel("更新说明之后的内容")
            layout.addWidget(tail)
            layout.addStretch(1)
            scroll.setWidget(contents)
            theme.install(window)
            window.show()
            app.processEvents()

            def check_geometry(previous_height=None):
                assert view.height() == view.heightForWidth(view.width()) > 0
                if previous_height is not None:
                    assert view.height() > previous_height
                for row in view._rows:
                    assert row.height() == row.heightForWidth(row.width())
                    for label in (row.title_label, row.body_label):
                        if label is not None:
                            assert label.height() >= label.heightForWidth(label.width())
                assert tail.geometry().top() >= view.geometry().bottom()
                # No oversized blank tail left behind by an unwrapped QLabel
                # size hint. The stretch has nothing left to fill.
                remaining = (contents.height() - tail.geometry().bottom() - 1
                             - layout.contentsMargins().bottom())
                assert 0 <= remaining <= 1, (contents.height(), tail.geometry(), remaining)

            check_geometry()
            light = view.grab().toImage()
            light_color = light.pixelColor(light.width() // 2, 10)
            first_height = view.height()
            window.resize(460, 420)
            app.processEvents()
            app.processEvents()
            check_geometry(first_height)

            theme.set_theme(Theme.DARK)
            app.processEvents()
            dark = view.grab().toImage()
            dark_color = dark.pixelColor(dark.width() // 2, 10)
            assert light_color.lightness() > dark_color.lightness(), (light_color.name(), dark_color.name())
            check_geometry(first_height)
            window.deleteLater()
            app.processEvents()
            print("UPDATE_CHANGELOG_UI_OK")
        ''')
        env = os.environ.copy()
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        if Path("C:/Windows/Fonts").is_dir():
            env["QT_QPA_FONTDIR"] = "C:/Windows/Fonts"
        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "check_update_changelog_ui.py"
            script_path.write_text(script, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(script_path)],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=90,
            )
        self.assertEqual(result.returncode, 0, result.stdout + "\n" + result.stderr)
        self.assertIn("UPDATE_CHANGELOG_UI_OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
