import io
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtCore import QEvent, QObject, QPointF, QSettings, Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QWidget

from app import (
    REPLAY_LIVE_RETURN_SECONDS, REPLAY_LIVE_RETURN_SETTING, CameraPreview, LocalReplayPane, MainWindow,
    ReplayIdleWatch, RtspCamera,
)


def pointer_move(widget: QWidget) -> None:
    QApplication.sendEvent(widget, QMouseEvent(
        QEvent.Type.MouseMove, QPointF(1, 1), QPointF(1, 1), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    ))


class ReplayLiveReturnTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix="intraswitch_okam_")
        self.settings = QSettings(str(Path(self.directory.name) / "settings.ini"), QSettings.Format.IniFormat)
        with patch("app.QSettings", return_value=self.settings), patch("app.QTimer.singleShot"):
            self.window = MainWindow()
        self.preview_start = patch.object(CameraPreview, "start").start()
        self.garden = SimpleNamespace(name="Jardin", uid="garden")
        self.entrance = RtspCamera("rtsp:entrance", "Entrée", "rtsp://192.0.2.10:8001/0")
        self.window.devices = [self.garden, self.entrance]
        self.window.selected_device = self.garden
        self.window.sync_previews()
        self.preview = self.window.previews[self.entrance.uid]
        self.recording = Path(self.directory.name) / "Entrée_entrance_20261210_150326.mkv"
        self.recording.write_bytes(b"video")

    def tearDown(self) -> None:
        patch.stopall()
        self.window.quit_requested = True
        self.window.close()
        self.directory.cleanup()

    def open_local_replay(self, player: Mock) -> LocalReplayPane:
        player.return_value.stdin = None
        player.return_value.poll.return_value = None
        self.window.open_local_replay(self.entrance)
        replay = self.window.local_replays[self.entrance.uid]
        replay.refresh_recordings()
        return replay

    def test_idle_watch_restarts_on_input_inside_its_pane_only(self) -> None:
        root = QWidget()
        overlay = QWidget(QWidget(root), Qt.WindowType.Tool)
        elsewhere = QWidget()
        expired = Mock()
        watch = ReplayIdleWatch(root, 10_000, expired)
        watch.timer.stop()
        watch.timer = Mock()
        pointer_move(elsewhere)
        watch.timer.start.assert_not_called()
        pointer_move(overlay)
        watch.timer.start.assert_called_once_with()
        watch.stop()
        pointer_move(overlay)
        watch.timer.start.assert_called_once_with()
        expired.assert_not_called()

    def test_idle_watch_waits_for_busy_work_before_expiring(self) -> None:
        root = QWidget()
        expired = Mock()
        busy = Mock(return_value=True)
        watch = ReplayIdleWatch(root, 10_000, expired, busy)
        watch.timer.timeout.emit()
        expired.assert_not_called()
        self.assertTrue(watch.timer.isActive())
        busy.return_value = False
        watch.timer.timeout.emit()
        expired.assert_called_once_with()
        self.assertFalse(watch.timer.isActive())

    def test_idle_local_replay_returns_its_pane_to_live(self) -> None:
        with patch("app.camera_recordings", return_value=[self.recording]), patch("app.subprocess.Popen") as player:
            replay = self.open_local_replay(player)
            self.assertIs(self.preview.video_stack.currentWidget(), replay)
            self.assertEqual(replay.idle_watch.timer.interval(), REPLAY_LIVE_RETURN_SECONDS * 1000)
            replay.idle_watch.timer.timeout.emit()
        self.assertNotIn(self.entrance.uid, self.window.local_replays)
        self.assertIs(self.preview.video_stack.currentWidget(), self.preview.frame)
        player.return_value.terminate.assert_called_once()

    def test_local_replay_stays_open_while_a_camera_clip_is_saved(self) -> None:
        with patch("app.QTimer.singleShot"):
            replay = LocalReplayPane(self.entrance, self.window, live_return_ms=10_000)
        live = Mock()
        replay.live_requested.connect(live)
        replay.remote_worker = SimpleNamespace(saving=threading.Event())
        replay.remote_worker.saving.set()
        replay.idle_watch.timer.timeout.emit()
        live.assert_not_called()
        replay.remote_worker.saving.clear()
        replay.idle_watch.timer.timeout.emit()
        live.assert_called_once_with()
        replay.remote_worker = None
        replay.stop()

    def test_zero_setting_keeps_local_replay_open(self) -> None:
        self.settings.setValue(REPLAY_LIVE_RETURN_SETTING, 0)
        with patch("app.camera_recordings", return_value=[self.recording]), patch("app.subprocess.Popen") as player:
            replay = self.open_local_replay(player)
        self.assertIsNone(replay.idle_watch)
        self.window.close_local_replay(self.entrance.uid)

    def test_idle_camera_card_replay_returns_to_live(self) -> None:
        class Replay(QObject):
            status_changed = pyqtSignal(str)
            playing_changed = pyqtSignal(bool)
            clip_available = pyqtSignal(bool)

            def __init__(self, *args: object) -> None:
                super().__init__()

            def start(self, output: object, moment: object) -> None:
                pass

            def stop(self) -> None:
                pass

        self.window.player = SimpleNamespace(stdin=io.BytesIO())
        with patch("app.ReplayController", Replay), patch.object(self.window, "start_player", return_value=True), patch(
            "app.stored_camera_password", return_value=""
        ), patch.object(self.window, "show_window_without_stream"), patch.object(self.window, "reconnect") as reconnect:
            self.window.enter_replay(None)
            self.assertIsNotNone(self.window.replay)
            self.window.replay_idle_watch.timer.timeout.emit()
            self.assertIsNone(self.window.replay)
            self.assertIsNone(self.window.replay_idle_watch)
            reconnect.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
