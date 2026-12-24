import unittest
from unittest.mock import Mock, PropertyMock, patch

import cv2
import numpy as np

from src.dial_vision import read_dial
from src.frame_geometry import CAPTURE_WITH_TITLE_BAR, client_area
from src.tasks import AutoSkillDialTask as module
from src.tasks.AutoSkillDialTask import AutoSkillDialTask


# Measured on game recordings.  Written out here instead of imported from the
# reader, so a wrong change to its calibration fails these tests.
CENTER = (0.6245, 0.476)
UNIT = 0.13 / 320
ZONE = (213, 114)  # start and length of the yellow arc in the game


def draw_dial(pointer, *, full=False, size=(1920, 1080), background=(70, 60, 50),
              health_bar=False):
    """The dial's layout and colours as measured on game recordings."""
    width, height = size
    frame = np.full((height, width, 3), background, np.uint8)
    unit = width * UNIT
    center = (round(width * CENTER[0]), round(height * CENTER[1]))

    def ring(radius, thickness, colour, start=0, length=360):
        cv2.ellipse(frame, center, (round(radius * unit),) * 2, -90, start, start + length,
                    colour, max(1, round(thickness * unit)))

    if health_bar:  # an enemy's bar is drawn under the dial and runs past its centre
        left, right = center[0] - round(260 * unit), center[0] + round(12 * unit)
        top = center[1] - round(22 * unit)
        cv2.rectangle(frame, (left, top), (right, top + round(14 * unit)), (240, 240, 240), -1)
    ring(105, 38, (68, 68, 122))
    ring(102, 10, (30, 32, 70))
    if full:
        ring(102, 10, (178, 250, 254))
    else:
        ring(102, 10, (178, 232, 254), *ZONE)
    angle = np.deg2rad(pointer)
    along = np.array([np.sin(angle), -np.cos(angle)])
    across = np.array([-along[1], along[0]])
    heart = np.array(center) + along * 44 * unit
    cv2.circle(frame, tuple(int(value) for value in heart.round()), round(9 * unit),
               (90, 225, 215), max(1, round(6 * unit)))
    tip = [along * 134, along * 94 + across * 10, along * 94 - across * 10]
    points = np.array([np.array(center) + point * unit for point in tip])
    cv2.fillPoly(frame, [points.round().astype(np.int32)], (250, 250, 250), cv2.LINE_AA)
    return frame


class TestDialVision(unittest.TestCase):
    def test_reads_pointer_and_zone_all_the_way_round(self):
        for size in ((1920, 1080), (2560, 1440), (1280, 720)):
            for pointer in range(0, 360, 15):
                with self.subTest(size=size, pointer=pointer):
                    dial = read_dial(draw_dial(pointer, size=size))
                    self.assertIsNotNone(dial)
                    self.assertFalse(dial.full)
                    self.assertLess(abs((dial.pointer - pointer + 180) % 360 - 180), 4)
                    self.assertLess(abs(dial.zone_center - (ZONE[0] + ZONE[1] / 2)), 12)

    def test_full_circle_is_reported_as_full(self):
        for pointer in (0, 90, 250):
            self.assertTrue(read_dial(draw_dial(pointer, full=True)).full)

    def test_bright_background_does_not_hide_the_dial(self):
        self.assertIsNotNone(read_dial(draw_dial(120, background=(235, 220, 205))))

    def test_health_bar_behind_the_dial_is_not_the_pointer(self):
        for pointer in range(0, 360, 15):
            with self.subTest(pointer=pointer):
                dial = read_dial(draw_dial(pointer, health_bar=True))
                self.assertIsNotNone(dial)
                self.assertLess(abs((dial.pointer - pointer + 180) % 360 - 180), 6)

    def test_capture_with_a_title_bar_reads_like_the_game_picture(self):
        for pointer in (0, 120, 270):
            window = np.full((*CAPTURE_WITH_TITLE_BAR, 3), 240, np.uint8)
            picture = draw_dial(pointer)
            client_area(window, inset_sides=True)[:] = picture
            self.assertIsNotNone(read_dial(window))
            self.assertEqual(read_dial(window), read_dial(picture))

    def test_other_pictures_are_not_a_dial(self):
        for colour in ((0, 0, 0), (255, 255, 255), (120, 180, 250), (68, 68, 122)):
            self.assertIsNone(read_dial(np.full((1080, 1920, 3), colour, np.uint8)))
        self.assertIsNone(read_dial(None))
        self.assertIsNone(read_dial(np.zeros((1080, 1080, 3), np.uint8)))


class TestAutoSkillDial(unittest.TestCase):
    """Play the task against a simulated dial on a simulated clock."""

    def play(self, *, start=0.0, cycle=0.06, speed=360.0, rest=0.13, full=False,
             still=False, latency=0.05, foreground=True, seconds=1.2):
        clock = [100.0]
        begin = clock[0]

        def pointer():
            if still:
                return start
            return (start + max(0.0, clock[0] - begin - rest) * speed) % 360

        def frame(_self):
            shown = draw_dial(pointer(), full=full, size=(1280, 720))
            clock[0] += 0.015  # capture and matching time
            return shown

        task = AutoSkillDialTask(Mock(), None)
        task.config = dict(task.default_config)
        task._enabled = True
        landed = []

        def send_key(key, down_time=0.0, **_kwargs):
            clock[0] += latency - 0.015
            landed.append((key, pointer()))
            clock[0] += down_time

        task.send_key = send_key
        task.log_info = Mock()
        fake_time = Mock()
        fake_time.monotonic = lambda: clock[0]
        fake_time.sleep = lambda value: clock.__setitem__(0, clock[0] + value)
        with patch.object(module, "time", fake_time), \
                patch.object(module, "record_diagnostic"), patch.object(module, "record_poll"), \
                patch.object(AutoSkillDialTask, "enabled", new_callable=PropertyMock, return_value=True), \
                patch.object(AutoSkillDialTask, "frame", new_callable=lambda: property(frame)), \
                patch.object(task, "_is_foreground", return_value=foreground):
            while clock[0] - begin < seconds and not landed:
                task.run()
                clock[0] += cycle
        return landed

    def assert_in_zone(self, landed):
        self.assertEqual(len(landed), 1)
        key, angle = landed[0]
        self.assertEqual(key, "e")
        into = (angle - ZONE[0]) % 360
        self.assertGreater(into, 5, angle)
        self.assertLess(into, ZONE[1] - 5, angle)

    def test_press_lands_in_the_zone_for_any_loop_timing(self):
        for cycle in (0.01, 0.03, 0.06, 0.1, 0.15, 0.2):
            for start in (0, 7, 15, 40):
                for latency in (0.03, 0.05, 0.09):
                    with self.subTest(cycle=cycle, start=start, latency=latency):
                        self.assert_in_zone(self.play(cycle=cycle, start=start, latency=latency))

    def test_slow_motion_is_followed(self):
        self.assert_in_zone(self.play(speed=120.0, seconds=3))

    def test_full_circle_is_pressed_at_once(self):
        landed = self.play(full=True)
        self.assertEqual(len(landed), 1)
        self.assertLess(landed[0][1], 180)

    def test_still_picture_or_background_window_gets_no_key(self):
        self.assertEqual(self.play(start=250, still=True), [])
        self.assertEqual(self.play(foreground=False), [])

    def test_settings_are_validated(self):
        task = AutoSkillDialTask(Mock(), None)
        for key, value in task.default_config.items():
            self.assertIsNone(task.validate_config(key, value))
        for key, value in (("Skill Key", ""), ("Skill Key", "nope"), ("Input Delay (s)", 1),
                           ("Input Delay (s)", True), ("Press Cooldown (s)", -1)):
            self.assertIsNotNone(task.validate_config(key, value))


if __name__ == "__main__":
    unittest.main()
