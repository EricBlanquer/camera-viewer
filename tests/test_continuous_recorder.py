import os
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from app import ContinuousRecorder, RtspCamera, camera_recordings, continuous_prefix, h264_sequence_parameters, main, prune_continuous_recordings, recorded_time, recover_continuous_recordings, segment_time

from test_video_recorder import FRAME_SECONDS, encoded_frames, probe_duration


def probe_size(path: Path) -> tuple[int, int]:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
        capture_output=True, check=True, text=True,
    )
    width, height = result.stdout.strip().split(",")
    return int(width), int(height)


class ContinuousRecorderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix="intraswitch_okam_")
        self.path = Path(self.directory.name)

    def tearDown(self) -> None:
        self.directory.cleanup()

    def wait_for_files(self, count: int) -> list[Path]:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            files = sorted(self.path.glob("*.mkv"))
            if len(files) == count and not list(self.path.glob("*.h264")):
                return files
            time.sleep(0.1)
        self.fail(f"expected {count} recordings, found {sorted(self.path.iterdir())}")

    def test_segments_rotate_on_a_keyframe(self) -> None:
        frames = encoded_frames()
        recorder = ContinuousRecorder(self.path, "Jardin")
        with mock.patch("app.CONTINUOUS_SEGMENT_SECONDS", 1.4):
            for index, frame in enumerate(frames[:20]):
                recorder.write(frame, index % 10 == 0, index * FRAME_SECONDS)
            time.sleep(1.1)
            for index, frame in enumerate(frames[20:], start=20):
                recorder.write(frame, index % 10 == 0, index * FRAME_SECONDS)
        recorder.close()
        files = self.wait_for_files(2)
        self.assertAlmostEqual(probe_duration(files[0]), 2.0, delta=0.15)
        self.assertAlmostEqual(probe_duration(files[1]), 1.0, delta=0.15)

    def test_sequence_parameters_identify_the_video_format(self) -> None:
        small, large = encoded_frames(), encoded_frames("640x360")
        self.assertTrue(h264_sequence_parameters(small[0]))
        self.assertEqual(h264_sequence_parameters(small[10]), h264_sequence_parameters(small[0]))
        self.assertNotEqual(h264_sequence_parameters(large[0]), h264_sequence_parameters(small[0]))
        self.assertEqual(h264_sequence_parameters(small[1]), b"")
        self.assertEqual(h264_sequence_parameters(b"\x00\x00\x00\x01\x67\x64\x00\x1f\x00\x00\x00\x01\x68\xee"), b"\x67\x64\x00\x1f")
        self.assertEqual(h264_sequence_parameters(b"\x00\x00\x01\x67\x64"), b"\x67\x64")
        self.assertEqual(h264_sequence_parameters(b"\x00\x00\x01\x09\xf0\x00\x00\x01\x06\x05" + b"\xff" * 700 + b"\x00\x00\x01\x67\x64"), b"\x67\x64")
        self.assertEqual(h264_sequence_parameters(b"\x00\x00\x01"), b"")
        self.assertEqual(h264_sequence_parameters(b""), b"")

    def test_segment_ends_when_the_video_format_changes(self) -> None:
        small, large = encoded_frames(), encoded_frames("640x360")
        recorder = ContinuousRecorder(self.path, "Jardin")
        for index, frame in enumerate(small[:20]):
            recorder.write(frame, index % 10 == 0, index * FRAME_SECONDS)
        time.sleep(1.1)
        for index, frame in enumerate(large[:20], start=20):
            recorder.write(frame, index % 10 == 0, index * FRAME_SECONDS)
        recorder.close()
        files = self.wait_for_files(2)
        self.assertEqual([probe_size(path) for path in files], [(320, 180), (640, 360)])
        self.assertAlmostEqual(probe_duration(files[0]), 2.0, delta=0.15)
        self.assertAlmostEqual(probe_duration(files[1]), 2.0, delta=0.15)

    def store(self, prefix: str, start: datetime, recorded: timedelta = timedelta(minutes=10)) -> Path:
        path = self.path / f"{prefix}_{start:%Y%m%d_%H%M%S}.mkv"
        path.write_bytes(b"video")
        end = (start + recorded).timestamp()
        os.utime(path, (end, end))
        return path

    def store_hours(self, prefix: str, start: datetime, hours: int) -> list[Path]:
        return [self.store(prefix, start + timedelta(minutes=10 * index)) for index in range(6 * hours)]

    def remaining(self) -> list[Path]:
        return sorted(self.path.iterdir())

    def test_each_camera_keeps_its_own_recorded_hours(self) -> None:
        start = datetime(2026, 9, 27, 12, 0, 0)
        kitchen = self.store_hours("Cuisine_b00fce86", start, 30)
        garden = self.store_hours("Jardin", start - timedelta(days=3), 25)
        garage = self.store_hours("Jardin_2", start - timedelta(days=40), 2)
        other = self.path / "notes.txt"
        active = self.path / "Jardin_20260926_120000.mkv.h264"
        for path in (other, active):
            path.write_bytes(b"x")
        prune_continuous_recordings(self.path, timedelta(hours=24))
        self.assertEqual(self.remaining(), sorted([*kitchen[36:], *garden[6:], *garage, other, active]))

    def test_hours_without_video_do_not_replace_recorded_hours(self) -> None:
        start = datetime(2026, 12, 30, 12, 0, 0)
        before = self.store_hours("Jardin", start, 24)
        after = self.store_hours("Jardin", start + timedelta(hours=59), 1)
        prune_continuous_recordings(self.path, timedelta(hours=24))
        self.assertEqual(self.remaining(), [*before[6:], *after])

    def test_interrupted_recordings_count_for_their_recorded_time(self) -> None:
        start = datetime(2026, 9, 27, 12, 0, 0)
        complete = self.store_hours("Jardin", start, 1)
        short = [self.store("Jardin", start + timedelta(hours=2, minutes=index), timedelta(seconds=10)) for index in range(6)]
        late = self.store("Jardin", start + timedelta(hours=3), timedelta(hours=9))
        undated = self.store("Jardin", start + timedelta(hours=4), timedelta(hours=-1))
        prune_continuous_recordings(self.path, timedelta(minutes=31))
        self.assertEqual(self.remaining(), [*complete[4:], *short, late, undated])

    def test_a_recording_removed_during_the_cleanup_is_ignored(self) -> None:
        missing = self.path / "Jardin_20260927_120000.mkv"
        kept = self.store("Jardin", datetime(2026, 9, 27, 11, 50, 0))
        with mock.patch.object(Path, "iterdir", return_value=iter([missing, kept])):
            prune_continuous_recordings(self.path, timedelta(minutes=10))
        self.assertEqual(self.remaining(), [kept])

    def test_local_replay_lists_every_kept_recording_of_its_camera(self) -> None:
        camera = RtspCamera("rtsp:27b7804d", "Entrée", "rtsp://192.0.2.10:8001/0")
        now = datetime.now()
        recent = self.path / f"{continuous_prefix(camera)}_{now:%Y%m%d_%H%M%S}.mkv"
        old = self.path / f"{continuous_prefix(camera)}_{now - timedelta(hours=25):%Y%m%d_%H%M%S}.mkv"
        other = self.path / f"Other_27b7804d_{now:%Y%m%d_%H%M%S}.mkv"
        active = self.path / f"{continuous_prefix(camera)}_{now - timedelta(minutes=1):%Y%m%d_%H%M%S}.mkv"
        for path in (recent, old, other):
            path.write_bytes(b"video")
            os.utime(path, (time.time() - 10, time.time() - 10))
        active.write_bytes(b"incomplete video")
        self.assertIsNone(segment_time(self.path / "Entrée_27b7804d_20261340_999999.mkv"))
        with mock.patch("app.continuous_directory", return_value=self.path):
            self.assertEqual(camera_recordings(camera), [old, recent])
            self.assertEqual(camera_recordings(camera, {recent}), [old])

    def test_interrupted_segment_is_recovered(self) -> None:
        frames = encoded_frames()
        start = (datetime.now() - timedelta(seconds=3)).replace(microsecond=0)
        raw = self.path / f"Jardin_{start:%Y%m%d_%H%M%S}.mkv.h264"
        raw.write_bytes(b"".join(frames))
        mtime = start.timestamp() + 3
        os.utime(raw, (mtime, mtime))
        recover_continuous_recordings(self.path)
        output = self.path / f"Jardin_{start:%Y%m%d_%H%M%S}.mkv"
        self.assertFalse(raw.exists())
        self.assertAlmostEqual(probe_duration(output), 3.0, delta=0.4)
        self.assertEqual(recorded_time(output), timedelta(seconds=3))

    def test_second_instance_does_not_recover_recordings(self) -> None:
        with mock.patch("app.sys.argv", ["app.py"]), mock.patch("app.QApplication"), mock.patch(
            "app.configure_logging"
        ), mock.patch("app.continuous_directory", return_value=self.path) as directory, mock.patch(
            "app.QLocalSocket"
        ) as socket, mock.patch("app.threading.Thread") as thread:
            socket.return_value.waitForConnected.return_value = True
            self.assertEqual(main(), 0)
            directory.assert_not_called()
            thread.assert_not_called()

    def test_recovery_only_touches_files_present_before_live_start(self) -> None:
        frames = encoded_frames()
        start = (datetime.now() - timedelta(seconds=3)).replace(microsecond=0)
        stale = self.path / f"Stale_{start:%Y%m%d_%H%M%S}.mkv.h264"
        active = self.path / f"Active_{start:%Y%m%d_%H%M%S}.mkv.h264"
        stale.write_bytes(b"".join(frames))
        os.utime(stale, (start.timestamp() + 3, start.timestamp() + 3))
        startup_files = tuple(self.path.glob("*.mkv.h264"))
        active.write_bytes(b"".join(frames))
        recover_continuous_recordings(self.path, startup_files)
        self.assertTrue(active.exists())
        self.assertFalse(stale.exists())


if __name__ == "__main__":
    unittest.main()
