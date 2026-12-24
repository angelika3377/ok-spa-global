import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, PropertyMock, patch

import cv2
import numpy as np

from src.f_prompt_vision import client_frame, find_finisher, find_qte, qte_is_yellow, reference_frame
from src.tasks import AutoFPromptTask as module
from src.tasks.AutoFPromptTask import AutoFPromptTask

ROOT = Path(__file__).resolve().parents[1]
KEYCAP = cv2.imread(str(ROOT / "assets" / "battle" / "f_keycap_1920x1080.png"))[4:32, 4:32]
GREY, YELLOW, FIRE = (150, 150, 150), (70, 200, 200), (40, 110, 230)


def blank():
    return np.full((1080, 1920, 3), 60, np.uint8)


def put_key(frame, center, size):
    x, y = center[0] - size // 2, center[1] - size // 2
    frame[y:y + size, x:x + size] = cv2.resize(KEYCAP, (size, size), interpolation=cv2.INTER_AREA)


def finisher(center=(800, 560), *, base=(50, 60, 190), key=True, ring=270, size=26):
    """Red disc, white countdown ring (its visible part in degrees) and the F keycap."""
    frame = blank()
    cv2.circle(frame, center, 40, base, -1)
    cv2.ellipse(frame, center, (31, 31), 0, 0, ring, (245, 245, 245), 3)
    if key:
        put_key(frame, center, size)
    return frame


def qte(center=(600, 720), *, colour=GREY, disc=True, key=True):
    frame = blank()
    if disc:
        cv2.circle(frame, center, 72, colour, -1)
    if key:
        put_key(frame, center, 28)
    return frame


def near(spot, center, limit):
    return spot is not None and max(abs(a - b) for a, b in zip(spot, center)) <= limit


class TestFPromptVision(unittest.TestCase):
    def test_finisher_is_found_anywhere(self):
        for center in ((800, 560), (801, 561), (801, 560), (300, 200), (1500, 800)):
            for size in (25, 26, 27):
                with self.subTest(center=center, size=size):
                    self.assertTrue(near(find_finisher(finisher(center, size=size)), center, 3))

    def test_finisher_needs_key_red_disc_and_ring(self):
        for lacks in (dict(key=False), dict(base=(150, 150, 150)), dict(ring=0), dict(center=(800, 1000))):
            with self.subTest(lacks=lacks):
                self.assertIsNone(find_finisher(finisher(**lacks)))

    def test_qte_needs_key_and_disc(self):
        for center in ((600, 720), (1050, 330), (1440, 720)):
            self.assertTrue(near(find_qte(qte(center)), center, 2), center)
        self.assertIsNone(find_qte(qte(disc=False)))
        self.assertIsNone(find_qte(qte(key=False)))

    def test_yellow_disc_is_not_confused_with_fire(self):
        self.assertTrue(qte_is_yellow(qte(colour=YELLOW), (600, 720)))
        self.assertFalse(qte_is_yellow(qte(), (600, 720)))
        self.assertFalse(qte_is_yellow(qte(colour=FIRE), (600, 720)))

    def test_other_16_by_9_sizes(self):
        for size in ((2560, 1440), (3840, 2160)):
            with self.subTest(size=size):
                self.assertIsNotNone(find_finisher(reference_frame(cv2.resize(finisher(), size))))
                self.assertIsNotNone(find_qte(reference_frame(cv2.resize(qte(), size))))
        self.assertIsNone(reference_frame(None))
        self.assertIsNone(reference_frame(np.zeros((1080, 1080, 3), np.uint8)))

    def test_title_bar_of_a_full_window_capture_is_cut_off(self):
        for draw, find, center in ((finisher, find_finisher, (800, 560)), (qte, find_qte, (600, 720))):
            window = np.zeros((1134, 1924, 3), np.uint8)
            window[52:1132, 2:1922] = draw()
            np.testing.assert_array_equal(client_frame(window), draw())
            self.assertTrue(near(find(reference_frame(window)), center, 3))

    def test_real_screens_have_no_prompt(self):
        """Fights, menus and the open world."""
        checked = 0
        for path in sorted((ROOT / "tests" / "images").rglob("*")):
            frame = reference_frame(cv2.imread(str(path))) if path.suffix.lower() in (".png", ".jpg") else None
            if frame is None:
                continue
            checked += 1
            with self.subTest(image=path.name):
                self.assertIsNone(find_finisher(frame))
                self.assertIsNone(find_qte(frame))
        self.assertGreater(checked, 10)


class TestAutoFPrompts(unittest.TestCase):
    """Run the task on a simulated clock; ``screen(t, held)`` draws the game."""

    def play(self, screen, *, seconds=2.0, cycle=0.1, foreground=lambda t: True, combat=True,
             dodge=False, player=lambda t: False, enabled=lambda t: True, **config):
        clock, begin = [100.0], 100.0
        self.held, self.events = False, []

        def now():
            return clock[0] - begin

        def frame(_self):
            clock[0] += 0.02
            return screen(now(), self.held)

        def key_down(key):
            self.held = True
            self.events.append(("down", key, now()))

        def key_up(key):
            self.held = False
            self.events.append(("up", key, now()))

        def send_key(key, down_time=0.0, after_sleep=0.0):
            self.events.append(("tap", key, now()))
            clock[0] += down_time + after_sleep

        task = AutoFPromptTask(Mock(), None)
        task.config = {**task.default_config, **config}
        task.send_key, task.send_key_down, task.send_key_up = send_key, key_down, key_up
        task.log_info = Mock()
        coordinator = Mock()
        coordinator.can_drive.return_value = True
        coordinator.prompt_response.side_effect = lambda: nullcontext()
        fake_time = Mock()
        fake_time.monotonic = lambda: clock[0]
        fake_time.sleep = lambda value: clock.__setitem__(0, clock[0] + value)
        with patch.object(module, "time", fake_time), patch.object(module, "combat_input", coordinator), \
                patch.object(module, "record_diagnostic"), patch.object(module, "record_poll"), \
                patch.object(module, "find_combat_hud", return_value=object() if combat else None), \
                patch.object(module, "find_dodge_prompt", return_value=object() if dodge else None), \
                patch.object(module, "find_resolve_prompt", return_value=None), \
                patch.object(module, "host_key_down", side_effect=lambda vk: player(now())), \
                patch.object(AutoFPromptTask, "enabled", new_callable=PropertyMock,
                             side_effect=lambda: enabled(now())), \
                patch.object(AutoFPromptTask, "frame", new_callable=lambda: property(frame)), \
                patch.object(task, "_is_foreground", side_effect=lambda: foreground(now())):
            while now() < seconds:
                task.run()
                clock[0] += cycle
        self.assertFalse(self.held, "F was left pressed")
        self.prompt_responses = coordinator.prompt_response.call_count
        return [kind for kind, _key, _at in self.events]

    def test_finisher_is_pressed_after_two_looks_and_not_more_than_once_a_second(self):
        self.assertEqual(self.play(lambda t, held: finisher(), seconds=1.9), ["tap", "tap"])
        self.assertGreaterEqual(self.events[1][2] - self.events[0][2], 1.0)
        self.assertEqual({key for _kind, key, _at in self.events}, {"f"})
        self.assertEqual(self.prompt_responses, 2)

    def test_finisher_seen_only_once_is_ignored(self):
        self.assertEqual(self.play(lambda t, held: finisher() if t < 0.1 else blank()), [])

    def test_finisher_waits_for_combat_and_yields(self):
        for options in (dict(combat=False), dict(dodge=True), dict(Finisher=False),
                        dict(foreground=lambda t: False), dict(player=lambda t: True)):
            with self.subTest(options=list(options)):
                self.assertEqual(self.play(lambda t, held: finisher(), **options), [])

    def test_qte_is_held_until_the_disc_disappears(self):
        self.assertEqual(self.play(lambda t, held: qte() if t < 1.5 else blank(), seconds=3), ["down", "up"])
        self.assertGreater(self.events[1][2], 1.5)
        self.assertLess(self.events[1][2], 2.1)

    def test_qte_is_tapped_after_a_yellow_flash(self):
        def screen(t, held):
            return blank() if t > 2.5 else qte(colour=YELLOW if t > 0.3 else GREY)
        events = self.play(screen, seconds=4)
        self.assertEqual(events[:2], ["down", "up"])
        self.assertLess(self.events[1][2], 0.6)
        self.assertGreater(events.count("tap"), 10)

    def test_endless_qte_is_left_to_the_player_until_it_is_gone(self):
        def screen(t, held):
            return blank() if 16 < t < 17 or t > 18 else qte()
        self.play(screen, seconds=20)
        times = [at for _kind, _key, at in self.events]
        self.assertFalse([at for at in times if 13 < at < 17])
        self.assertTrue([at for at in times if at > 17], "a new disc is answered again")

    def test_f_is_released_when_the_game_loses_focus_or_the_task_is_stopped(self):
        self.assertEqual(self.play(lambda t, held: qte(), foreground=lambda t: t < 0.6), ["down", "up"])
        self.assertEqual(self.play(lambda t, held: qte(), enabled=lambda t: t < 0.6)[:2], ["down", "up"])

    def test_player_answering_the_qte_is_not_disturbed(self):
        self.assertEqual(self.play(lambda t, held: qte(), player=lambda t: True), [])

    def test_qte_can_be_turned_off(self):
        self.assertEqual(self.play(lambda t, held: qte(), **{"Quick-Time Disc": False}), [])

    def test_settings_are_validated(self):
        task = AutoFPromptTask(Mock(), None)
        for key, value in task.default_config.items():
            self.assertIsNone(task.validate_config(key, value))
        for key, value in (("Finisher", 1), ("Quick-Time Disc", "yes"), ("Press Cooldown (s)", -1),
                           ("Press Cooldown (s)", True)):
            self.assertIsNotNone(task.validate_config(key, value))


if __name__ == "__main__":
    unittest.main()
