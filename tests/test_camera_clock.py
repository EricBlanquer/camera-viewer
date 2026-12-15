import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtCore import QSettings

from app import (
    CAMERA_CLOCK_RESPONSE_COMMAND, CAMERA_CLOCK_RETRY_SECONDS, CAMERA_CLOCK_SYNC_SETTING, CAMERA_STATUS_PATH,
    StreamWorker, camera_clock_offset, camera_clock_path, link_camera_clock,
)

PARIS_WINTER = SimpleNamespace(tm_gmtoff=3600)
NOW = 1797364960.4
CLOCK_REQUEST = "set_datetime.cgi?tz=-3600&ntp_enable=1&ntp_svr=time.windows.com&now=1797364960&"


def camera_status(offset: int) -> dict[str, str]:
    return {"now": str(int(NOW) + 3600 + offset)}


class CameraClockTest(unittest.TestCase):
    def setUp(self) -> None:
        self.worker = StreamWorker(SimpleNamespace(uid="garden", name="Jardin", device_password=""), "", io.BytesIO())
        self.clock = 100.0
        self.result: tuple[int, int] | None = (CAMERA_CLOCK_RESPONSE_COMMAND, 0)
        self.status = camera_status(20)

    def requests(self, action) -> list[str]:
        sent: list[str] = []
        with patch("app.make_cgi_request", side_effect=lambda path, user, password: path), \
                patch("app.write_command", side_effect=lambda session, request: sent.append(request)), \
                patch("app.read_response_fields", side_effect=lambda *arguments: self.status), \
                patch("app.read_command_result", side_effect=lambda *arguments, **options: self.result), \
                patch("app.time.localtime", return_value=PARIS_WINTER), \
                patch("app.time.time", return_value=NOW), \
                patch("app.time.monotonic", side_effect=lambda: self.clock):
            action()
        return sent

    def check(self) -> list[str]:
        return self.requests(lambda: self.worker._check_clock(Mock(), "admin", "password", self.status, NOW))

    def test_offset_compares_the_camera_local_time_with_this_computer(self) -> None:
        with patch("app.time.localtime", return_value=PARIS_WINTER):
            self.assertAlmostEqual(camera_clock_offset(camera_status(20), NOW), 19.6, places=3)
            self.assertAlmostEqual(camera_clock_offset(camera_status(0), NOW), -0.4, places=3)
            self.assertIsNone(camera_clock_offset({}, NOW))
            self.assertIsNone(camera_clock_offset({"now": "unknown"}, NOW))

    def test_clock_path_sends_utc_time_and_the_local_offset(self) -> None:
        with patch("app.time.localtime", return_value=PARIS_WINTER):
            self.assertEqual(camera_clock_path(NOW), CLOCK_REQUEST)
        with patch("app.time.localtime", return_value=SimpleNamespace(tm_gmtoff=7200)):
            self.assertIn("tz=-7200&", camera_clock_path(NOW))

    def test_a_drifted_camera_clock_is_set_once(self) -> None:
        with self.assertLogs("okam-linux", "INFO") as logs:
            self.assertEqual(self.check(), [CLOCK_REQUEST])
        self.assertIn("Set the clock of Jardin, which was +20 s off", logs.output[0])
        self.assertEqual(self.check(), [])

    def test_a_camera_clock_within_tolerance_is_left_alone(self) -> None:
        self.status = camera_status(2)
        self.assertEqual(self.check(), [])
        self.status = camera_status(-2)
        self.assertEqual(self.check(), [])

    def test_a_late_camera_clock_is_set(self) -> None:
        self.status = camera_status(-5)
        self.assertEqual(self.check(), [CLOCK_REQUEST])

    def test_a_rejected_clock_update_is_retried_later(self) -> None:
        self.result = (CAMERA_CLOCK_RESPONSE_COMMAND, -1)
        with self.assertLogs("okam-linux", "WARNING"):
            self.assertEqual(self.check(), [CLOCK_REQUEST])
        self.clock += CAMERA_CLOCK_RETRY_SECONDS - 1
        self.assertEqual(self.check(), [])
        self.clock += 1
        self.result = (CAMERA_CLOCK_RESPONSE_COMMAND, 0)
        self.assertEqual(self.check(), [CLOCK_REQUEST])

    def test_a_missing_status_or_disabled_sync_sends_nothing(self) -> None:
        self.status = None
        self.assertEqual(self.check(), [])
        self.status = camera_status(20)
        self.worker.clock_sync_enabled = False
        self.assertEqual(self.check(), [])

    def test_keep_alive_status_sets_a_drifted_clock(self) -> None:
        sent = self.requests(lambda: self.worker._keep_session_open(Mock(), "admin", "password"))
        self.assertEqual(sent, [CAMERA_STATUS_PATH, CLOCK_REQUEST])

    def test_setting_disables_the_clock_sync(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.Format.IniFormat)
            link_camera_clock(settings, self.worker)
            self.assertTrue(self.worker.clock_sync_enabled)
            settings.setValue(CAMERA_CLOCK_SYNC_SETTING, False)
            link_camera_clock(settings, self.worker)
            self.assertFalse(self.worker.clock_sync_enabled)


if __name__ == "__main__":
    unittest.main()
