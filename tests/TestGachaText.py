import ast
import os
from pathlib import Path
import re
import subprocess
import sys
import textwrap
import unittest
import urllib.request
from unittest import mock

from src import gacha_analysis as ga
from src import gacha_insights as gi
from src import gacha_odds as go
from src import gacha_text as gt
from src import silver_gacha_api as api

ROOT = Path(__file__).resolve().parents[1]
CJK = re.compile("[\u3400-\u9fff]")


def _error_texts(path: Path):
    """Yield the literal message of every user-facing error; values become 7."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call) or getattr(node.func, "id", "") not in {
                "SilverGachaError", "GachaFormatError", "GachaStoreError", "progress"} or not node.args:
            continue
        text = node.args[0]
        if isinstance(text, ast.Constant):
            yield text.value
        elif isinstance(text, ast.JoinedStr):
            yield "".join(part.value if isinstance(part, ast.Constant) else "7" for part in text.values)


class GachaEnglishTextTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(gt, "uses_simplified_chinese_ui", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_error_and_progress_message_has_english_copy(self):
        for name in ("silver_gacha_api", "gacha_analysis", "gacha_store"):
            texts = [text for text in _error_texts(ROOT / "src" / f"{name}.py") if CJK.search(text)]
            self.assertTrue(texts, name)
            for text in texts:
                with self.subTest(module=name, text=text):
                    self.assertIsNone(CJK.search(gt.localize(text)))

    def test_every_rating_and_pool_has_english_copy(self):
        for text in (*gi.RATING_ART, *gi.SILVER_CARD_ORDER):
            self.assertIsNone(CJK.search(gt.localize(text)), text)

    def test_forecast_help_is_english_for_every_pool(self):
        for name in gi.SILVER_CARD_ORDER:
            rule = go.rule_for_pool(name)
            for manual in (None, 5):
                text = gt.forecast_help(rule, target_is_up=gi.has_up(name), auto_pity=3, manual_pity=manual,
                                        chinese="中文")
                self.assertIsNone(CJK.search(text), text)

    def test_unknown_text_is_kept(self):
        self.assertEqual(gt.localize("辛西娅二世"), "辛西娅二世")
        self.assertEqual(gt.localize(None), "")

    def test_chinese_ui_keeps_the_original_text(self):
        with mock.patch.object(gt, "uses_simplified_chinese_ui", return_value=True):
            self.assertEqual(gt.localize("限时剧目"), "限时剧目")


class GachaSinceAnyTest(unittest.TestCase):
    def test_pulls_since_any_five_star_do_not_count_the_whole_history(self):
        rows = [{"pool_id": "2001", "name": "A", "time": f"2026-12-15 10:00:{second:02d}",
                 "level": 4 if second == 5 else 0} for second in range(10)]
        card = gi.build_silver_cards(ga.normalise_records("1", rows))[0]
        self.assertEqual(card.full_view.current_pity, 4)
        self.assertEqual(card.full_view.since_any, 4)


class GachaTokenDestinationTest(unittest.TestCase):
    """The login only ever goes to the official hosts."""

    def _redirect(self, target):
        request = urllib.request.Request("https://pd-release-eu-gacha.silverpalacegame.com/a",
                                         headers={"Authorization": "Bearer secret"})
        return api._SameHostRedirect().redirect_request(request, None, 302, "Found", {}, target)

    def test_redirects_stay_on_the_same_https_host(self):
        followed = self._redirect("https://pd-release-eu-gacha.silverpalacegame.com/b")
        self.assertEqual(followed.full_url, "https://pd-release-eu-gacha.silverpalacegame.com/b")
        for target in ("https://example.com/b", "http://pd-release-eu-gacha.silverpalacegame.com/b",
                       "https://pd-release-eu-gacha.silverpalacegame.com.example.com/b"):
            with self.subTest(target=target), self.assertRaises(api.SilverGachaError) as caught:
                self._redirect(target)
            self.assertEqual(caught.exception.code, "redirect")

    def test_requests_use_the_guarded_opener(self):
        with mock.patch.object(api.urllib.request, "build_opener") as build:
            build.return_value.open.side_effect = OSError
            self.assertEqual(api._http_request("https://example.invalid"), (0, {}, b""))
        self.assertIsInstance(build.call_args.args[0], api._SameHostRedirect)

    def test_global_client_asks_for_english_item_names(self):
        for edition, lang in (("global", "c_en"), ("cn", "c_zh")):
            session = api.LoginSession("1", "2", "3", "email", "1", "", "udid", Path("."), Path("."), "a", "b",
                                       client_edition=edition)
            self.assertIn(f"&lang={lang}&", api.build_redirect_url(session, "ticket", "2001", 1))


class GachaEnglishPageTest(unittest.TestCase):
    def test_no_chinese_text_is_left_on_the_english_page(self):
        script = textwrap.dedent(r'''
            import re, sys, tempfile
            from pathlib import Path
            from PySide6.QtCore import QSettings
            from PySide6.QtWidgets import QApplication, QWidget
            app = QApplication([])
            from ok.ui.qt.common.config import Language, cfg
            cfg.language = Language.ENGLISH
            from src import gacha_analysis as ga
            from src.gacha_page import GachaPage
            from src.gacha_preferences import GachaPreferences
            from src.gacha_store import GachaStore

            cjk = re.compile("[\u3400-\u9fff]")
            found = set()

            def scan():
                app.processEvents()
                for widget in page.findChildren(QWidget):
                    for name in ("text", "toolTip", "accessibleName", "accessibleDescription", "placeholderText"):
                        getter = getattr(widget, name, None)
                        value = getter() if callable(getter) else ""
                        if isinstance(value, str) and cjk.search(value):
                            found.add(value)
                model = page.history_view.model()
                for row in range(model.rowCount()):
                    from PySide6.QtCore import Qt
                    for role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
                        value = model.index(row, 0).data(role)
                        if isinstance(value, str) and cjk.search(value):
                            found.add(value)

            rows = []
            for pool_id, pool in ga.POOL_DEFS.items():
                for index in range(45):
                    level = 0
                    if index in (9, 20, 41):
                        level = 4 if pool["has_up"] and index != 20 else 3
                    elif index % 10 == 5:
                        level = 1
                    rows.append({"pool_id": pool_id, "name": "Rex", "item_type": "Character", "level": level,
                                 "time": f"2026-{11 + index // 25}-{1 + index % 25:02d} 10:00:00"})
            with tempfile.TemporaryDirectory() as folder:
                folder = Path(folder)
                store = GachaStore(folder / "records")
                store.merge("1", ga.normalise_records("1", rows))
                preferences = GachaPreferences(folder / "preferences.json")
                preferences.set_art_network(False)
                preferences.set_reduced_motion(True)
                page = GachaPage(store, preferences=preferences,
                                 settings=QSettings(str(folder / "s.ini"), QSettings.Format.IniFormat))
                page.resize(1200, 1200)
                page.show()
                page._refresh_accounts("1")
                page.refresh()
                scan()
                assert len(page._card_by_name) == 5
                for name in list(page._card_by_name):
                    page._select_pool(name)
                    for mode in ("score", "trend", "odds"):
                        page._switch_insight(mode)
                        scan()
                    page._set_history_mode("all")
                    scan()
                page.shutdown()
            assert not found, sorted(found)
        ''')
        result = subprocess.run(
            [sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": os.pathsep.join(
                filter(None, (str(ROOT), os.environ.get("PYTHONPATH")))), "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
