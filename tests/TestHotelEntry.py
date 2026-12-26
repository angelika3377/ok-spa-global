"""Hilbert's Hotel: the way from the world to the first room, without a game or an OCR engine."""
import unittest

import numpy as np

from src.hotel.entry import LOBBY_ONLY, EntryOptions, HotelEntry, read_entry
from src.hotel.session import HotelExit
from tests.TestHotel import FakeSession, ScreenVision

GLORY, HARDSHIP = "Tiers of Glory", "Tiers of Hardship"
HEADER = ("Hilbert's Hotel", .10, .06)
CENTERS = (165, 450, 735, 1020, 1305)


def picture(unlocked=0, selected=None, button=False):
    """A dark screen with lit difficulty tabs and, if asked, the gold button."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    for index in range(unlocked):
        frame[960:980, CENTERS[index] - 40:CENTERS[index] + 40] = 230
    if selected is not None:
        frame[1005:1019, CENTERS[selected] - 20:CENTERS[selected] + 20] = 120
    if button:
        frame[960:1016, 1500:1780] = (150, 200, 220)
    return frame


def registration(title=GLORY, *words, unlocked=3, selected=0, button="Check In", lit=True):
    return (picture(unlocked, selected, lit),
            (HEADER, (title, .80, .11), (button, .854, .915)) + words)


def see(frame, words, level=GLORY, difficulty="Lowest"):
    return read_entry(frame, ScreenVision(*words), EntryOptions(level, difficulty))


DARK = picture()
MENU = (DARK, (("City Events", .235, .446), ("City Affairs", .235, .556)))
HUB = (("City Events", .09, .063),)
EVENT = (DARK, HUB + (("Hilbert's Hotel", .09, .8), ("Hilbert's Hotel", .91, .18), ("Go", .86, .916)))
PROMPT = (DARK, (("Hilbert's Hotel", .60, .52),))
LOBBY = (DARK, (HEADER, (GLORY, .64, .908), (HARDSHIP, .80, .85)))
ROOM = (DARK, (("Progress 1/8", .08, .16),))
NOTHING = (DARK, ())


class ReadEntryTest(unittest.TestCase):
    def test_each_page_leads_to_the_next(self):
        self.assertEqual((see(*MENU).kind, see(*MENU).point), ("click", (.235, .446)))
        listed = see(DARK, HUB + (("Hilbert's Hotel", .09, .8),))
        self.assertEqual((listed.kind, listed.point), ("click", (.09, .8)))
        self.assertEqual(see(DARK, HUB + (("Major Cases", .09, .8),)).kind, "scroll")
        self.assertEqual(see(*EVENT).point, (.86, .916))
        self.assertEqual((see(*PROMPT).kind, see(*PROMPT).key), ("press", "f"))
        self.assertEqual(see(*ROOM).kind, "inside")
        self.assertIsNone(see(*NOTHING))

    def test_lobby_opens_only_the_chosen_tiers(self):
        self.assertEqual(see(*LOBBY).point, (.64, .908))
        self.assertEqual(see(*LOBBY, level=HARDSHIP).point, (.80, .85))
        self.assertEqual(see(*LOBBY, level="Tiers of Modernity").kind, "wait")

    def test_unfinished_stay_is_left_to_the_player(self):
        for label in ("Extend Stay", "Finish & Check Out"):
            step = see(DARK, LOBBY[1] + ((label, .85, .92),))
            self.assertEqual(step.kind, "stop")
            self.assertIn("unfinished stay", step.label)

        step = see(*registration(GLORY, ("Extend Stay", .91, .915), button="Finish & Check Out"))
        self.assertEqual(step.kind, "stop")

    def test_lobby_can_be_the_goal(self):
        self.assertEqual(see(*LOBBY, level=LOBBY_ONLY).kind, "inside")
        self.assertEqual(see(*registration(), level=LOBBY_ONLY).label, "Back to the lobby")

    def test_difficulty_is_selected_before_checking_in(self):
        self.assertEqual(see(*registration()).label, "Check In")
        for wanted, index in (("Highest Unlocked", 2), ("II", 1)):
            self.assertEqual(see(*registration(), difficulty=wanted).point,
                             (CENTERS[index] / 1920, 981 / 1080))
        self.assertEqual(see(*registration(selected=1), difficulty="Current").label, "Check In")

    def test_locked_difficulty_stops(self):
        step = see(*registration(), difficulty="V")
        self.assertEqual(step.kind, "stop")
        self.assertIn("V", step.label)

    def test_unclear_registration_is_never_clicked(self):
        self.assertEqual(see(*registration(selected=None)).kind, "wait")
        self.assertEqual(see(*registration(lit=False)).kind, "wait")
        self.assertEqual(see(*registration(button="Rules")).kind, "wait")

    def test_padlock_of_a_selected_locked_tab_does_not_unlock_it(self):
        # Seen on real English pages: the padlock lights up to 255 pixels, a caption 600 and more.
        frame, words = registration(unlocked=1, selected=2, lit=False)
        frame[965:980, 727:744] = 230
        self.assertEqual(see(frame, words, difficulty="Highest Unlocked").point, (165 / 1920, 981 / 1080))
        self.assertEqual(see(frame, words, difficulty="III").kind, "stop")

    def test_current_difficulty_needs_only_the_lit_button(self):
        self.assertEqual(see(*registration(selected=None), difficulty="Current").label, "Check In")

    def test_title_decides_when_no_tab_glows_and_must_not_contradict_the_glow(self):
        title = ("Difficulty I", .78, .142)
        self.assertEqual(see(*registration(GLORY, title, selected=None)).label, "Check In")
        self.assertEqual(see(*registration(GLORY, title, selected=1)).kind, "wait")

    def test_blurred_header_is_replaced_by_level_and_difficulty(self):
        frame, words = registration(GLORY, ("Difficulty I", .78, .142))
        self.assertEqual(see(frame, words[1:]).label, "Check In")

    def test_empty_team_stops(self):
        step = see(*registration(button="Edit Team"))
        self.assertEqual(step.kind, "stop")
        self.assertIn("team", step.label)

    def test_other_tiers_go_back_to_the_lobby(self):
        step = see(*registration(HARDSHIP))
        self.assertEqual((step.kind, step.label), ("click", "Back to the lobby"))


class HotelEntryTest(unittest.TestCase):
    def enter(self, script, in_world=lambda frame: False, **kw):
        """Show each (page, count); the last one stays. Return (session, None or HotelExit)."""
        session = FakeSession()
        pages = [page for page, count in script for _ in range(count)]
        vision = ScreenVision()

        def screen():
            session.time += .2
            frame, vision.words = pages.pop(0) if len(pages) > 1 else pages[0]
            return frame

        session.screen = screen
        try:
            HotelEntry(session, vision, EntryOptions(GLORY, "Lowest"), in_world, **kw).run()
        except HotelExit as exc:
            return session, exc
        return session, None

    def test_whole_way_from_the_world(self):
        world = (picture(1), ())
        session, stopped = self.enter(
            [(world, 6), (MENU, 2), (EVENT, 2), (NOTHING, 20), (PROMPT, 2), (LOBBY, 2),
             (registration(), 2), (NOTHING, 2)],
            in_world=lambda frame: frame.any())
        self.assertIsNone(stopped)
        self.assertEqual(session.inputs, [
            ("press", "esc"), ("click", .235, .446), ("click", .86, .916), ("press", "f"),
            ("click", .64, .908), ("click", .854, .915)])

    def test_inside_a_room_nothing_is_sent(self):
        session, stopped = self.enter([(ROOM, 1)], in_world=lambda frame: True)
        self.assertIsNone(stopped)
        self.assertEqual(session.inputs, [])

    def test_unknown_start_is_handed_to_the_room_runner(self):
        session, stopped = self.enter([(NOTHING, 1)])
        self.assertIsNone(stopped)
        self.assertEqual(session.inputs, [])
        self.assertLess(session.time, 15)

    def test_after_a_stay_a_long_loading_screen_is_waited_for(self):
        session, stopped = self.enter([(NOTHING, 60), (LOBBY, 2), (NOTHING, 1)], hand_over=False)
        self.assertIsInstance(stopped, HotelExit)
        self.assertEqual(session.inputs, [("click", .64, .908)])

    def test_running_fight_is_handed_over_at_once(self):
        session, stopped = self.enter([((DARK, (("Defeat all enemies: 0/6", .10, .285),)), 1)])
        self.assertIsNone(stopped)
        self.assertLess(session.time, 2)

    def test_reading_the_same_text_a_few_pixels_off_still_counts(self):
        moved = tuple((text, x + .001 * (text == GLORY), y) for text, x, y in LOBBY[1])
        session, _ = self.enter([(LOBBY, 1), ((DARK, moved), 1), (NOTHING, 1)])
        self.assertEqual(len(session.inputs), 1)

    def test_one_misread_frame_sends_nothing(self):
        session, _ = self.enter([(PROMPT, 1), (NOTHING, 1)])
        self.assertEqual(session.inputs, [])

    def test_lost_check_in_click_is_repeated_but_not_for_ever(self):
        session, stopped = self.enter([(registration(), 1)])
        self.assertIsInstance(stopped, HotelExit)
        self.assertEqual(session.inputs, [("click", .854, .915)] * 3)
        self.assertEqual(session.saved, ["entry"])

    def test_missing_event_stops_after_a_few_scrolls(self):
        session, stopped = self.enter([((DARK, HUB), 1)])
        self.assertIsInstance(stopped, HotelExit)
        self.assertEqual({i[0] for i in session.inputs}, {"scroll"})
        self.assertLessEqual(len(session.inputs), 6)

    def test_menu_is_not_opened_again_after_travelling(self):
        world = (picture(1), ())
        session, stopped = self.enter([(EVENT, 2), (world, 1)], in_world=lambda frame: frame.any())
        self.assertIsInstance(stopped, HotelExit)
        self.assertNotIn(("press", "esc"), session.inputs)


if __name__ == "__main__":
    unittest.main()
