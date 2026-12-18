import unittest
from pathlib import Path

import cv2

from src.story_vision import (
    StoryText,
    StoryVision,
    classify_story_texts,
    normalize_story_frame,
    story_gray,
)


class TestStoryVision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.vision = StoryVision()

    def scan_image(self, name, *, skip_enabled):
        frame = cv2.imread(str(self.root / "tests" / "images" / name))
        self.assertIsNotNone(frame, name)
        normalized = normalize_story_frame(frame)
        return self.vision.scan(story_gray(normalized), skip_enabled=skip_enabled)

    def test_real_dialogue_screenshot_advances_by_default_and_skips_only_when_enabled(self):
        off = self.scan_image("skip_story_screen_16x9.png", skip_enabled=False)
        self.assertFalse(off.exploration)
        self.assertIsNotNone(off.target)
        self.assertEqual(off.target.kind, "next")
        self.assertEqual((off.target.x, off.target.y), (1280, 1319))
        self.assertGreater(off.target.confidence, 0.99)

        on = self.scan_image("skip_story_screen_16x9.png", skip_enabled=True)
        self.assertFalse(on.exploration)
        self.assertIsNotNone(on.target)
        self.assertEqual(on.target.kind, "skip")
        self.assertEqual((on.target.x, on.target.y), (2458, 104))
        self.assertGreater(on.target.confidence, 0.99)

    def test_legacy_screenshot_still_advances_when_skip_control_is_not_usable(self):
        off = self.scan_image("skip_story_screen.png", skip_enabled=False)
        self.assertEqual(off.target.kind, "next")
        self.assertGreater(off.target.confidence, 0.90)
        self.assertLess(off.scores["arrows"], 0.81)  # legacy skip handled by template

        on = self.scan_image("skip_story_screen.png", skip_enabled=True)
        self.assertEqual(on.target.kind, "next")

    def test_confirmation_dialog_and_non_story_screens_have_no_anchor_target(self):
        for name in (
            "skip_story_confirm_screen_16x9.png",
            "login_screen.png",
            "auto_battle_locked.png",
        ):
            for skip_enabled in (False, True):
                with self.subTest(image=name, skip_enabled=skip_enabled):
                    result = self.scan_image(name, skip_enabled=skip_enabled)
                    self.assertFalse(result.exploration)
                    self.assertIsNone(result.target)

    def test_exploration_hud_returns_exploration_before_dialogue_detection(self):
        result = self.scan_image("exploration_hud_16x9.png", skip_enabled=False)
        self.assertTrue(result.exploration)
        self.assertIsNone(result.target)
        self.assertGreater(result.scores["hud"], 0.9)
        self.assertGreater(result.scores["esc"], 0.9)

    def test_normalization_accepts_16_by_9_scales_and_grayscale(self):
        frame = cv2.imread(str(self.root / "tests" / "images" / "skip_story_screen_16x9.png"))
        for width, height in ((2304, 1296), (1920, 1080), (1280, 720)):
            with self.subTest(size=(width, height)):
                resized = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
                result = self.vision.scan(
                    story_gray(normalize_story_frame(resized)), skip_enabled=False,
                )
                self.assertIsNotNone(result.target)
                self.assertEqual(result.target.kind, "next")
                self.assertGreater(result.target.confidence, 0.78)

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        normalized = normalize_story_frame(gray)
        self.assertEqual(normalized.shape, (1440, 2560, 3))
        result = self.vision.scan(story_gray(normalized), skip_enabled=True)
        self.assertEqual(result.target.kind, "skip")

        with self.assertRaises(ValueError):
            normalize_story_frame(None)


class TestStoryTextClassifier(unittest.TestCase):
    def word(self, text, *, x=100, y=100, width=80, height=30, confidence=0.95):
        return StoryText(text, x, y, width, height, confidence)

    def test_pending_window_requires_skip_description_single_confirm_and_no_spending_words(self):
        middle = [
            self.word("跳过", x=300, y=500),
            self.word("剧情", x=360, y=500),
            self.word("确 定", x=1500, y=900),
        ]
        decision = classify_story_texts([], [], middle, skip_enabled=True, pending=True)
        self.assertEqual(decision.target.kind, "confirm")
        self.assertEqual((decision.target.x, decision.target.y), (1500, 900))

        # Disabled switch disables confirmation entirely.
        decision = classify_story_texts([], [], middle, skip_enabled=False, pending=True)
        self.assertIsNone(decision.target)

        # One unsafe reward/purchase word vetoes the confirmation.
        for unsafe in ("支付", "购买", "消耗", "解锁", "充值", "兑换"):
            with self.subTest(unsafe=unsafe):
                risky = middle + [self.word(unsafe, x=800, y=500)]
                self.assertIsNone(classify_story_texts(
                    [], [], risky, skip_enabled=True, pending=True,
                ).target)

        # Wrong text, duplicate confirmation, too high/noised y, or missing
        # description keywords must not confirm.
        invalid_cases = [
            [self.word("跳过剧情"), self.word("取消", y=900)],
            [self.word("跳过剧情"), self.word("确定", y=900), self.word("确认", y=900)],
            [self.word("跳过剧情"), self.word("确定", y=700)],
            [self.word("跳过"), self.word("确定", y=900)],
            [self.word("跳过剧情")],
            [self.word("确认"), self.word("确定", y=900)],
        ]
        for middle in invalid_cases:
            with self.subTest(middle=middle):
                self.assertIsNone(classify_story_texts(
                    [], [], middle, skip_enabled=True, pending=True,
                ).target)

    def test_synopsis_page_confirms_its_skip_story_button_only_with_context_and_safe_position(self):
        # Coordinates are the centers OCR returns for the real 2560x1440
        # "剧情梗概" screenshot in tests/images.
        title = self.word("剧情梗概", x=1268, y=400, width=206, height=63, confidence=0.99)
        continue_watching = self.word(
            "继续观看", x=862, y=1126, width=131, height=45, confidence=0.99,
        )
        skip_story = self.word(
            "跳过剧情", x=1671, y=1125, width=132, height=54, confidence=0.99,
        )
        middle = [title, continue_watching, skip_story]
        decision = classify_story_texts([], [], middle, skip_enabled=True, pending=True)
        self.assertEqual(decision.label, "confirm_skip_story_synopsis")
        self.assertIsNotNone(decision.target)
        self.assertEqual(decision.target.kind, "confirm")
        self.assertEqual((decision.target.x, decision.target.y), (1671, 1125))
        self.assertIn("synopsis", decision.target.stage)

        self.assertIsNone(classify_story_texts(
            [], [], middle, skip_enabled=False, pending=True,
        ).target)

        invalid_cases = {
            # Without the synopsis title / "继续观看" context this could be the
            # first-step skip control or unrelated story text.
            "no_context": [skip_story],
            # A first-step top-right prompt must never be accepted as confirm.
            "top_right_prompt": [
                title, continue_watching,
                self.word("跳过剧情", x=2380, y=104, width=160, height=50),
            ],
            # An ordinary top/middle dialogue option is not the bottom-right button.
            "left_side_button": [
                title, continue_watching,
                self.word("跳过剧情", x=500, y=1125, width=132, height=54),
            ],
            # Ambiguous OCR output with two candidate buttons must not be clicked.
            "duplicate_buttons": [title, continue_watching, skip_story, skip_story],
            # Spending-related text anywhere in the confirmation still vetoes it.
            "unsafe_text": [title, continue_watching, skip_story, self.word("消耗", x=800, y=600)],
        }
        for reason, case in invalid_cases.items():
            with self.subTest(reason=reason):
                self.assertIsNone(classify_story_texts(
                    [], [], case, skip_enabled=True, pending=True,
                ).target)

    def test_skip_ocr_target_requires_enabled_switch_and_exactly_one_candidate(self):
        top = [self.word("跳过剧情", x=2300, y=100)]
        enabled = classify_story_texts(top, [], [], skip_enabled=True)
        self.assertEqual(enabled.target.kind, "skip")
        self.assertEqual((enabled.target.x, enabled.target.y), (2300, 100))
        disabled = classify_story_texts(top, [], [], skip_enabled=False)
        self.assertIsNone(disabled.target)

        duplicates = [self.word("跳过", x=2300, y=100), self.word("跳过剧情", x=2200, y=100)]
        self.assertIsNone(classify_story_texts(duplicates, [], [], skip_enabled=True).target)

        # Whitespace in OCR output is stripped before matching.
        spaced = [self.word(" 跳 过 剧 情 ", x=2300, y=100)]
        self.assertEqual(
            classify_story_texts(spaced, [], [], skip_enabled=True).target.kind, "skip",
        )

    def test_dialogue_continue_text_clicks_next_when_dialogue_or_skip_label_present(self):
        bottom = [self.word("继续对话", x=1280, y=1200), self.word("下一句", x=1300, y=1250)]
        for top in (
            [self.word("自动播放")],
            [self.word("对话记录")],
            [self.word("跳过剧情", x=2300, y=100)],  # skip disabled by default
        ):
            with self.subTest(top=top):
                decision = classify_story_texts(top, bottom[:1], [], skip_enabled=False)
                self.assertEqual(decision.target.kind, "next")
                self.assertEqual((decision.target.x, decision.target.y), (1280, 1200))

        # No dialogue/status/skip word -> don't treat arbitrary buttons as advance.
        self.assertIsNone(classify_story_texts([], bottom, [], skip_enabled=False).target)

    def test_dialogue_subtitle_sends_space_only_when_no_choice_menu_is_visible(self):
        top = [self.word("自动")]
        bottom = [self.word("这是一段剧情字幕", x=1280, y=1320, width=400, height=40)]
        decision = classify_story_texts(top, bottom, [], skip_enabled=False)
        self.assertEqual(decision.target.kind, "space")
        self.assertEqual((decision.target.x, decision.target.y), (1280, 1320))
        self.assertEqual(decision.target.width, 400)

        # Short OCR noise is not a subtitle.
        short = [self.word("对话", x=1280, y=1320)]
        self.assertIsNone(classify_story_texts(top, short, [], skip_enabled=False).target)

        # Subtitle must be in the lower band.
        high = [self.word("这是一句字幕", x=1280, y=1050)]
        self.assertIsNone(classify_story_texts(top, high, [], skip_enabled=False).target)

        # A long option in the right half of the center area means manual choice.
        option = [self.word("前往酒馆", x=1600, y=800)]
        blocked = classify_story_texts(top, bottom, option, skip_enabled=False)
        self.assertIsNone(blocked.target)
        self.assertIn("manual", blocked.label)

        # Short or left-half center text does not block dialogue subtitles.
        not_options = [self.word("嗯", x=1600, y=800), self.word("旁白字幕", x=1000, y=800)]
        self.assertEqual(
            classify_story_texts(top, bottom, not_options, skip_enabled=False).target.kind,
            "space",
        )

    def test_click_target_preserves_center_size_and_confidence(self):
        bottom = [self.word("继续对话", x=900, y=1200, width=180, height=44, confidence=0.91)]
        target = classify_story_texts(
            [self.word("自动对话")], bottom, [], skip_enabled=False,
        ).target
        self.assertEqual(
            (target.kind, target.x, target.y, target.width, target.height, target.confidence),
            ("next", 900, 1200, 180, 44, 0.91),
        )


if __name__ == "__main__":
    unittest.main()
