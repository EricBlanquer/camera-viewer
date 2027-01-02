import os
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QModelIndex, QSettings, QSize, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from app import DETECTION_NOTIFICATIONS_SETTING, LocalReplayPane, MainWindow, RtspCamera
from detections_window import (
    ALL_CAMERAS_LABEL, IMAGE_CACHE_LIMIT, TILE_MINIMUM_WIDTH, DetectionsWindow, day_label, detection_image,
)
from local_detection import (
    DetectionEvent, attach_cover, camera_key, detection_days, load_day_events, load_events, read_cover, save_event,
)

TODAY = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
ENTRANCE = RtspCamera("rtsp:entrance", "Entrée", "rtsp://192.0.2.10:8001/0")
KITCHEN = RtspCamera("rtsp:kitchen", "Cuisine", "rtsp://192.0.2.11:8001/0")
CAMERAS = {"Cuisine": frozenset({KITCHEN.uid}), "Entrée": frozenset({ENTRANCE.uid})}


def cover_image(color: str = "red") -> bytes:
    image = QImage(640, 360, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPG")
    return bytes(data)


class DetectionStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix="intraswitch_camera_detections_test_")
        self.root = Path(self.directory.name) / "Detections"
        self.root.mkdir()
        self.settings = QSettings(str(Path(self.directory.name) / "settings.ini"), QSettings.Format.IniFormat)
        patch("local_detection.event_directory", return_value=self.root).start()

    def tearDown(self) -> None:
        patch.stopall()
        self.directory.cleanup()
        QApplication.setQuitOnLastWindowClosed(True)

    def store(self, camera: RtspCamera, moment: datetime, *classes: str, status: str = "ready") -> DetectionEvent:
        day = self.root / f"{moment:%Y-%m-%d}"
        metadata = day / ".metadata" / camera_key(camera.uid)
        metadata.mkdir(parents=True, exist_ok=True)
        clip = day / f"{camera_key(camera.uid)}_{moment:%H%M%S}.mkv"
        clip.write_bytes(b"")
        event = DetectionEvent(camera.uid, camera.name, moment, moment + timedelta(seconds=4), classes or ("person",),
                               .8, clip, moment - timedelta(seconds=10))
        save_event(metadata / f"{moment:%H%M%S}.json", event, status)
        return event


class StoredDetectionTest(DetectionStore):
    def test_days_and_their_detections_are_listed_newest_first(self) -> None:
        older = self.store(ENTRANCE, TODAY - timedelta(days=40), "animal")
        first, second = self.store(KITCHEN, TODAY), self.store(ENTRANCE, TODAY + timedelta(minutes=1))
        self.store(ENTRANCE, TODAY + timedelta(minutes=2), status="pending")
        self.store(ENTRANCE, TODAY + timedelta(minutes=3)).clip.unlink()
        (self.root / "2025-03-holiday").mkdir()
        self.assertEqual(detection_days(), [TODAY.date(), older.first.date()])
        self.assertEqual(load_day_events(TODAY.date()), [second, first])
        self.assertEqual(load_day_events(older.first.date()), [older])
        self.assertEqual(load_events(ENTRANCE.uid, TODAY + timedelta(hours=1)), [second])

    def test_an_invalid_description_is_skipped(self) -> None:
        event = self.store(ENTRANCE, TODAY)
        (self.root / f"{TODAY:%Y-%m-%d}" / ".metadata" / camera_key(ENTRANCE.uid) / "broken.json").write_text("{")
        with self.assertLogs("okam-linux.local_detection", "WARNING"):
            self.assertEqual(load_day_events(TODAY.date()), [event])

    def test_the_embedded_image_is_read_without_decoding_the_video(self) -> None:
        plain, covered = Path(self.directory.name) / "plain.mkv", Path(self.directory.name) / "covered.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=64x36:r=5:d=1", str(plain)],
                       check=True, timeout=30)
        image = cover_image()
        attach_cover(plain, covered, image, 0)
        self.assertEqual(read_cover(covered), image)
        self.assertEqual(detection_image(covered).size(), QSize(480, 270))
        self.assertIsNone(read_cover(plain))
        self.assertTrue(detection_image(plain).isNull())
        for size in (0, 3, 60, 400):
            with self.subTest(size=size):
                plain.write_bytes(covered.read_bytes()[:size])
                self.assertTrue(detection_image(plain).isNull())
        with self.assertLogs("okam-linux.detections_window", "WARNING"):
            self.assertTrue(detection_image(Path(self.directory.name) / "missing.mkv").isNull())


class DetectionsWindowTest(DetectionStore):
    def setUp(self) -> None:
        super().setUp()
        self.image = patch("detections_window.read_cover", return_value=cover_image()).start()
        self.window = DetectionsWindow(self.settings)
        self.opened: list[DetectionEvent] = []
        self.window.detection_opened.connect(self.opened.append)

    def tearDown(self) -> None:
        self.window.close()
        super().tearDown()

    def labels(self) -> list[str]:
        model = self.window.model
        return [model.index(row).data() for row in range(model.rowCount())]

    def choose(self, camera: str) -> None:
        next(button for button in self.window.filter_group.buttons() if button.property("camera") == camera).click()

    def checked(self) -> list[str]:
        return [button.property("camera") for button in self.window.filter_group.buttons() if button.isChecked()]

    def load_all(self) -> None:
        while self.window.model.canFetchMore(QModelIndex()):
            self.window.model.fetchMore(QModelIndex())

    def test_detections_are_grouped_by_day_and_older_days_follow(self) -> None:
        self.store(ENTRANCE, TODAY, "animal", "person")
        self.store(KITCHEN, TODAY - timedelta(minutes=1))
        self.store(ENTRANCE, TODAY - timedelta(days=1), "animal")
        self.window.show_cameras(CAMERAS)
        self.assertEqual(self.labels()[:3], ["Today · 2", "12:00:00 · Entrée · animal, person", "11:59:00 · Cuisine · person"])
        self.load_all()
        self.assertEqual(self.labels()[3:], ["Yesterday · 1", "12:00:00 · Entrée · animal"])

    def test_choosing_a_camera_keeps_only_its_detections_across_days(self) -> None:
        self.store(ENTRANCE, TODAY)
        self.store(KITCHEN, TODAY - timedelta(days=3))
        self.window.show_cameras(CAMERAS)
        self.choose("Cuisine")
        self.assertEqual(self.labels()[1:], ["12:00:00 · Cuisine · person"])
        self.assertFalse(self.window.empty.isVisible())
        self.window.close()
        self.window.show_cameras(CAMERAS)
        self.assertEqual(len(self.labels()), 2)
        self.window.show_cameras({"Entrée": CAMERAS["Entrée"]})
        self.assertEqual(self.checked(), [ALL_CAMERAS_LABEL])
        self.load_all()
        self.assertEqual(len(self.labels()), 4)

    def test_several_cameras_are_shown_together(self) -> None:
        garden = RtspCamera("rtsp:garden", "Jardin", "rtsp://192.0.2.12:8001/0")
        for minute, camera in enumerate((ENTRANCE, KITCHEN, garden)):
            self.store(camera, TODAY + timedelta(minutes=minute))
        self.window.show_cameras({**CAMERAS, "Jardin": frozenset({garden.uid})})
        for camera, checked, count in (
                ("Entrée", ["Entrée"], 1), ("Jardin", ["Entrée", "Jardin"], 2), ("Entrée", ["Jardin"], 1),
                ("Jardin", [ALL_CAMERAS_LABEL], 3), (ALL_CAMERAS_LABEL, [ALL_CAMERAS_LABEL], 3),
                ("Cuisine", ["Cuisine"], 1), ("Entrée", ["Cuisine", "Entrée"], 2), (ALL_CAMERAS_LABEL, [ALL_CAMERAS_LABEL], 3)):
            with self.subTest(camera=camera, checked=checked):
                self.choose(camera)
                self.assertEqual(self.checked(), checked)
                self.assertEqual(len(self.labels()) - 1, count)
        self.choose("Entrée")
        self.choose("Jardin")
        self.window.add_detection(self.store(KITCHEN, TODAY + timedelta(minutes=8)))
        self.window.add_detection(self.store(garden, TODAY + timedelta(minutes=9)))
        self.assertEqual(self.labels(), ["Today · 3", "12:09:00 · Jardin · person", "12:02:00 · Jardin · person",
                                         "12:00:00 · Entrée · person"])

    def test_a_camera_without_detections_shows_a_message(self) -> None:
        self.store(ENTRANCE, TODAY)
        self.window.show_cameras(CAMERAS)
        self.choose("Cuisine")
        self.assertTrue(self.window.empty.isVisible())
        self.assertFalse(self.window.view.isVisible())
        self.window.add_detection(self.store(KITCHEN, TODAY))
        self.assertFalse(self.window.empty.isVisible())
        self.assertTrue(self.window.view.isVisible())

    def test_click_and_enter_each_open_a_detection_once(self) -> None:
        newest, oldest = self.store(ENTRANCE, TODAY), self.store(ENTRANCE, TODAY - timedelta(minutes=1))
        self.window.show_cameras(CAMERAS)
        view, model = self.window.view, self.window.model
        for row in (0, 1):
            QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=view.visualRect(model.index(row)).center())
        self.assertEqual(self.opened, [newest])
        QTest.keyClick(view, Qt.Key.Key_Right)
        QTest.keyClick(view, Qt.Key.Key_Return)
        self.assertEqual(self.opened, [newest, oldest])

    def test_tiles_fill_the_width_at_every_window_size(self) -> None:
        for minute in range(4):
            self.store(ENTRANCE, TODAY + timedelta(minutes=minute))
        self.window.show_cameras(CAMERAS)
        view, model = self.window.view, self.window.model
        for width in (760, 900, 1040, 1180):
            with self.subTest(width=width):
                self.window.resize(width, 700)
                self.application.processEvents()
                columns = view.viewport().width() // TILE_MINIMUM_WIDTH
                tops = [view.visualRect(model.index(row)).top() for row in range(1, 5)]
                self.assertEqual(tops.count(tops[0]), min(4, columns))
                self.assertGreater(tops[0], view.visualRect(model.index(0)).top())

    def test_images_are_loaded_once_and_released_with_the_window(self) -> None:
        event = self.store(ENTRANCE, TODAY)
        self.window.show_cameras(CAMERAS)
        self.application.processEvents()
        self.window.view.viewport().repaint()
        self.window.model.pool.waitForDone()
        self.application.processEvents()
        self.assertFalse(self.window.model.images[event.clip].isNull())
        self.window.view.viewport().repaint()
        self.window.view.viewport().repaint()
        self.image.assert_called_once_with(event.clip)
        for number in range(IMAGE_CACHE_LIMIT + 5):
            self.window.model.store_image(Path(str(number)), QImage())
        self.assertEqual(len(self.window.model.images), IMAGE_CACHE_LIMIT)
        self.window.close()
        self.assertEqual((self.window.model.rows, len(self.window.model.images)), ([], 0))

    def test_a_new_detection_takes_its_place_in_the_open_window_only(self) -> None:
        self.window.add_detection(self.store(KITCHEN, TODAY - timedelta(days=1)))
        self.assertEqual(self.labels(), [])
        self.window.show_cameras(CAMERAS)
        self.window.add_detection(self.store(ENTRANCE, TODAY + timedelta(minutes=5)))
        late = self.store(KITCHEN, TODAY + timedelta(minutes=1))
        self.window.add_detection(late)
        self.window.add_detection(late)
        self.assertEqual(self.labels(), ["Today · 2", "12:05:00 · Entrée · person", "12:01:00 · Cuisine · person",
                                         "Yesterday · 1", "12:00:00 · Cuisine · person"])
        self.choose("Entrée")
        self.window.add_detection(self.store(KITCHEN, TODAY + timedelta(minutes=6)))
        self.assertEqual(self.labels(), ["Today · 1", "12:05:00 · Entrée · person"])

    def test_the_window_keeps_its_size(self) -> None:
        self.window.show_cameras(CAMERAS)
        self.window.resize(812, 640)
        self.application.processEvents()
        QTest.keyClick(self.window.view, Qt.Key.Key_Escape)
        self.assertFalse(self.window.isVisible())
        self.assertEqual(DetectionsWindow(self.settings).size(), QSize(812, 640))

    def test_day_labels(self) -> None:
        today = date(2026, 12, 27)
        self.assertEqual(day_label(today, today), "Today")
        self.assertEqual(day_label(date(2026, 12, 26), today), "Yesterday")
        self.assertEqual(day_label(date(2026, 12, 25), today), "Friday 25 December 2026")


class DetectionsApplicationTest(DetectionStore):
    def setUp(self) -> None:
        super().setUp()
        with patch("app.QSettings", return_value=self.settings), patch("app.QTimer.singleShot"):
            self.window = MainWindow()
        if self.window.tray is None:
            self.window.create_tray()
        self.window.devices = [
            KITCHEN, ENTRANCE, SimpleNamespace(uid="garden", name="Jardin"),
            RtspCamera("rtsp:lens-1", "Maison 1", "", provider="v380", device_uid="v380:1", lens=0),
            RtspCamera("rtsp:lens-2", "Maison 2", "", provider="v380", device_uid="v380:1", lens=1),
        ]
        self.window.selected_device = ENTRANCE

    def tearDown(self) -> None:
        self.window.quit_requested = True
        self.window.close()
        super().tearDown()

    def open_window(self) -> DetectionsWindow:
        action = next(action for action in self.window.tray.contextMenu().actions() if action.text() == "Detections...")
        action.trigger()
        return self.window.detections_window

    def test_the_tray_opens_one_window_listing_every_camera_once(self) -> None:
        detections = self.open_window()
        self.assertTrue(detections.isVisible())
        self.assertEqual(detections.cameras, {
            "Cuisine": frozenset({KITCHEN.uid}), "Entrée": frozenset({ENTRANCE.uid}), "Jardin": frozenset({"garden"}),
            "Maison": frozenset({"rtsp:lens-1", "rtsp:lens-2"}),
        })
        self.assertIs(self.open_window(), detections)

    def test_a_displayed_camera_plays_in_its_pane_and_another_one_in_the_default_player(self) -> None:
        displayed, hidden = self.store(ENTRANCE, TODAY), self.store(KITCHEN, TODAY)
        detections = self.open_window()
        with patch.object(self.window, "open_local_detection") as pane, \
                patch("app.QDesktopServices.openUrl") as player:
            detections.detection_opened.emit(displayed)
            pane.assert_called_once_with(displayed)
            player.assert_not_called()
            detections.detection_opened.emit(hidden)
            pane.assert_called_once()
        self.assertEqual(player.call_args.args[0].toLocalFile(), str(hidden.clip))

    def test_a_new_detection_reaches_the_open_window_and_notifies_only_when_enabled(self) -> None:
        detections = self.open_window()
        with patch.object(self.window.notifier, "notify") as notify, patch.object(self.window, "show_notice") as notice:
            self.window.on_local_detection_ready(self.store(ENTRANCE, TODAY))
            self.assertEqual(len(detections.model.rows), 2)
            notify.assert_not_called()
            notice.assert_called_once()
            self.settings.setValue(DETECTION_NOTIFICATIONS_SETTING, True)
            self.window.on_local_detection_ready(self.store(ENTRANCE, TODAY + timedelta(minutes=1)))
            notify.assert_called_once()

    def test_the_window_stays_above_a_fullscreen_viewer_only(self) -> None:
        self.window.window_hints = hints = Mock()
        hints.frame_margins.return_value = None
        hints.work_areas.return_value = []
        self.window.reconnect = lambda: None
        self.window.show()
        self.window.toggle_fullscreen()
        detections = self.open_window()
        hints.set_keep_above.assert_called_with(True, detections)
        self.window.hide_to_tray()
        hints.set_keep_above.assert_called_with(False, detections)
        self.window.show_window()
        self.application.processEvents()
        hints.set_keep_above.assert_called_with(True, detections)
        self.window.toggle_fullscreen()
        hints.set_keep_above.assert_called_with(False, detections)
        self.window.window_hints = None

    def test_quitting_closes_the_window(self) -> None:
        detections = self.open_window()
        self.window.quit_requested = True
        self.window.close()
        self.assertFalse(detections.isVisible())

    def test_an_earlier_excerpt_stops_at_its_end_and_plays_again_from_its_beginning(self) -> None:
        event = self.store(ENTRANCE, TODAY - timedelta(days=12))
        recent = self.store(ENTRANCE, datetime.now().replace(microsecond=0) - timedelta(minutes=9))
        latest = self.store(ENTRANCE, datetime.now().replace(microsecond=0) - timedelta(minutes=5))
        parent = QWidget()
        with patch("app.camera_recordings", return_value=[]), \
                patch("app.mpv_request", return_value=(True, True)), \
                patch.object(LocalReplayPane, "start_replay_player") as start:
            pane = LocalReplayPane(ENTRANCE, parent, initial_detection=event)
            pane.refresh_recordings()
            pane.continue_after_end(event.clip)
            self.assertEqual(pane.current_path, event.clip)
            start.assert_called_once()
            pane.toggle_playing()
            self.assertEqual((pane.current_path, pane.pending_seek, start.call_count), (event.clip, 0, 2))
            pane.play_detection(recent)
            pane.continue_after_end(recent.clip)
            self.assertEqual(pane.current_path, latest.clip)
            pane.stop()
        parent.close()

    def test_detections_cover_the_kept_recordings_of_a_camera_that_was_off(self) -> None:
        start = datetime.now().replace(microsecond=0) - timedelta(days=3)
        forgotten = self.store(ENTRANCE, start - timedelta(hours=1))
        event = self.store(ENTRANCE, start + timedelta(minutes=3))
        recordings = [Path(f"Entrance_{moment:%Y%m%d_%H%M%S}.mkv")
                      for moment in (start, start + timedelta(minutes=10), datetime.now() - timedelta(minutes=5))]
        parent = QWidget()
        with patch("app.camera_recordings", return_value=recordings), \
                patch("app.mpv_request", return_value=(True, True)), \
                patch.object(LocalReplayPane, "start_replay_player"):
            pane = LocalReplayPane(ENTRANCE, parent, initial_detection=event)
            pane.refresh_recordings()
            self.assertEqual(pane.recordings, [recordings[0], event.clip, *recordings[1:]])
            self.assertNotIn(forgotten.clip, pane.recordings)
            self.assertEqual(pane.current_path, event.clip)
            for expected in recordings[1:]:
                pane.continue_after_end(pane.current_path)
                self.assertEqual(pane.current_path, expected)
            pane.stop()
        parent.close()

    def test_previous_and_next_play_whole_excerpts_in_order_even_before_the_detection(self) -> None:
        start = datetime.now().replace(microsecond=0) - timedelta(minutes=9)
        first, second, third = (self.store(ENTRANCE, start + timedelta(seconds=seconds)) for seconds in (0, 3, 60))
        parent = QWidget()
        with patch("app.camera_recordings", return_value=[]), patch.object(LocalReplayPane, "start_replay_player"):
            pane = LocalReplayPane(ENTRANCE, parent, initial_detection=second)
            pane.refresh_recordings()
            for event, direction, expected in ((second, 1, third), (second, -1, first), (third, -1, second)):
                with self.subTest(event=event.first, direction=direction):
                    pane.play_detection(event)
                    with patch.object(pane, "displayed_moment", return_value=event.first - timedelta(seconds=10)):
                        pane.jump_detection(direction)
                    self.assertEqual((pane.current_path, pane.pending_seek), (expected.clip, 0))
            with patch.object(pane, "displayed_moment", return_value=second.first + timedelta(seconds=3)):
                pane.jump_detection(-1)
            self.assertEqual(pane.current_path, second.clip)
            pane.stop()
        parent.close()

    def test_playback_reaches_a_detection_from_an_earlier_day_and_its_neighbours(self) -> None:
        earlier = TODAY - timedelta(days=12)
        previous, event = self.store(ENTRANCE, earlier - timedelta(hours=1)), self.store(ENTRANCE, earlier)
        recent = self.store(ENTRANCE, datetime.now().replace(microsecond=0) - timedelta(minutes=5))
        parent = QWidget()
        with patch("app.camera_recordings", return_value=[]), \
                patch.object(LocalReplayPane, "start_replay_player") as start:
            pane = LocalReplayPane(ENTRANCE, parent, initial_detection=event)
            pane.refresh_recordings()
            start.assert_called_once_with(str(event.clip))
            self.assertEqual(pane.pending_seek, 0)
            pane.refresh_recordings()
            start.assert_called_once()
            self.assertEqual(pane.recordings, [previous.clip, event.clip, recent.clip])
            with patch.object(pane, "displayed_moment", Mock(return_value=event.first)):
                pane.jump_detection(-1)
            self.assertEqual(pane.current_path, previous.clip)
            event.clip.unlink()
            pane.refresh_recordings()
            pane.play_detection(event)
            self.assertEqual(pane.current_path, previous.clip)
            pane.stop()
        parent.close()


if __name__ == "__main__":
    unittest.main()
