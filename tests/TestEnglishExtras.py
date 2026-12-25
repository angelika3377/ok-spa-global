"""English City Events sign-in and mailbox (no real screenshots in the repository)."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from src.daily_extras import DailyExtrasRunner
from src.daily_extras_reader import (ENGLISH_SIGNIN, DailyExtrasReader, MailSnapshot,
                                     SignInSnapshot)
from src.daily_rewards import RewardsError


def page(words, dot=None, lit=True):
    """Reader and frame whose OCR returns the given (text, x, y) inside each area."""
    reader = DailyExtrasReader(task=SimpleNamespace(ocr=lambda **kw: []))
    reader.words = lambda img, x, y, r, b, *a: [w for w in words if x <= w[1] < r and y <= w[2] < b]
    image = np.zeros((720, 1280, 3), np.uint8)
    if lit:
        image[638:672, 180:330] = 205
    if dot:
        image[dot - 4:dot + 5, 361:370] = (50, 70, 235)
    return reader, image


def events(kind, labels, layout=0):
    title, area, _, layouts = ENGLISH_SIGNIN[kind]
    cards = layouts[layout]
    return ([("CityEvents", 110, 44), (title, area[0] + 90, area[1] + 22)]
            + [(label, x, y) for label, (x, y) in zip(labels, cards) if label])


class TestEnglishExtrasReader(unittest.TestCase):
    def test_signin_pages(self):
        done, later = ["Claimed"], ["SignIn"]
        for kind in ENGLISH_SIGNIN:
            for labels, expected in (
                    (done*4 + later*3, "waiting"), (done*7, "done"),
                    (done*4 + ["Claim"] + later*2, "ready"),
                    (["Claim"] + later*6, "ready"),
                    (done*3 + ["Claim"]*2 + later*2, "unknown"),
                    (done*2 + later + ["Claim"] + later*3, "unknown"),
                    (done*4 + [""] + later*2, "unknown")):
                reader, image = page(events(kind, labels))
                reader.signin_page = kind
                snap = reader.signin(image)
                self.assertEqual(snap.kind, expected, (kind, labels))
                if expected == "ready":
                    self.assertEqual(snap.point, ENGLISH_SIGNIN[kind][3][0][labels.index("Claim")])
                else:
                    self.assertIsNone(snap.point)
                reader.signin_page = "opening" if kind == "fortnight" else "fortnight"
                self.assertIsNone(reader.signin(image))

    def test_second_week_of_the_fortnight(self):
        """Days 8-14 have four cards on top and three below (positions from the live page)."""
        spots = [(717, 385), (850, 385), (982, 385), (1115, 385), (717, 567), (850, 567), (1049, 567)]
        done, later = ["Claimed"], ["SignIn"]
        for labels, expected in (
                (done + ["Claim"] + later*5, "ready"),
                (done*6 + ["Claim"], "ready"),
                (done*4 + ["Tomorrow"] + later*2, "waiting"),
                (done*7, "done"),
                (done*2 + [""] + ["Claim"] + later*3, "unknown"),
                (done + ["Claim"]*2 + later*4, "unknown")):
            words = [("CityEvents", 110, 44), ("FortnightofDeduction", 1087, 161)]
            words += [(label, x, y) for label, (x, y) in zip(labels, spots) if label]
            reader, image = page(words)
            reader.signin_page = "fortnight"
            snap = reader.signin(image)
            self.assertEqual(snap.kind, expected, labels)
            if expected == "ready":
                x, y = spots[labels.index("Claim")]
                self.assertLessEqual(abs(snap.point[0] - x) + abs(snap.point[1] - y), 3)
            else:
                self.assertIsNone(snap.point)

    def test_signin_tabs(self):
        reader, image = page([("CityEvents", 110, 44), ("ortnightofDeduction", 126, 146),
                              ("OpeningSignIn", 98, 215)][:3])
        self.assertEqual(reader.signin_tab(image), (98, 215))

    def test_mail_claims_only_with_a_red_dot_and_a_lit_button(self):
        words = [("Mail", 84, 43), ("DeleteRead", 102, 655), ("ClaimAll", 253, 655),
                 ("+", 325, 656), ("Claim", 1124, 656)]
        for dot, lit, kind in ((89, True, "ready"), (233, True, "ready"),
                               (None, True, "idle"), (89, False, "idle")):
            reader, image = page(words, dot, lit)
            snap = reader.mail(image)
            self.assertEqual(snap.kind, kind)
            self.assertEqual(snap.point, (253, 655) if kind == "ready" else None)


class TestEnglishExtrasRunner(unittest.TestCase):
    def runner(self):
        session = Mock()
        session.stopped.return_value = False
        session.input_ready.return_value = (True, "", "")
        runner = DailyExtrasRunner(session, reader=Mock(), poll=0)
        runner._capture = Mock(return_value=np.zeros((720, 1280, 3), np.uint8))
        runner._ensure_home = Mock()
        return runner

    def test_both_english_signins_are_visited(self):
        for opening, second, expected in (("waiting", "claimed", "claimed"),
                                          ("claimed", "waiting", "claimed"),
                                          ("not_available", "waiting", "waiting")):
            runner = self.runner()
            seen = []
            results = iter((opening, second))
            runner._claim_signin = lambda: (seen.append(runner.reader.signin_page),
                                            next(results))[1]
            runner._signin()
            self.assertEqual(seen, ["opening", "fortnight"])
            self.assertEqual(runner.report.sections["signin"], expected)

    def test_finished_event_is_skipped_without_input(self):
        runner = self.runner()
        runner.reader.signin.return_value = None
        runner.reader.scene.return_value = ""
        runner.reader.signin_tab.return_value = None
        runner.reader.english_events.return_value = True
        self.assertEqual(runner._claim_signin(), "not_available")
        runner.session.click.assert_not_called()
        runner.session.press.assert_not_called()

    def test_claim_all_without_effect_does_not_block_later_runs(self):
        for label, blocked in (("Claim All", False), ("领取全部", True)):
            runner = self.runner()
            runner._active_claim = {"section": "mail", "label": label}
            runner.reader.scene.return_value = ""
            runner.reader.mail.return_value = MailSnapshot("ready", (253, 655), label)
            with patch("src.daily_rewards.DailyRewardsRunner._clock", side_effect=range(99)):
                if blocked:
                    with self.assertRaises(RewardsError):
                        runner._finish_mail()
                    self.assertFalse(runner.report.claim_confirmed)
                else:
                    self.assertEqual(runner._finish_mail(), "nothing_to_claim")
                    self.assertIsNone(runner._active_claim)

    def test_unreadable_day_never_clicks_and_keeps_the_screen(self):
        runner = self.runner()
        with patch("src.daily_rewards.DailyRewardsRunner._clock", side_effect=range(99)):
            with self.assertRaises(RewardsError):
                runner._confirmed_extra(lambda image: SignInSnapshot("unknown"), "unclear")
        runner.session.save_frame.assert_called_once()
        runner.session.click.assert_not_called()


if __name__ == "__main__":
    unittest.main()
