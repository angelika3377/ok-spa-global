"""Synthetic-window tests: a Qt widget is painted off-screen, grabbed as a QPixmap,
converted to a numpy frame and read by the real vision code — no game involved.

This exercises the same "render -> image -> ndarray -> normalize -> reader" path a
real capture takes, including the BGR channel order the reader expects, scaled
rendering, and privacy masking of a painted UID line.
"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np

from src.daily_rewards_reader import RewardsReader, normalize_frame
from src.screenshot_diagnostic import MASK_PRESETS, diagnose, mask_private
from tests.TestDailyRewards import got, menu, plan_frame, world


def _qt():
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication, QWidget
    return QApplication, QWidget, QImage, QPainter, QColor


def bgr_to_qimage(frame):
    """Build an owning RGB QImage from a contiguous BGR frame (copy inside)."""
    _, _, QImage, _, _ = _qt()
    rgb = np.ascontiguousarray(frame[:, :, ::-1])
    height, width = rgb.shape[:2]
    return QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888).copy()


def qimage_to_bgr(image):
    """Copy any QImage into a contiguous HxWx3 uint8 BGR ndarray (handles row padding)."""
    _, _, QImage, _, _ = _qt()
    converted = image.convertToFormat(QImage.Format.Format_BGR888)
    width, height = converted.width(), converted.height()
    stride = converted.bytesPerLine()
    raw = bytes(converted.constBits())
    rows = np.frombuffer(raw, dtype=np.uint8, count=stride * height).reshape(height, stride)
    return np.ascontiguousarray(rows[:, :width * 3]).reshape(height, width, 3)


def make_canvas(frame, width=None, height=None, overlay_text=None):
    """A plain QWidget that paints the frame (optionally with a UID-like line)."""
    _, QWidget, _, _, _ = _qt()
    image = bgr_to_qimage(frame)
    height = height or image.height()
    width = width or image.width()

    class Canvas(QWidget):
        def paintEvent(self, event):
            from PySide6.QtCore import QRect
            from PySide6.QtGui import QColor, QPainter
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(QRect(0, 0, width, height), image)
            if overlay_text:
                font = painter.font()
                font.setPixelSize(13)
                painter.setFont(font)
                metrics = painter.fontMetrics()
                text_width = metrics.horizontalAdvance(overlay_text)
                left = round(width * 0.025)
                box = QRect(left, height - 20, min(text_width + 8, round(width * 0.08)), 16)
                painter.fillRect(box, QColor(250, 250, 250))
                painter.setPen(QColor(20, 20, 20))
                painter.drawText(box, 0x0084, overlay_text)  # AlignCenter
            painter.end()

    canvas = Canvas()
    canvas.resize(width, height)
    return canvas


class TestSyntheticWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QApplication = _qt()[0]
        cls.app = QApplication.instance() or QApplication([])

    def grab(self, frame, width=None, height=None, overlay_text=None):
        canvas = make_canvas(frame, width, height, overlay_text)
        self.addCleanup(canvas.deleteLater)
        pixmap = canvas.grab()
        self.assertFalse(pixmap.isNull())
        return qimage_to_bgr(pixmap.toImage())

    def test_qimage_conversion_preserves_bgr_channel_order(self):
        _, _, QImage, _, QColor = _qt()
        image = QImage(2, 2, QImage.Format.Format_RGB888)
        image.setPixelColor(0, 0, QColor(10, 20, 30))
        bgr = qimage_to_bgr(image)
        self.assertEqual(bgr.shape, (2, 2, 3))
        self.assertEqual(bgr[0, 0].tolist(), [30, 20, 10])  # B, G, R

    def test_plan_page_painted_by_a_qt_widget_is_read_by_the_reader(self):
        canvas_frame = self.grab(plan_frame(ready=True))
        self.assertEqual(canvas_frame.shape, (720, 1280, 3))
        self.assertEqual(canvas_frame.dtype, np.uint8)
        self.assertIsNotNone(normalize_frame(canvas_frame))
        self.assertEqual(RewardsReader().scene(canvas_frame), "plan")
        report = diagnose(canvas_frame)
        self.assertTrue(report["usable"])
        self.assertEqual(report["checks"]["scene"]["value"], "plan")
        stage = report["checks"]["stage_reward"]["value"]
        self.assertIsInstance(stage, list)
        self.assertEqual(len(stage), 2)

    def test_scaled_render_is_normalized_back_to_1280x720(self):
        canvas_frame = self.grab(plan_frame(ready=True), 1920, 1080)
        self.assertEqual(canvas_frame.shape, (1080, 1920, 3))
        normalized = normalize_frame(canvas_frame)
        self.assertEqual(normalized.shape, (720, 1280, 3))
        report = diagnose(canvas_frame)
        self.assertEqual(report["normalized"], [1280, 720])
        self.assertEqual(report["checks"]["scene"]["value"], "plan")

    def test_world_and_menu_pages_from_qt_paint(self):
        self.assertTrue(diagnose(self.grab(world()))["checks"]["world_hud"]["value"])
        menu_report = diagnose(self.grab(menu()))
        self.assertTrue(menu_report["checks"]["menu"]["value"])
        self.assertEqual(diagnose(self.grab(got()))["checks"]["scene"]["value"], "got")

    def test_painted_uid_line_is_visible_in_grab_and_removed_by_uid_mask(self):
        canvas_frame = self.grab(plan_frame(ready=True), overlay_text="UID 1234567890")
        height, width = canvas_frame.shape[:2]
        x1, y1, x2, y2 = (round(v * s) for v, s in zip(MASK_PRESETS["uid"], (width, height, width, height)))
        label_region = canvas_frame[y1:y2, x1:x2]
        self.assertGreater(int((label_region >= 240).all(axis=2).sum()), 200,
                           "the painted UID line is missing from the grabbed frame")
        masked = mask_private(canvas_frame, (("uid",) + MASK_PRESETS["uid"],))
        self.assertTrue(np.all(masked[y1:y2, x1:x2] == 0),
                        "the UID line must be covered by an opaque solid black box")
        expected = canvas_frame.copy()
        expected[y1:y2, x1:x2] = 0
        self.assertTrue(np.array_equal(masked, expected), "UID masking changed pixels outside its box")


if __name__ == "__main__":
    unittest.main()
