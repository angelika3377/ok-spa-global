import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.combat_input import combat_input
from src.story_choice_vision import choice_is_safe, read_choice_menu, template
from src.tasks.AutoSkipStoryTask import ONLY_CHOICE_CONFIG_KEY, AutoSkipStoryTask


def paste(frame, name, x, y, strength=1.0):
    icon = template(name)
    height, width = icon.shape
    area = frame[y:y + height, x:x + width].astype(np.float32)
    drawn = cv2.cvtColor(icon, cv2.COLOR_GRAY2BGR).astype(np.float32)
    frame[y:y + height, x:x + width] = (area * (1 - strength) + drawn * strength).astype(np.uint8)


def dialogue(rows=(686,), selected=0, *, log=True, scroll=None, left=1229, dim=()):
    """The icons of a dialogue drawn where the English client shows them."""
    noise = np.random.default_rng(7).integers(30, 70, (270, 480, 3), dtype=np.uint8)
    frame = cv2.resize(noise, (1920, 1080), interpolation=cv2.INTER_CUBIC)
    if log:
        paste(frame, "dialogue_log", 48, 59)
    for index, y in enumerate(rows):
        paste(frame, "choice_bubble", left, y, 0.45 if index in dim else 1.0)
    if selected is not None and rows:
        y = rows[selected]
        paste(frame, "choice_key", left - 87, y - 2)
        if scroll if scroll is not None else len(rows) > 1:
            paste(frame, "choice_scroll", left - 134, y - 2)
    return frame


class TestChoiceMenu(unittest.TestCase):
    def test_one_row_is_an_only_choice(self):
        menu = read_choice_menu(dialogue())
        self.assertEqual(menu.rows, 1)
        self.assertTrue(menu.only)

    def test_two_and_three_rows_are_left_to_the_player(self):
        for rows in ((677, 751), (612, 687, 762)):
            menu = read_choice_menu(dialogue(rows))
            self.assertEqual(menu.rows, len(rows))
            self.assertFalse(menu.only)

    def test_answers_already_used_still_count(self):
        menu = read_choice_menu(dialogue((612, 687, 762), selected=2, dim=(0, 1)))
        self.assertEqual(menu.rows, 3)

    def test_scroll_icon_means_there_are_more_rows_than_were_read(self):
        self.assertFalse(read_choice_menu(dialogue(scroll=True)).only)

    def test_row_without_the_key_beside_it_is_not_ready(self):
        self.assertFalse(read_choice_menu(dialogue(selected=None)).only)

    def test_same_icons_outside_a_dialogue_are_ignored(self):
        self.assertIsNone(read_choice_menu(dialogue(log=False)))
        self.assertIsNone(read_choice_menu(dialogue(rows=())))

    def test_other_sizes_and_shifted_columns(self):
        frame = dialogue()
        for size in ((1280, 720), (2560, 1440)):
            self.assertTrue(read_choice_menu(cv2.resize(frame, size, interpolation=cv2.INTER_AREA)).only, size)
        self.assertTrue(read_choice_menu(dialogue(left=1199)).only)
        self.assertIsNone(read_choice_menu(None))
        self.assertIsNone(read_choice_menu(np.zeros((1200, 1920, 3), np.uint8)))

    def test_spending_and_unread_answers_are_not_safe(self):
        for text in ("Observe the thug.", "Why loiter around the scene?", "继续"):
            self.assertTrue(choice_is_safe(text), text)
        for text in ("", "Pay 500 Ounces.", "Buy it.", "Exchange now", "消耗金币", "购买"):
            self.assertFalse(choice_is_safe(text), text)


class TestOnlyChoiceTask(unittest.TestCase):
    def setUp(self):
        combat_input._last_combat_at = None

    def make_task(self, frame, text="Observe the thug."):
        task = AutoSkipStoryTask(Mock(), None)
        task.config = dict(task.default_config)
        task.executor.frame = frame
        task.click_box = Mock()
        task.send_key = Mock()
        task.info_set = Mock()
        task.log_info = Mock()
        task.ocr = Mock(return_value=[SimpleNamespace(name=text, x=0, confidence=0.99)])
        task._is_foreground = lambda: True
        return task

    def run_at(self, task, now):
        with patch("src.tasks.AutoSkipStoryTask.time.monotonic", return_value=now):
            return task.run()

    def test_presses_f_after_two_sightings(self):
        task = self.make_task(dialogue())
        self.assertFalse(self.run_at(task, 100.0))
        task.send_key.assert_not_called()
        self.assertTrue(self.run_at(task, 100.2))
        self.assertEqual(task.send_key.call_args.args, ("f",))
        task.click_box.assert_not_called()

    def test_stale_first_sighting_does_not_count(self):
        task = self.make_task(dialogue())
        self.run_at(task, 100.0)
        self.assertFalse(self.run_at(task, 110.0))
        task.send_key.assert_not_called()

    def test_menu_risky_text_and_disabled_setting_never_press(self):
        cases = (
            self.make_task(dialogue((677, 751))),
            self.make_task(dialogue(), text="Pay 500 Ounces."),
            self.make_task(dialogue(), text=""),
            self.make_task(dialogue()),
        )
        cases[-1].config[ONLY_CHOICE_CONFIG_KEY] = False
        for index, task in enumerate(cases):
            with self.subTest(index=index):
                for step in range(5):
                    self.run_at(task, 100.0 + step * 0.2)
                task.send_key.assert_not_called()

    def test_nothing_else_advances_the_story_while_answers_are_shown(self):
        task = self.make_task(dialogue((677, 751)))
        task._ocr_story_decision = Mock()
        self.assertFalse(self.run_at(task, 100.0))
        task._ocr_story_decision.assert_not_called()

    def test_unanswered_choice_is_retried_only_a_few_times(self):
        task = self.make_task(dialogue())
        for step in range(60):
            self.run_at(task, 100.0 + step * 0.7)
        self.assertEqual(task.send_key.call_count, 3)

    def test_next_question_is_answered_too(self):
        task = self.make_task(dialogue())
        for step in range(60):
            self.run_at(task, 100.0 + step * 0.7)
        task.ocr.return_value = [SimpleNamespace(name="Go on.", x=0, confidence=0.99)]
        for step in range(3):
            self.run_at(task, 200.0 + step * 0.7)
        self.assertEqual(task.send_key.call_count, 4)

    def test_focus_lost_while_reading_drops_the_press(self):
        task = self.make_task(dialogue())
        self.run_at(task, 100.0)
        task._is_foreground = Mock(side_effect=(True, False))
        self.assertFalse(self.run_at(task, 100.2))
        task.send_key.assert_not_called()

    def test_setting_must_be_a_switch(self):
        task = self.make_task(dialogue())
        self.assertIs(task.default_config[ONLY_CHOICE_CONFIG_KEY], True)
        self.assertIsNone(task.validate_config(ONLY_CHOICE_CONFIG_KEY, False))
        self.assertIsNotNone(task.validate_config(ONLY_CHOICE_CONFIG_KEY, "yes"))


if __name__ == "__main__":
    unittest.main()
