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
    CAMERA_CONTROL_RESPONSE_COMMAND, CAMERA_PARAMS_PATH, PATROL_NIGHT_VISION_RETRY_SECONDS,
    PATROL_NIGHT_VISION_SETTING, PATROL_NIGHT_VISION_SWITCHED_SETTING, StreamWorker, link_patrol_night_vision,
)

INFRARED_REQUESTS = ["camera_control.cgi?param=33&value=0&", "camera_control.cgi?param=14&value=1&"]
SMART_REQUESTS = ["camera_control.cgi?param=33&value=2&", "camera_control.cgi?param=14&value=1&"]


class PatrolNightVisionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.worker = StreamWorker(SimpleNamespace(uid="garden", name="Jardin", device_password=""), "", io.BytesIO())
        self.worker.patrol_presets = ["Preset 1", "Preset 2"]
        self.worker.patrol_night_vision_enabled = True
        self.changes: list[bool] = []
        self.worker.patrol_night_vision_changed.connect(self.changes.append)
        self.clock = 100.0
        self.mode = "2"
        self.control_result: tuple[int, int] | None = (CAMERA_CONTROL_RESPONSE_COMMAND, 0)

    def process(self) -> list[str]:
        requests: list[str] = []
        with patch("app.make_cgi_request", side_effect=lambda path, user, password: path), \
                patch("app.write_command", side_effect=lambda session, request: requests.append(request)), \
                patch("app.read_response_fields", side_effect=lambda *arguments: {"night_vision_mode": self.mode}), \
                patch("app.read_command_result", side_effect=lambda *arguments, **options: self.control_result), \
                patch("app.time.monotonic", side_effect=lambda: self.clock):
            self.worker._process_patrol_night_vision(Mock(), "admin", "password")
        return requests

    def test_patrol_switches_smart_night_vision_to_infrared_once(self) -> None:
        self.worker.set_patrol(True)
        self.assertEqual(self.process(), [CAMERA_PARAMS_PATH, *INFRARED_REQUESTS])
        self.assertEqual(self.changes, [True])
        self.assertEqual(self.process(), [])

    def test_stopping_the_patrol_restores_smart_night_vision(self) -> None:
        self.worker.patrol_night_vision_switched = True
        self.worker.patrol_night_vision_applied = True
        self.assertEqual(self.process(), SMART_REQUESTS)
        self.assertEqual(self.changes, [False])
        self.assertEqual(self.process(), [])

    def test_patrol_keeps_a_night_vision_mode_chosen_by_the_user(self) -> None:
        self.mode = "1"
        self.worker.set_patrol(True)
        self.assertEqual(self.process(), [CAMERA_PARAMS_PATH])
        self.assertEqual(self.process(), [])
        self.worker.set_patrol(False)
        self.assertEqual(self.process(), [])
        self.assertEqual(self.changes, [])

    def test_viewer_without_patrol_or_with_the_setting_off_leaves_night_vision_alone(self) -> None:
        self.assertEqual(self.process(), [])
        self.worker.patrol_night_vision_enabled = False
        self.worker.set_patrol(True)
        self.assertEqual(self.process(), [])
        self.assertEqual(self.changes, [])

    def test_rejected_night_vision_change_is_retried_later(self) -> None:
        self.control_result = None
        self.worker.set_patrol(True)
        self.assertEqual(self.process(), [CAMERA_PARAMS_PATH, INFRARED_REQUESTS[0]])
        self.assertEqual(self.changes, [True])
        self.clock += PATROL_NIGHT_VISION_RETRY_SECONDS - 1
        self.assertEqual(self.process(), [])
        self.control_result = (CAMERA_CONTROL_RESPONSE_COMMAND, 0)
        self.clock += 1
        self.assertEqual(self.process(), INFRARED_REQUESTS)
        self.assertEqual(self.process(), [])
        self.worker.set_patrol(False)
        self.assertEqual(self.process(), SMART_REQUESTS)
        self.assertEqual(self.changes, [True, False])

    def test_switch_is_remembered_across_viewer_restarts(self) -> None:
        with tempfile.TemporaryDirectory(prefix="intraswitch_okam_") as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.Format.IniFormat)
            first = StreamWorker(SimpleNamespace(uid="garden", name="Jardin", device_password=""), "", io.BytesIO())
            link_patrol_night_vision(settings, "garden", first)
            self.assertTrue(first.patrol_night_vision_enabled)
            self.assertFalse(first.patrol_night_vision_switched)
            first.patrol_night_vision_changed.emit(True)
            second = StreamWorker(SimpleNamespace(uid="garden", name="Jardin", device_password=""), "", io.BytesIO())
            link_patrol_night_vision(settings, "garden", second)
            self.assertTrue(second.patrol_night_vision_switched)
            self.assertTrue(second.patrol_night_vision_applied)
            settings.setValue(PATROL_NIGHT_VISION_SETTING, False)
            third = StreamWorker(SimpleNamespace(uid="garden", name="Jardin", device_password=""), "", io.BytesIO())
            link_patrol_night_vision(settings, "garden", third)
            self.assertFalse(third.patrol_night_vision_enabled)
            self.assertTrue(settings.value(f"{PATROL_NIGHT_VISION_SWITCHED_SETTING}/garden", False, bool))


if __name__ == "__main__":
    unittest.main()
