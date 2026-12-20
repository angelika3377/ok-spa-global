"""Exercise the upstream capture API without starting Windows sessions or an agent."""
from concurrent.futures import ThreadPoolExecutor
import io
import socket
import threading
import unittest
from unittest.mock import Mock, patch

from ok.child_session.client import AgentClient
from ok.child_session.protocol import AgentError
from ok.device.DeviceManager import DeviceManager
from ok.device.capture_methods import child_session, update
from ok.device.capture_methods.child_session import ChildSessionCaptureMethod, ChildSessionWindow

from src.child_session_capture import install_child_session_capture


class TestChildSessionCapture(unittest.TestCase):
    def setUp(self):
        class Capture(ChildSessionCaptureMethod):
            pass

        self.control = Mock(project_dir="test-project")
        self.control.call.return_value = {"exists": True}
        self.exit_event = threading.Event()
        window = ChildSessionWindow(self.control, self.exit_event)
        self.assertTrue(install_child_session_capture(Capture))
        self.assertTrue(install_child_session_capture(Capture))
        self.capture = Capture(self.control, window, self.exit_event)
        self.frames = self.capture._ok_spa_frames
        self.assertEqual(self.frames.project_dir, "test-project")
        # Keep the real AgentClient request lock, wire format and retry loop.
        self.agent = self.enterContext(patch.object(
            AgentClient, "agent_info", return_value={"pid": 1, "port": 2}))
        self.connect = self.enterContext(patch("ok.child_session.client.socket.create_connection"))
        self.connect.return_value.makefile.return_value = io.BytesIO(b'{}\n')
        self.sock = self.frames._sock = Mock()
        self.frames._reader = Mock()
        self.frames._agent = (1, 2)
        self.addCleanup(self.capture.close)

    def test_window_status_does_not_queue_behind_a_frame(self):
        started, release = threading.Event(), threading.Event()

        def blocked_frame():
            started.set()
            release.wait(5)

        self.frames.frame = blocked_frame
        worker = threading.Thread(target=self.capture.do_get_frame)
        worker.start()
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(self.capture.connected())
            self.control.call.assert_called_once_with("window_info")
            self.assertIs(self.capture.client, self.control)
            self.control.frame.assert_not_called()
            self.assertTrue(worker.is_alive())
        finally:
            release.set()
            worker.join(5)

    def test_no_stale_frame_and_only_frame_client_closed(self):
        first, fresh = object(), object()
        self.frames.frame = Mock(side_effect=[first, None, AgentError("offline"), fresh])
        self.assertIs(self.capture.do_get_frame(), first)
        self.assertIsNone(self.capture.do_get_frame())
        self.assertIsNone(self.capture.do_get_frame())
        self.assertEqual(self.capture._ok_spa_empty_frames, 2)
        self.assertIs(self.capture.do_get_frame(), fresh)
        self.assertEqual(self.capture._ok_spa_empty_frames, 0)
        self.capture.close()
        self.capture.close()
        self.assertIsNone(self.capture.do_get_frame())
        self.sock.close.assert_called_once_with()
        self.control.close.assert_not_called()

    def _close_while_blocked(self, operation, resume):
        """Pause one phase of a real frame request, then retire its capture."""
        started, release = threading.Event(), threading.Event()

        def blocked():
            started.set()
            if not release.wait(5):
                raise AssertionError("frame was never released")
            return resume()

        operation.side_effect = blocked
        with ThreadPoolExecutor(max_workers=2) as pool:
            worker = pool.submit(self.capture.do_get_frame)
            try:
                self.assertTrue(started.wait(2))
                pool.submit(self.capture.close).result(timeout=1)
                self.assertFalse(worker.done())
                self.assertIsNone(self.capture.do_get_frame())
            finally:
                release.set()
            self.assertIsNone(worker.result(timeout=2))
        self.assertIsNone(self.frames._sock)
        self.assertIsNone(self.frames._reader)
        self.sock.close.assert_called_once()

    def test_close_during_read_does_not_wait_or_retry(self):
        def interrupted():
            raise ConnectionError("interrupted frame")

        self._close_while_blocked(self.frames._reader.readline, interrupted)
        self.agent.assert_called_once()
        self.sock.sendall.assert_called_once()
        self.sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        self.connect.assert_not_called()

    def test_close_after_client_lookup_prevents_a_late_request(self):
        frame = self.frames.frame
        self.frames.frame = Mock()
        self._close_while_blocked(self.frames.frame, frame)
        self.agent.assert_not_called()
        self.connect.assert_not_called()
        self.sock.sendall.assert_not_called()

    def test_close_during_agent_lookup_does_not_open_a_socket(self):
        self._close_while_blocked(self.agent, lambda: {"pid": 3, "port": 4})
        self.connect.assert_not_called()

    def test_close_during_handshake_prevents_sending_frame_command(self):
        self.frames._agent = None
        pending = self.connect.return_value
        reader = pending.makefile.return_value = Mock()
        self._close_while_blocked(reader.readline, lambda: b'{}\n')
        pending.sendall.assert_called_once()
        self.assertIn(b'"hello"', pending.sendall.call_args.args[0])
        pending.close.assert_called_once()

    def test_shutdown_signals_peer_before_peer_releases_read(self):
        local, peer = socket.socketpair()
        with local, peer, ThreadPoolExecutor(max_workers=2) as pool:
            local.settimeout(5)
            peer.settimeout(2)
            self.frames._sock = local
            self.frames._reader = local.makefile("rb")
            worker = pool.submit(self.capture.do_get_frame)
            with peer.makefile("rb") as requests:
                self.assertIn(b'"frame"', requests.readline())
                pool.submit(self.capture.close).result(timeout=1)
                self.assertEqual(requests.readline(), b"")
            # Windows may finish the pending read only when the peer closes.
            peer.close()
            self.assertIsNone(worker.result(timeout=2))
        self.connect.assert_not_called()
        self.assertIsNone(self.frames._sock)
        self.assertIsNone(self.frames._reader)

    def test_late_reply_is_discarded_after_close(self):
        self.frames._reader.read.return_value = b"abc"
        self._close_while_blocked(self.frames._reader.readline, lambda: b'{"w":1,"h":1,"len":3}\n')
        self.connect.assert_not_called()

    def test_normal_retry_then_switch_back_and_exit(self):
        class DesktopCapture:
            def __init__(self, hwnd):
                self.close = Mock()

        manager = object.__new__(DeviceManager)
        manager.child_session_config = {"resolution": (1920, 1080)}
        manager.windows_capture_config = {"capture_method": ["BitBlt"]}
        manager.config = {"capture": "BitBlt"}
        manager.exit_event = self.exit_event
        manager.interaction = None
        manager._child_session_client = self.control
        manager._pc_hwnd_window = Mock()
        manager.hwnd_window = self.capture.hwnd_window
        manager.capture_method = self.capture
        self.frames._reader.readline.side_effect = ConnectionError("transient")
        reply = b'{"w":1,"h":1,"len":3}\nabc'
        self.connect.return_value.makefile.return_value = io.BytesIO(b'{}\n' + reply)
        self.assertEqual(self.capture.do_get_frame().tobytes(), b"abc")
        self.connect.assert_called_once()
        with patch.object(update, "BitBltCaptureMethod", DesktopCapture):
            manager.use_windows_capture()
        desktop = manager.capture_method
        self.assertIsInstance(desktop, DesktopCapture)
        self.assertIsNone(self.capture.do_get_frame())
        self.connect.return_value.close.assert_called_once()

        manager.config["capture"] = "ChildSession"
        with patch.object(child_session, "ChildSessionCaptureMethod", type(self.capture)):
            manager.use_windows_capture()
        desktop.close.assert_called_once()
        fresh = manager.capture_method
        self.assertIsNot(fresh._ok_spa_frames, self.frames)
        new_socket = self.connect.return_value = Mock()
        new_socket.makefile.return_value = io.BytesIO(b'{}\n' + reply)
        self.assertEqual(fresh.do_get_frame().tobytes(), b"abc")
        manager.close()
        self.assertIsNone(manager.capture_method)
        self.assertIsNone(fresh.do_get_frame())
        new_socket.close.assert_called_once()
        self.control.close.assert_not_called()
