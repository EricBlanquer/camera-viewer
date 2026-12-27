import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from app import (
    DETECTION_MENU_LIMIT, DETECTION_NOTIFICATIONS_SETTING, MainWindow, RtspCamera, detection_time_label,
)
from local_detection import DetectionEvent

ENTRANCE = RtspCamera("rtsp:entrance", "Entrée & porche", "rtsp://192.0.2.10:8001/0")
KITCHEN = RtspCamera("rtsp:kitchen", "Cuisine", "rtsp://192.0.2.11:8001/0")
GARDEN = SimpleNamespace(name="Jardin", uid="garden")


def detection(camera: object, moment: datetime, *classes: str) -> DetectionEvent:
    return DetectionEvent(camera.uid, camera.name, moment, moment + timedelta(seconds=4), classes, .8,
                          Path("/unused/event.mkv"), moment - timedelta(seconds=5))


class DetectionsMenuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix="intraswitch_okam_")
        self.settings = QSettings(str(Path(self.directory.name) / "settings.ini"), QSettings.Format.IniFormat)
        with patch("app.QSettings", return_value=self.settings), patch("app.QTimer.singleShot"):
            self.window = MainWindow()
        if self.window.tray is None:
            self.window.create_tray()
        self.window.devices = [KITCHEN, GARDEN, ENTRANCE]
        self.window.selected_device = GARDEN
        self.events: dict[str, list[DetectionEvent]] = {}
        self.now = datetime.now().replace(microsecond=0)
        patch("app.load_events", side_effect=lambda uid: self.events.get(uid, [])).start()

    def tearDown(self) -> None:
        patch.stopall()
        self.window.quit_requested = True
        self.window.close()
        self.directory.cleanup()
        QApplication.setQuitOnLastWindowClosed(True)

    def open_menu(self) -> list:
        self.window.detections_menu.aboutToShow.emit()
        return self.window.detections_menu.actions()

    def label(self, moment: datetime, description: str) -> str:
        return f"{detection_time_label(moment, datetime.now())} · {description}"

    def test_each_camera_lists_its_detections_newest_first(self) -> None:
        older, newer = self.now - timedelta(minutes=9), self.now - timedelta(minutes=2)
        self.events = {
            ENTRANCE.uid: [detection(ENTRANCE, older, "person"), detection(ENTRANCE, newer, "animal", "person")],
            GARDEN.uid: [detection(GARDEN, older, "animal")],
        }
        cameras = self.open_menu()
        self.assertEqual([action.text() for action in cameras], ["Entrée && porche · 2", "Jardin · 1"])
        self.assertEqual([action.text() for action in cameras[0].menu().actions()],
                         [self.label(newer, "animal, person"), self.label(older, "person")])

    def test_a_menu_entry_opens_its_own_detection(self) -> None:
        older, newer = (detection(ENTRANCE, self.now - timedelta(minutes=age), "person") for age in (9, 2))
        self.events = {ENTRANCE.uid: [older, newer]}
        entries = self.open_menu()[0].menu().actions()
        with patch.object(self.window, "show_window"), patch.object(self.window, "select_camera") as select:
            self.window.device_accounts = {ENTRANCE.uid: "rtsp"}
            entries[1].trigger()
        self.assertIs(self.window.pending_local_detection, older)
        select.assert_called_once_with("rtsp", ENTRANCE.uid)

    def test_a_long_list_ends_with_the_detections_before_it(self) -> None:
        events = [detection(ENTRANCE, self.now - timedelta(minutes=age), "person")
                  for age in range(DETECTION_MENU_LIMIT + 3, 0, -1)]
        self.events = {ENTRANCE.uid: events}
        camera = self.open_menu()[0]
        entries = camera.menu().actions()
        self.assertEqual(camera.text(), f"Entrée && porche · {DETECTION_MENU_LIMIT + 3}")
        self.assertEqual(len(entries), DETECTION_MENU_LIMIT + 1)
        self.assertEqual(entries[-1].text(), "3 earlier...")
        with patch.object(self.window, "show_window"), patch.object(self.window, "select_camera"):
            self.window.device_accounts = {ENTRANCE.uid: "rtsp"}
            entries[-1].trigger()
        self.assertIs(self.window.pending_local_detection, events[2])

    def test_recent_card_detections_join_the_local_ones(self) -> None:
        recent, expired = self.now - timedelta(minutes=5), self.now - timedelta(hours=25)
        local = self.now - timedelta(minutes=9)
        self.events = {GARDEN.uid: [detection(GARDEN, local, "animal")]}
        self.window.on_detections_listed([f"{moment:%Y%m%d%H%M%S}_011.mp4" for moment in (expired, recent)])
        entries = self.open_menu()[0].menu().actions()
        self.assertEqual([action.text() for action in entries],
                         [self.label(recent, "microSD recording"), self.label(local, "animal")])
        with patch.object(self.window, "open_camera_sd_replay") as replay:
            entries[0].trigger()
        replay.assert_called_once_with(GARDEN, recent)

    def test_the_menu_is_rebuilt_each_time_it_opens(self) -> None:
        self.assertEqual([(action.text(), action.isEnabled()) for action in self.open_menu()],
                         [("No detections in the last 24 hours", False)])
        self.events = {KITCHEN.uid: [detection(KITCHEN, self.now, "person")]}
        self.assertEqual([action.text() for action in self.open_menu()], ["Cuisine · 1"])
        self.events = {}
        self.assertEqual([action.text() for action in self.open_menu()], ["No detections in the last 24 hours"])

    def test_labels_name_the_day_only_before_today(self) -> None:
        now = datetime(2026, 12, 27, 15, 22)
        self.assertEqual(detection_time_label(datetime(2026, 12, 27, 0, 0, 1), now), "00:00:01")
        self.assertEqual(detection_time_label(datetime(2026, 12, 26, 23, 59, 59), now), "26/12 23:59:59")

    def test_desktop_notifications_are_sent_only_when_enabled(self) -> None:
        event = detection(ENTRANCE, self.now, "person")
        with patch.object(self.window.notifier, "notify") as notify, patch.object(self.window, "show_notice") as notice:
            self.window.on_local_detection_ready(event)
            notify.assert_not_called()
            notice.assert_called_once()
            self.settings.setValue(DETECTION_NOTIFICATIONS_SETTING, True)
            self.window.on_local_detection_ready(event)
            notify.assert_called_once()


if __name__ == "__main__":
    unittest.main()
