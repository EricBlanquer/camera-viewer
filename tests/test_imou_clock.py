import os
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from app import IMOU_CLOCK_SYNC_SETTING, ImouClockWorker, MainWindow, RtspCamera, imou_account_camera
from dahua import DAHUA_CLOCK_LIMIT_SECONDS, DAHUA_TIME_FORMAT, DahuaClient, DahuaError, clock_offset, correct_clock
from imou import ImouAccount, ImouDevice
from rtsp_tunnel import LocalRtspConnection

START = datetime(2026, 12, 27, 15, 23, 2).timestamp() + 0.3
CAMERA = replace(
    imou_account_camera(ImouAccount("owner@example.com", "application-id"), ImouDevice("device-id", "Cuisine", "0")),
    local_connection=LocalRtspConnection("rtsp://192.168.1.210:554/cam/realmonitor?channel=1&subtype=0"),
)
TARGET = ("192.168.1.210", 0, "admin")


class SimulatedCamera:
    def __init__(self, offset: float, round_trip: float = 0.02) -> None:
        self.now = START
        self.offset = offset
        self.round_trip = round_trip
        self.updates: list[dict] = []

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def call(self, method: str, params: dict | None = None) -> dict:
        self.now += self.round_trip / 2
        reply = {"result": True, "params": None}
        if method == "global.getCurrentTime":
            reply["params"] = {"time": datetime.fromtimestamp(int(self.now + self.offset)).strftime(DAHUA_TIME_FORMAT)}
        else:
            self.updates.append({"method": method, **params})
            self.offset = datetime.strptime(params["time"], DAHUA_TIME_FORMAT).timestamp() - self.now
        self.now += self.round_trip / 2
        return reply


class ImouClockTest(unittest.TestCase):
    def run_with(self, camera: SimulatedCamera, action):
        client = DahuaClient("192.168.1.210", "admin", "secret")
        client.call = camera.call
        with patch("dahua.time.time", side_effect=lambda: camera.now), \
                patch("dahua.time.monotonic", side_effect=lambda: camera.now), \
                patch("dahua.time.sleep", side_effect=camera.sleep):
            return action(client)

    def test_offset_is_measured_when_the_camera_second_changes(self) -> None:
        for offset in (-1.4, 0.0, 0.6, 20.0):
            with self.subTest(offset=offset):
                self.assertAlmostEqual(self.run_with(SimulatedCamera(offset), clock_offset), offset, delta=0.1)

    def test_a_late_clock_is_set_to_the_computer_time(self) -> None:
        camera = SimulatedCamera(-1.4)
        self.assertAlmostEqual(self.run_with(camera, correct_clock), -1.4, delta=0.1)
        self.assertEqual([update["method"] for update in camera.updates], ["global.setCurrentTime"])
        self.assertAlmostEqual(camera.offset, 0, delta=0.05)

    def test_a_clock_within_tolerance_or_in_another_time_zone_is_left_alone(self) -> None:
        for offset in (-0.8, 0.8, DAHUA_CLOCK_LIMIT_SECONDS + 1, -3600):
            with self.subTest(offset=offset):
                camera = SimulatedCamera(offset)
                self.assertIsNone(self.run_with(camera, correct_clock))
                self.assertEqual(camera.updates, [])

    def test_slow_answers_never_set_the_clock(self) -> None:
        camera = SimulatedCamera(-5, 0.6)
        with self.assertRaises(DahuaError):
            self.run_with(camera, correct_clock)
        self.assertEqual(camera.updates, [])

    def test_a_missing_clock_or_refused_update_is_a_camera_error(self) -> None:
        client = DahuaClient("192.168.1.210", "admin", "secret")
        for reply in ({"result": False, "params": None}, {"params": {"time": "unknown"}}, {"params": {}}):
            client.call = Mock(return_value=reply)
            with self.subTest(reply=reply), self.assertRaises(DahuaError):
                client.current_time()
        client.call = Mock(return_value={"result": False})
        with self.assertRaises(DahuaError):
            client.set_current_time(datetime(2026, 12, 27))


class ImouClockWorkerTest(unittest.TestCase):
    def run_worker(self, correction: Mock, password: str | None = "secret") -> None:
        with patch("app.stored_secret", return_value=password), patch("app.DahuaClient", MagicMock()) as self.client, \
                patch("app.correct_clock", correction):
            ImouClockWorker([(CAMERA.uid, "Cuisine", TARGET), ("other", "Salon", TARGET)]).run()

    def test_a_correction_is_logged_and_one_failure_does_not_stop_the_others(self) -> None:
        with self.assertLogs("okam-linux", "INFO") as logs:
            self.run_worker(Mock(side_effect=[DahuaError("unreachable"), -1.41]))
        self.assertEqual([record.getMessage() for record in logs.records], [
            "Unable to check the clock of Cuisine: unreachable", "Set the clock of Salon, which was -1.4 s off",
        ])

    def test_a_correct_clock_is_silent_and_a_missing_password_skips_the_camera(self) -> None:
        with self.assertNoLogs("okam-linux", "INFO"):
            self.run_worker(Mock(return_value=None))
        with self.assertLogs("okam-linux", "WARNING"):
            self.run_worker(Mock(), None)
        self.client.assert_not_called()


class ImouClockScheduleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix="intraswitch_okam_")
        self.settings = QSettings(str(Path(self.directory.name) / "settings.ini"), QSettings.Format.IniFormat)
        with patch("app.QSettings", return_value=self.settings), patch("app.QTimer.singleShot"):
            self.window = MainWindow()
        self.start = patch.object(ImouClockWorker, "start").start()
        self.window.devices = [RtspCamera("rtsp:door", "Door", "rtsp://192.168.1.20/stream"), CAMERA]

    def tearDown(self) -> None:
        self.window.imou_clock_worker = None
        self.window.quit_requested = True
        self.window.close()
        patch.stopall()
        self.directory.cleanup()
        QApplication.setQuitOnLastWindowClosed(True)

    def test_only_displayed_cameras_with_local_access_are_checked_once_at_a_time(self) -> None:
        self.window.sync_imou_clocks()
        self.assertEqual(self.window.imou_clock_worker.cameras, [(CAMERA.uid, "Cuisine", TARGET)])
        self.window.sync_imou_clocks()
        self.assertEqual(self.start.call_count, 1)
        self.window.on_imou_clocks_checked()
        self.window.sync_imou_clocks()
        self.assertEqual(self.start.call_count, 2)
        self.window.on_imou_clocks_checked()
        with patch.object(self.window, "camera_visible", side_effect=lambda uid: uid != CAMERA.uid):
            self.window.sync_imou_clocks()
        self.assertEqual(self.start.call_count, 2)

    def test_standby_and_the_setting_stop_the_checks(self) -> None:
        self.window.standby = True
        self.window.sync_imou_clocks()
        self.window.standby = False
        self.settings.setValue(IMOU_CLOCK_SYNC_SETTING, False)
        self.window.sync_imou_clocks()
        self.start.assert_not_called()

    def test_closing_waits_for_a_running_check(self) -> None:
        self.window.sync_imou_clocks()
        with patch.object(ImouClockWorker, "requestInterruption") as interrupt:
            self.window.quit_requested = True
            self.window.close()
        interrupt.assert_called_once_with()
        self.assertTrue(self.window.close_pending)
        with patch.object(self.window, "close") as close:
            self.window.on_imou_clocks_checked()
        close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
