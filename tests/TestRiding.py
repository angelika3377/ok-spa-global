import unittest
from unittest.mock import Mock, patch, call

import numpy as np

from src.riding import COURSES, Player, detector, navigation, organizer, pulse, racing, run_race, template


def reader(*strings):
    return Mock(side_effect=[[(s, .99)] for s in strings])


class TestRiding(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), np.uint8)

    def test_take_part_requires_selected_option_and_course(self):
        from src.riding import take_part
        labels = [(COURSES[0], .99), ("Royal Equestrian Tournament", .99)]
        for selected, title, course, expected in [
                (497, "Take part", 0, True), (573, "Take part", 0, False),
                (497, "Take part", 2, False), (497, "Leave", 0, False)]:
            read = Mock(side_effect=[[(title, .99)], [("Leave", .99)], labels])
            find = lambda name, x, y, *args: y == selected
            self.assertEqual(take_part(self.frame, read, COURSES[course], find), expected)

    @patch("src.riding.take_part", side_effect=[False, False, True, True])
    @patch("src.riding.organizer", return_value="talk")
    def test_dialogue_presses_f_twice_total(self, organizer, join):
        session = Mock()
        session.screen.side_effect = [self.frame]*8 + [RuntimeError("stop")]
        with self.assertRaisesRegex(RuntimeError, "stop"):
            run_race(session, reader(), COURSES[0], 180)
        self.assertEqual(session.press.call_args_list, [call("f"), call("f")])

    def test_confirm_course(self):
        from src.riding import course_screen
        self.frame[[308, 478], 140:525] = (162, 204, 222)
        for i, wanted in enumerate(COURSES):
            read = reader("Confirm Course 1/3", "Royal Equestrian Tournament", "Laps 2", COURSES[0])
            self.assertEqual(course_screen(self.frame, read, wanted), "mismatch" if i else "confirm")
        self.assertIsNone(course_screen(self.frame, reader("Confirm Course 2/3"), COURSES[0]))
        self.frame[308] = 0
        self.assertIsNone(course_screen(self.frame, reader(), COURSES[0]))

    @patch("src.riding.course_screen", return_value="confirm")
    def test_confirm_once(self, setup):
        session = Mock()
        session.screen.side_effect = [self.frame]*6 + [RuntimeError("stop")]
        with self.assertRaisesRegex(RuntimeError, "stop"):
            run_race(session, reader(), COURSES[0], 180)
        session.click.assert_called_once_with(1770/1920, 959/1080)

    def test_preview_and_ready(self):
        from src.riding import course_preview
        header = "Royal Equestrian Tournament"
        self.frame[986:996, 1550:1610] = 230
        for i, wanted in enumerate(COURSES):
            read = reader("Confirm Course 2/3", "Rewards Preview", COURSES[0], header)
            self.assertEqual(course_preview(self.frame, read, wanted, 6), "mismatch" if i else "preview")
        self.assertIsNone(course_preview(self.frame, reader(), COURSES[0], 7))
        self.frame[925:975, 1450:1710] = 230
        for i, wanted in enumerate(COURSES):
            read = reader("Ready 3/3", COURSES[0], header)
            self.assertEqual(course_preview(self.frame, read, wanted, 7), "mismatch" if i else "ready")
        self.assertIsNone(course_preview(self.frame, reader("Ready 2/3"), COURSES[0], 7))

    @patch("src.riding.course_screen", return_value="confirm")
    def test_three_distinct_confirmations(self, setup):
        session = Mock()
        preview = self.frame.copy()
        preview[986:996, 1550:1610] = 230
        ready = self.frame.copy()
        ready[925:975, 1450:1710] = 230
        session.screen.side_effect = [self.frame]*4 + [preview]*5 + [ready]*5 + [RuntimeError("stop")]
        header = "Royal Equestrian Tournament"
        read = reader(*(["Confirm Course 2/3", "Rewards Preview", COURSES[0], header]*2
                        + ["Ready 3/3", COURSES[0], header]*2))
        with self.assertRaisesRegex(RuntimeError, "stop"):
            run_race(session, read, COURSES[0], 180)
        self.assertEqual(session.click.call_args_list, [call(1770/1920, 959/1080)]*3)
        session.press.assert_not_called()

    def test_race_claim_once_even_during_lag(self):
        from src.riding import finish_race
        session = Mock()
        session.screen.return_value = self.frame
        read = reader(*(["Press anywhere to continue"]*2
                        + ["125/300", "Claim Rewards", "Cost: 25", "Forfeit Rewards", "25,000"]*2
                        + ["125/300", "Claim Rewards"]*3 + ["100/300", "Try Again"]))
        self.assertIn("claimed", finish_race(session, read, 30, True))
        self.assertEqual(session.click.call_args_list, [call(.5, .82), call(1215/1920, 989/1080)])

    def test_unverified_reward(self):
        from src.riding import finish_race
        for balance, cost in [("24/300", "Cost: 25"), ("125/300", "Cost: 250"),
                              ("125/300", "Cost: 25 x2"), ("", "Cost: 25")]:
            session = Mock()
            session.screen.return_value = self.frame
            read = reader(*(["Press anywhere to continue"]*2
                            + [balance, "Claim Rewards", cost, "Skip"]*2))
            with self.assertRaisesRegex(RuntimeError, "Claim manually"):
                finish_race(session, read, 30, True)
            session.click.assert_called_once_with(.5, .82)

    def test_manual_reward(self):
        from src.riding import finish_race
        session = Mock()
        session.screen.return_value = self.frame
        read = reader("Press anywhere to continue", "Press anywhere to continue",
                      "200/300", "Claim Rewards")
        self.assertIn("manual", finish_race(session, read, 30, False))
        session.click.assert_called_once_with(.5, .82)

    def test_card(self):
        read = reader("Recreational Pursuits", "Royal Equestrian Tournament")
        self.assertEqual(navigation(self.frame, read, COURSES[0]), (1, 482, 785))

    def test_organizer(self):
        labels = [(COURSES[0][:-1], .98), ("Equestrian Tournament", .99)]
        for key, text, expected in [(False, "", "walk"), (True, "Talk", "wait"),
                                    (False, "Royal Equestrian Tournament", "wait"),
                                    (True, "Royal Equestrian Tournament", "talk")]:
            read = Mock(side_effect=[labels, [(text, .99)] if text else []])
            find = lambda name, *args: name == "hud_h" or key
            self.assertEqual(organizer(self.frame, read, COURSES[0], find), expected)
        self.assertIsNone(organizer(self.frame, Mock(return_value=labels), COURSES[2], find))

    @patch("src.riding.organizer", side_effect=["walk"]*9 + ["talk"]*2)
    def test_bounded_walk_and_single_interaction(self, prompt):
        session = Mock()
        session.screen.side_effect = [self.frame]*14 + [RuntimeError("stop")]
        with self.assertRaisesRegex(RuntimeError, "stop"):
            run_race(session, reader(), COURSES[0], 180)
        self.assertEqual(session.hold.call_count, 3)
        session.press.assert_called_once_with("f")

    def test_same_course_name_different_district(self):
        read = reader("", "Activity Location", COURSES[2], COURSES[0])
        self.assertEqual(navigation(self.frame, read, COURSES[2]), (2, 225, 411))

    def test_travel(self):
        for course in COURSES:
            read = reader("", "Activity Location", course, course, "Fast Travel")
            self.assertEqual(navigation(self.frame, read, course), (3, 1617, 990))

    def test_unknown_title_or_payment(self):
        for title, action in [("Four Crowns Course", "Fast Travel"), (COURSES[1], "Buy")]:
            read = reader("", "Activity Location", COURSES[1], title, action)
            self.assertIsNone(navigation(self.frame, read, COURSES[1]))

    def test_hud(self):
        for key, x, y in [("hoof", 760, 960), ("shift", 1810, 780), ("ms", 870, 970)]:
            self.assertFalse(racing(detector(self.frame)))
            image = template(key)
            h, w = image.shape[:2]
            self.frame[y:y+h, x:x+w] = image
        self.assertTrue(racing(detector(self.frame)))
        self.assertIn("w", Player()._ride(self.frame, detector(self.frame))["keys"])

    def test_turn_and_boost(self):
        self.frame[1034:1041, 787:1134] = (165, 220, 144)
        for sign, key in [(-1, "a"), (1, "d")]:
            with patch("src.riding_steering._course", return_value=((40, sign), (0, 0), (-1, -1))):
                move = Player()._ride(self.frame, lambda name, *args: name == "ms")
                self.assertEqual(move["keys"], ("w", key, "shift"))

    def test_stalled(self):
        player = Player()
        for _ in range(12):
            move = player._ride(self.frame, lambda name, *args: name == "zero")
        self.assertEqual(move["page"], "stuck")

    def test_release_on_failure(self):
        session = Mock()
        session.task.send_key_down.side_effect = [None, RuntimeError()]
        with self.assertRaises(RuntimeError):
            pulse(session, {"keys": ("w", "a"), "seconds": .1})
        self.assertEqual(session.task.send_key_up.call_args_list, [call("a"), call("w")])

    @patch("src.riding.pulse")
    @patch("src.riding.racing", side_effect=[False]*5 + [True, True, False])
    @patch("src.riding.navigation", return_value=(3, 1617, 990))
    def test_no_double_travel_and_resume(self, navigate, hud, send):
        session = Mock()
        session.screen.side_effect = [self.frame]*8 + [RuntimeError("stop")]
        with self.assertRaisesRegex(RuntimeError, "stop"):
            run_race(session, reader(), COURSES[0], 180)
        session.click.assert_called_once()
        send.assert_called_once()
