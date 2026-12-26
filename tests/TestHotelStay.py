"""Hilbert's Hotel: retries after a lost fight and the free weekly rewards, without a game."""
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.hotel.rewards import FreeRewards, page_kind, ready_rewards
from src.hotel.session import HotelExit
from src.hotel.stay import play_stay
from tests.TestHotel import FakeSession, ScreenVision

LOBBY = (("Hilbert's Hotel", .10, .06), ("Weekly Earnings", .08, .29), ("Tiers of Glory", .64, .91))
WEEKLY = (("Weekly Earnings", .38, .32), ("Merit Progress", .83, .70))
POINTS = (("Points Exchange", .10, .06), ("Points Level", .17, .56))
OBTAINED = (("Obtained", .5, .215), ("Press anywhere to close", .5, .917))
COLUMNS = (588, 737, 888, 1036, 1186, 1334)
GOLD, TICK = (130, 190, 225), (80, 210, 160)


def weekly(merit, claimed):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    for x in COLUMNS[:claimed]:
        cv2.rectangle(frame, (x - 12, 493), (x + 12, 513), TICK, -1)
    return frame, WEEKLY + ((str(merit), .868, .736), ("/3000", .923, .753))


def points(reached, claimed, first=200):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    for index in range(reached):
        x = first + 144 * index
        frame[904:924, x - 58:x + 62] = GOLD
        if index < claimed:
            cv2.rectangle(frame, (x - 12, 824), (x + 12, 844), TICK, -1)
    return frame, POINTS


def plain(words):
    return np.zeros((1080, 1920, 3), np.uint8), words


def ready(page, kind):
    return ready_rewards(page[0], ScreenVision(*page[1]), kind)


class ReadRewardsTest(unittest.TestCase):
    def test_pages(self):
        for words, kind in ((LOBBY, "lobby"), (LOBBY + WEEKLY, "weekly"), (POINTS, "points"),
                            (OBTAINED, "obtained"), (WEEKLY + OBTAINED, "obtained"), ((), "")):
            self.assertEqual(page_kind(plain(words)[0], ScreenVision(*words)), kind)

    def test_weekly_milestones_reached_and_not_ticked_are_ready(self):
        self.assertEqual(ready(weekly(3000, 5), "weekly"), [(1334, 503)])
        self.assertEqual(ready(weekly(1200, 0), "weekly"), [(588, 503), (737, 503)])
        self.assertEqual(ready(weekly(1200, 2), "weekly"), [])
        self.assertIsNone(ready(plain(WEEKLY), "weekly"))  # Merit not read.
        self.assertIsNone(ready(weekly(9000, 0), "weekly"))

    def test_points_levels_with_a_full_bar_and_no_tick_are_ready(self):
        self.assertEqual([x for x, _ in ready(points(4, 3), "points")], [632])
        self.assertEqual(ready(points(4, 4), "points"), [])
        self.assertEqual(ready(points(0, 0), "points"), [])


class FreeRewardsTest(unittest.TestCase):
    def claim(self, script):
        """Pages change only through clicks: each entry is (page, clicks needed to leave it)."""
        session, vision, pages = FakeSession(), ScreenVision(), list(script)

        def screen():
            session.time += .2
            frame, vision.words = pages[0]
            return frame

        def click(x, y, delay=None):
            session.inputs.append((round(x * 1920), round(y * 1080)))
            if len(pages) > 1:
                pages.pop(0)

        session.screen, session.click = screen, click
        try:
            return session, FreeRewards(session, vision).run()
        except HotelExit as exc:
            return session, exc

    def test_both_pages_are_claimed_and_closed(self):
        session, result = self.claim([
            plain(LOBBY), weekly(3000, 5), plain(OBTAINED), weekly(3000, 6),
            plain(LOBBY), points(2, 1), plain(OBTAINED), points(2, 2), plain(LOBBY)])
        self.assertEqual(result, "Weekly Earnings claimed. Points Exchange claimed.")
        self.assertEqual(session.inputs, [
            (130, 315), (1334, 503), (960, 991), (1845, 61),
            (110, 420), (344, 834), (960, 991), (1845, 61)])

    def test_nothing_ready_is_only_looked_at(self):
        session, result = self.claim([plain(LOBBY), weekly(400, 0), plain(LOBBY), points(1, 1), plain(LOBBY)])
        self.assertEqual(result, "Weekly Earnings: nothing to claim. Points Exchange: nothing to claim.")
        self.assertEqual(session.inputs, [(130, 315), (1845, 61), (110, 420), (1845, 61)])

    def test_unconfirmed_claim_is_not_repeated(self):
        session, result = self.claim([plain(LOBBY), weekly(3000, 5), weekly(3000, 5)])
        self.assertIsInstance(result, HotelExit)
        self.assertEqual(session.inputs, [(130, 315), (1334, 503)])
        self.assertEqual(session.saved, ["rewards"])

    def test_unknown_page_gets_no_click(self):
        session, result = self.claim([plain(()), plain(())])
        self.assertIsInstance(result, HotelExit)
        self.assertEqual(session.inputs, [])


class PlayStayTest(unittest.TestCase):
    def play(self, outcomes, entry=True, rewards="Claimed.", **kw):
        """Every outcome is 'lost', 'won' (checked out) or 'last' (still in the last room)."""
        self.calls = calls = []
        outcomes = list(outcomes)

        class Runner:
            def __init__(self, session, vision, options, left):
                self.options = options

            def run(self):
                outcome = outcomes.pop(0)
                calls.append("stay")
                self.lost, self.checked_out = outcome == "lost", outcome == "won"
                return outcome

        class Entry:
            def __init__(self, session, vision, options, in_world, hand_over=True):
                self.what = (options.level or "lobby", hand_over)

            def run(self):
                calls.append(self.what)

        free = Mock()
        free.return_value.run.side_effect = lambda: calls.append("rewards") or rewards
        with patch("src.hotel.stay.HotelRunner", Runner), patch("src.hotel.stay.HotelEntry", Entry), \
                patch("src.hotel.stay.FreeRewards", free):
            from src.hotel.entry import EntryOptions
            from src.hotel.runner import HotelOptions
            return play_stay(FakeSession(), Mock(), HotelOptions(), Mock(),
                             EntryOptions("Tiers of Glory") if entry else None, **kw)

    def test_lost_stay_is_checked_in_again(self):
        self.assertEqual(self.play(["lost", "lost", "won"], retries=3), "won Stays repeated after a loss: 2.")
        self.assertEqual(self.calls, [("Tiers of Glory", True), "stay"] + [("Tiers of Glory", False), "stay"] * 2)

    def test_retries_are_bounded(self):
        with self.assertRaisesRegex(HotelExit, "2"):
            self.play(["lost"] * 5, retries=2)
        self.assertEqual(self.calls.count("stay"), 3)

    def test_free_rewards_only_after_checking_out(self):
        self.assertEqual(self.play(["won"], entry=False, claim_free=True), "won Claimed.")
        self.assertEqual(self.calls, ["stay", ("lobby", False), "rewards"])
        self.assertEqual(self.play(["last"], claim_free=True), "last")
        self.assertNotIn("rewards", self.calls)

    def test_failed_claim_keeps_the_result_of_the_stay(self):
        with patch.object(FakeSession, "log"):
            rewards = Mock(side_effect=HotelExit("Not confirmed."))
            with patch("src.hotel.stay.FreeRewards") as free, patch("src.hotel.stay.HotelEntry"), \
                    patch("src.hotel.stay.HotelRunner") as runner:
                free.return_value.run = rewards
                runner.return_value.run.return_value = "won"
                runner.return_value.lost, runner.return_value.checked_out = False, True
                self.assertEqual(play_stay(FakeSession(), Mock(), Mock(), Mock(), None, claim_free=True),
                                 "won Weekly rewards: Not confirmed.")


if __name__ == "__main__":
    unittest.main()
