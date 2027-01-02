#!/usr/bin/env python3

from __future__ import annotations

import asyncio
import http.client
import ipaddress
import json
import logging
import logging.handlers
import functools
import math
import os
import queue
import re
import unicodedata
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import OrderedDict, deque
from pathlib import Path
from dataclasses import asdict, dataclass, replace
from typing import BinaryIO, Callable
from datetime import datetime, timedelta, timezone

from PyQt6.QtCore import QEvent, QMargins, QMetaType, QObject, QPoint, QPointF, QProcess, QRect, QRectF, QSize, QSettings, QSocketNotifier, QStandardPaths, QThread, QTime, QTimer, QUrl, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import (
    QAction,
    QDesktopServices,
    QActionGroup,
    QColor,
    QCursor,
    QEnterEvent,
    QHideEvent,
    QIcon,
    QMouseEvent,
    QMoveEvent,
    QPainter,
    QPen,
    QPixmap,
    QRegion,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSpinBox,
    QSystemTrayIcon,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)
from PyQt6.QtDBus import QDBusArgument, QDBusConnection, QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from okam_native.account import AccountDevice, AccountError, Eye4AccountClient
from okam_native.cs2 import (
    LIVE_STREAM_RESPONSE_COMMANDS,
    LOGIN_RESPONSE_COMMAND,
    MAX_FRAME_BYTES,
    CS2Error,
    CS2Session,
    CS2Timeout,
    CameraLoginRejected,
    authenticate_camera,
    encrypt_packet,
    inspect_h264,
    make_cgi_request,
    parse_result,
    read_command,
    read_command_result,
    write_command,
)
from okam_native.p2p import (
    P2PError,
    get_service_parameter,
    resolve_client_id,
    select_camera_password,
)
from okam_native.wakeup import WakeError, load_wake_credentials, wake_camera
from icam365 import (
    PLAYBACK_SPEED_PARAMETERS, PTZ_COMMAND, PTZ_POSITION_COMMAND, SAVE_SPEED, NativeRecording, NativeReplay, PlaybackStream,
    close_bridge, get_bridge, load_config as load_icam365_config,
)
from dahua import DahuaClient, DahuaError, correct_clock, set_forced_night_vision
import v380
from imou import (
    IMOU_ACCOUNT_URL, IMOU_PRIVACY_MESSAGE, IMOU_REGIONS, IMOU_SECRET_MISSING_MESSAGE, IMOU_TRAFFIC_MESSAGE,
    ImouAccount, ImouClient, ImouDevice, ImouError, ImouRecording,
)
from rtsp_tunnel import (
    ImouReplayTunnel, LocalRtspConnection, LocalRtspMediaBridge, LocalRtspTunnel,
    RtspWebSocketTunnel, rtsp_certificate_sha256,
)
from detections_window import DetectionsWindow
from hardware import hardware_decode_device
from local_detection import (
    EVENT_TAIL_SECONDS, MOTION_AREA_THRESHOLD, PLAYBACK_PERIOD, DetectionEngine, DetectionEvent, DetectionPipeline,
    add_missing_covers, load_events, model_path, organize_events,
)
from camera_position import (
    MISPLACED, PENDING, SAVED, SUSPECTED, PositionCheck, PositionCorrection, PositionReferences,
)
from Xlib import X as X11, Xatom, Xutil, display as xdisplay
from Xlib.protocol import event as xevent


APPLICATION_NAME = "Camera Viewer"
DESKTOP_FILE_NAME = "camera-viewer"
STORAGE_NAME = "O-KAM Linux"
RTSP_ACCOUNT = "rtsp"
RTSP_CAMERAS_SETTING = "cameras/rtsp"
RTSP_SOUND_SETTING = "audio/rtsp_sound"
PATROL_SETTING = "movement/patrol"
PATROL_NIGHT_VISION_SETTING = "movement/patrol_night_vision"
PATROL_NIGHT_VISION_SWITCHED_SETTING = "movement/patrol_night_vision_switched"
CAMERA_CLOCK_SYNC_SETTING = "clock/sync_okam"
IMOU_CLOCK_SYNC_SETTING = "clock/sync_imou"
IMOU_PROVIDER = "imou"
IMOU_ACCOUNT_PROVIDER = "imou_account"
V380_PROVIDER = "v380"
V380_SECRET_LABEL = "Camera Viewer V380 device password"
IMOU_ACCOUNTS_SETTING = "accounts/imou"
IMOU_CAMERAS_SETTING = "cameras/imou"
IMOU_LOCAL_CONNECTIONS_SETTING = "cameras/imou_local_connections"
IMOU_LOADING_MESSAGE = "An Imou account is already loading."
IMOU_INPUT_CLOCK = "use_wallclock_as_timestamps=1"
IMOU_RTSP_PATH = "/cam/realmonitor"
MULTIVIEW_SETTING = "view/show_all_cameras"
CAMERA_VISIBLE_SETTING = "view/camera_visible"
NO_VISIBLE_CAMERAS_MESSAGE = "No cameras selected."
MULTIVIEW_LAYOUT_SETTING = "view/camera_layout"
CAMERA_ORDER_SETTING = "view/camera_order"
CAMERA_FULLSCREEN_ORDER_SETTING = "view/camera_order_fullscreen"
CAMERA_DOCKED_ORDER_SETTING = "view/camera_order_docked"
CAMERA_PROFILES_SETTING = "view/camera_profiles"
CAMERA_PROFILE_NAME_LIMIT = 60
CAMERA_PROFILE_NAME_MESSAGE = "Enter a profile name."
CAMERA_PROFILE_REPLACE_MESSAGE = "The existing profile with this name will be replaced."
FULLSCREEN_ALIGNMENT_SETTING = "view/fullscreen_alignment"
FULLSCREEN_ALIGNMENTS = ("top", "center", "bottom")
FULLSCREEN_DEFAULT_ALIGNMENT = "center"
LOG = logging.getLogger("okam-linux")
LOG_DIRECTORY = Path.home() / ".cache/okam-linux"
LOG_FILE_NAME = "okam-linux.log"
LOG_MAX_BYTES = 1024 * 1024
LOG_BACKUPS = 2
TRAY_ARGUMENT = "--tray"
NOTICE_MS = 4000
CAMERA_PASSWORD_ARGUMENT = "--camera-password"
SIGNAL_POLL_MS = 500
INSTANCE_SERVER_PREFIX = "okam-linux"
INSTANCE_CONNECT_TIMEOUT_MS = 500
SHOW_WINDOW_REQUEST = b"show"
ACCOUNT_REJECTED_MESSAGE = "O-KAM account login was rejected."
ACCOUNT_INPUT_MESSAGE = "Enter your O-KAM account and password."
ACCOUNT_LOADING_MESSAGE = "An account is already loading."
CAMERA_SOURCE_LABELS = ("O-KAM account", "RTSP camera", "Imou Life camera (local)", "Imou Life account", "V380 camera")
CAMERA_LAYOUTS = (("horizontal", "Side by side"), ("vertical", "Stacked"), ("grid", "Grid 2 × 2"))
CAMERA_LAYOUT_VALUES = tuple(value for value, label in CAMERA_LAYOUTS)
CAMERA_GRID_COLUMNS = 2
CAMERA_GRID_MIN_ROWS = 2
FORM_ERROR_STYLE = "color: #bd4242;"
ACCOUNT_ERROR_STYLE = "color: #ffb4ab; background-color: #3d2020; padding: 8px;"
WAKE_SOURCE = Path.home() / ".local/share/okam-linux/vendor/device_wakeup_server.dart"
ICON_NAME_PROPERTY = "iconName"
CONTROL_WIDTH_PROPERTY = "controlWidth"
CONTROL_ICON_SIZE = 28
CONTROL_SPACING = 12
ICON_DIRECTORY = Path(__file__).resolve().parent / "assets/icons"
MAX_ACCOUNT_RESPONSE_BYTES = 1024 * 1024
SECRET_APPLICATION_ATTRIBUTES = ("application", "okam-linux")
MOTOR_COMMANDS = {"Left": (4, 5), "Right": (6, 7), "Up": (0, 1), "Down": (2, 3)}
PRESET_COMMANDS = {f"Preset {index}": 29 + index * 2 for index in range(1, 6)}
PRESET_FLAGS_FIELD = "preset_value"
PRESET_FLAG_BITS = 16
PATROL_STEP_SECONDS = 8
PATROL_TRAVEL_SECONDS = 4
PATROL_MANUAL_PAUSE_SECONDS = 30
PATROL_MOTION_HOLD_SECONDS = 10
PATROL_MOTION_LIMIT_SECONDS = 120
POSITION_CORRECTION = "Correct position"
POSITION_CORRECTION_FAILED = "Camera position correction failed."
POSITION_CORRECTION_COMMAND = 25
POSITION_CORRECTION_INTERVAL_SECONDS = 1800
POSITION_DIRECTORY = LOG_DIRECTORY / "positions"
PTZ_RESPONSE_COMMAND = 0x6019
MOTOR_PULSE_SECONDS = 0.12
DRAG_PIXELS_PER_STEP = 90
MAX_DRAG_STEPS = 4
VIDEO_READ_TIMEOUT_SECONDS = 2
VIDEO_STALL_SECONDS = 12
CAMERA_KEEP_ALIVE_SECONDS = 45
CAMERA_CLOCK_PATH = "set_datetime.cgi?tz={tz}&ntp_enable=1&ntp_svr=time.windows.com&now={now}&"
CAMERA_CLOCK_RESPONSE_COMMAND = 0x6013
CAMERA_TIME_FIELD = "now"
CAMERA_CLOCK_TOLERANCE_SECONDS = 3
CAMERA_CLOCK_RETRY_SECONDS = 600
CAMERA_CLOCK_JUMP_SECONDS = 1
IMOU_CLOCK_CHECK_MS = 15 * 60 * 1000
PLAYER_FEED_FRAMES = 32
PLAYER_FEED_POLL_SECONDS = 0.1
LIVE_STREAM_PATH = "livestream.cgi?streamid=10&substream={substream}&"
MAIN_SUBSTREAM = 2
SECONDARY_SUBSTREAM = 4
SECONDARY_STREAM_ASPECT = "16:9"
STREAM_ASPECT = "-1"
STREAM_CHANGE_SECONDS = 15
H264_START_CODE = b"\x00\x00\x01"
H264_SEQUENCE_PARAMETERS = 7
RTSP_STALL_SECONDS = 10
RTSP_MAX_ACCUMULATED_DELAY_SECONDS = 6
RTSP_DELAY_CONFIRM_SECONDS = 3
LIVE_DELAY_MESSAGE = "Live playback delay increased by {delay:.1f}s. Reconnecting to live video."
LIVE_STALL_MESSAGE = "The RTSP video stream stopped producing frames."
LIVE_RELOAD_BUFFER_SECONDS = 1
LIVE_READAHEAD_SECONDS = 10
LIVE_AUDIO_BUFFER_SECONDS = 0.2
LIVE_BUFFER_SECONDS = 0.25
LIVE_BUFFER_TOLERANCE_SECONDS = 0.1
LIVE_BUFFER_WINDOW_SECONDS = 12
LIVE_BUFFER_OBSERVATION_SECONDS = 5
LIVE_BOOST_PER_BUFFERED_SECOND = 0.25
LIVE_MIN_BOOST = 0.05
LIVE_MAX_BOOST = 0.5
LIVE_SPEED_STEP = 0.05
MPV_AUDIO_TRACK_ON = "auto"
MPV_AUDIO_TRACK_OFF = "no"
MPV_SOFTWARE_DECODE_OPTION = "--hwdec=auto-safe"
MPV_FILL_OPTION = "--panscan=1.0"
MPV_VAAPI_DECODE_OPTION = "--hwdec=vaapi"
MPV_COMMON_OPTIONS = (
    "--no-config",
    "--no-terminal",
    "--really-quiet",
    "--vo=gpu,x11",
    MPV_SOFTWARE_DECODE_OPTION,
    "--osc=no",
    "--input-cursor=no",
    "--input-default-bindings=no",
    "--force-window=yes",
)
RTSP_AUDIO_FILTER = "--af=lavfi=[volume=25dB,alimiter=limit=0.95]"
AUDIO_RESPONSE_COMMAND = 0x6031
RECONNECT_MAX_SECONDS = 30
OVERLAY_TIMEOUT_MS = 5000
CURSOR_POLL_MS = 200
CURSOR_HIDE_DELAY_MS = 2000
CORNER_BUTTON_SIZE = 24
CORNER_ICON_SIZE = 20
CORNER_BUTTON_MARGIN = 8
CORNER_BUTTON_OPACITY = 0.6
CORNER_BUTTON_STYLE = "QPushButton { background: transparent; border: none; padding: 0; }"
CORNER_SHADOW_COLOR = QColor(0, 0, 0, 200)
CORNER_SHADOW_BLUR = 6
SOLO_CAMERA_LABEL = "Show this camera alone in full screen"
ALL_CAMERAS_LABEL = "Show all cameras"
ICAM365_LIGHT_PORT = 8001
ICAM365_LIGHT_PATH = "/whitelight"
ICAM365_LIGHT_ON = "on"
ICAM365_LIGHT_AUTO = "2"
ICAM365_PTZ_PATH = "/ptzctrl"
ICAM365_TILT_ACTIONS = {"Up": 1, "Down": 3}
ICAM365_PTZ_STOP = 0
ICAM365_TILT_PULSE_SECONDS = 0.12
RTSP_DENOISE_FILTER = "--vf=lavfi=[hqdn3d=4:3:6:4.5]"
# denoise_vaapi takes 0-64; 48 is the step whose smoothing looks closest to
# hqdn3d=4:3:6:4.5 on these sensors at night while still keeping edges.
RTSP_VAAPI_DENOISE_LEVEL = 48
RTSP_VAAPI_DENOISE_FILTER = f"--vf=lavfi=[denoise_vaapi=denoise={RTSP_VAAPI_DENOISE_LEVEL}]"
ICAM365_SERVER = "TAS-Tech IPCam"
TOOLTIP_STYLE = (
    "QToolTip { color: white; background-color: rgb(32, 32, 32);"
    " border: 1px solid rgba(255, 255, 255, 60); border-radius: 6px; padding: 4px 8px; }"
)
MENU_STYLE = (
    "QMenu { color: #f5f5f5; background-color: #242424; border: 1px solid #666666; padding: 4px; }"
    "QMenu::item { padding: 6px 24px; }"
    "QMenu::item:selected { color: white; background-color: #355c88; }"
    "QMenu::item:disabled { color: #aaaaaa; background-color: #242424; }"
    "QMenu::separator { height: 1px; background-color: #666666; margin: 4px 8px; }"
)
CAMERA_CONTROLS_STYLE = (
    "#cameraControls QPushButton { color: white; background-color: transparent;"
    " border: none; border-radius: 6px; padding: 4px; }"
    "#cameraControls QPushButton:hover { background-color: rgba(255, 255, 255, 35); }"
    "#ptzPanel, #presetControls, #liveBar, #replayBar { background: transparent; }"
    "#cameraControls #pillButton { border: 2px solid white; border-radius: 8px;"
    " font-weight: 600; margin: 6px 2px; }"
    "#cameraControls QPushButton:disabled { color: rgba(255, 255, 255, 90);"
    " border-color: rgba(255, 255, 255, 90); }"
    + TOOLTIP_STYLE
)
MAX_ZOOM_LEVEL = 4
X11_WHEEL_UP = 4
X11_WHEEL_DOWN = 5
MAX_MPV_RESPONSE_BYTES = 65536
OVERLAY_COLOR = QColor(24, 24, 24, 170)
OVERLAY_MAX_RADIUS = 32
OVERLAY_MARGIN = 16
OVERLAY_MAX_WIDTH = 640
VIDEO_ASPECT_WIDTH = 16
VIDEO_ASPECT_HEIGHT = 9
NET_FRAME_EXTENTS_ATOM = "_NET_FRAME_EXTENTS"
NET_WM_STATE_ATOM = "_NET_WM_STATE"
NET_CURRENT_DESKTOP_ATOM = "_NET_CURRENT_DESKTOP"
GTK_WORKAREAS_ATOM_PREFIX = "_GTK_WORKAREAS_D"
POINTER_BUTTON_MASK = X11.Button1Mask | X11.Button2Mask | X11.Button3Mask
NET_WM_STATE_MAXIMIZED_VERT_ATOM = "_NET_WM_STATE_MAXIMIZED_VERT"
NET_WM_STATE_MAXIMIZED_HORZ_ATOM = "_NET_WM_STATE_MAXIMIZED_HORZ"
NET_MOVERESIZE_WINDOW_ATOM = "_NET_MOVERESIZE_WINDOW"
NET_WM_STATE_REMOVE = 0
NET_WM_STATE_ADD = 1
NET_WM_STATE_ABOVE_ATOM = "_NET_WM_STATE_ABOVE"
NET_WM_SOURCE_APPLICATION = 1
NET_MOVERESIZE_GEOMETRY_FLAGS = 0xF00
NET_MOVERESIZE_SOURCE_SHIFT = 12
WM_NORMAL_HINTS_FIELDS = (
    "flags",
    "min_width",
    "min_height",
    "max_width",
    "max_height",
    "width_inc",
    "height_inc",
    "min_aspect",
    "max_aspect",
    "base_width",
    "base_height",
    "win_gravity",
)
CAMERA_STATUS_PATH = "get_status.cgi?"
TRANSPARENT_RESPONSE_COMMAND = 0x60D1
CAMERA_CONTROL_RESPONSE_COMMAND = 0x6012
WHITE_LIGHT_COMMAND = "2109"
WHITE_LIGHT_SET_COMMAND = "0"
WHITE_LIGHT_STATUS_COMMAND = "2"
WHITE_LIGHT_OFF_STATUS = "0"
WHITE_LIGHT_SET_PATH = "trans_cmd_string.cgi?cmd=2109&command=0&light={light}&"
WHITE_LIGHT_STATUS_PATH = "trans_cmd_string.cgi?cmd=2109&command=2&"
VIDEO_QUALITY_PATH = "camera_control.cgi?param=16&value={value}&"
CAMERA_PARAMS_PATH = "get_camera_params.cgi?"
CAMERA_PARAMS_RESPONSE_COMMAND = 0x6003
NIGHT_VISION_MODE_FIELD = "night_vision_mode"
NIGHT_VISION_MODE_PATH = "camera_control.cgi?param=33&value={mode}&"
NIGHT_VISION_INFRARED_PATH = "camera_control.cgi?param=14&value=1&"
INFRARED_NIGHT_VISION_MODE = "0"
SMART_NIGHT_VISION_MODE = "2"
PATROL_NIGHT_VISION_RETRY_SECONDS = 60
VIDEO_QUALITIES = {"Super HD": 100, "HD": 1, "SD": 2, "Low": 4}
SUPER_HD_QUALITY = "Super HD"
RESTART_REQUIRED_PIXELS = ("200", "300")
SETTING_LIGHT = "light"
SETTING_GUARD = "guard"
GUARD_FIELD = "watch_preset"
GUARD_SUPPORT_FIELD = "support_ptz_guard"
GUARD_PATH = "set_sensor_preset.cgi?sensorid=255&presetid={preset}&"
GUARD_RESPONSE_COMMAND = 0x60B7
GUARD_DISABLED = 255
SETTING_QUALITY = "quality"
SETTING_RESPONSE_SECONDS = 5
RESPONSE_FIELD_PATTERN = re.compile(r'(?:var\s+)?([\w\[\]]+)\s*=\s*"?([^";\r\n]*)"?\s*;')
RECORD_LIST_PATH = "get_record_file.cgi?GetType=file&dirname={day}&"
RECORD_LIST_RESPONSE_COMMAND = 0x6007
RECORD_LIST_SECONDS = 20
RECORD_NAME_FIELD = "record_name["
RECORD_DURATION_FIELD = "record_duration["
RECORD_SIZE_FIELD = "record_size["
RECORDING_NAME_PATTERN = re.compile(r"(\d{14})_(\d{3})\.mp4")
CONTINUOUS_RECORDING_TYPE = "100"
RECORDING_TIME_LENGTH = 14
RECORDING_TIME_FORMAT = "%Y%m%d%H%M%S"
RECORD_DAY_FORMAT = "%Y%m%d"
CARD_PLAY_PATH = "livestream.cgi?streamid=4&filename={name}&offset=0&download=1&"
CARD_STOP_PATH = "livestream.cgi?streamid=17&"
CARD_CHANNEL = 4
CARD_PLAY_RESPONSE_COMMAND = 0x6037
CARD_RESPONSE_SECONDS = 10
CARD_FRAME_SECONDS = 15
CARD_QUIET_SECONDS = 0.3
CARD_DRAIN_SECONDS = 3.0
CARD_TIME_MARGIN_SECONDS = 15
CARD_START_FRAME_TYPE = 0x63
CARD_END_FRAME_TYPE = 0x64
CARD_VIDEO_FRAME_TYPES = (0x00, 0x01)
CARD_AUDIO_FRAME_TYPE = 0x0D
DIRECT_CONNECT_SECONDS = 10
RELAY_CONNECT_SECONDS = 55
SEQUENCE_HALF_RANGE = 0x8000
MAX_OUT_OF_ORDER_PACKETS = 4096
ACKNOWLEDGEMENT_DELAY_SECONDS = 0.01
MAX_ACKNOWLEDGED_PACKETS = 32
KEY_FRAME_TYPE = 0x00
MATROSKA_SUFFIX = ".mkv"
CAMERA_DOWNLOAD_PREFIX = "intraswitch_camera_viewer_"
CAMERA_SAVE_MARGIN_SECONDS = 90
CAMERA_STREAM_CACHE_OPTIONS = ("--cache=yes", "--cache-pause-initial=yes", "--cache-pause-wait=1.5")
PACER_IDLE_SECONDS = 0.1
PACER_RESYNC_SECONDS = 1.0
PACER_POSITION_SECONDS = 0.25
REPLAY_SPEEDS = (1, 2, 4, 8)
LOCAL_REPLAY_MAX_SPEED = 4
REPLAY_DEFAULT_REWIND_SECONDS = 60
REPLAY_LIVE_RETURN_SETTING = "replay/return_to_live_seconds"
REPLAY_LIVE_RETURN_SECONDS = 5 * 60
REPLAY_ACTIVITY_EVENTS = frozenset({
    QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseMove, QEvent.Type.Wheel,
    QEvent.Type.KeyPress,
})
REPLAY_SPEED_LABEL = "{speed}x"
LIVE_BUTTON_LABEL = "LIVE"
LOADING_STATUS = "Loading {moment:%d/%m/%Y %H:%M:%S} {percent}%"
DETECTION_JUMP_MARGIN_SECONDS = 5
DETECTION_RECENT_SECONDS = 30
DETECTION_MERGE_SECONDS = 10
RECORDING_CHAIN_TOLERANCE_SECONDS = 5
MAX_RECORDING_RELOADS = 2
MAX_REPLAY_DAYS = 31
LOADING_MIN_FRACTION = 0.02
REPLAY_WORKER_WAIT_MS = 20000
TIMELINE_HEIGHT = 84
TIMELINE_HEADER_HEIGHT = 28
TIMELINE_TICK_HEIGHT = 10
TIMELINE_DRAG_PIXELS = 4
TIMELINE_MERGE_SECONDS = 2
TIMELINE_MAX_LABELS = 8
TIMELINE_DEFAULT_ZOOM = 4
TIMELINE_SPANS = (600, 1800, 3600, 3 * 3600, 6 * 3600, 12 * 3600, 24 * 3600, 3 * 24 * 3600)
TIMELINE_LABEL_STEPS = (60, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400)
TIMELINE_PREFERRED_WIDTH = 4096
TIMELINE_HEADER_COLOR = QColor(0, 0, 0, 0)
TIMELINE_EMPTY_COLOR = QColor(255, 255, 255, 40)
TIMELINE_RECORDING_COLOR = QColor(122, 168, 245)
TIMELINE_DETECTION_COLOR = QColor(244, 122, 111)
TIMELINE_LABEL_COLOR = QColor(220, 220, 220)
TIMELINE_TICK_COLOR = QColor(150, 150, 150)
TIMELINE_CURSOR_COLOR = QColor(34, 184, 216)
TIMELINE_CURSOR_TEXT_COLOR = QColor(255, 255, 255)
TIMELINE_CURSOR_LABEL_WIDTH = 150
TIMELINE_LABEL_WIDTH = 80
REPLAY_ATTEMPTS = 2
REPLAY_LIST_REQUEST = "list"
REPLAY_DOWNLOAD_REQUEST = "download"
FRAME_MAGIC = b"\x55\xaa\x15\xa8"
AAC_SUFFIX = ".aac"
ADTS_HEADER_BYTES = 7
ADTS_AAC_LC_PROFILE = 1
ADTS_16000_HZ_INDEX = 8
ADTS_MONO_CHANNELS = 1
DETECTION_POLL_MS = 60 * 1000
CONTINUOUS_FOLDER = "Continuous"
CONTINUOUS_TIME_FORMAT = "%Y%m%d_%H%M%S"
CONTINUOUS_NAME_PATTERN = re.compile(r"[^/]+_(\d{8}_\d{6})\.mkv")
CONTINUOUS_SEGMENT_SECONDS = 10 * 60
CONTINUOUS_RETENTION = timedelta(hours=24)
CONTINUOUS_RETRY_SECONDS = 5
REPLAY_FILE_IDLE_SECONDS = 5
CONTINUOUS_SETTING = "recording/continuous"
DETECTION_SETTING = "detections/last_seen"
LOCAL_DETECTION_SETTING = "detections/local_enabled"
LOCAL_DETECTION_CAMERAS_SETTING = "detections/camera_enabled"
LOCAL_MOTION_AREA_SETTING = "detections/motion_area_percent"
DETECTION_NOTIFICATIONS_SETTING = "detections/notifications"
DETECTION_TAIL_SETTING = "detections/seconds_after_movement"
SECONDARY_STREAM_CAMERAS_SETTING = "view/secondary_stream"
STANDBY_HOST_SETTING = "standby/host"
STANDBY_PROBE_COMMAND = "ping"
STANDBY_PROBE_ARGUMENTS = ("-n", "-q", "-c", "1", "-w", "3", "--")
STANDBY_PROBE_MS = 10000
STANDBY_PROBE_STOP_MS = 1000
STANDBY_RELEASE_PROBES = 3
STANDBY_STATUS = "Standby while {host} is on."
HIDDEN_PAUSE_STATUS = "Paused while the window is hidden."
HIDDEN_PAUSE_DELAY_MS = 30000
STANDBY_DESCRIPTION = ("Camera connections close while this computer answers on the network and reopen when it stops answering. "
                       "Leave the address empty to keep the cameras connected.")
STANDBY_HOST_MESSAGE = "Enter a host name or an IP address."
NIGHT_VISION_SETTING = "image/night_vision"
NIGHT_VISION_TIME_FORMAT = "HH:mm"
NIGHT_VISION_SEPARATOR = "-"
NIGHT_VISION_DEFAULT_START = "18:00"
NIGHT_VISION_DEFAULT_END = "08:00"
NIGHT_VISION_TIMER_MS = 60 * 1000
NIGHT_VISION_CHECK_SECONDS = 15 * 60
NIGHT_VISION_DESCRIPTION = ("The camera stays in black-and-white night vision during these hours and returns to automatic "
                            "day and night switching outside them. Camera Viewer applies the schedule through the camera's "
                            "local address and device password while it is running. This configuration service is not "
                            "encrypted: the password is not sent, but a response derived from it crosses the network, so use "
                            "it only on the home network or through the home VPN.")
NIGHT_VISION_SAME_TIME_MESSAGE = "Choose different start and end times."
NIGHT_VISION_PASSWORD_MESSAGE = "The Imou camera password is unavailable in the desktop keyring."
NIGHT_VISION_FAILURE_MESSAGE = "Unable to change the camera night vision."
HOST_NAME_PATTERN = re.compile(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)(?:\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*")
DETECTION_MESSAGE_MS = 15000
NOTIFICATIONS_SERVICE = "org.freedesktop.Notifications"
NOTIFICATIONS_PATH = "/org/freedesktop/Notifications"
NOTIFICATION_DEFAULT_ACTION = "default"
NOTIFICATION_DEFAULT_LABEL = "Play detection"
NOTIFICATION_CALL_TIMEOUT_MS = 5000
NOTIFICATION_HISTORY_LIMIT = 50
RAW_RECORDING_SUFFIX = ".h264"
MIN_RECORDING_FRAMES = 2
RECORDING_REMUX_TIMEOUT_SECONDS = 600
RECORDING_TICK_MS = 1000
RECORDING_DOT_COLOR = "#ff4d4d"


def configure_logging() -> None:
    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        LOG_DIRECTORY / LOG_FILE_NAME, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)


def set_button_icon(button: QPushButton, name: str, label: str, size: int = 44) -> None:
    button.setText("")
    button.setProperty(ICON_NAME_PROPERTY, name)
    button.setIcon(QIcon(str(ICON_DIRECTORY / f"{name}.svg")))
    button.setIconSize(QSize(CONTROL_ICON_SIZE, CONTROL_ICON_SIZE))
    button.setFixedSize(size, size)
    button.setProperty(CONTROL_WIDTH_PROPERTY, size)
    button.setToolTip(label)
    button.setAccessibleName(label)


def set_icam365_light_icon(button: QPushButton, mode: str | None) -> None:
    enabled = mode == ICAM365_LIGHT_ON
    set_button_icon(button, "light_on" if enabled else "light",
                    "Use automatic white light" if enabled else "Turn white light on")


class X11WindowHints:
    def __init__(self, window: QWidget, frame_changed: Callable[[], None]) -> None:
        self.aspect_width = VIDEO_ASPECT_WIDTH
        self.aspect_height = VIDEO_ASPECT_HEIGHT
        self.frame_changed = frame_changed
        self.x_display = xdisplay.Display()
        self.window = self.x_display.create_resource_object("window", int(window.winId()))
        self.normal_hints_atom = self.x_display.intern_atom("WM_NORMAL_HINTS")
        self.frame_extents_atom = self.x_display.intern_atom(NET_FRAME_EXTENTS_ATOM)
        self.state_atom = self.x_display.intern_atom(NET_WM_STATE_ATOM)
        self.maximized_atoms = {self.x_display.intern_atom(NET_WM_STATE_MAXIMIZED_VERT_ATOM),
                                self.x_display.intern_atom(NET_WM_STATE_MAXIMIZED_HORZ_ATOM)}
        self.window.change_attributes(event_mask=X11.StructureNotifyMask | X11.PropertyChangeMask)
        self.notifier = QSocketNotifier(self.x_display.fileno(), QSocketNotifier.Type.Read, window)
        self.notifier.activated.connect(self.process_events)
        self.apply_aspect_ratio()

    def process_events(self) -> None:
        while self.x_display.pending_events():
            event = self.x_display.next_event()
            if event.type != X11.PropertyNotify:
                continue
            if event.atom in (self.normal_hints_atom, self.state_atom):
                self.apply_aspect_ratio()
            if event.atom in (self.frame_extents_atom, self.state_atom):
                self.frame_changed()

    def pointer_pressed(self) -> bool:
        return bool(self.x_display.screen().root.query_pointer().mask & POINTER_BUTTON_MASK)

    def sized_by_window_manager(self) -> bool:
        state = self.window.get_full_property(self.state_atom, Xatom.ATOM)
        return state is not None and not self.maximized_atoms.isdisjoint(state.value)

    def work_areas(self) -> list[QRect]:
        root = self.x_display.screen().root
        desktop = root.get_full_property(self.x_display.intern_atom(NET_CURRENT_DESKTOP_ATOM), Xatom.CARDINAL)
        if desktop is None or not len(desktop.value):
            return []
        areas = root.get_full_property(self.x_display.intern_atom(f"{GTK_WORKAREAS_ATOM_PREFIX}{desktop.value[0]}"),
                                       Xatom.CARDINAL)
        if areas is None:
            return []
        values = list(areas.value)
        return [QRect(*values[index:index + 4]) for index in range(0, len(values) - 3, 4)]

    def frame_margins(self) -> QMargins | None:
        extents = self.window.get_full_property(self.frame_extents_atom, Xatom.CARDINAL)
        if extents is None or len(extents.value) != 4:
            return None
        left, right, top, bottom = extents.value
        return QMargins(left, top, right, bottom)

    def place_untiled(self, client: QRect) -> None:
        self.send_root_message(NET_WM_STATE_ATOM, [
            NET_WM_STATE_REMOVE, self.x_display.intern_atom(NET_WM_STATE_MAXIMIZED_VERT_ATOM),
            self.x_display.intern_atom(NET_WM_STATE_MAXIMIZED_HORZ_ATOM), NET_WM_SOURCE_APPLICATION, 0,
        ])
        self.send_root_message(NET_MOVERESIZE_WINDOW_ATOM, [
            X11.StaticGravity | NET_MOVERESIZE_GEOMETRY_FLAGS | NET_WM_SOURCE_APPLICATION << NET_MOVERESIZE_SOURCE_SHIFT,
            client.x(), client.y(), client.width(), client.height(),
        ])
        self.x_display.flush()

    def set_keep_above(self, enabled: bool, window: QWidget | None = None) -> None:
        self.send_root_message(NET_WM_STATE_ATOM, [
            NET_WM_STATE_ADD if enabled else NET_WM_STATE_REMOVE,
            self.x_display.intern_atom(NET_WM_STATE_ABOVE_ATOM), 0, NET_WM_SOURCE_APPLICATION, 0,
        ], window)
        self.x_display.flush()

    def send_root_message(self, atom: str, data: list[int], window: QWidget | None = None) -> None:
        target = self.window if window is None else self.x_display.create_resource_object("window", int(window.winId()))
        message = xevent.ClientMessage(window=target, client_type=self.x_display.intern_atom(atom), data=(32, data))
        self.x_display.screen().root.send_event(
            message, event_mask=X11.SubstructureRedirectMask | X11.SubstructureNotifyMask,
        )

    def apply_aspect_ratio(self) -> None:
        hints = self.window.get_wm_normal_hints()
        aspect = {"num": self.aspect_width, "denum": self.aspect_height}
        constrained = not self.sized_by_window_manager()
        has_aspect = hints is not None and bool(hints.flags & Xutil.PAspect)
        if not constrained and not has_aspect:
            return
        if constrained and has_aspect and hints.min_aspect == aspect and hints.max_aspect == aspect:
            return
        fields = {"flags": 0} if hints is None else {field: getattr(hints, field) for field in WM_NORMAL_HINTS_FIELDS}
        if constrained:
            fields["flags"] |= Xutil.PAspect
            fields["min_aspect"] = aspect
            fields["max_aspect"] = aspect
        else:
            fields["flags"] &= ~Xutil.PAspect
        self.window.set_wm_normal_hints(fields)
        self.x_display.flush()

    def set_aspect_ratio(self, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            return
        self.aspect_width = width
        self.aspect_height = height
        self.apply_aspect_ratio()

    def close(self) -> None:
        self.notifier.setEnabled(False)
        self.x_display.close()


def response_fields(payload: bytes) -> dict[str, str]:
    return dict(RESPONSE_FIELD_PATTERN.findall(payload.decode("utf-8", "replace")))


def read_response_fields(
    session: CS2Session, command_id: int, expected: dict[str, str], timeout: float
) -> dict[str, str] | None:
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            command, payload = read_command(session, timeout=remaining)
        except CS2Timeout:
            return None
        if command != command_id:
            continue
        fields = response_fields(payload)
        if parse_result(payload) == 0 and all(fields.get(key) == value for key, value in expected.items()):
            return fields
    return None


def available_qualities(status: dict[str, str]) -> list[str]:
    if not status or status.get("pixel") in RESTART_REQUIRED_PIXELS:
        return []
    qualities = list(VIDEO_QUALITIES)
    if status.get("support_pixel_shift") != "1":
        qualities.remove(SUPER_HD_QUALITY)
    return qualities


def white_light_path(enabled: bool) -> str:
    return WHITE_LIGHT_SET_PATH.format(light=int(enabled))


def video_quality_path(quality: str) -> str:
    return VIDEO_QUALITY_PATH.format(value=VIDEO_QUALITIES[quality])


def stored_secret(category: str, identifier: str) -> str | None:
    try:
        result = subprocess.run(
            ["secret-tool", "lookup", "application", "okam-linux", category, identifier],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    try:
        return result.stdout.decode("utf-8").removesuffix("\n")
    except UnicodeError:
        return None


def stored_account_password(username: str) -> str | None:
    return stored_secret("account", username)


def stored_camera_password(uid: str) -> str | None:
    return stored_secret("camera", uid)


def save_account_password(username: str, password: str) -> bool:
    return save_device_secret("account", username, password, "O-KAM Linux account")


def save_device_secret(category: str, identifier: str, secret: str, label: str) -> bool:
    try:
        result = subprocess.run(
            ["secret-tool", "store", f"--label={label}", *SECRET_APPLICATION_ATTRIBUTES, category, identifier],
            input=secret.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return result.returncode == 0
    except OSError:
        return False


def clear_account_password(username: str) -> bool:
    return clear_device_secret("account", username)


def clear_device_secret(category: str, identifier: str) -> bool:
    try:
        result = subprocess.run(
            ["secret-tool", "clear", *SECRET_APPLICATION_ATTRIBUTES, category, identifier],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return result.returncode == 0
    except OSError:
        return False


def reconnect_delay(attempts: int) -> int:
    return min(RECONNECT_MAX_SECONDS, 2 ** (attempts + 1))


def account_request(request: urllib.request.Request, timeout: float) -> bytes:
    path = urllib.parse.urlsplit(request.full_url).path
    stage = {
        "/user/summary": "account lookup",
        "/login/token": "account login",
        "/PC/device/show": "camera list",
    }.get(path, "account")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read(MAX_ACCOUNT_RESPONSE_BYTES + 1)
            if response.status != 200 or len(payload) > MAX_ACCOUNT_RESPONSE_BYTES:
                raise AccountError(f"O-KAM {stage} returned an invalid response.")
            return payload
    except urllib.error.HTTPError as ex:
        if path == "/login/token" and ex.code in (401, 403):
            raise AccountError(ACCOUNT_REJECTED_MESSAGE) from None
        raise AccountError(f"O-KAM {stage} failed (HTTP {ex.code}).") from None
    except urllib.error.URLError:
        raise AccountError(f"O-KAM {stage} is unreachable.") from None


class AccountWorker(QThread):
    devices_found = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, username: str, password: str) -> None:
        super().__init__()
        self.username = username
        self.password = password

    def run(self) -> None:
        try:
            client = Eye4AccountClient(opener=account_request)
            self.devices_found.emit(client.enumerate(self.username, self.password))
        except AccountError as ex:
            self.failed.emit(str(ex))
        except Exception:
            self.failed.emit("Unable to reach the O-KAM account service.")
        finally:
            self.username = ""
            self.password = ""


class ImouAccountWorker(QThread):
    devices_found = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, account: ImouAccount, secret: str | None = None) -> None:
        super().__init__()
        self.account = account
        self.secret = secret

    def run(self) -> None:
        try:
            secret = self.secret or stored_secret(IMOU_ACCOUNT_PROVIDER, self.account.app_id)
            devices = ImouClient(self.account, secret or "").devices()
            if self.isInterruptionRequested():
                return
            if self.secret and not save_device_secret(
                IMOU_ACCOUNT_PROVIDER, self.account.app_id, self.secret, "Camera Viewer Imou Life account",
            ):
                raise ImouError("Unable to save the Imou application key in the desktop keyring.")
            self.devices_found.emit(devices)
        except ImouError as ex:
            self.failed.emit(str(ex))
        except Exception:
            self.failed.emit("Unable to load the Imou Life account.")
        finally:
            self.secret = None


class NightVisionWorker(QThread):
    completed = pyqtSignal(str, bool, bool, str)

    def __init__(self, uid: str, target: tuple[str, int, str], forced: bool) -> None:
        super().__init__()
        self.uid = uid
        self.target = target
        self.forced = forced

    def run(self) -> None:
        host, channel, username = self.target
        try:
            password = stored_secret(IMOU_PROVIDER, self.uid)
            if not password:
                raise DahuaError(NIGHT_VISION_PASSWORD_MESSAGE)
            with DahuaClient(host, username, password) as client:
                changed = set_forced_night_vision(client, channel, self.forced)
            self.completed.emit(self.uid, self.forced, changed, "")
        except DahuaError as ex:
            self.completed.emit(self.uid, self.forced, False, str(ex))
        except Exception:
            self.completed.emit(self.uid, self.forced, False, NIGHT_VISION_FAILURE_MESSAGE)


class ImouClockWorker(QThread):
    def __init__(self, cameras: list[tuple[str, str, tuple[str, int, str]]]) -> None:
        super().__init__()
        self.cameras = cameras

    def run(self) -> None:
        for uid, name, (host, _, username) in self.cameras:
            if self.isInterruptionRequested():
                return
            try:
                password = stored_secret(IMOU_PROVIDER, uid)
                if not password:
                    raise DahuaError(NIGHT_VISION_PASSWORD_MESSAGE)
                with DahuaClient(host, username, password) as client:
                    offset = correct_clock(client)
                if offset is not None:
                    LOG.info("Set the clock of %s, which was %+.1f s off", name, offset)
            except DahuaError as ex:
                LOG.warning("Unable to check the clock of %s: %s", name, ex)
            except Exception as ex:
                LOG.warning("Unable to check the clock of %s: %s", name, type(ex).__name__)


class CameraFrameReader:
    def __init__(self) -> None:
        self.pending_frame: tuple[int, int, float] | None = None
        self.timestamp: float | None = None

    def read(self, session: CS2Session) -> tuple[bytes, int]:
        if self.pending_frame is None:
            header = session.read_exact(1, 32, timeout=VIDEO_READ_TIMEOUT_SECONDS)
            if header[:4] != b"\x55\xaa\x15\xa8":
                raise CS2Error("camera video framing is invalid")
            length = int.from_bytes(header[16:20], "little")
            if not 0 < length <= MAX_FRAME_BYTES:
                raise CS2Error("camera video frame is invalid")
            self.pending_frame = (
                length, header[4], int.from_bytes(header[8:12], "little") + int.from_bytes(header[6:8], "little") / 1000,
            )
        frame = session.read_exact(1, self.pending_frame[0], timeout=VIDEO_READ_TIMEOUT_SECONDS)
        frame_type = self.pending_frame[1]
        self.timestamp = self.pending_frame[2]
        self.pending_frame = None
        return frame, frame_type


def remux_to_matroska(
    video_path: Path,
    frame_rate: float,
    output_path: Path,
    audio_path: Path | None = None,
    audio_offset: float = 0.0,
) -> None:
    command = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "h264",
        "-i",
        str(video_path),
    ]
    if audio_path is not None:
        command += ["-itsoffset", f"{audio_offset:.3f}", "-f", "aac", "-i", str(audio_path), "-map", "0:v", "-map", "1:a"]
    command += [
        "-c",
        "copy",
        "-bsf:v",
        f"setts=ts=N/({frame_rate:.6f}*TB)",
        "-f",
        "matroska",
        str(output_path),
    ]
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=RECORDING_REMUX_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        output_path.unlink(missing_ok=True)
        raise OSError("ffmpeg did not finish the recording.") from None
    if result.returncode != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
        output_path.unlink(missing_ok=True)
        raise OSError(result.stderr.decode("utf-8", "replace").strip() or "ffmpeg failed.")


def mpv_stream_command(socket_path: Path, window_id: int, fill: bool) -> list[str]:
    command = [
        "mpv",
        *MPV_COMMON_OPTIONS,
        "--input-vo-keyboard=no",
        "--profile=low-latency",
        "--cache=no",
        "--untimed",
        "--no-audio",
        "--demuxer=lavf",
        "--demuxer-lavf-format=h264",
        f"--input-ipc-server={socket_path}",
        f"--wid={window_id}",
    ]
    if fill:
        command.append(MPV_FILL_OPTION)
    return command + ["-"]


def mpv_rtsp_command(
    socket_path: Path, window_id: int, fill: bool, camera: RtspCamera,
    sound_enabled: bool = False, playlist_fd: int | None = None,
) -> list[str]:
    command = mpv_stream_command(socket_path, window_id, fill)
    command.remove("--demuxer-lavf-format=h264")
    command.remove("--untimed")
    command.remove("--no-audio")
    command.insert(-1, "--mute=no" if sound_enabled else "--mute=yes")
    command.insert(-1, f"--aid={MPV_AUDIO_TRACK_ON if sound_enabled else MPV_AUDIO_TRACK_OFF}")
    command.insert(-1, f"--demuxer-readahead-secs={LIVE_READAHEAD_SECONDS}")
    command.insert(-1, f"--audio-buffer={LIVE_AUDIO_BUFFER_SECONDS}")
    command.insert(-1, RTSP_AUDIO_FILTER)
    # Denoising seven live windows with hqdn3d costs about four cores and drags
    # every frame back from the decoder; the iGPU does the same job for free.
    if hardware_decode_device() is None:
        command.insert(-1, RTSP_DENOISE_FILTER)
    else:
        command[command.index(MPV_SOFTWARE_DECODE_OPTION)] = MPV_VAAPI_DECODE_OPTION
        command.insert(-1, RTSP_VAAPI_DENOISE_FILTER)
    if camera.provider == IMOU_ACCOUNT_PROVIDER:
        command[-1] = "--idle=yes"
        command.insert(-1, "--demuxer-lavf-probesize=32768")
        command.insert(-1, "--demuxer-lavf-analyzeduration=0.000001")
        command.insert(-1, "--demuxer-lavf-o-add=fpsprobesize=0")
    elif camera.provider == IMOU_PROVIDER:
        if playlist_fd is None:
            raise ValueError("A private Imou stream playlist is required.")
        command[-1] = f"--playlist=/proc/self/fd/{playlist_fd}"
    elif camera.provider == V380_PROVIDER:
        bridge = v380.peek_bridge(camera.device_uid)
        if bridge is None:
            raise CameraCredentialError("The V380 camera is not connected.")
        command[-1] = bridge.url
        # This later --vf replaces the denoise chain, as it already did in
        # software: the lens crop needs the stream size, which only a filter
        # expression knows, so these windows keep paying for a copy back to
        # system memory but no longer for a software denoise.
        command.insert(-1, f"--vf=lavfi=[crop=iw:ih/{v380.LENS_COUNT}:0:ih/{v380.LENS_COUNT}*{camera.lens}]")
    else:
        bridge = get_bridge(camera.uid)
        command[-1] = bridge.url if bridge is not None else camera.url
    command.insert(-1, f"--rtsp-transport={camera.transport}")
    return command


def v380_password(camera: RtspCamera) -> str:
    password = stored_secret(V380_PROVIDER, camera.device_uid)
    if not password:
        raise CameraCredentialError("The V380 camera password is unavailable in the desktop keyring.")
    return password


def v380_bridge(camera: RtspCamera, main_stream: bool) -> v380.NativeBridge:
    bridge = v380.get_bridge(camera.device_uid, v380_password(camera), main_stream)
    if bridge is None:
        raise CameraCredentialError("The V380 camera is not configured.")
    return bridge


def v380_credentials_valid(camera: v380.DiscoveredCamera, username: str, password: str) -> bool:
    session = v380.V380Session(v380.V380Config(did=camera.did, address=camera.address, username=username), password)
    try:
        session.authenticate()
        return True
    except OSError:
        return False


def stop_mpv_player(player: subprocess.Popen[bytes] | None) -> None:
    if player is None:
        return
    if player.stdin is not None:
        try:
            player.stdin.close()
        except OSError:
            pass
    if player.poll() is None:
        player.terminate()
        try:
            player.wait(timeout=3)
        except subprocess.TimeoutExpired:
            player.kill()
            player.wait(timeout=3)


def media_directory() -> Path:
    pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    directory = (Path(pictures) if pictures else Path.home() / "Pictures") / STORAGE_NAME
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def safe_camera_name(name: str) -> str:
    return re.sub(r"[^\w.-]+", "_", name, flags=re.UNICODE).strip("._") or "Camera"


@dataclass(frozen=True)
class RtspCamera:
    uid: str
    name: str
    url: str
    transport: str = "tcp"
    provider: str = "rtsp"
    username: str = ""
    imou_account: ImouAccount | None = None
    imou_device: ImouDevice | None = None
    local_connection: LocalRtspConnection | None = None
    device_uid: str = ""
    lens: int = 0


def v380_device_uid(did: int) -> str:
    return f"rtsp:v380-{did}"


def v380_lens_uid(did: int, lens: int) -> str:
    return f"rtsp:v380-{did}-{lens}"


def detection_camera_name(camera: AccountDevice | RtspCamera) -> str:
    if isinstance(camera, RtspCamera) and camera.provider == V380_PROVIDER:
        suffix = f" {camera.lens + 1}"
        if camera.name.endswith(suffix) and len(camera.name) > len(suffix):
            return camera.name.removesuffix(suffix)
    return camera.name


def v380_cameras(did: int, base_name: str, username: str) -> list[RtspCamera]:
    device_uid = v380_device_uid(did)
    names = [f"{base_name} {lens + 1}" for lens in range(v380.LENS_COUNT)]
    return [
        RtspCamera(v380_lens_uid(did, lens), names[lens], "", "tcp", V380_PROVIDER, username,
                   device_uid=device_uid, lens=lens)
        for lens in range(v380.LENS_COUNT)
    ]


def imou_account_camera(account: ImouAccount, device: ImouDevice, settings: QSettings | None = None) -> RtspCamera:
    connection = None
    if settings is not None:
        try:
            records = json.loads(settings.value(IMOU_LOCAL_CONNECTIONS_SETTING, "{}", str))
            if not isinstance(records, dict):
                raise ValueError()
            record = records.get(device.uid(account.app_id))
            if record is not None:
                if not isinstance(record, dict):
                    raise ValueError()
                connection = LocalRtspConnection(**record)
        except (TypeError, ValueError):
            raise ValueError("The local Imou camera configuration is invalid.") from None
    return RtspCamera(device.uid(account.app_id), device.name, "", "tcp", IMOU_ACCOUNT_PROVIDER,
                      account.email, account, device, connection)


def load_imou_accounts(settings: QSettings) -> list[ImouAccount]:
    try:
        records = json.loads(settings.value(IMOU_ACCOUNTS_SETTING, "[]", str))
    except (ValueError, TypeError):
        return []
    accounts = {}
    for record in records if isinstance(records, list) else []:
        try:
            account = ImouAccount(**record)
            accounts[account.app_id] = account
        except (TypeError, ValueError):
            continue
    return list(accounts.values())


def load_imou_cameras(settings: QSettings, accounts: list[ImouAccount]) -> list[RtspCamera]:
    try:
        records = json.loads(settings.value(IMOU_CAMERAS_SETTING, "[]", str))
    except (ValueError, TypeError):
        return []
    cameras = {}
    by_id = {account.app_id: account for account in accounts}
    for record in records if isinstance(records, list) else []:
        try:
            account = by_id[record["app_id"]]
            camera = imou_account_camera(account, ImouDevice(**record["device"]), settings)
            cameras[camera.uid] = camera
        except (TypeError, ValueError, KeyError):
            continue
    return list(cameras.values())


@dataclass(frozen=True)
class CameraProfile:
    name: str
    cameras: tuple[str, ...]
    layout: str


def load_camera_profiles(settings: QSettings) -> list[CameraProfile]:
    try:
        records = json.loads(settings.value(CAMERA_PROFILES_SETTING, "[]", str))
    except (ValueError, TypeError):
        return []
    profiles = []
    for record in records if isinstance(records, list) else []:
        if not isinstance(record, dict):
            continue
        name, cameras, layout = record.get("name"), record.get("cameras"), record.get("layout")
        if (isinstance(name, str) and name.strip() and layout in CAMERA_LAYOUT_VALUES and isinstance(cameras, list)
                and all(isinstance(uid, str) for uid in cameras)):
            profiles.append(CameraProfile(name.strip(), tuple(cameras), layout))
    return sorted(profiles, key=lambda profile: profile.name.casefold())


def save_camera_profiles(settings: QSettings, profiles: list[CameraProfile]) -> None:
    ordered = sorted(profiles, key=lambda profile: profile.name.casefold())
    settings.setValue(CAMERA_PROFILES_SETTING, json.dumps([asdict(profile) for profile in ordered], ensure_ascii=False))
    settings.sync()


def fullscreen_alignment_records(settings: QSettings) -> list[dict]:
    try:
        records = json.loads(settings.value(FULLSCREEN_ALIGNMENT_SETTING, "[]", str))
    except (ValueError, TypeError):
        return []
    return [
        record for record in records if isinstance(record, dict) and record.get("layout") in CAMERA_LAYOUT_VALUES
        and isinstance(record.get("cameras"), list) and record.get("alignment") in FULLSCREEN_ALIGNMENTS
    ] if isinstance(records, list) else []


def load_fullscreen_alignment(settings: QSettings, layout: str, cameras: tuple[str, ...]) -> str:
    key = sorted(cameras)
    return next((record["alignment"] for record in fullscreen_alignment_records(settings)
                 if record["layout"] == layout and record["cameras"] == key), FULLSCREEN_DEFAULT_ALIGNMENT)


def save_fullscreen_alignment(settings: QSettings, layout: str, cameras: tuple[str, ...], alignment: str) -> None:
    key = sorted(cameras)
    records = [record for record in fullscreen_alignment_records(settings)
               if record["layout"] != layout or record["cameras"] != key]
    if alignment != FULLSCREEN_DEFAULT_ALIGNMENT:
        records.append({"layout": layout, "cameras": key, "alignment": alignment})
    settings.setValue(FULLSCREEN_ALIGNMENT_SETTING, json.dumps(records))
    settings.sync()


def fullscreen_alignment_top(alignment: str, slack: int) -> int:
    return FULLSCREEN_ALIGNMENTS.index(alignment) * slack // 2


def nearest_fullscreen_alignment(slack: int, top: int) -> str:
    return min(FULLSCREEN_ALIGNMENTS, key=lambda alignment: abs(fullscreen_alignment_top(alignment, slack) - top))


MOSAIC_TILE_ASPECT = VIDEO_ASPECT_WIDTH / VIDEO_ASPECT_HEIGHT
MOSAIC_MAX_CAMERAS = 12
MOSAIC_MAX_CELLS = 12
MOSAIC_MIN_COVERAGE = 0.9
DOCK_TOLERANCE_PX = 8
MOSAIC_ASPECT_TOLERANCE = 0.15
DOCK_FRACTIONS = (0.5, 1.0)
DOCK_FIT_DELAY_MS = 1000


@functools.lru_cache(maxsize=None)
def _mosaic_pack(count: int, aspect: float) -> tuple[float, tuple[tuple[float, float, float, float], ...]]:
    if count == 1:
        if aspect >= MOSAIC_TILE_ASPECT:
            tile_w, tile_h = MOSAIC_TILE_ASPECT / aspect, 1.0
        else:
            tile_w, tile_h = 1.0, aspect / MOSAIC_TILE_ASPECT
        return tile_w * tile_h, (((1 - tile_w) / 2, (1 - tile_h) / 2, tile_w, tile_h),)
    best = (-1.0, ())
    ratios = [index / 12 for index in range(1, 12)]
    for first in range(1, count):
        second = count - first
        for ratio in ratios:
            left_cov, left = _mosaic_pack(first, round(ratio * aspect, 2))
            right_cov, right = _mosaic_pack(second, round((1 - ratio) * aspect, 2))
            coverage = left_cov * ratio + right_cov * (1 - ratio)
            if coverage > best[0]:
                placed = tuple((x * ratio, y, w * ratio, h) for x, y, w, h in left)
                placed += tuple((ratio + x * (1 - ratio), y, w * (1 - ratio), h) for x, y, w, h in right)
                best = (coverage, placed)
            top_cov, top = _mosaic_pack(first, round(aspect / ratio, 2))
            bottom_cov, bottom = _mosaic_pack(second, round(aspect / (1 - ratio), 2))
            coverage = top_cov * ratio + bottom_cov * (1 - ratio)
            if coverage > best[0]:
                placed = tuple((x, y * ratio, w, h * ratio) for x, y, w, h in top)
                placed += tuple((x, ratio + y * (1 - ratio), w, h * (1 - ratio)) for x, y, w, h in bottom)
                best = (coverage, placed)
    return best


def _compute_mosaic_grid(count: int, aspect: float) -> tuple[int, list[tuple[int, int, int, int]]] | None:
    if not 2 <= count <= MOSAIC_MAX_CAMERAS or aspect <= 0:
        return None
    coverage, rects = _mosaic_pack(count, round(aspect, 2))
    if coverage < MOSAIC_MIN_COVERAGE:
        return None
    for cells in range(2, MOSAIC_MAX_CELLS + 1):
        spans = []
        for x, y, w, h in rects:
            left, top = round(x * cells), round(y * cells)
            colspan, rowspan = round(w * cells), round(h * cells)
            if colspan < 1 or rowspan < 1 or abs(x * cells - left) > 0.08 or abs(y * cells - top) > 0.08 \
                    or abs(w * cells - colspan) > 0.08 or abs(h * cells - rowspan) > 0.08:
                break
            spans.append((top, left, rowspan, colspan))
        else:
            if all(0 <= r and 0 <= c and r + rs <= cells and c + cs <= cells for r, c, rs, cs in spans):
                spans.sort(key=lambda span: (-span[2] * span[3], span[0], span[1]))
                return cells, spans
    return None


_MOSAIC_CACHE: dict[tuple[int, float], tuple[int, list[tuple[int, int, int, int]]] | None] = {}
_MOSAIC_LOCK = threading.Lock()


def camera_sort_key(camera: AccountDevice | RtspCamera) -> tuple[tuple[str | int, ...], str]:
    name = unicodedata.normalize("NFKD", camera.name).encode("ascii", "ignore").decode().casefold()
    return tuple(int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)), camera.uid


def docked_span(start: int, length: int, area_start: int, area_length: int) -> bool:
    touches = (abs(start - area_start) <= DOCK_TOLERANCE_PX
               or abs(start + length - area_start - area_length) <= DOCK_TOLERANCE_PX)
    return touches and any(abs(length - area_length * fraction) <= DOCK_TOLERANCE_PX for fraction in DOCK_FRACTIONS)


def rects_close(first: QRect, second: QRect) -> bool:
    return all(abs(a - b) <= DOCK_TOLERANCE_PX for a, b in zip(first.getCoords(), second.getCoords()))


MOSAIC_ASPECTS = tuple(sorted({round(MOSAIC_TILE_ASPECT * wide / tall, 2) for wide in range(1, 4) for tall in range(1, 4)}))


def mosaic_key(count: int, width: int, height: int) -> tuple[int, float]:
    return count, round(width / height, 2)


def aspect_distance(aspect: float, target: float) -> float:
    return abs(math.log(aspect / target))


def aspect_close(aspect: float, target: float) -> bool:
    return aspect_distance(aspect, target) <= math.log1p(MOSAIC_ASPECT_TOLERANCE)


def mosaic_aspects(width: int, height: int, tolerant: bool = False) -> list[float]:
    aspect = round(width / height, 2)
    if not tolerant:
        return [aspect]
    nearby = sorted((candidate for candidate in MOSAIC_ASPECTS
                     if candidate != aspect and aspect_close(candidate, aspect)),
                    key=lambda candidate: aspect_distance(candidate, aspect))
    return [aspect, *nearby]


def mosaic_computed(count: int, width: int, height: int, tolerant: bool = False) -> bool:
    if width <= 0 or height <= 0:
        return True
    with _MOSAIC_LOCK:
        return all((count, aspect) in _MOSAIC_CACHE for aspect in mosaic_aspects(width, height, tolerant))


def compute_mosaic(count: int, width: int, height: int, tolerant: bool = False) -> None:
    if width <= 0 or height <= 0:
        return
    for aspect in mosaic_aspects(width, height, tolerant):
        with _MOSAIC_LOCK:
            if (count, aspect) in _MOSAIC_CACHE:
                continue
        result = _compute_mosaic_grid(count, aspect)
        with _MOSAIC_LOCK:
            _MOSAIC_CACHE[(count, aspect)] = result


def mosaic_grid(
    count: int, width: int, height: int, tolerant: bool = False,
) -> tuple[int, list[tuple[int, int, int, int]]] | None:
    """A square cell grid and one (row, col, rowspan, colspan) span per tile that fills the screen
    with varied 16:9 sizes, read from the cache that precompute_mosaics fills in the background;
    returns None (uniform grid) when the layout is not yet computed or has no clean fill."""
    if width <= 0 or height <= 0:
        return None
    with _MOSAIC_LOCK:
        return next((grid for aspect in mosaic_aspects(width, height, tolerant)
                     if (grid := _MOSAIC_CACHE.get((count, aspect))) is not None), None)


def precompute_mosaics(width: int, height: int, counts: range = range(2, 10)) -> None:
    for count in counts:
        compute_mosaic(count, width, height)


def camera_continuous_allowed(camera: AccountDevice | RtspCamera) -> bool:
    return (not isinstance(camera, RtspCamera) or camera.provider != IMOU_ACCOUNT_PROVIDER
            or camera.local_connection is not None
            or camera.imou_account is not None and camera.imou_account.cloud_recording)


def vendor_connection_available(camera: AccountDevice | RtspCamera) -> bool:
    if isinstance(camera, RtspCamera) and camera.provider == V380_PROVIDER:
        return False
    if not isinstance(camera, RtspCamera) or camera.provider == IMOU_ACCOUNT_PROVIDER:
        return True
    try:
        return load_icam365_config(camera.uid) is not None
    except OSError:
        return False


def create_menu(parent: QWidget) -> QMenu:
    menu = QMenu(parent)
    menu.setStyleSheet(MENU_STYLE)
    return menu


def set_replay_menu(button: QPushButton, remote: Callable[[], None], local: Callable[[], None]) -> None:
    previous = button.menu()
    if previous is not None:
        previous.deleteLater()
    menu = create_menu(button)
    menu.addAction("Camera recordings").triggered.connect(remote)
    menu.addAction("Local recordings (24 h)").triggered.connect(local)
    button.setMenu(menu)


class CameraCredentialError(OSError):
    pass


def imou_rtsp_url(address: str, port: int = 554, channel: int = 1) -> str:
    host = ipaddress.ip_address(address)
    if (not host.is_private or host.is_loopback or host.is_multicast or host.is_unspecified
            or not 1 <= port <= 65535 or not 1 <= channel <= 128):
        raise ValueError("Enter a local camera address, port, and channel.")
    authority = f"[{host}]" if host.version == 6 else str(host)
    return f"rtsp://{authority}:{port}{IMOU_RTSP_PATH}?channel={channel}&subtype=0"


class ImouCameraForm(QFormLayout):
    def __init__(self, camera: RtspCamera | None = None) -> None:
        super().__init__()
        connection = camera.local_connection if camera is not None else None
        parsed = urllib.parse.urlsplit(connection.url if connection is not None else camera.url if camera else "")
        query = dict(urllib.parse.parse_qsl(parsed.query))
        default_channel = int(camera.imou_device.channel_id) + 1 if camera and camera.imou_device else 1
        self.name = QLineEdit(camera.name if camera else "")
        self.name.setPlaceholderText("Driveway")
        self.address = QLineEdit(parsed.hostname or "")
        self.address.setPlaceholderText("192.168.1.100")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(parsed.port or 554)
        self.channel = QSpinBox()
        self.channel.setRange(1, 128)
        self.channel.setValue(int(query.get("channel", default_channel)))
        self.username = QLineEdit(connection.username if connection else "admin")
        self.password = QLineEdit(stored_secret(IMOU_PROVIDER, camera.uid) or "" if camera else "")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Camera safety code or device password")
        for label, field in (("Name", self.name), ("Local IP address", self.address), ("RTSP port", self.port),
                             ("Channel", self.channel), ("Camera username", self.username), ("Device password", self.password)):
            self.addRow(label, field)

    def local_url(self) -> str:
        return imou_rtsp_url(self.address.text().strip(), self.port.value(), self.channel.value())


def camera_stream_url(camera: RtspCamera) -> str:
    if camera.provider != IMOU_PROVIDER:
        return camera.url
    return authenticated_imou_url(camera, camera.url, camera.username)


def authenticated_imou_url(camera: RtspCamera, url: str, username: str) -> str:
    password = stored_secret(IMOU_PROVIDER, camera.uid)
    if not password:
        raise CameraCredentialError("The Imou camera password is unavailable in the desktop keyring.")
    parsed = urllib.parse.urlsplit(url)
    username = urllib.parse.quote(username, safe="")
    password = urllib.parse.quote(password, safe="")
    url = urllib.parse.urlunsplit((
        parsed.scheme, f"{username}:{password}@{parsed.netloc}", parsed.path, parsed.query, parsed.fragment,
    ))
    if "\n" in url or "\r" in url:
        raise CameraCredentialError("The Imou camera URL is invalid.")
    return url


def private_stream_descriptor(contents: str) -> int:
    descriptor = os.memfd_create("camera-viewer-stream", os.MFD_CLOEXEC)
    try:
        data = contents.encode("utf-8")
        with os.fdopen(descriptor, "wb", closefd=False) as stream:
            stream.write(data)
        os.lseek(descriptor, 0, os.SEEK_SET)
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


def imou_mpv_playlist(camera: RtspCamera) -> int:
    return private_stream_descriptor(f"{camera_stream_url(camera)}\n")


def imou_ffmpeg_playlist(camera: RtspCamera) -> int:
    return private_ffmpeg_playlist(camera_stream_url(camera), camera.transport)


def private_ffmpeg_playlist(url: str, transport: str, wallclock: bool = False, low_latency: bool = False) -> int:
    url = url.replace("'", "'\\''")
    contents = f"ffconcat version 1.0\nfile '{url}'\noption rtsp_transport {transport}\n"
    if wallclock:
        contents += f"option {IMOU_INPUT_CLOCK.replace('=', ' ')}\n"
    if low_latency:
        contents += "option analyzeduration 1000000\noption probesize 32768\noption fpsprobesize 0\n"
    return private_stream_descriptor(contents)


def icam365_control_request(
    camera: RtspCamera, method: str, path: str, status: int, body: bytes | None = None,
) -> bool:
    if camera.provider != "rtsp":
        return False
    connection: http.client.HTTPConnection | None = None
    try:
        host = urllib.parse.urlsplit(camera.url).hostname
        if host is None:
            return False
        connection = http.client.HTTPConnection(host, ICAM365_LIGHT_PORT, timeout=3)
        connection.request(method, path)
        response = connection.getresponse()
        return response.status == status and response.getheader("Server") == ICAM365_SERVER and (
            body is None or response.read() == body
        )
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        if connection is not None:
            connection.close()


def icam365_light_request(camera: RtspCamera, mode: str | None = None) -> bool:
    if mode is not None and mode not in (ICAM365_LIGHT_ON, ICAM365_LIGHT_AUTO):
        return False
    path = ICAM365_LIGHT_PATH if mode is None else f"{ICAM365_LIGHT_PATH}?mode={mode}"
    return icam365_control_request(camera, "HEAD" if mode is None else "GET", path, 200,
                                   None if mode is None else b"OK")


def icam365_ptz_request(camera: RtspCamera, direction: str | None = None) -> bool:
    if direction is None:
        return icam365_control_request(camera, "HEAD", ICAM365_PTZ_PATH, 400)
    action = ICAM365_TILT_ACTIONS.get(direction)
    if action is None:
        return False
    started = False
    try:
        started = icam365_control_request(camera, "GET", f"{ICAM365_PTZ_PATH}?act={action}", 200, b"OK")
        if started:
            time.sleep(ICAM365_TILT_PULSE_SECONDS)
    finally:
        stopped = icam365_control_request(camera, "GET", f"{ICAM365_PTZ_PATH}?act={ICAM365_PTZ_STOP}", 200, b"OK")
        if not stopped:
            stopped = icam365_control_request(camera, "GET", f"{ICAM365_PTZ_PATH}?act={ICAM365_PTZ_STOP}", 200, b"OK")
    return started and stopped


def valid_rtsp_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url)
        return (parsed.scheme.lower() == "rtsp" and bool(parsed.hostname)
                and not parsed.username and not parsed.password and parsed.port != 0)
    except ValueError:
        return False


def valid_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return len(host) <= 253 and HOST_NAME_PATTERN.fullmatch(host) is not None
    return True


def load_rtsp_cameras(settings: QSettings) -> list[RtspCamera]:
    try:
        records = json.loads(settings.value(RTSP_CAMERAS_SETTING, "[]", str))
        if not isinstance(records, list):
            return []
        return [
            RtspCamera(
                record["uid"], record["name"], record["url"], record.get("transport", "tcp"),
                record.get("provider", "rtsp"), record.get("username", ""),
                device_uid=record.get("device_uid", ""), lens=record.get("lens", 0),
            )
            for record in records
            if isinstance(record, dict)
            and isinstance(record.get("uid"), str)
            and record["uid"].startswith("rtsp:")
            and isinstance(record.get("name"), str)
            and record["name"].strip()
            and isinstance(record.get("url"), str)
            and (valid_rtsp_url(record["url"]) or record.get("provider") == V380_PROVIDER)
            and record.get("transport", "tcp") in ("udp", "tcp")
            and record.get("provider", "rtsp") in ("rtsp", IMOU_PROVIDER, V380_PROVIDER)
            and isinstance(record.get("username", ""), str)
            and (record.get("provider", "rtsp") != IMOU_PROVIDER or bool(record.get("username", "").strip()))
            and (record.get("provider", "rtsp") != V380_PROVIDER
                 or (isinstance(record.get("device_uid"), str) and record["device_uid"].startswith("rtsp:v380-")
                     and isinstance(record.get("lens"), int) and 0 <= record["lens"] < v380.LENS_COUNT))
        ]
    except (ValueError, TypeError):
        return []


def rtsp_sound_enabled(settings: QSettings | None, camera: RtspCamera) -> bool:
    return settings.value(f"{RTSP_SOUND_SETTING}/{camera.uid}", False, bool) if settings is not None else False


def patrol_enabled(settings: QSettings | None, uid: str) -> bool:
    return settings.value(f"{PATROL_SETTING}/{uid}", False, bool) if settings is not None else False


def apply_patrol(
    settings: QSettings | None, uid: str, panel: MovementControls,
    worker: StreamWorker | RtspStreamWorker | None, enabled: bool,
) -> None:
    if settings is not None:
        settings.setValue(f"{PATROL_SETTING}/{uid}", enabled)
        settings.sync()
    panel.set_patrol(enabled)
    if isinstance(worker, StreamWorker):
        worker.set_patrol(enabled)


def link_patrol_night_vision(settings: QSettings | None, uid: str, worker: StreamWorker) -> None:
    if settings is None:
        return
    worker.patrol_night_vision_enabled = settings.value(PATROL_NIGHT_VISION_SETTING, True, bool)
    worker.patrol_night_vision_switched = settings.value(f"{PATROL_NIGHT_VISION_SWITCHED_SETTING}/{uid}", False, bool)
    worker.patrol_night_vision_applied = worker.patrol_night_vision_switched
    worker.patrol_night_vision_changed.connect(lambda switched: store_patrol_night_vision(settings, uid, switched))


def link_camera_clock(settings: QSettings | None, worker: StreamWorker) -> None:
    if settings is not None:
        worker.clock_sync_enabled = settings.value(CAMERA_CLOCK_SYNC_SETTING, True, bool)


def camera_clock_offset(status: dict[str, str], received: float) -> float | None:
    try:
        camera_time = int(status[CAMERA_TIME_FIELD])
    except (KeyError, ValueError):
        return None
    return camera_time - received - time.localtime(received).tm_gmtoff


def camera_clock_path(moment: float) -> str:
    return CAMERA_CLOCK_PATH.format(tz=-time.localtime(moment).tm_gmtoff, now=int(moment))


def store_patrol_night_vision(settings: QSettings, uid: str, switched: bool) -> None:
    settings.setValue(f"{PATROL_NIGHT_VISION_SWITCHED_SETTING}/{uid}", switched)
    settings.sync()


def night_vision_target(camera: AccountDevice | RtspCamera) -> tuple[str, int, str] | None:
    if not isinstance(camera, RtspCamera):
        return None
    if camera.provider == IMOU_PROVIDER:
        url, username = camera.url, camera.username
    elif camera.provider == IMOU_ACCOUNT_PROVIDER and camera.local_connection is not None:
        url, username = camera.local_connection.url, camera.local_connection.username
    else:
        return None
    try:
        parsed = urllib.parse.urlsplit(url)
        channel = urllib.parse.parse_qs(parsed.query).get("channel", ["1"])[0]
    except ValueError:
        return None
    if not parsed.hostname or not username or not channel.isdecimal() or int(channel) < 1:
        return None
    return parsed.hostname, int(channel) - 1, username


def night_vision_schedule(settings: QSettings, uid: str) -> tuple[QTime, QTime] | None:
    start, separator, end = settings.value(f"{NIGHT_VISION_SETTING}/{uid}", "", str).partition(NIGHT_VISION_SEPARATOR)
    schedule = QTime.fromString(start, NIGHT_VISION_TIME_FORMAT), QTime.fromString(end, NIGHT_VISION_TIME_FORMAT)
    if not separator or not all(value.isValid() for value in schedule) or schedule[0] == schedule[1]:
        return None
    return schedule


def night_vision_label(schedule: tuple[QTime, QTime]) -> str:
    return f"{schedule[0].toString(NIGHT_VISION_TIME_FORMAT)} to {schedule[1].toString(NIGHT_VISION_TIME_FORMAT)}"


def night_vision_forced(schedule: tuple[QTime, QTime], now: QTime) -> bool:
    start, end = schedule
    return start <= now < end if start < end else now >= start or now < end


def available_presets(status: dict[str, str]) -> list[str]:
    try:
        flags = f"{int(status.get(PRESET_FLAGS_FIELD, '0')):0{PRESET_FLAG_BITS}b}"
    except ValueError:
        return []
    return [command for command, flag in zip(PRESET_COMMANDS, flags) if flag == "1"]


def patrol_order(presets: list[str]) -> list[str]:
    return presets + presets[-2:0:-1]


def guard_preset(status: dict[str, str]) -> str | None:
    command = f"Preset {status.get(GUARD_FIELD, '')}"
    return command if command in PRESET_COMMANDS else None


def guard_path(command: str | None) -> str:
    return GUARD_PATH.format(preset=GUARD_DISABLED if command is None else command.removeprefix("Preset "))


def camera_time(timestamp: float) -> datetime:
    return datetime.fromtimestamp(timestamp, timezone.utc).replace(tzinfo=None)


def camera_timestamp(moment: datetime) -> float:
    return moment.replace(tzinfo=timezone.utc).timestamp()


def mpv_request(socket_path: Path | None, command: list[object]) -> tuple[bool, object]:
    if socket_path is None:
        return False, None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(2)
            connection.connect(str(socket_path))
            connection.sendall(json.dumps({"command": command}).encode("utf-8") + b"\n")
            response = bytearray()
            while b"\n" not in response and len(response) < MAX_MPV_RESPONSE_BYTES:
                chunk = connection.recv(4096)
                if not chunk:
                    break
                response.extend(chunk)
        answer = json.loads(response.split(b"\n", 1)[0])
        return answer.get("error") == "success", answer.get("data")
    except (OSError, ValueError, IndexError, AttributeError):
        return False, None


def zoomed_video_pan(
    pan: tuple[float, float], old_level: int, new_level: int,
    x: int, y: int, width: int, height: int,
) -> tuple[float, float]:
    old_scale = 2 ** (old_level / 2)
    new_scale = 2 ** (new_level / 2)
    offset_x = (x - width / 2) / max(1, width)
    offset_y = (y - height / 2) / max(1, height)
    return (
        offset_x / new_scale - (offset_x / old_scale - pan[0]),
        offset_y / new_scale - (offset_y / old_scale - pan[1]),
    )


def dragged_video_pan(
    pan: tuple[float, float], level: int, dx: int, dy: int, width: int, height: int,
) -> tuple[float, float]:
    scale = 2 ** (level / 2)
    return (pan[0] + dx / max(1, width * scale), pan[1] + dy / max(1, height * scale))


def set_mpv_sound(command: Callable[[list[object]], bool], enabled: bool) -> bool:
    return (command(["set_property", "aid", MPV_AUDIO_TRACK_ON if enabled else MPV_AUDIO_TRACK_OFF])
            and command(["set_property", "mute", not enabled]))


def apply_mpv_video_pan(
    command: Callable[[list[object]], bool], pan: tuple[float, float], level: int,
) -> tuple[float, float]:
    limit = (1 - 1 / 2 ** (level / 2)) / 2
    clamped = tuple(min(limit, max(-limit, value)) for value in pan)
    command(["set_property", "video-pan-x", clamped[0]])
    command(["set_property", "video-pan-y", clamped[1]])
    return clamped


class VideoRecorder:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.raw_path = path.with_name(path.name + RAW_RECORDING_SUFFIX)
        self.raw_file: BinaryIO | None = None
        self.frames = 0
        self.first_frame_time = 0.0
        self.last_frame_time = 0.0

    @property
    def started(self) -> bool:
        return self.raw_file is not None

    def write(self, frame: bytes, keyframe: bool, now: float) -> bool:
        if self.raw_file is None:
            if not keyframe:
                return False
            self.raw_file = self.raw_path.open("xb")
            self.first_frame_time = now
        self.raw_file.write(frame)
        self.frames += 1
        self.last_frame_time = now
        return True

    def frame_rate(self) -> float:
        duration = self.last_frame_time - self.first_frame_time
        return (self.frames - 1) / duration

    def finish(self) -> Path:
        if self.raw_file is None:
            raise OSError("No video was recorded.")
        self.raw_file.close()
        try:
            if self.frames < MIN_RECORDING_FRAMES or self.last_frame_time <= self.first_frame_time:
                raise OSError("The recording is too short.")
            remux_to_matroska(self.raw_path, self.frame_rate(), self.path)
        finally:
            self.raw_path.unlink(missing_ok=True)
        return self.path


def continuous_directory() -> Path:
    videos = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
    directory = (Path(videos) if videos else Path.home() / "Videos") / STORAGE_NAME / CONTINUOUS_FOLDER
    directory.mkdir(parents=True, exist_ok=True)
    return directory


_LOCAL_DETECTION_ENGINE: DetectionEngine | None = None
_LOCAL_DETECTION_LOCK = threading.Lock()


def local_detection_engine() -> DetectionEngine:
    global _LOCAL_DETECTION_ENGINE
    with _LOCAL_DETECTION_LOCK:
        if _LOCAL_DETECTION_ENGINE is None or _LOCAL_DETECTION_ENGINE.stopped.is_set():
            tail_seconds = QSettings(STORAGE_NAME, STORAGE_NAME).value(DETECTION_TAIL_SETTING, EVENT_TAIL_SECONDS, int)
            _LOCAL_DETECTION_ENGINE = DetectionEngine(continuous_directory(), max(1, tail_seconds))
        return _LOCAL_DETECTION_ENGINE


def measured_video_rate(times: deque[float]) -> float | None:
    if len(times) < 4 or times[-1] - times[0] < 2:
        return None
    rate = (len(times) - 1) / (times[-1] - times[0])
    return round(rate, 3) if 1 <= rate <= 60 else None


def update_local_detector(
    worker: StreamWorker | RtspStreamWorker, camera: AccountDevice | RtspCamera,
    source: Callable[[], tuple[list[str], int | None, bool]],
) -> DetectionPipeline | None:
    enabled = worker.local_detection_enabled and worker.continuous_enabled.is_set()
    if isinstance(worker, StreamWorker):
        enabled = enabled and worker.continuous is not None
    elif worker.continuous is None or worker.continuous.poll() is not None:
        enabled = False
    if not enabled:
        if worker.local_detector is not None:
            worker.local_detector.close()
            worker.local_detector = None
        return None
    if worker.local_detector is not None:
        if worker.local_detector.process.poll() is None and not worker.local_detector.engine.stopped.is_set():
            return worker.local_detector
        worker.local_detection_retry_at = time.monotonic() + 10
        worker.local_error_callback(f"Local detection decoder stopped for {camera.name}.")
        worker.local_detector.close()
        worker.local_detector = None
        return None
    if worker.local_event_callback is None or time.monotonic() < worker.local_detection_retry_at:
        return None
    try:
        if not model_path().is_file():
            raise OSError("The local detection model is missing; run ./install.sh.")
        input_args, descriptor, raw_input = source()
        worker.local_detector = DetectionPipeline(
            local_detection_engine(), camera.uid, detection_camera_name(camera), continuous_prefix(camera),
            input_args, worker.local_event_callback, worker.local_error_callback, descriptor, raw_input,
            worker.local_motion_area,
            stacked_lenses=v380.LENS_COUNT if isinstance(camera, RtspCamera) and camera.provider == V380_PROVIDER else 1,
        )
        LOG.info("Local detection started for %s", camera.name)
        return worker.local_detector
    except (OSError, ValueError, ImportError) as ex:
        worker.local_detection_retry_at = time.monotonic() + 60
        LOG.warning("Local detection unavailable for %s: %s", camera.name, ex)
        worker.local_error_callback(f"Local detection unavailable for {camera.name}.")
        return None


def local_motion_area(settings: QSettings | None, uid: str) -> float:
    if settings is None:
        return MOTION_AREA_THRESHOLD
    return settings.value(f"{LOCAL_MOTION_AREA_SETTING}/{uid}", MOTION_AREA_THRESHOLD * 100, float) / 100


def continuous_prefix(camera: AccountDevice | RtspCamera) -> str:
    name = safe_camera_name(camera.name)
    return f"{name}_{camera.uid[5:13]}" if isinstance(camera, RtspCamera) else name


def camera_recordings(camera: AccountDevice | RtspCamera, active: set[Path] | None = None) -> list[Path]:
    prefix = continuous_prefix(camera) + "_"
    latest_write = time.time() - REPLAY_FILE_IDLE_SECONDS
    active = active or set()
    recordings = []
    for path in continuous_directory().glob(f"{prefix}*{MATROSKA_SUFFIX}"):
        if not path.name.startswith(prefix) or segment_time(path) is None:
            continue
        try:
            details = path.stat()
        except OSError:
            continue
        if details.st_size > 0 and details.st_mtime <= latest_write and path not in active:
            recordings.append(path)
    return sorted(recordings, key=lambda path: path.name)


def segment_time(path: Path) -> datetime | None:
    match = CONTINUOUS_NAME_PATTERN.fullmatch(path.name)
    if match is None:
        return None
    try:
        return datetime.strptime(match.group(1), CONTINUOUS_TIME_FORMAT)
    except ValueError:
        return None


def recorded_time(path: Path) -> timedelta:
    start = segment_time(path)
    try:
        elapsed = path.stat().st_mtime - start.timestamp() if start is not None else 0.0
    except OSError:
        return timedelta()
    return timedelta(seconds=min(max(0.0, elapsed), CONTINUOUS_SEGMENT_SECONDS))


def prune_continuous_recordings(directory: Path, retention: timedelta) -> None:
    cameras: dict[str, list[Path]] = {}
    for path in directory.iterdir():
        if segment_time(path) is not None:
            cameras.setdefault(path.name.rsplit("_", 2)[0], []).append(path)
    for paths in cameras.values():
        kept = timedelta()
        for path in sorted(paths, key=lambda path: path.name, reverse=True):
            if kept < retention:
                kept += recorded_time(path)
                continue
            path.unlink(missing_ok=True)
            LOG.info("Deleted continuous recording %s", path.name)


def recover_continuous_recordings(directory: Path, raw_paths: tuple[Path, ...] | None = None) -> None:
    for raw_path in raw_paths if raw_paths is not None else directory.glob(f"*{MATROSKA_SUFFIX}{RAW_RECORDING_SUFFIX}"):
        output = raw_path.with_suffix("")
        start = segment_time(output)
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=nb_read_packets",
                 "-of", "csv=p=0", "-f", "h264", str(raw_path)],
                capture_output=True,
                text=True,
                timeout=RECORDING_REMUX_TIMEOUT_SECONDS,
                check=False,
            )
            frames = int(result.stdout.strip().split(",")[0])
            recorded_until = raw_path.stat().st_mtime
            duration = datetime.fromtimestamp(recorded_until) - start if start is not None else timedelta()
            if frames < MIN_RECORDING_FRAMES or duration.total_seconds() <= 0:
                raise OSError("The interrupted recording is empty.")
            remux_to_matroska(raw_path, frames / duration.total_seconds(), output)
            os.utime(output, (recorded_until, recorded_until))
            raw_path.unlink(missing_ok=True)
            LOG.info("Recovered interrupted recording %s", output.name)
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as ex:
            LOG.info("Could not recover %s: %s", raw_path.name, ex)


def h264_sequence_parameters(frame: bytes) -> bytes:
    start = frame.find(H264_START_CODE)
    while 0 <= start < len(frame) - len(H264_START_CODE):
        end = frame.find(H264_START_CODE, start + len(H264_START_CODE))
        if frame[start + len(H264_START_CODE)] & 0x1F == H264_SEQUENCE_PARAMETERS:
            return frame[start + len(H264_START_CODE):end if end >= 0 else len(frame)].rstrip(b"\x00")
        start = end
    return b""


class ContinuousRecorder:
    def __init__(self, directory: Path, prefix: str) -> None:
        self.directory = directory
        self.prefix = prefix
        self.recorder: VideoRecorder | None = None
        self.segment_started = 0.0
        self.sequence_parameters = b""

    def write(self, frame: bytes, keyframe: bool, now: float) -> None:
        sequence_parameters = h264_sequence_parameters(frame) if keyframe else b""
        if self.recorder is not None and keyframe and (
                now - self.segment_started >= CONTINUOUS_SEGMENT_SECONDS
                or sequence_parameters and sequence_parameters != self.sequence_parameters):
            self.close()
        if self.recorder is None:
            if not keyframe:
                return
            path = self.directory / f"{self.prefix}_{datetime.now():{CONTINUOUS_TIME_FORMAT}}{MATROSKA_SUFFIX}"
            self.recorder = VideoRecorder(path)
            self.segment_started = now
            self.sequence_parameters = sequence_parameters
            prune_continuous_recordings(self.directory, CONTINUOUS_RETENTION)
        try:
            self.recorder.write(frame, keyframe, now)
        except OSError as ex:
            LOG.info("Continuous recording stopped: %s", ex)
            self.close()

    def close(self) -> None:
        recorder = self.recorder
        self.recorder = None
        if recorder is None or not recorder.started:
            return
        threading.Thread(target=self._save, args=(recorder,)).start()

    def _save(self, recorder: VideoRecorder) -> None:
        try:
            LOG.info("Saved continuous recording %s", recorder.finish().name)
        except OSError as ex:
            LOG.info("Could not save continuous recording %s: %s", recorder.path.name, ex)


RELAY_SLUG_MAX_LENGTH = 40
CAMERA_RELAY_RETRY_SECONDS = 5
CAMERA_RELAY_MAX_RETRY_SECONDS = 300
CAMERA_RELAY_STABLE_SECONDS = 20
CAMERA_RELAY_STOP_SECONDS = 3
SRT_PACKET_SIZE = 1316


def camera_relay_url(name: str, settings_path: Path = v380.RELAY_SETTINGS_PATH) -> tuple[str, str] | None:
    settings = v380.read_relay_settings(settings_path)
    base = settings.get("url", "")
    if not base:
        return None
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:RELAY_SLUG_MAX_LENGTH].strip("-")
    parsed = urllib.parse.urlsplit(base if isinstance(base, str) else "")
    try:
        port = parsed.port
    except ValueError:
        port = None
    credentials = v380.relay_credentials_from(settings)
    if not (slug and credentials is not None and parsed.scheme == "srt" and parsed.hostname is not None
            and v380.is_local_address(parsed.hostname) and port is not None and parsed.username is None
            and parsed.password is None and not parsed.query and not parsed.fragment
            and v380.RELAY_PATH_PATTERN.fullmatch(parsed.path + slug) is not None):
        LOG.warning("No relay for %s: the relay needs an srt:// address of the local network, a user and a password", name)
        return None
    path = parsed.path.lstrip("/") + slug
    user, password = credentials
    return f"srt://{parsed.hostname}:{port}?streamid=publish:{path}:{user}:{password}&pkt_size={SRT_PACKET_SIZE}", path


def camera_relay_output(url: str) -> list[str]:
    return ["-map", "0:v:0", "-c", "copy", "-f", "mpegts", url]


class CameraRelay:
    def __init__(self, url: str, path: str, name: str) -> None:
        self.url = url
        self.path = path
        self.name = name
        self.process: subprocess.Popen[bytes] | None = None
        self.started_at = 0.0
        self.retry_at = 0.0
        self.quick_failures = 0

    def _launch(self, command: list[str], stdin: int, now: float) -> bool:
        try:
            self.process = subprocess.Popen(command, stdin=stdin, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, bufsize=0)
        except OSError as ex:
            LOG.warning("Camera relay for %s could not start: %s", self.name, ex)
            self._schedule_retry(now, False)
            return False
        self.started_at = now
        LOG.info("Camera relay started for %s to %s", self.name, self.path)
        return True

    def _schedule_retry(self, now: float, stable: bool) -> None:
        self.quick_failures = 0 if stable else self.quick_failures + 1
        self.retry_at = now + min(CAMERA_RELAY_RETRY_SECONDS * 2 ** self.quick_failures, CAMERA_RELAY_MAX_RETRY_SECONDS)

    def _reap(self, now: float) -> None:
        if self.process is None or self.process.poll() is None:
            return
        exit_code = self.process.returncode
        self._release()
        self._schedule_retry(now, now - self.started_at >= CAMERA_RELAY_STABLE_SECONDS)
        LOG.info("Camera relay for %s stopped with exit code %s; retrying in %.0f s", self.name, exit_code, self.retry_at - now)

    def _release(self) -> None:
        self.process = None

    def _terminate(self) -> None:
        process = self.process
        self._release()
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=CAMERA_RELAY_STOP_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=CAMERA_RELAY_STOP_SECONDS)

    def _abort(self, now: float, reason: str) -> None:
        self._terminate()
        self._schedule_retry(now, now - self.started_at >= CAMERA_RELAY_STABLE_SECONDS)
        LOG.info("Camera relay for %s stopped: %s; retrying in %.0f s", self.name, reason, self.retry_at - now)

    def stop(self) -> None:
        if self.process is None:
            return
        self._terminate()
        self.retry_at = 0.0
        LOG.info("Camera relay stopped for %s", self.name)


class SourceRelay(CameraRelay):
    def update(self, enabled: bool, input_arguments: Callable[[], list[str] | None], now: float) -> None:
        self._reap(now)
        if not enabled:
            self.stop()
            return
        if self.process is not None or now < self.retry_at:
            return
        arguments = input_arguments()
        if arguments is not None:
            self._launch(["ffmpeg", "-nostdin", "-nostats", "-loglevel", "error", *arguments, *camera_relay_output(self.url)],
                         subprocess.DEVNULL, now)


class FrameRelay(CameraRelay):
    def __init__(self, url: str, path: str, name: str) -> None:
        super().__init__(url, path, name)
        self.feed_writer: PlayerFeed | None = None
        self.needs_keyframe = True

    def feed(self, frame: bytes, keyframe: bool, rate: float, now: float) -> None:
        self._reap(now)
        if self.process is None:
            if not keyframe or now < self.retry_at:
                return
            command = ["ffmpeg", "-nostats", "-loglevel", "error", "-r", str(rate), "-f", "h264", "-i", "pipe:0",
                       *camera_relay_output(self.url)]
            if not self._launch(command, subprocess.PIPE, now):
                return
            assert self.process is not None and self.process.stdin is not None
            self.feed_writer = PlayerFeed(self.process.stdin)
            self.needs_keyframe = True
        if self.needs_keyframe and not keyframe:
            return
        assert self.feed_writer is not None
        try:
            self.needs_keyframe = not self.feed_writer.write(frame)
        except BrokenPipeError:
            self._abort(now, "its input pipe broke")

    def _release(self) -> None:
        process = self.process
        if self.feed_writer is not None:
            self.feed_writer.close()
            self.feed_writer = None
        if process is not None and process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        super()._release()


class ControlsOverlay(QWidget):
    owner_window: QWidget | None = None

    def __init__(self, parent: QWidget) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.requested_visible = False
        self.owner_window: QWidget | None = None
        parent.installEventFilter(self)
        QApplication.instance().focusWindowChanged.connect(self.schedule_visibility_refresh)

    def schedule_visibility_refresh(self) -> None:
        QTimer.singleShot(0, self.refresh_visibility)

    def setVisible(self, visible: bool) -> None:
        self.requested_visible = visible
        self.refresh_visibility()

    def refresh_visibility(self) -> None:
        owner = self.parentWidget().window()
        if self.owner_window is not owner:
            if self.owner_window is not None:
                self.owner_window.removeEventFilter(self)
            self.owner_window = owner
            owner.installEventFilter(self)
        active = QApplication.activeWindow()
        active_tool = (active is not None and active.parentWidget() is not None
                       and active.windowType() == Qt.WindowType.Tool and active.parentWidget().window() is owner)
        visible = (self.requested_visible and self.parentWidget().isVisible() and owner.isVisible()
                   and (owner.isActiveWindow() or active_tool) and not owner.isMinimized())
        if visible:
            self.follow_owner_window(owner)
        super().setVisible(visible)

    def follow_owner_window(self, owner: QWidget) -> None:
        handle = self.windowHandle()
        owner_handle = owner.windowHandle()
        if handle is not None and owner_handle is not None and handle.transientParent() is not owner_handle:
            handle.setTransientParent(owner_handle)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.owner_window or watched is self.parentWidget():
            if event.type() == QEvent.Type.Hide:
                super().setVisible(False)
            elif event.type() in (QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate,
                                   QEvent.Type.Show, QEvent.Type.WindowStateChange):
                self.schedule_visibility_refresh()
        return super().eventFilter(watched, event)

    def in_use(self) -> bool:
        return self.isVisible() and (QApplication.mouseButtons() != Qt.MouseButton.NoButton
                                     or self.frameGeometry().contains(QCursor.pos()))

    def hide_unless_in_use(self, timer: QTimer) -> None:
        if self.in_use():
            timer.start(OVERLAY_TIMEOUT_MS)
        else:
            self.hide()

    def fit_controls(self, width: int) -> None:
        layout = self.layout()
        if layout is None:
            return
        self._fit_layout(layout, width)
        self.setMinimumSize(0, 0)
        layout.invalidate()
        layout.activate()

    def _fit_layout(self, layout: QLayout, width: int) -> None:
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        buttons = [layout.itemAt(index).widget() for index in range(layout.count())
                   if isinstance(layout.itemAt(index).widget(), QPushButton)
                   and not layout.itemAt(index).widget().isHidden()]
        if isinstance(layout, QHBoxLayout) and buttons:
            layout.setContentsMargins(0, 0, 0, 0)
        margins = layout.contentsMargins()
        available = max(1, width - margins.left() - margins.right())
        if isinstance(layout, QHBoxLayout) and buttons:
            widths = []
            for button in buttons:
                preferred = button.property(CONTROL_WIDTH_PROPERTY)
                if preferred is None:
                    preferred = button.width()
                    button.setProperty(CONTROL_WIDTH_PROPERTY, preferred)
                widths.append(preferred)
            total = sum(widths)
            spacing = min(CONTROL_SPACING, max(0, (available - total) // max(1, len(buttons) - 1)))
            layout.setSpacing(spacing)
            scale = min(1.0, available / max(1, total))
            offset = 0
            for button, preferred in zip(buttons, widths):
                target = max(1, round((offset + preferred) * scale) - round(offset * scale))
                button.setFixedWidth(target)
                icon_size = min(CONTROL_ICON_SIZE, max(1, target - 8))
                button.setIconSize(QSize(icon_size, icon_size))
                offset += preferred
        for index in range(layout.count()):
            item = layout.itemAt(index)
            widget = item.widget()
            child = item.layout()
            if widget is not None and not widget.isHidden() and widget.layout() is not None:
                widget.setMinimumSize(0, 0)
                child = widget.layout()
            if child is not None:
                self._fit_layout(child, available)

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(OVERLAY_COLOR)
        radius = min(self.height() / 2, OVERLAY_MAX_RADIUS)
        painter.drawRoundedRect(self.rect(), radius, radius)
        painter.end()


class CornerButtonOverlay(ControlsOverlay):
    def __init__(self, video: VideoWidget) -> None:
        super().__init__(video)
        self.setStyleSheet(CORNER_BUTTON_STYLE)
        self.setWindowOpacity(CORNER_BUTTON_OPACITY)
        self.available = False
        self.hovered = False
        self.button = QPushButton()
        shadow = QGraphicsDropShadowEffect(self.button)
        shadow.setColor(CORNER_SHADOW_COLOR)
        shadow.setBlurRadius(CORNER_SHADOW_BLUR)
        shadow.setOffset(0, 0)
        self.button.setGraphicsEffect(shadow)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.set_view(False, False)
        video.set_corner_overlay(self)
        self.hide()

    def set_view(self, available: bool, solo: bool) -> None:
        self.available = available
        set_button_icon(self.button, "exit_fullscreen" if solo else "fullscreen",
                        ALL_CAMERAS_LABEL if solo else SOLO_CAMERA_LABEL, CORNER_BUTTON_SIZE)
        self.button.setIconSize(QSize(CORNER_ICON_SIZE, CORNER_ICON_SIZE))
        if not available:
            self.timer.stop()
            self.hide()

    def reveal(self) -> None:
        if not self.available:
            return
        self.parentWidget().place_overlay()
        self.show()
        self.raise_()
        if not self.hovered:
            self.timer.start(CURSOR_HIDE_DELAY_MS)

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self.hovered = True
        self.timer.stop()
        self.setWindowOpacity(1.0)

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self.hovered = False
        self.timer.start(CURSOR_HIDE_DELAY_MS)
        self.setWindowOpacity(CORNER_BUTTON_OPACITY)

    def paintEvent(self, event: object) -> None:
        pass


class PresetButton(QPushButton):
    activated = pyqtSignal()
    double_clicked = pyqtSignal()

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.double_click_enabled = False
        self.click_timer = QTimer(self)
        self.click_timer.setSingleShot(True)
        self.click_timer.timeout.connect(self.activated.emit)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        if self.double_click_enabled:
            self.click_timer.start(QApplication.doubleClickInterval())
        else:
            self.activated.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if not self.double_click_enabled:
            super().mouseDoubleClickEvent(event)
            return
        self.click_timer.stop()
        self.double_clicked.emit()
        event.accept()


class MovementControls(QWidget):
    command_requested = pyqtSignal(str)
    patrol_requested = pyqtSignal(bool)
    guard_requested = pyqtSignal(object)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("ptzPanel")
        self.buttons: list[QPushButton] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        directions = QHBoxLayout()
        for direction in ("Left", "Right", "Up", "Down"):
            button = QPushButton()
            set_button_icon(button, direction.lower(), f"Move camera {direction.lower()}", 40)
            button.setEnabled(False)
            button.clicked.connect(lambda checked=False, value=direction: self.command_requested.emit(value))
            directions.addWidget(button)
            self.buttons.append(button)
        self.patrol_active = False
        self.patrol_button = QPushButton()
        self.patrol_button.clicked.connect(lambda: self.patrol_requested.emit(not self.patrol_active))
        self.patrol_button.hide()
        self.set_patrol(False)
        directions.addWidget(self.patrol_button)
        self.correction_button = QPushButton()
        set_button_icon(self.correction_button, "correct_position", "Correct the camera position", 40)
        self.correction_button.setEnabled(False)
        self.correction_button.clicked.connect(lambda: self.command_requested.emit(POSITION_CORRECTION))
        self.correction_button.hide()
        directions.addWidget(self.correction_button)
        layout.addLayout(directions)
        self.presets = QWidget(self)
        self.presets.setObjectName("presetControls")
        presets = QHBoxLayout(self.presets)
        presets.setContentsMargins(0, 0, 0, 0)
        self.guard_available = False
        self.guard: str | None = None
        self.preset_names: dict[str, str] = {}
        self.preset_buttons: list[PresetButton] = []
        for index in range(1, 6):
            command = f"Preset {index}"
            button = PresetButton()
            set_button_icon(button, f"preset_{index}", f"Go to {command.lower()}", 40)
            button.setEnabled(False)
            button.activated.connect(lambda value=command: self.command_requested.emit(value))
            button.double_clicked.connect(lambda value=command: self._toggle_guard(value))
            button.setProperty("movementCommand", command)
            presets.addWidget(button)
            self.buttons.append(button)
            self.preset_buttons.append(button)
        layout.addWidget(self.presets)

    def set_tilt_only(self, tilt_only: bool) -> None:
        self.set_capabilities(not tilt_only, {} if tilt_only else None)

    def set_patrol(self, enabled: bool) -> None:
        self.patrol_active = enabled
        set_button_icon(self.patrol_button, "patrol_on" if enabled else "patrol",
                        "Stop patrol" if enabled else "Patrol between saved positions", 40)

    def set_position_tools_available(self, available: bool) -> None:
        self.patrol_button.setVisible(available)
        self.correction_button.setVisible(available)

    def set_guard(self, available: bool, command: str | None) -> None:
        self.guard_available = available
        self.guard = command if available else None
        for button in self.preset_buttons:
            preset = button.property("movementCommand")
            icon = preset.lower().replace(" ", "_")
            set_button_icon(button, f"{icon}_on" if preset == self.guard else icon, button.toolTip(), 40)
            button.double_click_enabled = available
        self._update_preset_labels()

    def _toggle_guard(self, command: str) -> None:
        if self.guard_available:
            self.guard_requested.emit(None if command == self.guard else command)

    def _update_preset_labels(self) -> None:
        for button in self.buttons[4:]:
            command = button.property("movementCommand")
            if command not in self.preset_names:
                continue
            label = f"Go to {self.preset_names[command]}"
            if command == self.guard:
                label += " (guard position, double-click to disable it)"
            elif self.guard_available:
                label += " (double-click to make it the guard position)"
            button.setToolTip(label)
            button.setAccessibleName(label)

    def set_capabilities(self, pan: bool, presets: dict[str, str] | None) -> None:
        for index, button in enumerate(self.buttons[:4]):
            button.setVisible(pan or index in (2, 3))
        available = presets if presets is not None else {f"Preset {index}": f"Preset {index}" for index in range(1, 6)}
        self.preset_names = available
        commands = {button.property("movementCommand") for button in self.buttons[4:]}
        for command in available.keys() - commands:
            button = PresetButton(command.removeprefix("Preset "))
            button.setFixedSize(40, 40)
            button.setProperty("movementCommand", command)
            button.activated.connect(lambda value=command: self.command_requested.emit(value))
            self.presets.layout().addWidget(button)
            self.buttons.append(button)
        for button in self.buttons[4:]:
            button.setVisible(button.property("movementCommand") in available)
        self._update_preset_labels()
        self.presets.setVisible(bool(available))


class VideoStatusOverlay(ControlsOverlay):
    def __init__(self, video: VideoWidget) -> None:
        super().__init__(video)
        self.label = QLabel()
        self.label.setStyleSheet("color: white; background: transparent; font-weight: 600;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 8, 18, 8)
        layout.addWidget(self.label)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        video.set_status_overlay(self)
        self.hide()

    def display(self, message: str, persistent: bool = False) -> None:
        if message.startswith("Playback "):
            self.timer.stop()
            self.hide()
            return
        self.label.setText(message)
        self.label.setWordWrap(True)
        self.adjustSize()
        self.parentWidget().place_overlay()
        if self.parentWidget().isVisible():
            self.show()
            self.raise_()
        else:
            self.hide()
        if persistent or message.startswith("Loading") or message.startswith("Looking"):
            self.timer.stop()
        else:
            self.timer.start(NOTICE_MS)


class ReliableCS2Session(CS2Session):
    def __init__(self, *arguments: object, **options: object) -> None:
        super().__init__(*arguments, **options)
        self._unacknowledged: dict[int, dict[int, None]] = {}
        self._acknowledge_at: float | None = None

    def discard_channel(self, channel: int, quiet_seconds: float, limit_seconds: float) -> None:
        deadline = time.monotonic() + limit_seconds
        last_size = -1
        quiet_since = time.monotonic()
        while time.monotonic() < deadline:
            size = len(self._channel_buffers[channel]) + len(self._out_of_order[channel])
            if size != last_size:
                last_size = size
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= quiet_seconds:
                break
            self._pump()
        self._channel_buffers[channel].clear()
        waiting = self._out_of_order[channel]
        if waiting:
            expected = self._incoming_sequence[channel]
            furthest = max(waiting, key=lambda sequence: (sequence - expected) & 0xFFFF)
            self._incoming_sequence[channel] = (furthest + 1) & 0xFFFF
        self._out_of_order[channel].clear()

    def _handle_data(self, packet: bytes) -> None:
        declared = int.from_bytes(packet[2:4], "big") if len(packet) >= 4 else -1
        body = packet[4:]
        if declared != len(body) or len(body) < 4 or body[0] != 0xD1 or body[1] >= 8:
            self._count("data_packets_invalid")
            return
        channel = body[1]
        sequence = int.from_bytes(body[2:4], "big")
        expected = self._incoming_sequence[channel]
        waiting = self._out_of_order[channel]
        distance = (sequence - expected) & 0xFFFF
        if 0 < distance < SEQUENCE_HALF_RANGE and sequence not in waiting:
            if len(waiting) >= MAX_OUT_OF_ORDER_PACKETS:
                self._count("data_packets_deferred")
                return
            waiting[sequence] = body[4:]
        self._count(f"channel{channel}_packets")
        self._count(f"channel{channel}_bytes", len(body) - 4)
        self._acknowledge(channel, sequence)
        if distance != 0:
            return
        self._channel_buffers[channel].extend(body[4:])
        expected = (expected + 1) & 0xFFFF
        while expected in waiting:
            self._channel_buffers[channel].extend(waiting.pop(expected))
            expected = (expected + 1) & 0xFFFF
        self._incoming_sequence[channel] = expected

    def _acknowledge(self, channel: int, sequence: int) -> None:
        sequences = self._unacknowledged.setdefault(channel, {})
        sequences[sequence] = None
        now = time.monotonic()
        if self._acknowledge_at is None:
            self._acknowledge_at = now + ACKNOWLEDGEMENT_DELAY_SECONDS
        if now >= self._acknowledge_at or len(sequences) >= MAX_ACKNOWLEDGED_PACKETS:
            self._send_acknowledgements()

    def _send_acknowledgements(self) -> None:
        unacknowledged = self._unacknowledged
        self._unacknowledged = {}
        self._acknowledge_at = None
        if self._socket is None or self._peer is None:
            raise CS2Error("P2P socket is unavailable")
        for channel, sequences in unacknowledged.items():
            body = (b"\xd1" + bytes([channel]) + len(sequences).to_bytes(2, "big")
                    + b"".join(sequence.to_bytes(2, "big") for sequence in sequences))
            try:
                self._socket.sendto(encrypt_packet(self.key, b"\xf1\xd1" + len(body).to_bytes(2, "big") + body), self._peer)
            except OSError:
                raise CS2Error("native P2P send failed") from None

    def _pump(self) -> None:
        if self._acknowledge_at is not None and self._socket is not None:
            remaining = self._acknowledge_at - time.monotonic()
            if remaining <= 0 or not select.select([self._socket], [], [], remaining)[0]:
                self._send_acknowledgements()
        super()._pump()


def open_camera_session(client_id: str, service_parameter: object) -> ReliableCS2Session:
    direct = ReliableCS2Session(client_id, service_parameter, prefer_relay=False)
    try:
        direct.connect(timeout=DIRECT_CONNECT_SECONDS)
        LOG.info("Camera session is direct with %s", direct._peer[0] if direct._peer else "unknown")
        return direct
    except CS2Error as ex:
        LOG.info("Direct camera session failed (%s); using the relay", ex)
    relay = ReliableCS2Session(client_id, service_parameter)
    relay.connect(timeout=RELAY_CONNECT_SECONDS)
    LOG.info("Camera session uses the relay")
    return relay


def prepare_camera_connection(
    device: AccountDevice, report: Callable[[str], None], stop_requested: threading.Event
) -> tuple[str, object] | None:
    credentials = load_wake_credentials(WAKE_SOURCE)
    if credentials is None:
        raise WakeError("Verified O-KAM wake configuration is unavailable. Run install.sh.")
    report("Resolving camera connection...")
    client_id = resolve_client_id(device.uid)
    service_parameter = get_service_parameter(client_id)
    if stop_requested.is_set():
        return None
    report("Waking camera...")
    try:
        asyncio.run(wake_camera(device.uid, credentials))
    except WakeError:
        report("Wake service did not respond; trying the camera connection...")
    if stop_requested.is_set():
        return None
    report("Connecting to camera...")
    return client_id, service_parameter


@dataclass(frozen=True)
class CardRecording:
    name: str
    start: datetime
    duration: int
    size: int
    detection_event: bool | None = None

    @property
    def end(self) -> datetime:
        return self.start + timedelta(seconds=self.duration)

    @property
    def detection(self) -> bool:
        return self.detection_event if self.detection_event is not None else is_detection_recording(self.name)


def list_recordings(session: CS2Session, user: str, password: str, day: str) -> list[CardRecording]:
    write_command(session, make_cgi_request(RECORD_LIST_PATH.format(day=day), user, password))
    deadline = time.monotonic() + RECORD_LIST_SECONDS
    recordings: list[CardRecording] = []
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            command, payload = read_command(session, timeout=remaining)
        except CS2Timeout:
            raise CS2Error("The camera did not list its recordings.") from None
        if command != RECORD_LIST_RESPONSE_COMMAND:
            continue
        if parse_result(payload) != 0:
            raise CS2Error("The camera rejected the recording list request.")
        fields = response_fields(payload)
        for key, name in fields.items():
            if not key.startswith(RECORD_NAME_FIELD) or RECORDING_NAME_PATTERN.fullmatch(name) is None:
                continue
            index = key[len(RECORD_NAME_FIELD):]
            try:
                duration = int(fields.get(f"{RECORD_DURATION_FIELD}{index}", "0"))
                size = int(fields.get(f"{RECORD_SIZE_FIELD}{index}", "0"))
            except ValueError:
                continue
            recordings.append(CardRecording(name, recording_time(name), duration, size))
        if fields.get("current_page", "0") == fields.get("totol_page", "0"):
            return sorted(recordings, key=lambda recording: recording.name)
    raise CS2Error("The camera did not finish listing its recordings.")


def list_detections(session: CS2Session, user: str, password: str, day: str) -> list[str]:
    return [recording.name for recording in list_recordings(session, user, password, day) if recording.detection]


def adts_header(length: int) -> bytes:
    size = length + ADTS_HEADER_BYTES
    return bytes(
        [
            0xFF,
            0xF1,
            (ADTS_AAC_LC_PROFILE << 6) | (ADTS_16000_HZ_INDEX << 2),
            (ADTS_MONO_CHANNELS << 6) | (size >> 11),
            (size >> 3) & 0xFF,
            ((size & 0x07) << 5) | 0x1F,
            0xFC,
        ]
    )


class CardClipWriter:
    def __init__(self, path: Path, directory: Path) -> None:
        self.path = path
        self.video_path = directory / f"{path.stem}{RAW_RECORDING_SUFFIX}"
        self.audio_path = directory / f"{path.stem}{AAC_SUFFIX}"
        self.video_file = self.video_path.open("wb")
        self.audio_file = self.audio_path.open("wb")
        self.video_frames = 0
        self.first_video_time: float | None = None
        self.last_video_time = 0.0
        self.first_audio_time: float | None = None

    def add(self, frame_type: int, timestamp: float, body: bytes) -> None:
        if frame_type in CARD_VIDEO_FRAME_TYPES:
            if self.first_video_time is None:
                self.first_video_time = timestamp
            self.last_video_time = timestamp
            self.video_frames += 1
            self.video_file.write(body)
        elif frame_type == CARD_AUDIO_FRAME_TYPE and body:
            if self.first_audio_time is None:
                self.first_audio_time = timestamp
            self.audio_file.write(adts_header(len(body)) + body)

    def finish(self) -> Path:
        self.close()
        try:
            if (
                self.first_video_time is None
                or self.video_frames < MIN_RECORDING_FRAMES
                or self.last_video_time <= self.first_video_time
            ):
                raise OSError(
                    f"The camera sent no playable video ({self.video_frames} video frames,"
                    f" first {self.first_video_time}, last {self.last_video_time})."
                )
            frame_rate = (self.video_frames - 1) / (self.last_video_time - self.first_video_time)
            audio_path = self.audio_path if self.first_audio_time is not None else None
            audio_offset = (self.first_audio_time or 0.0) - self.first_video_time
            remux_to_matroska(self.video_path, frame_rate, self.path, audio_path, audio_offset)
        finally:
            self.discard()
        return self.path

    def close(self) -> None:
        self.video_file.close()
        self.audio_file.close()

    def discard(self) -> None:
        self.close()
        self.video_path.unlink(missing_ok=True)
        self.audio_path.unlink(missing_ok=True)


def download_card_recording(
    session: CS2Session,
    user: str,
    password: str,
    recording: CardRecording,
    on_frame: Callable[[int, float, bytes], None],
    progress: Callable[[float], None],
    cancelled: Callable[[], bool],
    idle: Callable[[], None] = lambda: None,
) -> bool:
    if isinstance(session, ReliableCS2Session):
        session.discard_channel(CARD_CHANNEL, CARD_QUIET_SECONDS, CARD_DRAIN_SECONDS)
    write_command(session, make_cgi_request(CARD_PLAY_PATH.format(name=recording.name), user, password))
    earliest = camera_timestamp(recording.start) - CARD_TIME_MARGIN_SECONDS
    latest = camera_timestamp(recording.end) + CARD_TIME_MARGIN_SECONDS
    response = read_command_result(session, (CARD_PLAY_RESPONSE_COMMAND,), timeout=CARD_RESPONSE_SECONDS)
    if response is None or response[1] != 0:
        raise CS2Error("The camera rejected the playback request.")
    started = False
    received = 0
    try:
        while not cancelled():
            header = session.read_exact(CARD_CHANNEL, 32, timeout=CARD_FRAME_SECONDS)
            if header[:4] != FRAME_MAGIC:
                raise CS2Error("camera playback framing is invalid")
            frame_type = header[4]
            milliseconds, seconds, _frame_number, length = struct.unpack_from("<HIII", header, 6)
            if length > MAX_FRAME_BYTES:
                raise CS2Error("camera playback frame is invalid")
            body = session.read_exact(CARD_CHANNEL, length, timeout=CARD_FRAME_SECONDS) if length else b""
            if frame_type == CARD_START_FRAME_TYPE:
                started = True
                continue
            if not started:
                continue
            if frame_type == CARD_END_FRAME_TYPE:
                if received == 0:
                    continue
                return True
            timestamp = seconds + milliseconds / 1000
            if not earliest <= timestamp <= latest:
                continue
            on_frame(frame_type, timestamp, body)
            idle()
            received += len(header) + length
            if recording.size > 0:
                progress(min(1.0, received / recording.size))
    except CS2Timeout:
        raise CS2Error("The camera stopped sending the recording.") from None
    write_command(session, make_cgi_request(CARD_STOP_PATH, user, password))
    return False


def is_detection_recording(name: str) -> bool:
    match = RECORDING_NAME_PATTERN.fullmatch(name)
    return match is not None and match.group(2) != CONTINUOUS_RECORDING_TYPE


def recording_time(name: str) -> datetime:
    return datetime.strptime(name[:RECORDING_TIME_LENGTH], RECORDING_TIME_FORMAT)


class DetectionWorker(QThread):
    detections_listed = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, device: AccountDevice, camera_password: str, days: list[str]) -> None:
        super().__init__()
        self.device = device
        self.camera_password = camera_password
        self.days = days
        self.stop_requested = threading.Event()

    def run(self) -> None:
        try:
            connection = prepare_camera_connection(self.device, lambda message: None, self.stop_requested)
            if connection is None:
                return
            session = open_camera_session(*connection)
            try:
                login = authenticate_camera(
                    session, select_camera_password(self.device.device_password, self.camera_password)
                )
                names: list[str] = []
                for day in self.days:
                    names += list_detections(session, login.user, login.password, day)
                self.detections_listed.emit(names)
            finally:
                session.close()
        except Exception as ex:
            print(f"Detection check error: {type(ex).__name__}: {ex}", file=sys.stderr, flush=True)
            self.failed.emit("Unable to check camera detections.")
        finally:
            self.camera_password = ""


class PlayerFeed:
    def __init__(self, output: BinaryIO) -> None:
        self.output = output
        self.frames: queue.Queue[bytes] = queue.Queue(maxsize=PLAYER_FEED_FRAMES)
        self.stopped = threading.Event()
        self.thread: threading.Thread | None = None

    def write(self, frame: bytes) -> bool:
        if self.thread is None:
            os.set_blocking(self.output.fileno(), False)
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
        elif not self.thread.is_alive():
            raise BrokenPipeError
        try:
            self.frames.put_nowait(frame)
        except queue.Full:
            return False
        return True

    def close(self) -> None:
        if self.thread is not None:
            self.stopped.set()
            self.thread.join()
            if not self.output.closed:
                os.set_blocking(self.output.fileno(), True)

    def _run(self) -> None:
        try:
            while not self.stopped.is_set():
                try:
                    remaining = memoryview(self.frames.get(timeout=PLAYER_FEED_POLL_SECONDS))
                except queue.Empty:
                    continue
                while remaining and not self.stopped.is_set():
                    written = self.output.write(remaining)
                    if written:
                        remaining = remaining[written:]
                    else:
                        select.select([], [self.output], [], PLAYER_FEED_POLL_SECONDS)
        except (OSError, ValueError):
            pass


class StreamWorker(QThread):
    status_changed = pyqtSignal(str)
    failed = pyqtSignal(str)
    control_completed = pyqtSignal(str)
    control_failed = pyqtSignal(str)
    sound_changed = pyqtSignal(bool)
    sound_failed = pyqtSignal(str)
    recording_started = pyqtSignal()
    recording_saved = pyqtSignal(str)
    recording_failed = pyqtSignal(str)
    capabilities_found = pyqtSignal(list, object)
    guard_found = pyqtSignal(bool, object)
    detections_listed = pyqtSignal(list)
    detections_failed = pyqtSignal(str)
    setting_completed = pyqtSignal(str, object)
    setting_failed = pyqtSignal(str, str)
    patrol_night_vision_changed = pyqtSignal(bool)

    def __init__(
        self,
        device: AccountDevice,
        camera_password: str,
        player_input: BinaryIO,
        continuous: ContinuousRecorder | None = None,
    ) -> None:
        super().__init__()
        self.device = device
        self.camera_password = camera_password
        self.player = PlayerFeed(player_input)
        self.stop_requested = threading.Event()
        self.controls: queue.Queue[tuple[str, ...]] = queue.Queue(maxsize=1)
        self.settings: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=1)
        self.sound_requested = threading.Event()
        self.sound_active = False
        self.audio_player: subprocess.Popen[bytes] | None = None
        self.recording_request: Path | None = None
        self.recorder: VideoRecorder | None = None
        self.continuous = continuous
        self.continuous_enabled = threading.Event()
        self.local_detection_enabled = False
        self.local_motion_area = MOTION_AREA_THRESHOLD
        self.local_detection_retry_at = 0.0
        self.local_detector: DetectionPipeline | None = None
        self.local_frame_times: deque[float] = deque(maxlen=90)
        self.local_input_rate: float | None = None
        self.local_event_callback: Callable[[DetectionEvent], None] | None = None
        self.local_error_callback: Callable[[str], None] = lambda message: LOG.warning("%s", message)
        self.detection_days: list[str] | None = None
        self.display_enabled = threading.Event()
        self.display_enabled.set()
        self.display_needs_keyframe = False
        self.main_stream = True
        self.patrol_requested = threading.Event()
        self.patrol_presets: list[str] = []
        self.patrol_step = 0
        self.patrol_next_at = 0.0
        self.patrol_rest_at: float | None = None
        self.patrol_hold_since: float | None = None
        self.patrol_night_vision_enabled = False
        self.patrol_night_vision_switched = False
        self.patrol_night_vision_applied = False
        self.patrol_night_vision_checked = False
        self.patrol_night_vision_retry_at = 0.0
        self.clock_sync_enabled = True
        self.clock_retry_at = 0.0
        self.position_references = PositionReferences(POSITION_DIRECTORY)
        self.position_check: PositionCheck | None = None
        self.position_correction: PositionCorrection | None = None
        self.position_corrected_at: float | None = None
        self.last_preset: str | None = None
        relay_target = camera_relay_url(device.name)
        self.relay = FrameRelay(*relay_target, device.name) if relay_target else None

    def set_main_stream(self, enabled: bool) -> None:
        self.main_stream = enabled

    def set_patrol(self, enabled: bool) -> None:
        if enabled == self.patrol_requested.is_set():
            return
        LOG.info("Patrol %s for %s", "started" if enabled else "stopped", self.device.name)
        self.patrol_night_vision_checked = False
        if enabled:
            self.patrol_requested.set()
        else:
            self.patrol_requested.clear()

    def queue_setting(self, name: str, value: object) -> bool:
        try:
            self.settings.put_nowait((name, value))
            return True
        except queue.Full:
            return False

    def set_continuous(self, enabled: bool) -> None:
        if enabled:
            self.continuous_enabled.set()
        else:
            self.continuous_enabled.clear()

    def set_display(self, enabled: bool) -> None:
        if enabled:
            self.display_enabled.set()
        else:
            self.display_enabled.clear()

    def request_detections(self, days: list[str]) -> None:
        self.detection_days = days

    def set_recording(self, path: Path | None) -> None:
        self.recording_request = path

    def stop(self) -> None:
        self.stop_requested.set()

    def queue_control(self, commands: tuple[str, ...]) -> bool:
        try:
            self.controls.put_nowait(commands)
            return True
        except queue.Full:
            return False

    def set_sound(self, enabled: bool) -> None:
        if enabled:
            self.sound_requested.set()
        else:
            self.sound_requested.clear()

    def run(self) -> None:
        try:
            self._stream()
        except CameraLoginRejected:
            if not self.stop_requested.is_set():
                self.failed.emit("The camera rejected the available credentials.")
        except (OSError, CS2Error, P2PError, WakeError) as ex:
            if not self.stop_requested.is_set():
                print(f"Camera stream error: {type(ex).__name__}: {ex}", file=sys.stderr, flush=True)
                message = str(ex) if isinstance(ex, (CS2Error, P2PError, WakeError)) else "Camera connection failed."
                LOG.info("Camera stream stopped: %s", message)
                self.failed.emit(message)
        except Exception as ex:
            if not self.stop_requested.is_set():
                print(f"Camera stream error: {type(ex).__name__}: {ex}", file=sys.stderr, flush=True)
                self.failed.emit("Unable to start the camera stream.")
        finally:
            self.player.close()
            self.camera_password = ""

    def _stream(self) -> None:
        connection = prepare_camera_connection(self.device, self.status_changed.emit, self.stop_requested)
        if connection is None:
            return
        client_id, service_parameter = connection
        password = select_camera_password(self.device.device_password, self.camera_password)
        session = open_camera_session(client_id, service_parameter)
        stream_started = False
        try:
            if self.stop_requested.is_set():
                return
            login = authenticate_camera(session, password)
            self._read_capabilities(session, login.user, login.password)
            self.patrol_night_vision_checked = False
            stream_started = True
            main_stream = self.main_stream
            self._request_stream(session, login.user, login.password, main_stream)
            received_video = False
            last_video = time.monotonic()
            last_keep_alive = last_video
            latency_guard = LiveLatencyGuard()
            frame_reader = CameraFrameReader()
            video_timestamp: float | None = None
            while not self.stop_requested.is_set():
                self._process_control(session, login.user, login.password)
                self._process_correction(session, login.user, login.password)
                self._process_position(session, login.user, login.password)
                self._process_patrol_night_vision(session, login.user, login.password)
                self._process_patrol(session, login.user, login.password)
                self._process_setting(session, login.user, login.password)
                self._process_detections(session, login.user, login.password)
                self._update_sound(session, login.user, login.password)
                if time.monotonic() - last_keep_alive >= CAMERA_KEEP_ALIVE_SECONDS:
                    self._keep_session_open(session, login.user, login.password)
                    last_keep_alive = time.monotonic()
                if main_stream != self.main_stream:
                    main_stream = self.main_stream
                    self._request_stream(session, login.user, login.password, main_stream)
                try:
                    frame, frame_type = frame_reader.read(session)
                except CS2Timeout:
                    if time.monotonic() - last_video >= VIDEO_STALL_SECONDS:
                        raise P2PError("The camera stopped sending video.") from None
                    continue
                if frame_type == 12:
                    self._play_audio(frame)
                    continue
                if frame_type in (0x10, 0x11):
                    continue
                valid, keyframe = inspect_h264(frame)
                if not valid:
                    continue
                last_video = time.monotonic()
                if video_timestamp is not None and frame_reader.timestamp < video_timestamp - CAMERA_CLOCK_JUMP_SECONDS:
                    latency_guard = LiveLatencyGuard()
                video_timestamp = frame_reader.timestamp
                delay = latency_guard.observe(frame_reader.timestamp, last_video)
                if delay is not None:
                    raise P2PError(LIVE_DELAY_MESSAGE.format(delay=delay))
                self.local_frame_times.append(last_video)
                self._record_frame(frame, keyframe, last_video)
                if self.continuous is not None:
                    if self.continuous_enabled.is_set():
                        self.continuous.write(frame, keyframe, last_video)
                    else:
                        self.continuous.close()
                if self.local_input_rate is None:
                    self.local_input_rate = measured_video_rate(self.local_frame_times)
                detector = update_local_detector(
                    self, self.device,
                    lambda: (["-r", str(self.local_input_rate), "-f", "h264", "-i", "pipe:0"], None, True),
                ) if self.local_input_rate is not None else None
                if detector is not None:
                    detector.feed(frame, keyframe)
                if not received_video:
                    received_video = True
                    self.status_changed.emit("Live video")
                if self.relay is not None:
                    if self.display_enabled.is_set() and self.local_input_rate is not None:
                        self.relay.feed(frame, keyframe, self.local_input_rate, last_video)
                    else:
                        self.relay.stop()
                if not self.display_enabled.is_set():
                    self.display_needs_keyframe = True
                    continue
                if self.display_needs_keyframe and not keyframe:
                    continue
                try:
                    self.display_needs_keyframe = not self.player.write(frame)
                except BrokenPipeError:
                    raise P2PError("The video player stopped unexpectedly.") from None
        finally:
            if self.sound_active:
                try:
                    self._send_sound_command(session, login.user, login.password, False)
                except CS2Error:
                    pass
            self._close_audio_player()
            self.recording_request = None
            self._finish_recording()
            if self.relay is not None:
                self.relay.stop()
            if self.continuous is not None:
                self.continuous.close()
            if self.local_detector is not None:
                self.local_detector.close()
                self.local_detector = None
            if stream_started:
                try:
                    write_command(
                        session,
                        make_cgi_request(
                            "livestream.cgi?streamid=16&substream=0&", login.user, login.password
                        ),
                    )
                except CS2Error:
                    pass
            session.close()

    def _request_stream(self, session: CS2Session, user: str, password: str, main_stream: bool) -> None:
        substream = MAIN_SUBSTREAM if main_stream else SECONDARY_SUBSTREAM
        write_command(session, make_cgi_request(LIVE_STREAM_PATH.format(substream=substream), user, password))
        response = read_command_result(session, LIVE_STREAM_RESPONSE_COMMANDS, timeout=10)
        if response is not None and response[1] != 0:
            raise P2PError("The camera rejected the live stream request.")

    def _keep_session_open(self, session: CS2Session, user: str, password: str) -> None:
        write_command(session, make_cgi_request(CAMERA_STATUS_PATH, user, password))
        status = read_response_fields(session, LOGIN_RESPONSE_COMMAND, {}, SETTING_RESPONSE_SECONDS)
        self._check_clock(session, user, password, status, time.time())

    def _check_clock(
        self, session: CS2Session, user: str, password: str, status: dict[str, str] | None, received: float
    ) -> None:
        if not self.clock_sync_enabled or not status or time.monotonic() < self.clock_retry_at:
            return
        offset = camera_clock_offset(status, received)
        if offset is None or abs(offset) < CAMERA_CLOCK_TOLERANCE_SECONDS:
            return
        self.clock_retry_at = time.monotonic() + CAMERA_CLOCK_RETRY_SECONDS
        write_command(session, make_cgi_request(camera_clock_path(time.time()), user, password))
        response = read_command_result(session, (CAMERA_CLOCK_RESPONSE_COMMAND,), timeout=SETTING_RESPONSE_SECONDS)
        if response is None or response[1] != 0:
            LOG.warning("%s did not accept its clock update", self.device.name)
            return
        LOG.info("Set the clock of %s, which was %+.0f s off", self.device.name, offset)

    def _process_detections(self, session: CS2Session, user: str, password: str) -> None:
        days = self.detection_days
        if days is None:
            return
        self.detection_days = None
        try:
            names: list[str] = []
            for day in days:
                names += list_detections(session, user, password, day)
        except CS2Error as ex:
            print(f"Detection check error: {ex}", file=sys.stderr, flush=True)
            self.detections_failed.emit("Unable to check camera detections.")
            return
        self.detections_listed.emit(names)

    def _read_capabilities(self, session: CS2Session, user: str, password: str) -> None:
        write_command(session, make_cgi_request(CAMERA_STATUS_PATH, user, password))
        status = read_response_fields(session, LOGIN_RESPONSE_COMMAND, {}, SETTING_RESPONSE_SECONDS) or {}
        self._check_clock(session, user, password, status, time.time())
        self.patrol_presets = available_presets(status)
        self.guard_found.emit(status.get(GUARD_SUPPORT_FIELD) == "1", guard_preset(status))
        write_command(session, make_cgi_request(WHITE_LIGHT_STATUS_PATH, user, password))
        light = read_response_fields(
            session,
            TRANSPARENT_RESPONSE_COMMAND,
            {"cmd": WHITE_LIGHT_COMMAND, "command": WHITE_LIGHT_STATUS_COMMAND},
            SETTING_RESPONSE_SECONDS,
        )
        light_on = None
        if light is not None and "lightStatus" in light and status.get("support_manual_light", "1") == "1":
            light_on = light["lightStatus"] != WHITE_LIGHT_OFF_STATUS
        self.capabilities_found.emit(available_qualities(status), light_on)

    def _process_setting(self, session: CS2Session, user: str, password: str) -> None:
        try:
            name, value = self.settings.get_nowait()
        except queue.Empty:
            return
        try:
            if name == SETTING_LIGHT:
                write_command(session, make_cgi_request(white_light_path(bool(value)), user, password))
                accepted = (
                    read_response_fields(
                        session,
                        TRANSPARENT_RESPONSE_COMMAND,
                        {"cmd": WHITE_LIGHT_COMMAND, "command": WHITE_LIGHT_SET_COMMAND},
                        SETTING_RESPONSE_SECONDS,
                    )
                    is not None
                )
            elif name == SETTING_GUARD:
                write_command(session, make_cgi_request(guard_path(value), user, password))
                response = read_command_result(session, (GUARD_RESPONSE_COMMAND,), timeout=SETTING_RESPONSE_SECONDS)
                accepted = response is not None and response[1] == 0
            else:
                write_command(session, make_cgi_request(video_quality_path(str(value)), user, password))
                response = read_command_result(
                    session, (CAMERA_CONTROL_RESPONSE_COMMAND,), timeout=SETTING_RESPONSE_SECONDS
                )
                accepted = response is not None and response[1] == 0
        except (CS2Error, OSError):
            accepted = False
        if accepted:
            self.setting_completed.emit(name, value)
        elif not self.stop_requested.is_set():
            self.setting_failed.emit(name, "The camera rejected the setting.")

    def _record_frame(self, frame: bytes, keyframe: bool, now: float) -> None:
        if self.recorder is not None and self.recorder.path != self.recording_request:
            self._finish_recording()
        if self.recorder is None and self.recording_request is not None:
            self.recorder = VideoRecorder(self.recording_request)
        if self.recorder is None:
            return
        was_started = self.recorder.started
        try:
            if self.recorder.write(frame, keyframe, now) and not was_started:
                self.recording_started.emit()
        except OSError:
            self.recording_request = None
            if self.recorder.started:
                self._finish_recording()
            else:
                self.recorder = None
                self.recording_failed.emit("Unable to write the recording.")

    def _finish_recording(self) -> None:
        recorder = self.recorder
        self.recorder = None
        if recorder is None:
            return
        if not recorder.started:
            self.recording_failed.emit("Recording stopped before any video arrived.")
            return
        threading.Thread(target=self._save_recording, args=(recorder,)).start()

    def _save_recording(self, recorder: VideoRecorder) -> None:
        try:
            self.recording_saved.emit(str(recorder.finish()))
        except OSError as ex:
            print(f"Recording error: {ex}", file=sys.stderr, flush=True)
            self.recording_failed.emit("Unable to save the recording.")

    def _send_sound_command(
        self, session: CS2Session, user: str, password: str, enabled: bool
    ) -> None:
        stream_id = 7 if enabled else 16
        path = f"audiostream.cgi?streamid={stream_id}&"
        write_command(session, make_cgi_request(path, user, password))
        response = read_command_result(session, (AUDIO_RESPONSE_COMMAND,), timeout=5)
        if response is None or response[1] != 0:
            raise CS2Error("The camera rejected the sound request.")

    def _update_sound(self, session: CS2Session, user: str, password: str) -> None:
        enabled = self.sound_requested.is_set()
        if enabled == self.sound_active:
            return
        if enabled:
            sound_started = False
            try:
                self._send_sound_command(session, user, password, True)
                sound_started = True
                self.audio_player = subprocess.Popen(
                    [
                        "ffplay",
                        "-nodisp",
                        "-loglevel",
                        "error",
                        "-f",
                        "alaw",
                        "-ar",
                        "8000",
                        "-ac",
                        "1",
                        "-i",
                        "pipe:0",
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self.sound_active = True
                self.sound_changed.emit(True)
            except (CS2Error, OSError):
                self.sound_requested.clear()
                if sound_started:
                    try:
                        self._send_sound_command(session, user, password, False)
                    except CS2Error:
                        pass
                self._close_audio_player()
                self.sound_failed.emit("Camera sound is unavailable.")
        else:
            try:
                self._send_sound_command(session, user, password, False)
            except CS2Error:
                self.sound_failed.emit("The camera did not acknowledge sound stop.")
            self.sound_active = False
            self._close_audio_player()
            self.sound_changed.emit(False)

    def _play_audio(self, frame: bytes) -> None:
        if not self.sound_active or self.audio_player is None or self.audio_player.stdin is None:
            return
        try:
            self.audio_player.stdin.write(frame)
        except (BrokenPipeError, OSError):
            self.sound_requested.clear()
            self.sound_failed.emit("The audio player stopped unexpectedly.")

    def _close_audio_player(self) -> None:
        if self.audio_player is None:
            return
        if self.audio_player.stdin is not None:
            try:
                self.audio_player.stdin.close()
            except OSError:
                pass
        if self.audio_player.poll() is None:
            self.audio_player.terminate()
            try:
                self.audio_player.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.audio_player.kill()
                self.audio_player.wait(timeout=2)
        self.audio_player = None

    def _process_control(self, session: CS2Session, user: str, password: str) -> None:
        if self.position_correction is not None:
            return
        try:
            commands = self.controls.get_nowait()
        except queue.Empty:
            return
        self._pause_patrol()
        self.position_check = None
        if commands == (POSITION_CORRECTION,):
            try:
                self._start_correction(session, user, password, self.last_preset, False)
            except (CS2Error, OSError):
                if not self.stop_requested.is_set():
                    self.control_failed.emit(POSITION_CORRECTION_FAILED)
            return
        try:
            for command in commands:
                if self.stop_requested.is_set():
                    break
                if command in MOTOR_COMMANDS:
                    self._move_one_step(session, user, password, command)
                else:
                    self._send_command(session, user, password, PRESET_COMMANDS[command])
                    self._require_control_response(session)
                    self._watch_position(command, False)
            if not self.stop_requested.is_set():
                self.control_completed.emit(commands[0] if len(commands) == 1 else "Drag")
        except (CS2Error, OSError):
            if not self.stop_requested.is_set():
                self.control_failed.emit("Camera movement failed.")

    def _watch_position(self, preset: str, trusted: bool) -> None:
        self.last_preset = preset
        self.position_check = PositionCheck(self.device.uid, preset, time.monotonic(), trusted, self.position_references)

    def _start_correction(
        self, session: CS2Session, user: str, password: str, preset: str | None, automatic: bool
    ) -> None:
        self._pause_patrol()
        self.position_check = None
        self._send_command(session, user, password, POSITION_CORRECTION_COMMAND)
        self._require_control_response(session)
        self.position_correction = PositionCorrection(preset, automatic, time.monotonic())
        if automatic:
            self.position_corrected_at = self.position_correction.started
        LOG.info("Correcting the position of %s", self.device.name)

    def _process_correction(self, session: CS2Session, user: str, password: str) -> None:
        correction = self.position_correction
        if correction is None or time.monotonic() < correction.next_status_at:
            return
        try:
            write_command(session, make_cgi_request(CAMERA_STATUS_PATH, user, password))
            status = read_response_fields(session, LOGIN_RESPONSE_COMMAND, {}, SETTING_RESPONSE_SECONDS)
            now = time.monotonic()
            if not correction.finished(status, now):
                return
            self.position_correction = None
            self.patrol_next_at = now + PATROL_STEP_SECONDS
            LOG.info("Corrected the position of %s", self.device.name)
            if correction.preset is not None:
                self._send_command(session, user, password, PRESET_COMMANDS[correction.preset])
                self._require_control_response(session)
                self._watch_position(correction.preset, True)
        except (CS2Error, OSError) as ex:
            self.position_correction = None
            LOG.warning("Position correction of %s failed: %s", self.device.name, ex)
            if not correction.automatic and not self.stop_requested.is_set():
                self.control_failed.emit(POSITION_CORRECTION_FAILED)
            return
        if not correction.automatic:
            self.control_completed.emit(POSITION_CORRECTION)

    def _process_position(self, session: CS2Session, user: str, password: str) -> None:
        check = self.position_check
        if check is None or self.position_correction is not None:
            return
        detector = self.local_detector
        now = time.monotonic()
        try:
            result = check.observe(detector.latest_frame if detector is not None else None, now)
        except OSError as ex:
            self.position_check = None
            LOG.warning("Position check of %s stopped: %s", self.device.name, ex)
            return
        if result == PENDING:
            return
        if result == SUSPECTED:
            self.patrol_next_at = max(self.patrol_next_at, now + PATROL_STEP_SECONDS)
            return
        self.position_check = None
        if result == SAVED:
            LOG.info("Saved the reference image of %s at %s", self.device.name, check.preset.lower())
        if result != MISPLACED:
            return
        LOG.warning("%s is away from %s", self.device.name, check.preset.lower())
        if self.position_corrected_at is not None and now - self.position_corrected_at < POSITION_CORRECTION_INTERVAL_SECONDS:
            LOG.warning("Position of %s was already corrected less than %d minutes ago", self.device.name,
                        POSITION_CORRECTION_INTERVAL_SECONDS // 60)
            return
        try:
            self._start_correction(session, user, password, check.preset, True)
        except (CS2Error, OSError) as ex:
            LOG.warning("Position correction of %s failed: %s", self.device.name, ex)

    def _pause_patrol(self) -> None:
        self.patrol_next_at = time.monotonic() + PATROL_MANUAL_PAUSE_SECONDS
        self.patrol_rest_at = None
        self.patrol_hold_since = None
        if self.local_detector is not None:
            self.local_detector.rest(None)

    def _process_patrol_night_vision(self, session: CS2Session, user: str, password: str) -> None:
        if not self.patrol_night_vision_enabled or time.monotonic() < self.patrol_night_vision_retry_at:
            return
        patrol = self.patrol_requested.is_set() and bool(self.patrol_presets)
        try:
            if patrol and not self.patrol_night_vision_switched:
                if self.patrol_night_vision_checked:
                    return
                write_command(session, make_cgi_request(CAMERA_PARAMS_PATH, user, password))
                params = read_response_fields(session, CAMERA_PARAMS_RESPONSE_COMMAND, {}, SETTING_RESPONSE_SECONDS)
                if params is None:
                    raise CS2Error("the camera did not return its night vision mode")
                if params.get(NIGHT_VISION_MODE_FIELD) != SMART_NIGHT_VISION_MODE:
                    self.patrol_night_vision_checked = True
                    return
                self._mark_patrol_night_vision(True)
                self.patrol_night_vision_applied = False
            if patrol and not self.patrol_night_vision_applied:
                self._set_night_vision(session, user, password, INFRARED_NIGHT_VISION_MODE)
                self.patrol_night_vision_applied = True
                LOG.info("Night vision of %s switched to infrared for the patrol", self.device.name)
            elif not patrol and self.patrol_night_vision_switched:
                self._set_night_vision(session, user, password, SMART_NIGHT_VISION_MODE)
                self._mark_patrol_night_vision(False)
                LOG.info("Night vision of %s back to smart after the patrol", self.device.name)
        except (CS2Error, OSError) as ex:
            self.patrol_night_vision_retry_at = time.monotonic() + PATROL_NIGHT_VISION_RETRY_SECONDS
            LOG.warning("Could not change the night vision of %s for the patrol: %s", self.device.name, ex)

    def _mark_patrol_night_vision(self, switched: bool) -> None:
        self.patrol_night_vision_switched = switched
        self.patrol_night_vision_changed.emit(switched)

    def _set_night_vision(self, session: CS2Session, user: str, password: str, mode: str) -> None:
        for path in (NIGHT_VISION_MODE_PATH.format(mode=mode), NIGHT_VISION_INFRARED_PATH):
            write_command(session, make_cgi_request(path, user, password))
            response = read_command_result(session, (CAMERA_CONTROL_RESPONSE_COMMAND,), timeout=SETTING_RESPONSE_SECONDS)
            if response is None or response[1] != 0:
                raise CS2Error("the camera rejected the night vision mode")

    def _process_patrol(self, session: CS2Session, user: str, password: str) -> None:
        if not self.patrol_requested.is_set() or not self.patrol_presets or self.position_correction is not None:
            return
        now = time.monotonic()
        detector = self.local_detector
        if self.patrol_rest_at is not None and now >= self.patrol_rest_at:
            self.patrol_rest_at = None
            if detector is not None:
                detector.rest(datetime.now())
        if now < self.patrol_next_at:
            return
        self.patrol_next_at = now + PATROL_STEP_SECONDS
        if self._patrol_held(detector, now):
            return
        order = patrol_order(self.patrol_presets)
        self.patrol_step %= len(order)
        command = order[self.patrol_step]
        self.patrol_step += 1
        self.patrol_rest_at = now + PATROL_TRAVEL_SECONDS
        if detector is not None:
            detector.rest(None)
        try:
            self._send_command(session, user, password, PRESET_COMMANDS[command])
            self._require_control_response(session)
            self._watch_position(command, False)
        except (CS2Error, OSError) as ex:
            LOG.warning("Patrol could not move %s to %s: %s", self.device.name, command.lower(), ex)

    def _patrol_held(self, detector: DetectionPipeline | None, now: float) -> bool:
        since = datetime.now() - timedelta(seconds=PATROL_MOTION_HOLD_SECONDS)
        if detector is None or not detector.moved_at_rest(since):
            self.patrol_hold_since = None
            return False
        if self.patrol_hold_since is None:
            self.patrol_hold_since = now
            LOG.info("Patrol of %s paused on movement", self.device.name)
        if now - self.patrol_hold_since < PATROL_MOTION_LIMIT_SECONDS:
            return True
        self.patrol_hold_since = None
        return False

    def _send_command(self, session: CS2Session, user: str, password: str, value: int) -> None:
        path = f"decoder_control.cgi?command={value}&onestep=0&"
        write_command(session, make_cgi_request(path, user, password))

    def _require_control_response(self, session: CS2Session) -> None:
        response = read_command_result(session, (PTZ_RESPONSE_COMMAND,), timeout=5)
        if response is None or response[1] != 0:
            raise CS2Error("The camera rejected the movement command.")

    def _move_one_step(
        self, session: CS2Session, user: str, password: str, direction: str
    ) -> None:
        start, stop = MOTOR_COMMANDS[direction]
        self._send_command(session, user, password, start)
        try:
            time.sleep(MOTOR_PULSE_SECONDS)
        finally:
            self._send_command(session, user, password, stop)
        self._require_control_response(session)
        self._require_control_response(session)


@dataclass(frozen=True)
class RecordingSpan:
    start: datetime
    end: datetime
    first: CardRecording


def merge_recordings(recordings: list[CardRecording], gap: timedelta) -> list[RecordingSpan]:
    spans: list[RecordingSpan] = []
    for recording in sorted(recordings, key=lambda item: item.start):
        if spans and recording.start <= spans[-1].end + gap:
            last = spans[-1]
            spans[-1] = RecordingSpan(last.start, max(last.end, recording.end), last.first)
        else:
            spans.append(RecordingSpan(recording.start, recording.end, recording))
    return spans


@dataclass(frozen=True)
class CardFrame:
    timestamp: float
    frame_type: int
    body: bytes


class ReplayBuffer:
    def __init__(self, recording: CardRecording) -> None:
        self.recording = recording
        self.frames: list[CardFrame] = []
        self.ended = False
        self.condition = threading.Condition()

    def add(self, frame_type: int, timestamp: float, body: bytes) -> None:
        with self.condition:
            self.frames.append(CardFrame(timestamp, frame_type, body))
            self.condition.notify_all()

    def end(self) -> None:
        with self.condition:
            self.ended = True
            self.condition.notify_all()

    def frame(self, index: int, timeout: float) -> CardFrame | None:
        with self.condition:
            if index >= len(self.frames) and not self.ended:
                self.condition.wait(timeout)
            return self.frames[index] if index < len(self.frames) else None

    def exhausted(self, index: int) -> bool:
        with self.condition:
            return self.ended and index >= len(self.frames)

    def start_index(self, timestamp: float, timeout: float) -> int | None:
        deadline = time.monotonic() + timeout
        with self.condition:
            while True:
                reached = bool(self.frames) and self.frames[-1].timestamp >= timestamp
                if reached or self.ended:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self.condition.wait(remaining)
            start = None
            for index, frame in enumerate(self.frames):
                if frame.timestamp > timestamp and start is not None:
                    break
                if frame.frame_type == KEY_FRAME_TYPE:
                    start = index
            return start


class ReplayPacer(threading.Thread):
    def __init__(
        self,
        video_output: BinaryIO,
        position: Callable[[float], None],
        finished: Callable[[str], None],
    ) -> None:
        super().__init__(daemon=True)
        self.video_output = video_output
        self.position = position
        self.finished = finished
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.stop_requested = threading.Event()
        self.buffer: ReplayBuffer | None = None
        self.target: float | None = None
        self.index = 0
        self.playing = False
        self.speed = 1.0
        self.sound = False
        self.audio_player: subprocess.Popen[bytes] | None = None
        self.anchor: tuple[float, float] | None = None
        self.last_position = 0.0

    def load(self, buffer: ReplayBuffer, timestamp: float) -> None:
        with self.lock:
            self.buffer = buffer
            self.target = timestamp
            self.anchor = None
            self.playing = True
        self.wake.set()

    def seek(self, timestamp: float) -> None:
        with self.lock:
            self.target = timestamp
            self.anchor = None
            self.playing = True
        self.wake.set()

    def set_playing(self, playing: bool) -> None:
        with self.lock:
            self.playing = playing
            self.anchor = None
        self.wake.set()

    def set_speed(self, speed: float) -> None:
        with self.lock:
            self.speed = speed
            self.anchor = None
        self.wake.set()

    def set_sound(self, enabled: bool) -> None:
        with self.lock:
            self.sound = enabled
        if not enabled:
            self._close_audio()

    def stop(self) -> None:
        self.stop_requested.set()
        self.wake.set()

    def run(self) -> None:
        try:
            while not self.stop_requested.is_set():
                self._step()
        finally:
            self._close_audio()

    def _step(self) -> None:
        with self.lock:
            buffer = self.buffer
            target = self.target
            playing = self.playing
        if buffer is None or not playing:
            self.wake.wait(PACER_IDLE_SECONDS)
            self.wake.clear()
            return
        if target is not None:
            start = buffer.start_index(target, PACER_IDLE_SECONDS)
            if start is None:
                return
            with self.lock:
                if self.target == target and self.buffer is buffer:
                    self.index = start
                    self.target = None
                    self.anchor = None
            return
        with self.lock:
            index = self.index
            speed = self.speed
            anchor = self.anchor
        frame = buffer.frame(index, PACER_IDLE_SECONDS)
        if frame is None:
            if buffer.exhausted(index):
                with self.lock:
                    self.playing = False
                self.finished(buffer.recording.name)
            return
        now = time.monotonic()
        if anchor is None or now - (anchor[0] + (frame.timestamp - anchor[1]) / speed) > PACER_RESYNC_SECONDS:
            anchor = (now, frame.timestamp)
            with self.lock:
                self.anchor = anchor
        delay = anchor[0] + (frame.timestamp - anchor[1]) / speed - now
        if delay > 0:
            self.wake.wait(min(delay, PACER_IDLE_SECONDS))
            self.wake.clear()
            return
        with self.lock:
            if self.buffer is not buffer or self.index != index or self.target is not None:
                return
            self.index = index + 1
            sound = self.sound and speed == 1.0
        self._output(frame, sound)
        if now - self.last_position >= PACER_POSITION_SECONDS:
            self.last_position = now
            self.position(frame.timestamp)

    def _output(self, frame: CardFrame, sound: bool) -> None:
        try:
            if frame.frame_type in CARD_VIDEO_FRAME_TYPES:
                self.video_output.write(frame.body)
            elif frame.frame_type == CARD_AUDIO_FRAME_TYPE and sound and frame.body:
                audio = self._audio_input()
                if audio is not None:
                    audio.write(adts_header(len(frame.body)) + frame.body)
        except (BrokenPipeError, OSError):
            if frame.frame_type in CARD_VIDEO_FRAME_TYPES:
                self.stop_requested.set()
            else:
                self._close_audio()

    def _audio_input(self) -> BinaryIO | None:
        if self.audio_player is None or self.audio_player.poll() is not None:
            try:
                self.audio_player = subprocess.Popen(
                    ["ffplay", "-nodisp", "-loglevel", "error", "-f", "aac", "-i", "pipe:0"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                self.audio_player = None
                return None
        return self.audio_player.stdin

    def _close_audio(self) -> None:
        player = self.audio_player
        self.audio_player = None
        if player is None:
            return
        if player.stdin is not None:
            try:
                player.stdin.close()
            except OSError:
                pass
        if player.poll() is None:
            player.terminate()
            try:
                player.wait(timeout=2)
            except subprocess.TimeoutExpired:
                player.kill()
                player.wait(timeout=2)


class ReplayWorker(QThread):
    day_listed = pyqtSignal(str, list)
    progress = pyqtSignal(str, float)
    downloaded = pyqtSignal(str, str)
    failed = pyqtSignal(str)

    def __init__(self, device: AccountDevice, camera_password: str, directory: Path) -> None:
        super().__init__()
        self.device = device
        self.camera_password = camera_password
        self.directory = directory
        self.listings: queue.Queue[str] = queue.Queue()
        self.downloads: queue.Queue[ReplayBuffer] = queue.Queue()
        self.wake = threading.Event()
        self.stop_requested = threading.Event()
        self.cancel_download = threading.Event()
        self.session: CS2Session | None = None
        self.login_user = ""
        self.login_password = ""

    def list_day(self, day: str) -> None:
        self.listings.put(day)
        self.wake.set()

    def download(self, buffer: ReplayBuffer) -> None:
        self.cancel_download.set()
        self.downloads.put(buffer)
        self.wake.set()

    def stop(self) -> None:
        self.stop_requested.set()
        self.cancel_download.set()
        self.wake.set()

    def run(self) -> None:
        try:
            while not self.stop_requested.is_set():
                request = self._next_request()
                if request is None:
                    continue
                for attempt in range(REPLAY_ATTEMPTS):
                    try:
                        self._handle(*request)
                        break
                    except Exception as ex:
                        print(f"Replay error: {type(ex).__name__}: {ex}", file=sys.stderr, flush=True)
                        self._close_session()
                        retry = (
                            attempt + 1 < REPLAY_ATTEMPTS
                            and not self.stop_requested.is_set()
                            and not (
                                isinstance(request[1], ReplayBuffer)
                                and (request[1].frames or self.cancel_download.is_set())
                            )
                        )
                        if retry:
                            continue
                        if isinstance(request[1], ReplayBuffer):
                            request[1].end()
                        if not self.stop_requested.is_set():
                            self.failed.emit("The camera recording could not be read.")
                        break
        finally:
            self._close_session()
            self.camera_password = ""

    def _next_request(self) -> tuple[str, object] | None:
        self.wake.wait(PACER_IDLE_SECONDS)
        self.wake.clear()
        try:
            return REPLAY_LIST_REQUEST, self.listings.get_nowait()
        except queue.Empty:
            pass
        latest: ReplayBuffer | None = None
        while True:
            try:
                buffer = self.downloads.get_nowait()
            except queue.Empty:
                break
            if latest is not None:
                latest.end()
            latest = buffer
        if latest is None:
            return None
        if not self.listings.empty() or not self.downloads.empty():
            self.wake.set()
        return REPLAY_DOWNLOAD_REQUEST, latest

    def _serve_listings(self, session: CS2Session) -> None:
        while True:
            try:
                day = self.listings.get_nowait()
            except queue.Empty:
                return
            LOG.info("Replay request list %s during a download", day)
            self.day_listed.emit(day, list_recordings(session, self.login_user, self.login_password, day))

    def _open_session(self) -> CS2Session:
        if self.session is not None:
            return self.session
        connection = prepare_camera_connection(self.device, lambda message: None, self.stop_requested)
        if connection is None:
            raise CS2Error("Replay stopped.")
        session = open_camera_session(*connection)
        try:
            login = authenticate_camera(
                session, select_camera_password(self.device.device_password, self.camera_password)
            )
        except Exception:
            session.close()
            raise
        self.session = session
        self.login_user = login.user
        self.login_password = login.password
        return session

    def _close_session(self) -> None:
        if self.session is not None:
            self.session.close()
            self.session = None

    def _handle(self, kind: str, value: object) -> None:
        session = self._open_session()
        LOG.info("Replay request %s %s", kind, value.recording.name if isinstance(value, ReplayBuffer) else value)
        if kind == REPLAY_LIST_REQUEST:
            day = str(value)
            self.day_listed.emit(day, list_recordings(session, self.login_user, self.login_password, day))
            if not self.listings.empty() or not self.downloads.empty():
                self.wake.set()
            return
        buffer = value
        assert isinstance(buffer, ReplayBuffer)
        self.cancel_download.clear()
        recording = buffer.recording
        writer = CardClipWriter(self.directory / f"{Path(recording.name).stem}{MATROSKA_SUFFIX}", self.directory)

        def keep(frame_type: int, timestamp: float, body: bytes) -> None:
            buffer.add(frame_type, timestamp, body)
            writer.add(frame_type, timestamp, body)

        try:
            complete = download_card_recording(
                session,
                self.login_user,
                self.login_password,
                recording,
                keep,
                lambda fraction: self.progress.emit(recording.name, fraction),
                lambda: self.cancel_download.is_set() or self.stop_requested.is_set(),
                lambda: self._serve_listings(session),
            )
        except Exception:
            writer.discard()
            raise
        buffer.end()
        LOG.info("Download of %s %s with %d frames", recording.name, "finished" if complete else "stopped", len(buffer.frames))
        if not complete:
            writer.discard()
            return
        try:
            clip = str(writer.finish())
        except OSError as ex:
            print(f"Replay clip error: {recording.name}: {ex}", file=sys.stderr, flush=True)
            clip = ""
        self.downloaded.emit(recording.name, clip)


class VideoWidget(QWidget):
    clicked = pyqtSignal()
    dragged = pyqtSignal(int, int)
    drag_moved = pyqtSignal(int, int)
    wheel_zoomed = pyqtSignal(int, int, int)
    double_clicked = pyqtSignal(int, int)
    camera_dragged = pyqtSignal(str, QPoint)
    camera_drop_requested = pyqtSignal(str, QPoint)
    pointer_moved = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.setMouseTracking(True)
        self.drag_start: tuple[int, int] | None = None
        self.drag_last: tuple[int, int] | None = None
        self.drag_origin = QPoint()
        self.camera_uid = ""
        self.reorder_enabled = False
        self.is_zoomed: Callable[[], bool] = lambda: False
        self.drag_camera_uid = ""
        self.drag_exceeded = False
        self.drag_button = Qt.MouseButton.NoButton
        self.click_timer = QTimer(self)
        self.click_timer.setSingleShot(True)
        self.click_timer.timeout.connect(self.clicked.emit)
        self.controls_overlay: ControlsOverlay | None = None
        self.recording_badge: QWidget | None = None
        self.status_overlay: QWidget | None = None
        self.corner_overlay: QWidget | None = None
        self.retained_frame = QPixmap()
        self.frame_placeholder = QLabel(self)
        self.frame_placeholder.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.frame_placeholder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.frame_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.frame_placeholder.setStyleSheet("background-color: #171717;")
        self.frame_placeholder.hide()
        self.reconnected_socket: Path | None = None
        self.frame_ready_timer = QTimer(self)
        self.frame_ready_timer.setInterval(100)
        self.frame_ready_timer.timeout.connect(self.refresh_reconnected_frame)
        self.x_display = xdisplay.Display() if QApplication.platformName() == "xcb" else None
        self.input_window = None
        self.input_timer = QTimer(self)
        self.input_timer.timeout.connect(self.read_mouse_events)
        self.geometry_timer = QTimer(self)
        self.geometry_timer.setSingleShot(True)
        self.geometry_timer.timeout.connect(self.sync_player_geometry)
        if self.x_display is not None:
            self.input_timer.start(20)

    def set_recording_badge(self, badge: QWidget) -> None:
        self.recording_badge = badge

    def set_status_overlay(self, overlay: QWidget) -> None:
        self.status_overlay = overlay

    def set_corner_overlay(self, overlay: QWidget) -> None:
        self.corner_overlay = overlay

    def set_controls_overlay(self, overlay: ControlsOverlay) -> None:
        self.controls_overlay = overlay
        if self.x_display is None:
            self.place_overlay()
            return
        parent = self.x_display.create_resource_object("window", int(self.winId()))
        parent.change_attributes(event_mask=X11.SubstructureNotifyMask)
        self.input_window = parent.create_window(
            0,
            0,
            self.width(),
            self.height(),
            0,
            0,
            X11.InputOnly,
            X11.CopyFromParent,
            event_mask=X11.ButtonPressMask | X11.ButtonReleaseMask | X11.PointerMotionMask,
        )
        self.input_window.map()
        self.place_overlay()

    def raise_interaction_layer(self) -> None:
        if not self.retained_frame.isNull():
            self.frame_placeholder.raise_()
        if self.input_window is not None:
            self.input_window.configure(stack_mode=X11.Above)
        for overlay in (self.controls_overlay, self.recording_badge, self.status_overlay, self.corner_overlay):
            if overlay is not None and overlay.isVisible():
                overlay.raise_()
        if self.x_display is not None:
            self.x_display.flush()

    def place_overlay(self) -> None:
        if self.status_overlay is not None:
            self.status_overlay.setMaximumWidth(max(1, self.width() - 2 * OVERLAY_MARGIN))
            status_size = self.status_overlay.sizeHint()
            self.status_overlay.setGeometry(
                QRect(
                    self.mapToGlobal(QPoint((self.width() - status_size.width()) // 2, OVERLAY_MARGIN)),
                    status_size,
                )
            )
        if self.recording_badge is not None:
            badge_size = self.recording_badge.sizeHint()
            self.recording_badge.setGeometry(
                QRect(
                    self.mapToGlobal(QPoint((self.width() - badge_size.width()) // 2, OVERLAY_MARGIN)),
                    badge_size,
                )
            )
        if self.corner_overlay is not None:
            corner_size = self.corner_overlay.sizeHint()
            self.corner_overlay.setGeometry(
                QRect(
                    self.mapToGlobal(QPoint(self.width() - corner_size.width() - CORNER_BUTTON_MARGIN,
                                            CORNER_BUTTON_MARGIN)),
                    corner_size,
                )
            )
        if self.controls_overlay is None:
            return
        width = min(max(1, self.width() - 2 * OVERLAY_MARGIN), OVERLAY_MAX_WIDTH)
        self.controls_overlay.fit_controls(width)
        height = self.controls_overlay.sizeHint().height()
        position = self.mapToGlobal(
            QPoint(
                (self.width() - width) // 2,
                max(OVERLAY_MARGIN, self.height() - height - OVERLAY_MARGIN),
            )
        )
        self.controls_overlay.setGeometry(QRect(position, QSize(width, height)))
        self.raise_interaction_layer()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.place_retained_frame()
        if self.input_window is not None:
            self.input_window.configure(width=self.width(), height=self.height())
            self.x_display.flush()
        self.geometry_timer.start(0)
        self.place_overlay()

    def sync_player_geometry(self) -> None:
        if self.x_display is None or not self.isVisible():
            return
        parent = self.x_display.create_resource_object("window", int(self.winId()))
        geometry = parent.get_geometry()
        parent.send_event(xevent.ConfigureNotify(
            event=parent, window=parent, above_sibling=X11.NONE,
            x=geometry.x, y=geometry.y, width=geometry.width, height=geometry.height,
            border_width=geometry.border_width, override=False,
        ), event_mask=X11.StructureNotifyMask)
        self.x_display.flush()

    def retain_player_frame(self, socket_path: Path | None) -> None:
        self.frame_ready_timer.stop()
        self.reconnected_socket = None
        if socket_path is None:
            return
        try:
            with tempfile.TemporaryDirectory(prefix="intraswitch_camera_viewer_frame_") as directory:
                path = Path(directory) / "frame.png"
                saved, _ = mpv_request(socket_path, ["screenshot-to-file", str(path), "video"])
                frame = QPixmap(str(path)) if saved else QPixmap()
        except OSError:
            return
        if frame.isNull():
            return
        self.retained_frame = frame
        self.place_retained_frame()
        self.frame_placeholder.show()
        self.raise_interaction_layer()

    def place_retained_frame(self) -> None:
        if self.retained_frame.isNull():
            return
        scaled = self.retained_frame.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                          Qt.TransformationMode.SmoothTransformation)
        self.frame_placeholder.setGeometry(self.rect())
        self.frame_placeholder.setPixmap(scaled.copy((scaled.width() - self.width()) // 2,
                                                     (scaled.height() - self.height()) // 2,
                                                     self.width(), self.height()))

    def await_reconnected_frame(self, socket_path: Path | None) -> None:
        if not self.retained_frame.isNull() and socket_path is not None:
            self.reconnected_socket = socket_path
            self.frame_ready_timer.start()

    def refresh_reconnected_frame(self) -> None:
        configured, parameters = mpv_request(self.reconnected_socket, ["get_property", "video-out-params"])
        if configured and isinstance(parameters, dict):
            positioned, position = mpv_request(self.reconnected_socket, ["get_property", "time-pos"])
            if positioned and isinstance(position, (int, float)):
                self.clear_retained_frame()

    def clear_retained_frame(self) -> None:
        self.frame_ready_timer.stop()
        self.reconnected_socket = None
        self.retained_frame = QPixmap()
        self.frame_placeholder.hide()
        self.frame_placeholder.clear()

    def _start_drag(self, x: int, y: int, position: QPoint, button: Qt.MouseButton = Qt.MouseButton.LeftButton) -> None:
        self.drag_start = (x, y)
        self.drag_last = (x, y)
        self.drag_origin = position
        self.drag_button = button
        reordering = self.reorder_enabled and button == Qt.MouseButton.LeftButton and not self.is_zoomed()
        self.drag_camera_uid = self.camera_uid if reordering else ""
        self.drag_exceeded = False

    def _move_drag(self, x: int, y: int, position: QPoint) -> None:
        if self.drag_last is None:
            return
        dx = x - self.drag_last[0]
        dy = y - self.drag_last[1]
        self.drag_last = (x, y)
        if self.drag_camera_uid:
            if (position - self.drag_origin).manhattanLength() >= QApplication.startDragDistance():
                self.drag_exceeded = True
                self.click_timer.stop()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self.drag_exceeded:
                self.camera_dragged.emit(self.drag_camera_uid, position - self.drag_origin)
            return
        if dx or dy:
            self.drag_moved.emit(dx, dy)

    def _finish_drag(self, x: int, y: int, position: QPoint) -> None:
        self.drag_last = None
        if self.drag_start is None:
            return
        dx = x - self.drag_start[0]
        dy = y - self.drag_start[1]
        self.drag_start = None
        if self.drag_camera_uid:
            self.unsetCursor()
            if self.drag_exceeded or (position - self.drag_origin).manhattanLength() >= QApplication.startDragDistance():
                self.click_timer.stop()
                self.camera_drop_requested.emit(self.drag_camera_uid, position)
                return
        if self.drag_button == Qt.MouseButton.RightButton:
            if abs(dx) >= DRAG_PIXELS_PER_STEP // 2 or abs(dy) >= DRAG_PIXELS_PER_STEP // 2:
                self.dragged.emit(dx, dy)
            return
        if abs(dx) < DRAG_PIXELS_PER_STEP // 2 and abs(dy) < DRAG_PIXELS_PER_STEP // 2:
            if self.click_timer.isActive():
                self.click_timer.stop()
                self.double_clicked.emit(x, y)
            else:
                self.click_timer.start(QApplication.doubleClickInterval())
        else:
            self.dragged.emit(dx, dy)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self._start_drag(round(event.position().x()), round(event.position().y()),
                             event.globalPosition().toPoint(), event.button())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self.pointer_moved.emit()
        self._move_drag(round(event.position().x()), round(event.position().y()), event.globalPosition().toPoint())

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.angleDelta().y():
            self.wheel_zoomed.emit(
                1 if event.angleDelta().y() > 0 else -1, round(event.position().x()), round(event.position().y())
            )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == self.drag_button:
            self._finish_drag(round(event.position().x()), round(event.position().y()), event.globalPosition().toPoint())
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def read_mouse_events(self) -> None:
        if self.x_display is None:
            return
        motion: tuple[int, int, QPoint] | None = None
        moved = False
        while self.x_display.pending_events():
            event = self.x_display.next_event()
            if self.input_window is None:
                continue
            if event.type == X11.MapNotify and event.window != self.input_window:
                self.geometry_timer.start(0)
                self.raise_interaction_layer()
                continue
            if event.type == X11.MotionNotify:
                motion = (event.event_x, event.event_y, QPoint(event.root_x, event.root_y))
                moved = True
                continue
            if event.type not in (X11.ButtonPress, X11.ButtonRelease):
                continue
            if motion is not None:
                self._move_drag(*motion)
                motion = None
            if event.type == X11.ButtonPress and event.detail in (X11_WHEEL_UP, X11_WHEEL_DOWN):
                self.wheel_zoomed.emit(1 if event.detail == X11_WHEEL_UP else -1, event.event_x, event.event_y)
            elif event.detail in (1, 3):
                button = Qt.MouseButton.LeftButton if event.detail == 1 else Qt.MouseButton.RightButton
                if event.type == X11.ButtonPress:
                    self._start_drag(event.event_x, event.event_y, QPoint(event.root_x, event.root_y), button)
                elif button == self.drag_button:
                    self._finish_drag(event.event_x, event.event_y, QPoint(event.root_x, event.root_y))
        if motion is not None:
            self._move_drag(*motion)
        if moved:
            self.pointer_moved.emit()

    def closeEvent(self, event: object) -> None:
        self.input_timer.stop()
        self.geometry_timer.stop()
        self.clear_retained_frame()
        if self.x_display is not None:
            self.x_display.close()
        super().closeEvent(event)


class AspectVideoFrame(QWidget):
    def __init__(self, video: QWidget) -> None:
        super().__init__()
        self.video = video
        video.setParent(self)
        video.setMinimumSize(1, 1)
        self.setMinimumSize(320, 180)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("background-color: #171717;")
        self.fill = False

    def set_fill(self, fill: bool) -> None:
        if fill != self.fill:
            self.fill = fill
            self.place_video()

    def fills_frame(self) -> bool:
        return (self.fill and self.height() > 0
                and aspect_close(self.width() / self.height(), VIDEO_ASPECT_WIDTH / VIDEO_ASPECT_HEIGHT))

    def place_video(self) -> None:
        if self.fills_frame():
            self.video.setGeometry(self.rect())
            return
        width = min(self.width(), round(self.height() * VIDEO_ASPECT_WIDTH / VIDEO_ASPECT_HEIGHT))
        height = min(self.height(), round(width * VIDEO_ASPECT_HEIGHT / VIDEO_ASPECT_WIDTH))
        self.video.setGeometry((self.width() - width) // 2, (self.height() - height) // 2, width, height)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.place_video()


class TimelineWidget(QWidget):
    seek_requested = pyqtSignal(object)
    range_changed = pyqtSignal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(TIMELINE_HEIGHT)
        self.setMaximumHeight(TIMELINE_HEIGHT)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.center = datetime.now()
        self.zoom_index = TIMELINE_DEFAULT_ZOOM
        self.recordings: list[CardRecording] = []
        self.drag_x: float | None = None
        self.drag_center = self.center
        self.dragged = False

    def sizeHint(self) -> QSize:
        return QSize(TIMELINE_PREFERRED_WIDTH, TIMELINE_HEIGHT)

    @property
    def span(self) -> float:
        return TIMELINE_SPANS[self.zoom_index]

    def visible_range(self) -> tuple[datetime, datetime]:
        half = timedelta(seconds=self.span / 2)
        return self.center - half, self.center + half

    def set_recordings(self, recordings: list[CardRecording]) -> None:
        self.recordings = recordings
        self.update()

    def set_center(self, moment: datetime) -> None:
        if self.drag_x is not None:
            return
        self.center = moment
        self.update()
        self.range_changed.emit(*self.visible_range())

    def zoom(self, step: int) -> None:
        index = min(len(TIMELINE_SPANS) - 1, max(0, self.zoom_index + step))
        if index == self.zoom_index:
            return
        self.zoom_index = index
        self.update()
        self.range_changed.emit(*self.visible_range())

    def time_at(self, x: float) -> datetime:
        return self.center + timedelta(seconds=(x - self.width() / 2) * self.span / max(1, self.width()))

    def x_at(self, moment: datetime) -> float:
        return self.width() / 2 + (moment - self.center).total_seconds() * self.width() / self.span

    def label_step(self) -> int:
        return next(
            (step for step in TIMELINE_LABEL_STEPS if self.span / step <= TIMELINE_MAX_LABELS),
            TIMELINE_LABEL_STEPS[-1],
        )

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        painter.fillRect(0, 0, width, TIMELINE_HEADER_HEIGHT, TIMELINE_HEADER_COLOR)
        painter.fillRect(0, TIMELINE_HEADER_HEIGHT, width, self.height() - TIMELINE_HEADER_HEIGHT, TIMELINE_EMPTY_COLOR)
        start, end = self.visible_range()
        bar_top = TIMELINE_HEADER_HEIGHT + TIMELINE_TICK_HEIGHT + 4
        bar_height = self.height() - bar_top - 6
        gap = timedelta(seconds=TIMELINE_MERGE_SECONDS)
        continuous = merge_recordings([recording for recording in self.recordings if not recording.detection], gap)
        detections = merge_recordings([recording for recording in self.recordings if recording.detection], gap)
        for spans, color in ((continuous, TIMELINE_RECORDING_COLOR), (detections, TIMELINE_DETECTION_COLOR)):
            for span in spans:
                if span.end < start or span.start > end:
                    continue
                left = max(0.0, self.x_at(span.start))
                right = min(float(width), self.x_at(span.end))
                painter.fillRect(QRectF(left, bar_top, max(2.0, right - left), bar_height), color)
        step = self.label_step()
        first = datetime.fromtimestamp((camera_timestamp(start) // step + 1) * step, timezone.utc).replace(tzinfo=None)
        painter.setPen(TIMELINE_LABEL_COLOR)
        moment = first
        middle = width / 2
        while moment <= end:
            x = self.x_at(moment)
            label = f"{moment:%d/%m}" if moment.hour == 0 and moment.minute == 0 else f"{moment:%H:%M}"
            if abs(x - middle) > TIMELINE_CURSOR_LABEL_WIDTH / 2 + TIMELINE_LABEL_WIDTH / 2:
                painter.drawText(
                    QRectF(x - TIMELINE_LABEL_WIDTH / 2, 0, TIMELINE_LABEL_WIDTH, TIMELINE_HEADER_HEIGHT),
                    Qt.AlignmentFlag.AlignCenter,
                    label,
                )
            painter.setPen(TIMELINE_TICK_COLOR)
            painter.drawLine(QPointF(x, TIMELINE_HEADER_HEIGHT), QPointF(x, TIMELINE_HEADER_HEIGHT + TIMELINE_TICK_HEIGHT))
            painter.setPen(TIMELINE_LABEL_COLOR)
            moment += timedelta(seconds=step)
        cursor_label = QRectF(middle - TIMELINE_CURSOR_LABEL_WIDTH / 2, 3, TIMELINE_CURSOR_LABEL_WIDTH, TIMELINE_HEADER_HEIGHT - 6)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(TIMELINE_CURSOR_COLOR)
        painter.drawRoundedRect(cursor_label, cursor_label.height() / 2, cursor_label.height() / 2)
        painter.setPen(TIMELINE_CURSOR_TEXT_COLOR)
        painter.drawText(cursor_label, Qt.AlignmentFlag.AlignCenter, f"{self.center:%a %d/%m %H:%M:%S}")
        painter.setPen(QPen(TIMELINE_CURSOR_COLOR, 2))
        painter.drawLine(QPointF(middle, TIMELINE_HEADER_HEIGHT), QPointF(middle, self.height()))
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.drag_x = event.position().x()
        self.drag_center = self.center
        self.dragged = False
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.drag_x is None:
            return
        offset = event.position().x() - self.drag_x
        if abs(offset) >= TIMELINE_DRAG_PIXELS:
            self.dragged = True
        if self.dragged:
            self.center = self.drag_center - timedelta(seconds=offset * self.span / max(1, self.width()))
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self.drag_x is None:
            return
        if not self.dragged:
            self.center = self.time_at(event.position().x())
        self.drag_x = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()
        self.range_changed.emit(*self.visible_range())
        self.seek_requested.emit(self.center)

    def wheelEvent(self, event: QWheelEvent) -> None:
        self.zoom(-1 if event.angleDelta().y() > 0 else 1)


class ReplayControls(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("replayBar")
        controls = QHBoxLayout(self)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(12)
        self.live_button = QPushButton(LIVE_BUTTON_LABEL)
        self.live_button.setObjectName("pillButton")
        self.live_button.setFixedSize(64, 44)
        self.live_button.setToolTip("Back to live video")
        self.live_button.setAccessibleName("Back to live video")
        self.previous_button = QPushButton()
        self.play_button = QPushButton()
        self.next_button = QPushButton()
        self.sound_button = QPushButton()
        self.speed_button = QPushButton(REPLAY_SPEED_LABEL.format(speed=REPLAY_SPEEDS[0]))
        self.speed_button.setObjectName("pillButton")
        self.speed_button.setFixedSize(56, 44)
        self.speed_button.setToolTip("Playback speed")
        self.speed_button.setAccessibleName("Playback speed")
        self.snapshot_button = QPushButton()
        self.save_button = QPushButton()
        self.zoom_out_button = QPushButton()
        self.zoom_in_button = QPushButton()
        for button, icon_name, label in (
            (self.previous_button, "previous_detection", "Previous recording"),
            (self.play_button, "pause", "Pause"),
            (self.next_button, "next_detection", "Next recording"),
            (self.sound_button, "sound_on", "Mute playback"),
            (self.snapshot_button, "photo", "Save picture"),
            (self.save_button, "download", "Save this recording"),
            (self.zoom_out_button, "zoom_out", "Show a longer period"),
            (self.zoom_in_button, "zoom_in", "Show a shorter period"),
        ):
            set_button_icon(button, icon_name, label)
        controls.addStretch(1)
        for button in (
            self.live_button,
            self.previous_button,
            self.play_button,
            self.next_button,
            self.sound_button,
            self.speed_button,
            self.snapshot_button,
            self.save_button,
            self.zoom_out_button,
            self.zoom_in_button,
        ):
            controls.addWidget(button)
        controls.addStretch(1)
        self.timeline = TimelineWidget()
        self.zoom_out_button.clicked.connect(lambda: self.timeline.zoom(1))
        self.zoom_in_button.clicked.connect(lambda: self.timeline.zoom(-1))


class ReplayController(QObject):
    status_changed = pyqtSignal(str)
    position_changed = pyqtSignal(float)
    playback_finished = pyqtSignal(str)
    playing_changed = pyqtSignal(bool)
    clip_available = pyqtSignal(bool)

    def __init__(self, device: AccountDevice, camera_password: str, timeline: TimelineWidget) -> None:
        super().__init__()
        self.device = device
        self.timeline = timeline
        self.directory = tempfile.TemporaryDirectory(prefix="intraswitch_okam_replay_")
        self.recordings: dict[str, list[CardRecording]] = {}
        self.requested_days: set[str] = set()
        self.saved_clips: dict[str, Path | None] = {}
        self.start_request: datetime | None = None
        self.current: ReplayBuffer | None = None
        self.prefetched: ReplayBuffer | None = None
        self.target_fraction = 0.0
        self.loading_target = datetime.now()
        self.waiting_for_target = False
        self.pending_jump = 0
        self.jump_origin = datetime.now()
        self.last_position: datetime | None = None
        self.reloads = 0
        self.playing = False
        self.sound = True
        self.speed_index = 0
        self.pacer: ReplayPacer | None = None
        self.worker = ReplayWorker(device, camera_password, Path(self.directory.name))
        self.worker.day_listed.connect(self.on_day_listed)
        self.worker.progress.connect(self.on_progress)
        self.worker.downloaded.connect(self.on_downloaded)
        self.worker.failed.connect(self.status_changed)
        self.worker.failed.connect(self.cancel_jump)
        self.position_changed.connect(self.on_position)
        self.playback_finished.connect(self.on_finished)
        self.timeline.seek_requested.connect(self.seek)
        self.timeline.range_changed.connect(self.load_visible_days)
        self.worker.start()

    @property
    def speed(self) -> int:
        return REPLAY_SPEEDS[self.speed_index]

    def start(self, video_output: BinaryIO, start: datetime | None) -> None:
        self.start_request = start
        self.pacer = ReplayPacer(video_output, self.position_changed.emit, self.playback_finished.emit)
        self.pacer.set_sound(self.sound)
        self.pacer.start()
        self.timeline.set_recordings(self.all_recordings())
        self.timeline.set_center(start or datetime.now())
        self.status_changed.emit("Loading recordings...")
        visible_start, visible_end = self.timeline.visible_range()
        self.load_visible_days(visible_start - timedelta(days=1), visible_end)

    def stop(self) -> None:
        self.timeline.seek_requested.disconnect(self.seek)
        self.timeline.range_changed.disconnect(self.load_visible_days)
        self.worker.stop()
        if self.pacer is not None:
            self.pacer.stop()
            self.pacer.join(timeout=3)
            self.pacer = None
        self.worker.wait(REPLAY_WORKER_WAIT_MS)
        self.directory.cleanup()

    def load_visible_days(self, start: datetime, end: datetime) -> None:
        day = start.date()
        today = datetime.now().date()
        while day <= min(end.date(), today):
            key = day.strftime(RECORD_DAY_FORMAT)
            if key not in self.requested_days:
                self.requested_days.add(key)
                self.worker.list_day(key)
            day += timedelta(days=1)

    def all_recordings(self) -> list[CardRecording]:
        return sorted(
            (recording for recordings in self.recordings.values() for recording in recordings),
            key=lambda recording: recording.name,
        )

    def on_day_listed(self, day: str, recordings: list[CardRecording]) -> None:
        self.recordings[day] = recordings
        self.timeline.set_recordings(self.all_recordings())
        if self.pending_jump:
            self.continue_jump()
            return
        if self.current is not None:
            return
        if self.start_request is not None:
            if any(recording.start <= self.start_request < recording.end for recording in recordings):
                self.seek(self.start_request)
            return
        if day == datetime.now().strftime(RECORD_DAY_FORMAT):
            latest = self.all_recordings()
            if latest:
                self.seek(max(latest[-1].start, latest[-1].end - timedelta(seconds=REPLAY_DEFAULT_REWIND_SECONDS)))
            else:
                self.status_changed.emit("No recording today.")

    def jump_to_detection(self, direction: int) -> None:
        self.jump_origin = self.timeline.center
        self.pending_jump = direction
        self.continue_jump()

    def detection_events(self) -> list[RecordingSpan]:
        detections = [recording for recording in self.all_recordings() if recording.detection]
        return merge_recordings(detections, timedelta(seconds=DETECTION_MERGE_SECONDS))

    def continue_jump(self) -> None:
        direction = self.pending_jump
        events = self.detection_events()
        recent = timedelta(seconds=DETECTION_RECENT_SECONDS)
        containing = next(
            (event for event in events if event.start <= self.jump_origin <= event.end + recent),
            None,
        )
        margin = timedelta(seconds=DETECTION_JUMP_MARGIN_SECONDS)
        if direction < 0:
            limit = containing.start if containing is not None else self.jump_origin
            found = next((event for event in reversed(events) if event.start < limit - margin), None)
        else:
            limit = containing.end if containing is not None else self.jump_origin + margin
            found = next((event for event in events if event.start > limit), None)
        if found is not None:
            self.pending_jump = 0
            LOG.info("Jump %s from %s to detection %s", "back" if direction < 0 else "forward", self.jump_origin, found.first.name)
            self.seek(found.start, found.first)
            return
        loaded = sorted(self.recordings)
        today = datetime.now().strftime(RECORD_DAY_FORMAT)
        if loaded and (direction < 0 or loaded[-1] < today):
            step = timedelta(days=-1 if direction < 0 else 1)
            edge = loaded[0] if direction < 0 else loaded[-1]
            neighbour = (datetime.strptime(edge, RECORD_DAY_FORMAT) + step).strftime(RECORD_DAY_FORMAT)
            exhausted = direction < 0 and (not self.recordings[edge] or len(loaded) >= MAX_REPLAY_DAYS)
            if not exhausted:
                if neighbour not in self.requested_days:
                    self.requested_days.add(neighbour)
                    self.worker.list_day(neighbour)
                self.status_changed.emit(
                    "Looking for an earlier detection..." if direction < 0 else "Looking for a later detection..."
                )
                return
        LOG.info("No %s detection from %s with days %s", "earlier" if direction < 0 else "later", self.jump_origin, loaded)
        self.pending_jump = 0
        self.status_changed.emit("No earlier detection." if direction < 0 else "No later detection.")

    def cancel_jump(self) -> None:
        self.pending_jump = 0

    def recording_at(self, moment: datetime) -> CardRecording | None:
        recordings = self.all_recordings()
        for recording in recordings:
            if recording.start <= moment < recording.end:
                return recording
        return next((recording for recording in recordings if recording.start > moment), None)

    def seek(self, moment: datetime, preferred: CardRecording | None = None, retry: bool = False) -> None:
        if not retry:
            self.reloads = 0
        recording = preferred or self.recording_at(moment)
        LOG.info("Seek to %s in %s", moment, recording.name if recording is not None else "no recording")
        if recording is None:
            self.status_changed.emit("No recording at this time.")
            return
        target = max(moment, recording.start)
        self.timeline.set_center(target)
        self.set_playing(True)
        self.target_fraction = (target - recording.start).total_seconds() / max(1, recording.duration)
        self.waiting_for_target = True
        if self.current is not None and self.current.recording == recording and self.current.frames:
            if self.pacer is not None:
                self.pacer.seek(camera_timestamp(target))
            return
        self.clip_available.emit(self.saved_clips.get(recording.name) is not None)
        self.loading_target = target
        self.status_changed.emit(LOADING_STATUS.format(moment=target, percent=0))
        if self.prefetched is not None and self.prefetched.recording == recording:
            self.current = self.prefetched
            self.prefetched = None
            if recording.name in self.saved_clips:
                self.prefetch_following()
        else:
            self.prefetched = None
            self.current = ReplayBuffer(recording)
            self.worker.download(self.current)
        if self.pacer is not None:
            self.pacer.load(self.current, camera_timestamp(target))

    def on_position(self, timestamp: float) -> None:
        self.last_position = camera_time(timestamp)
        self.waiting_for_target = False
        moment = camera_time(timestamp)
        self.timeline.set_center(moment)
        self.status_changed.emit(f"Playback {moment:%d/%m/%Y %H:%M:%S}")

    def next_recording(self, recording: CardRecording) -> CardRecording | None:
        moment = recording.end
        others = [candidate for candidate in self.all_recordings() if candidate != recording]
        covering = [
            candidate
            for candidate in others
            if candidate.start <= moment < candidate.end - timedelta(seconds=RECORDING_CHAIN_TOLERANCE_SECONDS)
        ]
        if covering:
            return max(covering, key=lambda candidate: (candidate.detection, candidate.end))
        later = [candidate for candidate in others if candidate.start >= moment - timedelta(seconds=RECORDING_CHAIN_TOLERANCE_SECONDS)]
        return min(later, key=lambda candidate: candidate.start) if later else None

    def on_finished(self, name: str) -> None:
        if self.current is None or self.current.recording.name != name:
            return
        recording = self.current.recording
        resume = self.last_position
        if name not in self.saved_clips and resume is not None and resume < recording.end and self.reloads < MAX_RECORDING_RELOADS:
            self.reloads += 1
            self.current = None
            self.seek(resume, recording, retry=True)
            return
        following = self.next_recording(recording)
        if following is None:
            self.set_playing(False)
            self.status_changed.emit("End of the recordings.")
            return
        self.seek(max(following.start, recording.end), following)

    def on_progress(self, name: str, fraction: float) -> None:
        if self.current is None or self.current.recording.name != name or not self.waiting_for_target:
            return
        percent = min(99, round(100 * fraction / max(self.target_fraction, LOADING_MIN_FRACTION)))
        self.status_changed.emit(LOADING_STATUS.format(moment=self.loading_target, percent=percent))

    def on_downloaded(self, name: str, path: str) -> None:
        self.saved_clips[name] = Path(path) if path else None
        if self.current is None or self.current.recording.name != name:
            return
        self.clip_available.emit(bool(path))
        self.prefetch_following()

    def prefetch_following(self) -> None:
        if self.current is None or self.prefetched is not None:
            return
        following = self.next_recording(self.current.recording)
        if following is not None:
            self.prefetched = ReplayBuffer(following)
            self.worker.download(self.prefetched)

    def set_playing(self, playing: bool) -> None:
        self.playing = playing
        if self.pacer is not None:
            self.pacer.set_playing(playing)
        self.playing_changed.emit(playing)

    def toggle_playing(self) -> None:
        if self.current is None:
            self.seek(self.timeline.center)
        else:
            self.set_playing(not self.playing)

    def toggle_sound(self) -> bool:
        self.sound = not self.sound
        if self.pacer is not None:
            self.pacer.set_sound(self.sound)
        return self.sound

    def change_speed(self) -> int:
        self.speed_index = (self.speed_index + 1) % len(REPLAY_SPEEDS)
        if self.pacer is not None:
            self.pacer.set_speed(float(self.speed))
        return self.speed

    def save_clip(self) -> Path | None:
        source = self.saved_clips.get(self.current.recording.name) if self.current is not None else None
        if source is None:
            return None
        target = media_directory() / f"{safe_camera_name(self.device.name)}_{Path(self.current.recording.name).stem}{MATROSKA_SUFFIX}"
        shutil.copyfile(source, target)
        return target


class LiveLatencyGuard:
    def __init__(self) -> None:
        self.minimum_offset: float | None = None
        self.delayed_since: float | None = None

    def observe(self, position: object, now: float) -> float | None:
        if not isinstance(position, (int, float)) or isinstance(position, bool) or not math.isfinite(position):
            self.delayed_since = None
            return None
        offset = now - position
        self.minimum_offset = offset if self.minimum_offset is None else min(self.minimum_offset, offset)
        delay = offset - self.minimum_offset
        if delay < RTSP_MAX_ACCUMULATED_DELAY_SECONDS:
            self.delayed_since = None
        elif self.delayed_since is None:
            self.delayed_since = now
        elif now - self.delayed_since >= RTSP_DELAY_CONFIRM_SECONDS:
            return delay
        return None


class LiveCatchUp:
    def __init__(self) -> None:
        self.levels: deque[tuple[float, float]] = deque()

    def speed(self, buffered: object, now: float) -> float:
        if not isinstance(buffered, (int, float)) or isinstance(buffered, bool) or not math.isfinite(buffered):
            self.levels.clear()
            return 1.0
        self.levels.append((now, buffered))
        while now - self.levels[0][0] > LIVE_BUFFER_WINDOW_SECONDS:
            self.levels.popleft()
        excess = min(level for _, level in self.levels) - LIVE_BUFFER_SECONDS
        if now - self.levels[0][0] < LIVE_BUFFER_OBSERVATION_SECONDS or excess <= LIVE_BUFFER_TOLERANCE_SECONDS:
            return 1.0
        boost = min(LIVE_MAX_BOOST, max(LIVE_MIN_BOOST, excess * LIVE_BOOST_PER_BUFFERED_SECOND))
        return round(1 + round(boost / LIVE_SPEED_STEP) * LIVE_SPEED_STEP, 2)


class RtspStreamWorker(QThread):
    status_changed = pyqtSignal(str)
    failed = pyqtSignal(str)
    recording_started = pyqtSignal()
    recording_saved = pyqtSignal(str)
    recording_failed = pyqtSignal(str)
    continuous_failed = pyqtSignal(str)
    audio_available = pyqtSignal()
    light_available = pyqtSignal()
    light_changed = pyqtSignal(str)
    light_failed = pyqtSignal()
    ptz_available = pyqtSignal()
    control_completed = pyqtSignal(str)
    control_failed = pyqtSignal(str)
    capabilities_found = pyqtSignal(list, object)
    setting_completed = pyqtSignal(str, object)
    setting_failed = pyqtSignal(str, str)

    def __init__(self, camera: RtspCamera, player: subprocess.Popen[bytes], socket_path: Path,
                 quality: str = "HD") -> None:
        super().__init__()
        self.camera = camera
        self.player = player
        self.socket_path = socket_path
        self.stop_requested = threading.Event()
        self.continuous_enabled = threading.Event()
        self.local_detection_enabled = False
        self.local_motion_area = MOTION_AREA_THRESHOLD
        self.local_detection_retry_at = 0.0
        self.local_detector: DetectionPipeline | None = None
        self.local_event_callback: Callable[[DetectionEvent], None] | None = None
        self.local_error_callback: Callable[[str], None] = lambda message: LOG.warning("%s", message)
        self.recording_request: Path | None = None
        self.recording: subprocess.Popen[bytes] | None = None
        self.recording_path: Path | None = None
        self.recording_announced = False
        self.continuous: subprocess.Popen[bytes] | None = None
        self.continuous_retry_at = 0.0
        self.stream_change_height: object = None
        self.stream_change_deadline = 0.0
        self.light_lock = threading.Lock()
        self.light_request: str | None = None
        self.ptz_lock = threading.Lock()
        self.ptz_request: str | None = None
        self.native_bridge = None
        self.v380_bridge: v380.NativeBridge | None = None
        self.imou_stream_url = ""
        self.imou_tunnel: RtspWebSocketTunnel | LocalRtspMediaBridge | None = None
        self.recording_tunnels: dict[subprocess.Popen[bytes], RtspWebSocketTunnel] = {}
        self.imou_client: ImouClient | None = None
        self.imou_collections: dict[str, str] = {}
        self.quality = quality if quality in ("HD", "SD") else "HD"
        self.requested_quality = self.quality
        self.settings_requests: queue.Queue[tuple[str, object]] = queue.Queue()
        self.display_enabled = threading.Event()
        self.display_enabled.set()
        relay_target = camera_relay_url(camera.name) if camera.provider not in (V380_PROVIDER, IMOU_PROVIDER) else None
        self.relay = SourceRelay(*relay_target, camera.name) if relay_target else None

    def set_display(self, enabled: bool) -> None:
        if enabled:
            self.display_enabled.set()
        else:
            self.display_enabled.clear()

    def _relay_input(self) -> list[str] | None:
        url = self._live_url()
        if url is None:
            return None
        return ["-rtsp_transport", self.camera.transport, "-i", url] if url.startswith("rtsp") else ["-i", url]

    def queue_setting(self, name: str, value: object) -> bool:
        if self.camera.provider != IMOU_ACCOUNT_PROVIDER or name != SETTING_QUALITY or value not in ("HD", "SD"):
            return False
        self.settings_requests.put((name, value))
        return True

    def set_main_stream(self, enabled: bool) -> None:
        quality = "HD" if enabled else "SD"
        if quality != self.requested_quality:
            self.requested_quality = quality
            if not self.queue_setting(SETTING_QUALITY, quality):
                self.quality = quality

    def set_continuous(self, enabled: bool) -> None:
        if enabled and camera_continuous_allowed(self.camera):
            self.continuous_enabled.set()
        else:
            self.continuous_enabled.clear()

    def set_recording(self, path: Path | None) -> None:
        self.recording_request = path

    def set_light(self, mode: str) -> None:
        with self.light_lock:
            self.light_request = mode

    def set_ptz(self, direction: str) -> bool:
        if self.v380_bridge is not None:
            if direction not in v380.PTZ_COMMANDS:
                return False
        elif self.native_bridge is not None or self.imou_client is not None:
            pan, presets = self.movement_options()
            if direction not in ICAM365_TILT_ACTIONS and not (pan and direction in ("Left", "Right")) and direction not in presets:
                return False
        elif direction not in ICAM365_TILT_ACTIONS:
            return False
        with self.ptz_lock:
            if self.ptz_request is not None:
                return False
            self.ptz_request = direction
        return True

    def movement_options(self) -> tuple[bool, dict[str, str]]:
        if self.v380_bridge is not None:
            return True, {}
        if self.imou_client is not None and self.camera.imou_device is not None:
            return self.camera.imou_device.supports("PT", "PTZ"), self.imou_collections
        if self.native_bridge is None:
            return False, {}
        return self.native_bridge.pan_supported, {command: preset.name for command, preset in self.native_bridge.presets.items()}

    def stop(self) -> None:
        self.stop_requested.set()

    def _local_detection_source(self) -> tuple[list[str], int | None, bool]:
        if self.v380_bridge is not None:
            return ["-analyzeduration", "10000000", "-probesize", "50000000", "-i", self.v380_bridge.url], None, False
        if self.native_bridge is not None:
            return ["-i", self.native_bridge.url], None, False
        if self.camera.local_connection is not None:
            return ["-i", self._shared_imou_url()], None, False
        if self.camera.provider in (IMOU_PROVIDER, IMOU_ACCOUNT_PROVIDER):
            descriptor = self._private_playlist()
            return [
                "-f", "concat", "-safe", "0", "-protocol_whitelist", "file,pipe,rtsp,tcp,udp,rtp",
                "-i", f"/proc/self/fd/{descriptor}",
            ], descriptor, False
        return ["-rtsp_transport", self.camera.transport, "-i", self.camera.url], None, False

    def _private_playlist(self) -> int:
        if self.camera.provider == IMOU_PROVIDER:
            return imou_ffmpeg_playlist(self.camera)
        if self.camera.local_connection is not None:
            return private_stream_descriptor(f"ffconcat version 1.0\nfile '{self._shared_imou_url()}'\n")
        if self.imou_client is None or self.camera.imou_device is None:
            raise ImouError("The private Imou stream is not connected.")
        return private_ffmpeg_playlist(self.imou_client.stream_url(self.camera.imou_device), self.camera.transport, True)

    def _load_imou_stream(self) -> None:
        account = self.camera.imou_account
        device = self.camera.imou_device
        if account is None or device is None:
            raise ImouError("The Imou camera account configuration is invalid.")
        if device.privacy:
            raise ImouError(IMOU_PRIVACY_MESSAGE)
        self.imou_client = ImouClient(account, stored_secret(IMOU_ACCOUNT_PROVIDER, account.app_id) or "")
        self.imou_tunnel = self._open_imou_tunnel(self.quality)
        self.imou_stream_url = self.imou_tunnel.url
        deadline = time.monotonic() + 10
        while not self.stop_requested.is_set():
            if self.player.poll() is not None:
                raise ImouError("The camera video player stopped.")
            if self.socket_path.exists():
                if not self._play_imou_stream(self.imou_stream_url, self.quality):
                    raise ImouError("Unable to open the private Imou stream in the video player.")
                return
            if time.monotonic() >= deadline:
                raise ImouError("The camera video player did not start.")
            self.stop_requested.wait(0.1)

    def _play_imou_stream(self, url: str, quality: str) -> bool:
        if not mpv_request(self.socket_path, ["loadfile", url, "replace"])[0]:
            return False
        mpv_request(self.socket_path, ["set_property", "video-aspect-override",
                                       STREAM_ASPECT if quality == "HD" else SECONDARY_STREAM_ASPECT])
        return True

    def _shared_imou_url(self) -> str:
        if self.imou_tunnel is None:
            raise ImouError("The local Imou video is not connected.")
        return self.imou_tunnel.url

    def _imou_private_playlist(self, tunnel: LocalRtspTunnel) -> int:
        try:
            url = authenticated_imou_url(self.camera, tunnel.url, self.camera.local_connection.username)
            return private_ffmpeg_playlist(url, self.camera.transport, low_latency=True)
        except OSError:
            tunnel.close()
            raise

    def _open_imou_tunnel(self, quality: str) -> RtspWebSocketTunnel | LocalRtspMediaBridge:
        if self.camera.local_connection is not None:
            connection = self.camera.local_connection
            parsed = urllib.parse.urlsplit(connection.url)
            query = dict(urllib.parse.parse_qsl(parsed.query))
            query["subtype"] = "0" if quality == "HD" else "1"
            url = urllib.parse.urlunsplit(parsed._replace(query=urllib.parse.urlencode(query)))
            tunnel = LocalRtspTunnel(replace(connection, url=url))
            descriptor = self._imou_private_playlist(tunnel)
            try:
                return LocalRtspMediaBridge(tunnel, descriptor)
            except OSError:
                tunnel.close()
                raise
            finally:
                os.close(descriptor)
        if self.imou_client is None or self.camera.imou_device is None:
            raise ImouError("The private Imou stream is not connected.")
        return RtspWebSocketTunnel(self.imou_client.secure_stream_url(
            self.camera.imou_device, 0 if quality == "HD" else 1,
        ))

    def _change_imou_quality(self, quality: str) -> None:
        tunnel = self._open_imou_tunnel(quality)
        url = tunnel.url
        if not self._play_imou_stream(url, quality):
            tunnel.close()
            raise ImouError("Unable to change the camera video quality.")
        self._stop_continuous()
        previous = self.imou_tunnel
        self.imou_tunnel = tunnel
        self.imou_stream_url = url
        self.quality = quality
        if previous is not None:
            previous.close()

    def _ffmpeg(self, output: Path, segmented: bool) -> subprocess.Popen[bytes]:
        playlist_fd = None
        tunnel = None
        command = ["ffmpeg", "-nostats", "-loglevel", "error"]
        if self.camera.local_connection is not None:
            command += ["-i", self._shared_imou_url()]
        elif self.camera.provider == IMOU_ACCOUNT_PROVIDER:
            tunnel = self._open_imou_tunnel(self.quality)
            command += ["-analyzeduration", "1", "-probesize", "32768", "-fpsprobesize", "0",
                        "-rtsp_transport", "tcp", "-i", tunnel.url]
        elif self.camera.provider == IMOU_PROVIDER:
            playlist_fd = self._private_playlist()
            command += [
                "-f", "concat", "-safe", "0", "-protocol_whitelist", "file,pipe,rtsp,tcp,udp,rtp",
                "-i", f"/proc/self/fd/{playlist_fd}",
            ]
        elif self.camera.provider == V380_PROVIDER:
            command += ["-use_wallclock_as_timestamps", "1", "-analyzeduration", "10000000",
                        "-probesize", "50000000", "-i", self.v380_bridge.url]
        else:
            bridge = get_bridge(self.camera.uid)
            command += (["-i", bridge.url] if bridge is not None else ["-rtsp_transport", self.camera.transport, "-i", self.camera.url])
        command += ["-map", "0:v:0", "-map", "0:a?", "-c", "copy"]
        if segmented:
            command += [
                "-f", "segment", "-segment_format", "matroska",
                "-segment_time", str(CONTINUOUS_SEGMENT_SECONDS),
                "-reset_timestamps", "1", "-strftime", "1",
            ]
        else:
            command += ["-f", "matroska"]
        try:
            process = subprocess.Popen(
                command + [str(output)], stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                pass_fds=(playlist_fd,) if playlist_fd is not None else (),
            )
            if tunnel is not None:
                self.recording_tunnels[process] = tunnel
            return process
        except OSError:
            if tunnel is not None:
                tunnel.close()
            raise
        finally:
            if playlist_fd is not None:
                os.close(playlist_fd)

    @staticmethod
    def _finish(process: subprocess.Popen[bytes]) -> bool:
        try:
            if process.poll() is None:
                process.communicate(input=b"q", timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait(timeout=5)
        return process.returncode == 0

    def _finish_recording_process(self, process: subprocess.Popen[bytes]) -> bool:
        try:
            return self._finish(process)
        finally:
            tunnel = self.recording_tunnels.pop(process, None)
            if tunnel is not None:
                tunnel.close()

    def _live_url(self) -> str | None:
        if self.camera.provider == IMOU_PROVIDER or (
                self.camera.provider == IMOU_ACCOUNT_PROVIDER and self.camera.local_connection is None):
            return None
        if self.v380_bridge is not None:
            return self.v380_bridge.url
        return self.imou_stream_url or (self.native_bridge.url if self.native_bridge is not None else self.camera.url)

    def _reload_player(self, buffered: object) -> bool:
        url = self._live_url()
        return (url is not None and isinstance(buffered, (int, float)) and not isinstance(buffered, bool)
                and buffered >= LIVE_RELOAD_BUFFER_SECONDS
                and mpv_request(self.socket_path, ["loadfile", url, "replace"])[0])

    def _stop_continuous(self) -> None:
        if self.continuous is not None:
            self._finish_recording_process(self.continuous)
            self.continuous = None

    def _video_height(self) -> object:
        return mpv_request(self.socket_path, ["get_property", "video-params/h"])[1]

    def _select_native_stream(self) -> None:
        main_stream = self.quality == "HD"
        if self.native_bridge is not None and self.native_bridge.main_stream != main_stream:
            self._stop_continuous()
            self.native_bridge.set_main_stream(main_stream)
            self.stream_change_height = self._video_height()
            self.stream_change_deadline = time.monotonic() + STREAM_CHANGE_SECONDS

    def _stream_changing(self, now: float) -> bool:
        if now < self.stream_change_deadline and self._video_height() in (None, self.stream_change_height):
            return True
        self.stream_change_deadline = 0.0
        return False

    def _update_continuous(self, now: float) -> None:
        if self.continuous is not None and self.continuous.poll() is not None:
            exit_code = self.continuous.returncode
            self._finish_recording_process(self.continuous)
            self.continuous = None
            self.continuous_retry_at = now + CONTINUOUS_RETRY_SECONDS
            LOG.info("Continuous RTSP recording stopped for %s with exit code %s", self.camera.name, exit_code)
            self.continuous_failed.emit("Continuous RTSP recording stopped.")
        if (self.continuous_enabled.is_set() and self.continuous is None and now >= self.continuous_retry_at
                and not self._stream_changing(now)):
            try:
                directory = continuous_directory()
                pattern = directory / f"{safe_camera_name(self.camera.name)}_{self.camera.uid[5:13]}_%Y%m%d_%H%M%S.mkv"
                self.continuous = self._ffmpeg(pattern, True)
            except OSError as ex:
                self.continuous_retry_at = now + CONTINUOUS_RETRY_SECONDS
                LOG.info("Continuous RTSP recording could not start: %s", ex)
                self.continuous_failed.emit("Unable to start continuous RTSP recording.")
        elif not self.continuous_enabled.is_set():
            self._stop_continuous()

    def _stop_recording(self) -> None:
        process = self.recording
        path = self.recording_path
        self.recording = None
        self.recording_path = None
        self.recording_announced = False
        if process is None or path is None:
            return
        if self._finish_recording_process(process) and path.is_file() and path.stat().st_size > 0:
            self.recording_saved.emit(str(path))
        else:
            path.unlink(missing_ok=True)
            self.recording_failed.emit("Unable to save the recording.")

    def run(self) -> None:
        try:
            if self.camera.provider == IMOU_ACCOUNT_PROVIDER:
                self._load_imou_stream()
            elif self.camera.provider == V380_PROVIDER:
                self.v380_bridge = v380.peek_bridge(self.camera.device_uid)
                if self.v380_bridge is None:
                    raise OSError("The V380 camera is not connected.")
                v380.register_continuous_lens(self.camera.device_uid, self.camera.lens)
            else:
                self.native_bridge = get_bridge(self.camera.uid)
                self._select_native_stream()
            deadline = time.monotonic() + (60 if self.native_bridge is not None or self.v380_bridge is not None else 30)
            while not self.stop_requested.is_set():
                if self.imou_tunnel is not None and self.imou_tunnel.error:
                    raise OSError(self.imou_tunnel.error)
                if self.native_bridge is not None and self.native_bridge.error:
                    raise OSError(self.native_bridge.error)
                if self.v380_bridge is not None and self.v380_bridge.error:
                    raise OSError(self.v380_bridge.error)
                if self.player.poll() is not None:
                    raise OSError("The camera video player stopped.")
                ready, configured = mpv_request(self.socket_path, ["get_property", "vo-configured"])
                frame_ready = (self.camera.provider != IMOU_ACCOUNT_PROVIDER
                               or isinstance(mpv_request(self.socket_path, ["get_property", "video-params"])[1], dict))
                if ready and configured is True and frame_ready:
                    break
                if time.monotonic() >= deadline:
                    raise OSError("The RTSP camera did not provide video.")
                self.stop_requested.wait(0.25)
            if self.stop_requested.is_set():
                return
            self.status_changed.emit("Live video")
            if self.imou_client is not None:
                self.capabilities_found.emit(["HD", "SD"], None)
            tracks_ready, tracks = mpv_request(self.socket_path, ["get_property", "track-list"])
            if tracks_ready and isinstance(tracks, list) and any(
                isinstance(track, dict) and track.get("type") == "audio" for track in tracks
            ):
                self.audio_available.emit()
            if self.v380_bridge is not None:
                light_supported = True
            elif self.native_bridge is not None:
                light_supported = self.native_bridge.light_supported
            else:
                light_supported = icam365_light_request(self.camera)
            if light_supported:
                self.light_available.emit()
            if self.native_bridge is not None and self.native_bridge.light_mode is not None:
                self.light_changed.emit(self.native_bridge.light_mode)
            if self.v380_bridge is not None:
                ptz_supported = True
            elif self.imou_client is not None and self.camera.imou_device is not None:
                ptz_supported = self.camera.imou_device.supports("PT", "PTZ")
                try:
                    self.imou_collections = self.imou_client.collections(self.camera.imou_device)
                except ImouError:
                    self.control_failed.emit("Unable to read saved camera positions.")
            else:
                ptz_supported = self.native_bridge.ptz_supported if self.native_bridge is not None else icam365_ptz_request(self.camera)
            if ptz_supported:
                self.ptz_available.emit()
            movement_options = self.movement_options()
            last_prune = 0.0
            last_position = None
            last_progress_at = time.monotonic()
            latency_guard = LiveLatencyGuard()
            catch_up = LiveCatchUp()
            playback_speed = 1.0
            player_reloaded = False
            pending_light = None
            pending_ptz = None
            v380_stop_at = None
            while not self.stop_requested.is_set():
                if self.imou_tunnel is not None and self.imou_tunnel.error:
                    raise OSError(self.imou_tunnel.error)
                if self.native_bridge is not None and self.native_bridge.error:
                    raise OSError(self.native_bridge.error)
                if self.v380_bridge is not None and self.v380_bridge.error:
                    raise OSError(self.v380_bridge.error)
                if self.player.poll() is not None:
                    raise OSError("The camera video player stopped.")
                try:
                    setting, quality = self.settings_requests.get_nowait()
                except queue.Empty:
                    pass
                else:
                    try:
                        if quality != self.quality:
                            self._change_imou_quality(quality)
                            latency_guard = LiveLatencyGuard()
                            catch_up = LiveCatchUp()
                            last_progress_at = time.monotonic()
                        self.setting_completed.emit(setting, quality)
                    except OSError as ex:
                        self.setting_failed.emit(setting, str(ex))
                self._select_native_stream()
                current_options = self.movement_options()
                current_ptz = self.native_bridge.ptz_supported if self.native_bridge is not None else ptz_supported
                if current_ptz and (not ptz_supported or current_options != movement_options):
                    movement_options = current_options
                    self.ptz_available.emit()
                ptz_supported = current_ptz
                with self.light_lock:
                    light_mode = self.light_request
                    self.light_request = None
                if light_mode is not None:
                    if self.v380_bridge is not None:
                        mode = {ICAM365_LIGHT_ON: "on", ICAM365_LIGHT_AUTO: "auto"}.get(light_mode, "off")
                        if self.v380_bridge.set_light(mode):
                            self.light_changed.emit(light_mode)
                        else:
                            self.light_failed.emit()
                    elif self.native_bridge is not None:
                        if self.native_bridge.control(0x8014, struct.pack("<III", 0, 1 if light_mode == ICAM365_LIGHT_ON else 2, 0)):
                            pending_light = (light_mode, time.monotonic() + 8)
                        else:
                            self.light_failed.emit()
                    elif light_supported and icam365_light_request(self.camera, light_mode):
                        self.light_changed.emit(light_mode)
                    else:
                        self.light_failed.emit()
                with self.ptz_lock:
                    direction = self.ptz_request
                    self.ptz_request = None
                if direction is not None:
                    if self.v380_bridge is not None:
                        if self.v380_bridge.move_camera(direction):
                            v380_stop_at = time.monotonic() + v380.PTZ_PULSE_SECONDS
                            self.control_completed.emit(direction)
                        else:
                            self.control_failed.emit("Camera movement failed.")
                    elif self.imou_client is not None and self.camera.imou_device is not None:
                        try:
                            self.imou_client.move(self.camera.imou_device, direction, self.imou_collections)
                            self.control_completed.emit(direction)
                        except ImouError as ex:
                            self.control_failed.emit(str(ex))
                    elif self.native_bridge is not None:
                        if self.native_bridge.move_camera(direction):
                            pending_ptz = (direction, time.monotonic() + 8)
                        else:
                            self.control_failed.emit("Camera movement failed.")
                    elif ptz_supported and icam365_ptz_request(self.camera, direction):
                        self.control_completed.emit(direction)
                    else:
                        self.control_failed.emit("Camera movement failed.")
                if self.native_bridge is not None:
                    while not self.native_bridge.control_results.empty():
                        command, success = self.native_bridge.control_results.get_nowait()
                        if command == 0x8014 and pending_light is not None:
                            if success:
                                self.light_changed.emit(pending_light[0])
                            else:
                                self.light_failed.emit()
                            pending_light = None
                        elif command in (PTZ_COMMAND, PTZ_POSITION_COMMAND) and pending_ptz is not None:
                            if success:
                                self.control_completed.emit(pending_ptz[0])
                            else:
                                self.control_failed.emit("Camera movement failed.")
                            pending_ptz = None
                    if pending_light is not None and time.monotonic() > pending_light[1]:
                        self.light_failed.emit()
                        pending_light = None
                    if pending_ptz is not None and time.monotonic() > pending_ptz[1]:
                        self.control_failed.emit("Camera movement failed.")
                        pending_ptz = None
                if v380_stop_at is not None and time.monotonic() >= v380_stop_at:
                    self.v380_bridge.stop_movement()
                    v380_stop_at = None
                position_ready, position = mpv_request(self.socket_path, ["get_property", "time-pos"])
                buffer_ready, buffered = mpv_request(self.socket_path, ["get_property", "demuxer-cache-duration"])
                delay = latency_guard.observe(position if position_ready else None, time.monotonic())
                if position_ready and isinstance(position, (int, float)) and position != last_position:
                    last_position = position
                    last_progress_at = time.monotonic()
                    player_reloaded = False
                if delay is not None or time.monotonic() - last_progress_at > RTSP_STALL_SECONDS:
                    reason = LIVE_STALL_MESSAGE if delay is None else LIVE_DELAY_MESSAGE.format(delay=delay)
                    if player_reloaded or not self._reload_player(buffered if buffer_ready else None):
                        raise OSError(reason)
                    LOG.info("Reloaded the %s player on its live stream: %s", self.camera.name, reason)
                    player_reloaded = True
                    latency_guard = LiveLatencyGuard()
                    last_progress_at = time.monotonic()
                speed = catch_up.speed(buffered if buffer_ready else None, time.monotonic())
                if speed != playback_speed and mpv_request(self.socket_path, ["set_property", "speed", speed])[0]:
                    playback_speed = speed
                if self.relay is not None:
                    self.relay.update(self.display_enabled.is_set(), self._relay_input, time.monotonic())
                if self.camera.provider != V380_PROVIDER or self.camera.lens == v380.continuous_host_lens(self.camera.device_uid):
                    self._update_continuous(time.monotonic())
                    update_local_detector(self, self.camera, self._local_detection_source)
                elif self.camera.provider == V380_PROVIDER:
                    self._stop_continuous()
                    if self.local_detector is not None:
                        self.local_detector.close()
                        self.local_detector = None
                if self.recording_request != self.recording_path:
                    self._stop_recording()
                    if self.recording_request is not None:
                        try:
                            self.recording = self._ffmpeg(self.recording_request, False)
                            self.recording_path = self.recording_request
                        except OSError as ex:
                            LOG.info("RTSP recording could not start: %s", ex)
                            self.recording_request = None
                            self.recording_failed.emit("Unable to start the recording.")
                if self.recording is not None:
                    if self.recording.poll() is not None:
                        self._stop_recording()
                        self.recording_request = None
                    elif not self.recording_announced and self.recording_path is not None and self.recording_path.is_file() and self.recording_path.stat().st_size > 0:
                        self.recording_announced = True
                        self.recording_started.emit()
                if time.monotonic() - last_prune >= 60:
                    try:
                        prune_continuous_recordings(continuous_directory(), CONTINUOUS_RETENTION)
                    except OSError as ex:
                        LOG.info("Could not prune continuous RTSP recordings: %s", ex)
                    last_prune = time.monotonic()
                self.stop_requested.wait(0.25)
        except OSError as ex:
            if not self.stop_requested.is_set():
                LOG.info("RTSP camera stream stopped: %s", ex)
                self.failed.emit(str(ex))
        finally:
            self.imou_stream_url = ""
            self.imou_client = None
            self._stop_recording()
            self._stop_continuous()
            if self.relay is not None:
                self.relay.stop()
            if self.imou_tunnel is not None:
                self.imou_tunnel.close()
                self.imou_tunnel = None
            if self.local_detector is not None:
                self.local_detector.close()
                self.local_detector = None
            if self.v380_bridge is not None:
                v380.unregister_continuous_lens(self.camera.device_uid, self.camera.lens)
            close_bridge(self.camera.uid)


class CameraPreview(QWidget):
    stopped = pyqtSignal()
    replay_requested = pyqtSignal(object)
    camera_replay_requested = pyqtSignal(object)
    fullscreen_requested = pyqtSignal()
    solo_requested = pyqtSignal()

    def __init__(
        self, camera: AccountDevice | RtspCamera, continuous_enabled: bool = False,
        settings: QSettings | None = None,
        local_detection_enabled: bool = False,
        on_local_event: Callable[[DetectionEvent], None] | None = None,
        on_local_error: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("background-color: #171717;")
        self.camera = camera
        self.local_detection_enabled = local_detection_enabled
        self.on_local_event = on_local_event
        self.on_local_error = on_local_error
        self.continuous_enabled = continuous_enabled
        self.main_stream = True
        self.suspended_status: str | None = None
        self.settings = settings
        self.player: subprocess.Popen[bytes] | None = None
        self.mpv_directory: tempfile.TemporaryDirectory[str] | None = None
        self.worker: StreamWorker | RtspStreamWorker | None = None
        self.v380_bridge_held = False
        self.closing = False
        self.retry_enabled = True
        self.retry_seconds = 2
        self.live = False
        self.recording_path: Path | None = None
        self.zoom_level = 0
        self.video_pan = (0.0, 0.0)
        self.sound_enabled = rtsp_sound_enabled(settings, camera) if isinstance(camera, RtspCamera) else False
        self.control_pending = False
        self.rtsp_ptz_available = False
        self.setting_pending = False
        self.light_on: bool | None = None
        self.retry_timer = QTimer(self)
        self.retry_timer.setSingleShot(True)
        self.retry_timer.timeout.connect(self.start)
        self.overlay_timer = QTimer(self)
        self.overlay_timer.setSingleShot(True)
        self.overlay_timer.timeout.connect(lambda: self.overlay.hide_unless_in_use(self.overlay_timer))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.video = VideoWidget()
        self.video.camera_uid = camera.uid
        self.video.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.video.setStyleSheet("background-color: #171717;")
        self.video.clicked.connect(self.toggle_overlay)
        self.video.double_clicked.connect(lambda x, y: self.fullscreen_requested.emit())
        self.video.wheel_zoomed.connect(self.change_zoom)
        self.video.drag_moved.connect(self.pan_zoomed_video)
        self.video.is_zoomed = lambda: self.zoom_level > 0
        self.video.dragged.connect(self.move_by_drag)
        self.frame = AspectVideoFrame(self.video)
        self.video_stack = QStackedWidget()
        self.video_stack.addWidget(self.frame)
        layout.addWidget(self.video_stack, 1)
        self.status_overlay = VideoStatusOverlay(self.video)
        self.corner_overlay = CornerButtonOverlay(self.video)
        self.corner_overlay.button.clicked.connect(self.solo_requested.emit)
        self.video.pointer_moved.connect(self.corner_overlay.reveal)
        self.overlay = ControlsOverlay(self.video)
        self.overlay.setObjectName("cameraControls")
        self.overlay.setStyleSheet(CAMERA_CONTROLS_STYLE)
        overlay_layout = QVBoxLayout(self.overlay)
        overlay_layout.setContentsMargins(24, 10, 24, 10)
        controls = QHBoxLayout()
        overlay_layout.addLayout(controls)
        controls.setSpacing(12)
        controls.addStretch(1)
        self.replay_button = QPushButton()
        set_button_icon(self.replay_button, "replay", "Play back recordings")
        if vendor_connection_available(camera):
            set_replay_menu(self.replay_button, lambda: self.camera_replay_requested.emit(self.camera),
                            lambda: self.replay_requested.emit(self.camera))
        else:
            self.replay_button.clicked.connect(lambda: self.replay_requested.emit(self.camera))
        controls.addWidget(self.replay_button)
        self.snapshot_button = QPushButton()
        self.record_button = QPushButton()
        self.zoom_out_button = QPushButton()
        self.zoom_in_button = QPushButton()
        for button, icon_name, label, handler in (
            (self.snapshot_button, "photo", "Save picture", self.take_snapshot),
            (self.record_button, "record", "Record video", self.toggle_recording),
        ):
            set_button_icon(button, icon_name, label)
            button.setEnabled(False)
            button.clicked.connect(handler)
            controls.addWidget(button)
        self.sound_button = QPushButton()
        set_button_icon(self.sound_button, "sound", "Listen to camera")
        self.sound_button.setEnabled(False)
        self.sound_button.clicked.connect(self.toggle_sound)
        self.sound_button.setVisible(not isinstance(camera, RtspCamera))
        controls.addWidget(self.sound_button)
        self.rtsp_light_button: QPushButton | None = None
        self.rtsp_light_mode: str | None = None
        self.light_action: QAction | None = None
        if isinstance(camera, RtspCamera):
            self.rtsp_light_button = QPushButton()
            set_icam365_light_icon(self.rtsp_light_button, None)
            self.rtsp_light_button.clicked.connect(self.toggle_rtsp_light)
            self.rtsp_light_button.hide()
            controls.addWidget(self.rtsp_light_button)
        for button, icon_name, label, handler in (
            (self.zoom_out_button, "zoom_out", "Zoom out", lambda: self.change_zoom(-1)),
            (self.zoom_in_button, "zoom_in", "Zoom in", lambda: self.change_zoom(1)),
        ):
            set_button_icon(button, icon_name, label)
            button.setEnabled(False)
            button.clicked.connect(handler)
            controls.addWidget(button)
        self.ptz_button = QPushButton()
        set_button_icon(
            self.ptz_button, "ptz", "Tilt controls" if isinstance(camera, RtspCamera) else "Pan and tilt controls"
        )
        self.ptz_button.setEnabled(False)
        self.ptz_button.clicked.connect(self.toggle_ptz_panel)
        self.ptz_panel = MovementControls(self.overlay)
        self.ptz_panel.set_tilt_only(isinstance(camera, RtspCamera))
        self.ptz_panel.set_position_tools_available(not isinstance(camera, RtspCamera))
        self.ptz_panel.set_patrol(patrol_enabled(settings, camera.uid))
        self.ptz_panel.command_requested.connect(self.move_camera)
        self.ptz_panel.patrol_requested.connect(self.set_patrol)
        self.ptz_panel.guard_requested.connect(lambda command: self._queue_setting(SETTING_GUARD, command))
        self.ptz_panel.hide()
        overlay_layout.addWidget(self.ptz_panel)
        if not isinstance(camera, RtspCamera):
            self.light_button = QPushButton()
            self.light_button.hide()
            controls.insertWidget(controls.indexOf(self.zoom_out_button), self.light_button)
            self.light_action = QAction("Turn white light on", self)
            self.light_action.setVisible(False)
            self.light_action.triggered.connect(self.toggle_light)
            self.light_action.changed.connect(self._update_light_action)
            self.light_button.clicked.connect(self.light_action.trigger)
        if isinstance(camera, RtspCamera):
            self.ptz_button.hide()
        controls.addWidget(self.ptz_button)
        controls.addStretch(1)
        self.video.set_controls_overlay(self.overlay)
        for button in self.overlay.findChildren(QPushButton):
            button.clicked.connect(self.show_overlay)
        self.overlay.hide()

    def show_status(self, message: str, persistent: bool = False) -> None:
        if message == "Live video":
            self.status_overlay.timer.stop()
            self.status_overlay.hide()
        else:
            self.status_overlay.display(message, persistent)

    def show_overlay(self) -> None:
        if not self.isVisible():
            return
        self.video.place_overlay()
        self.overlay.show()
        self.video.raise_interaction_layer()
        self.overlay_timer.start(OVERLAY_TIMEOUT_MS)

    def hide_overlay(self) -> None:
        self.overlay.hide()

    def toggle_overlay(self) -> None:
        if self.overlay.isVisible():
            self.overlay_timer.stop()
            self.hide_overlay()
        else:
            self.show_overlay()

    def toggle_ptz_panel(self) -> None:
        self.ptz_panel.setVisible(not self.ptz_panel.isVisible())
        self.video.place_overlay()
        self.show_overlay()

    def set_movement_enabled(self, enabled: bool) -> None:
        self.ptz_button.setEnabled(enabled)
        self.ptz_panel.correction_button.setEnabled(enabled)
        for button in self.ptz_panel.buttons:
            button.setEnabled(enabled)

    def start(self) -> None:
        if self.closing or self.suspended_status is not None or self.worker is not None:
            return
        self.retry_enabled = True
        if (isinstance(self.camera, RtspCamera) and self.camera.imou_device is not None
                and self.camera.imou_device.privacy):
            self._on_failed(IMOU_PRIVACY_MESSAGE)
            return
        if isinstance(self.camera, RtspCamera):
            self.sound_enabled = rtsp_sound_enabled(self.settings, self.camera)
            self.sound_button.hide()
            set_button_icon(
                self.sound_button, "sound_on" if self.sound_enabled else "sound",
                "Mute camera" if self.sound_enabled else "Listen to camera",
            )
            self.rtsp_ptz_available = False
            self.ptz_button.hide()
            self.ptz_panel.hide()
        if self.rtsp_light_button is not None:
            self.rtsp_light_button.hide()
            self.rtsp_light_mode = None
            set_icam365_light_icon(self.rtsp_light_button, None)
        self.show_status("Connecting...", True)
        try:
            self.mpv_directory = tempfile.TemporaryDirectory(prefix="okam-linux-mpv-")
        except OSError:
            self.show_status("Player unavailable", True)
            self._retry()
            return
        socket_path = Path(self.mpv_directory.name) / "control.sock"
        rtsp_camera = self.camera if isinstance(self.camera, RtspCamera) else None
        playlist_fd = None
        try:
            if rtsp_camera is not None and rtsp_camera.provider == IMOU_PROVIDER:
                playlist_fd = imou_mpv_playlist(rtsp_camera)
            if rtsp_camera is not None and rtsp_camera.provider == V380_PROVIDER:
                v380_bridge(rtsp_camera, self.main_stream)
                self.v380_bridge_held = True
            command = (
                mpv_rtsp_command(socket_path, int(self.video.winId()), True, rtsp_camera, self.sound_enabled, playlist_fd)
                if rtsp_camera else mpv_stream_command(socket_path, int(self.video.winId()), True)
            )
            self.player = subprocess.Popen(
                command, stdin=subprocess.DEVNULL if rtsp_camera else subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, bufsize=0,
                pass_fds=(playlist_fd,) if playlist_fd is not None else (),
            )
        except OSError as ex:
            if rtsp_camera is not None:
                close_bridge(rtsp_camera.uid)
            message = str(ex) if isinstance(ex, CameraCredentialError) else "Player unavailable"
            self.show_status(message)
            self._cleanup_player()
            self._retry()
            return
        finally:
            if playlist_fd is not None:
                os.close(playlist_fd)
        if rtsp_camera:
            self.worker = RtspStreamWorker(rtsp_camera, self.player, socket_path, "HD" if self.main_stream else "SD")
            self.worker.set_display(self.isVisible())
        else:
            assert self.player.stdin is not None
            try:
                continuous = ContinuousRecorder(continuous_directory(), continuous_prefix(self.camera))
            except OSError:
                continuous = None
                self.show_status("Unable to create the recording folder")
            self.worker = StreamWorker(
                self.camera, stored_camera_password(self.camera.uid) or "", self.player.stdin, continuous,
            )
            self.worker.set_display(self.isVisible())
            self.worker.set_main_stream(self.main_stream)
            self.worker.set_patrol(self.ptz_panel.patrol_active)
            link_patrol_night_vision(self.settings, self.camera.uid, self.worker)
            link_camera_clock(self.settings, self.worker)
        self.worker.set_continuous(self.continuous_enabled)
        self.worker.local_detection_enabled = self.local_detection_enabled
        self.worker.local_motion_area = local_motion_area(self.settings, self.camera.uid)
        self.worker.local_event_callback = self.on_local_event
        if self.on_local_error is not None:
            self.worker.local_error_callback = self.on_local_error
        self.worker.status_changed.connect(self._on_status)
        self.worker.failed.connect(self._on_failed)
        self.worker.recording_started.connect(self._on_recording_started)
        self.worker.recording_saved.connect(self._on_recording_saved)
        self.worker.recording_failed.connect(self._on_recording_failed)
        if isinstance(self.worker, RtspStreamWorker):
            self.worker.continuous_failed.connect(self._on_continuous_failed)
            self.worker.audio_available.connect(self._on_rtsp_audio_available)
            self.worker.light_available.connect(self._on_rtsp_light_available)
            self.worker.light_changed.connect(self._on_rtsp_light_changed)
            self.worker.light_failed.connect(self._on_rtsp_light_failed)
            self.worker.ptz_available.connect(self._on_rtsp_ptz_available)
            self.worker.control_completed.connect(self._on_control_finished)
            self.worker.control_failed.connect(self._on_control_failed)
        if isinstance(self.worker, StreamWorker):
            self.worker.sound_changed.connect(self._on_sound_changed)
            self.worker.sound_failed.connect(self._on_sound_failed)
            self.worker.control_completed.connect(self._on_control_finished)
            self.worker.control_failed.connect(self._on_control_failed)
            self.worker.guard_found.connect(self.ptz_panel.set_guard)
        self.worker.capabilities_found.connect(self._on_capabilities)
        self.worker.setting_completed.connect(self._on_setting_completed)
        self.worker.setting_failed.connect(self._on_setting_failed)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()

    def _on_status(self, message: str) -> None:
        if message == "Live video":
            socket_path = Path(self.mpv_directory.name) / "control.sock" if self.mpv_directory is not None else None
            self.video.await_reconnected_frame(socket_path)
            self.retry_seconds = 2
            self.live = True
            self.snapshot_button.setEnabled(True)
            self.record_button.setEnabled(True)
            self.zoom_in_button.setEnabled(True)
            if self.sound_button is not None and not isinstance(self.worker, RtspStreamWorker):
                self.sound_button.setEnabled(True)
            self.set_movement_enabled(not isinstance(self.worker, RtspStreamWorker) or self.rtsp_ptz_available)
        self.show_status(message)

    def _on_failed(self, message: str) -> None:
        self.control_pending = False
        self.setting_pending = False
        self.show_status(message, True)
        self.retry_enabled = message not in (
            "The camera rejected the available credentials.", IMOU_PRIVACY_MESSAGE,
            IMOU_SECRET_MISSING_MESSAGE, IMOU_TRAFFIC_MESSAGE,
        )
        if self.retry_enabled and self.live and not self.closing:
            socket_path = Path(self.mpv_directory.name) / "control.sock" if self.mpv_directory is not None else None
            self.video.retain_player_frame(socket_path)
        elif not self.retry_enabled:
            self.video.clear_retained_frame()
        if not self.retry_enabled:
            self.retry_timer.stop()

    def _on_finished(self) -> None:
        self.live = False
        self.recording_path = None
        self.zoom_level = 0
        self.video_pan = (0.0, 0.0)
        self.sound_enabled = False
        self.control_pending = False
        self.rtsp_ptz_available = False
        self.set_movement_enabled(False)
        self.ptz_panel.hide()
        for button in (self.snapshot_button, self.record_button, self.zoom_out_button, self.zoom_in_button,
                       self.sound_button, self.ptz_button, self.rtsp_light_button):
            if button is not None:
                button.setEnabled(False)
        set_button_icon(self.record_button, "record", "Record video", 30)
        self.worker = None
        self._cleanup_player()
        if self.closing:
            self.stopped.emit()
        elif self.suspended_status is not None:
            self.show_status(self.suspended_status, True)
        elif self.retry_enabled:
            self._retry()

    def _mpv_command(self, command: list[object]) -> bool:
        socket_path = Path(self.mpv_directory.name) / "control.sock" if self.mpv_directory is not None else None
        return mpv_request(socket_path, command)[0]

    def take_snapshot(self) -> None:
        if not self.live:
            return
        try:
            path = media_directory() / f"{safe_camera_name(self.camera.name)}_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
        except OSError:
            self._on_failed("Unable to create the picture folder.")
            return
        if not self._mpv_command(["screenshot-to-file", str(path), "video"]):
            self._on_failed("Unable to save a picture.")

    def toggle_recording(self) -> None:
        if not self.live or self.worker is None:
            return
        if self.recording_path is None:
            try:
                self.recording_path = media_directory() / f"{safe_camera_name(self.camera.name)}_{datetime.now():%Y%m%d_%H%M%S_%f}.mkv"
            except OSError:
                self._on_failed("Unable to create the recording folder.")
                return
            self.worker.set_recording(self.recording_path)
            set_button_icon(self.record_button, "recording", "Stop recording", 30)
        else:
            self.worker.set_recording(None)
            self.recording_path = None
            set_button_icon(self.record_button, "record", "Record video", 30)

    def _on_recording_started(self) -> None:
        self.show_status("Recording video")

    def _on_recording_saved(self, path: str) -> None:
        self.show_status("Live video")

    def _on_recording_failed(self, message: str) -> None:
        self.recording_path = None
        set_button_icon(self.record_button, "record", "Record video", 30)
        self.show_status(message)

    def _on_continuous_failed(self, message: str) -> None:
        self.show_status(message)

    def _on_rtsp_light_available(self) -> None:
        if self.rtsp_light_button is not None and self.live:
            self.rtsp_light_button.setEnabled(True)
            self.rtsp_light_button.show()
            self.video.place_overlay()

    def set_rtsp_light(self, mode: str) -> None:
        if isinstance(self.worker, RtspStreamWorker) and self.live:
            if self.rtsp_light_button is not None:
                self.rtsp_light_button.setEnabled(False)
            self.worker.set_light(mode)

    def toggle_rtsp_light(self) -> None:
        self.set_rtsp_light(ICAM365_LIGHT_AUTO if self.rtsp_light_mode == ICAM365_LIGHT_ON else ICAM365_LIGHT_ON)

    def _on_rtsp_light_changed(self, mode: str) -> None:
        self.rtsp_light_mode = mode
        if self.rtsp_light_button is not None:
            set_icam365_light_icon(self.rtsp_light_button, mode)
            self.rtsp_light_button.setEnabled(self.live)

    def _on_rtsp_light_failed(self) -> None:
        if self.rtsp_light_button is not None:
            self.rtsp_light_button.setEnabled(self.live)
        self.show_status("Unable to change white light mode")

    def _on_rtsp_ptz_available(self) -> None:
        if self.live and isinstance(self.worker, RtspStreamWorker):
            self.rtsp_ptz_available = True
            self.ptz_panel.set_capabilities(*self.worker.movement_options())
            self.set_movement_enabled(not self.control_pending)
            set_button_icon(self.ptz_button, "ptz", "Pan and tilt controls" if self.worker.movement_options()[0] else "Tilt controls")
            self.ptz_button.show()
            self.video.place_overlay()

    def set_continuous(self, enabled: bool) -> None:
        self.continuous_enabled = enabled
        if self.worker is not None:
            self.worker.set_continuous(enabled)

    def change_zoom(self, step: int, x: int | None = None, y: int | None = None) -> None:
        if not self.live:
            return
        level = min(MAX_ZOOM_LEVEL, max(0, self.zoom_level + step))
        if level == self.zoom_level or not self._mpv_command(["set_property", "video-zoom", level / 2]):
            return
        if x is not None and y is not None:
            self.video_pan = zoomed_video_pan(
                self.video_pan, self.zoom_level, level, x, y, self.video.width(), self.video.height()
            )
        self.zoom_level = level
        self.apply_video_pan()
        self.zoom_out_button.setEnabled(level > 0)
        self.zoom_in_button.setEnabled(level < MAX_ZOOM_LEVEL)

    def pan_zoomed_video(self, dx: int, dy: int) -> None:
        if not self.live or self.zoom_level == 0:
            return
        self.video_pan = dragged_video_pan(
            self.video_pan, self.zoom_level, dx, dy, self.video.width(), self.video.height()
        )
        self.apply_video_pan()

    def apply_video_pan(self) -> None:
        self.video_pan = apply_mpv_video_pan(self._mpv_command, self.video_pan, self.zoom_level)

    def toggle_sound(self) -> None:
        if isinstance(self.worker, RtspStreamWorker):
            if set_mpv_sound(self._mpv_command, not self.sound_enabled):
                self._on_sound_changed(not self.sound_enabled)
            else:
                self._on_sound_failed("Unable to change camera sound")
            return
        if isinstance(self.worker, StreamWorker) and self.sound_button is not None:
            self.sound_button.setEnabled(False)
            self.worker.set_sound(not self.sound_enabled)

    def _on_rtsp_audio_available(self) -> None:
        if self.live and isinstance(self.worker, RtspStreamWorker):
            self.sound_button.setEnabled(True)
            self.sound_button.show()
            self.video.place_overlay()

    def _on_sound_changed(self, enabled: bool) -> None:
        self.sound_enabled = enabled
        if isinstance(self.camera, RtspCamera) and self.settings is not None:
            self.settings.setValue(f"{RTSP_SOUND_SETTING}/{self.camera.uid}", enabled)
            self.settings.sync()
        if self.sound_button is not None:
            set_button_icon(self.sound_button, "sound_on" if enabled else "sound",
                            "Mute camera" if enabled else "Listen to camera", 30)
            self.sound_button.setEnabled(self.live)

    def _on_sound_failed(self, message: str) -> None:
        if self.sound_button is not None:
            self.sound_button.setEnabled(self.live)
        self.show_status(message)

    def move_camera(self, direction: str) -> None:
        if not self.live or self.control_pending:
            return
        if isinstance(self.worker, RtspStreamWorker):
            queued = self.rtsp_ptz_available and self.worker.set_ptz(direction)
        elif isinstance(self.worker, StreamWorker):
            queued = self.worker.queue_control((direction,))
        else:
            queued = False
        if queued:
            self.control_pending = True
            self.set_movement_enabled(False)

    def set_patrol(self, enabled: bool) -> None:
        apply_patrol(self.settings, self.camera.uid, self.ptz_panel, self.worker, enabled)

    def move_by_drag(self, dx: int, dy: int) -> None:
        if self.zoom_level > 0 or not self.live or not isinstance(self.worker, RtspStreamWorker):
            return
        if self.worker.movement_options()[0] and abs(dx) >= max(abs(dy), DRAG_PIXELS_PER_STEP // 2):
            self.move_camera("Left" if dx > 0 else "Right")
        elif abs(dy) >= max(abs(dx), DRAG_PIXELS_PER_STEP // 2):
            self.move_camera("Up" if dy > 0 else "Down")

    def _on_control_finished(self, command: str) -> None:
        self.control_pending = False
        self.set_movement_enabled(self.live and (
            not isinstance(self.worker, RtspStreamWorker) or self.rtsp_ptz_available
        ))

    def _on_control_failed(self, message: str) -> None:
        self._on_control_finished("")
        self.show_status(message)

    def _on_capabilities(self, _qualities: list[str], light_on: bool | None) -> None:
        self.light_on = light_on
        if self.light_action is not None:
            self.light_action.setVisible(light_on is not None)
            self._update_light_action()
        self.video.place_overlay()

    def _update_light_action(self) -> None:
        if self.light_action is not None:
            label = "Turn white light off" if self.light_on else "Turn white light on"
            if self.light_action.text() != label:
                self.light_action.setText(label)
            set_button_icon(self.light_button, "light_on" if self.light_on else "light",
                            "Turn white light off" if self.light_on else "Turn white light on")
            self.light_button.setVisible(self.light_action.isVisible())
            self.light_button.setEnabled(self.light_action.isEnabled())

    def _queue_setting(self, name: str, value: object) -> None:
        if not self.live or self.worker is None or self.setting_pending:
            return
        if self.worker.queue_setting(name, value):
            self.setting_pending = True
            if self.light_action is not None:
                self.light_action.setEnabled(False)

    def toggle_light(self) -> None:
        if self.light_on is not None:
            self._queue_setting(SETTING_LIGHT, not self.light_on)

    def _on_setting_completed(self, name: str, value: object) -> None:
        self.setting_pending = False
        if self.light_action is not None:
            self.light_action.setEnabled(True)
        if name == SETTING_LIGHT:
            self.light_on = bool(value)
            self._update_light_action()
        elif name == SETTING_GUARD:
            self.ptz_panel.set_guard(True, value)

    def _on_setting_failed(self, _name: str, message: str) -> None:
        self.setting_pending = False
        if self.light_action is not None:
            self.light_action.setEnabled(True)
        self.show_status(message)

    def _retry(self) -> None:
        if self.closing:
            return
        self.retry_timer.start(self.retry_seconds * 1000)
        self.retry_seconds = min(60, self.retry_seconds * 2)

    def _cleanup_player(self) -> None:
        stop_mpv_player(self.player)
        self.player = None
        if self.mpv_directory is not None:
            self.mpv_directory.cleanup()
            self.mpv_directory = None
        if getattr(self, "v380_bridge_held", False):
            self.v380_bridge_held = False
            v380.release_bridge(self.camera.device_uid)

    def set_display(self, enabled: bool) -> None:
        if not enabled:
            self.overlay_timer.stop()
            self.hide_overlay()
            self.status_overlay.hide()
        if isinstance(self.worker, (StreamWorker, RtspStreamWorker)):
            self.worker.set_display(enabled)

    def set_local_detection(self, enabled: bool) -> None:
        self.local_detection_enabled = enabled
        if self.worker is not None:
            self.worker.local_detection_enabled = enabled

    def set_main_stream(self, enabled: bool) -> None:
        self.main_stream = enabled
        if self.worker is not None:
            self.worker.set_main_stream(enabled)

    def set_suspended(self, status: str | None) -> None:
        self.suspended_status = status
        if status is None:
            self.start()
            return
        self.retry_timer.stop()
        self.video.clear_retained_frame()
        self.show_status(status, True)
        if self.worker is not None:
            self.worker.stop()

    def stop(self) -> None:
        self.closing = True
        self.video.clear_retained_frame()
        self.retry_timer.stop()
        self.overlay_timer.stop()
        self.hide_overlay()
        self.status_overlay.timer.stop()
        self.status_overlay.hide()
        if self.worker is not None:
            self.worker.stop()
        else:
            self._cleanup_player()
            self.stopped.emit()


class CameraReplayWorker(QThread):
    catalog_ready = pyqtSignal(list)
    playback_ready = pyqtSignal(str, str, float)
    saved = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, camera: RtspCamera) -> None:
        super().__init__()
        self.camera = camera
        self.requests: queue.Queue[tuple[str, object]] = queue.Queue()
        self.downloads: queue.Queue[tuple[ImouRecording | NativeRecording, Path]] = queue.Queue()
        self.saving = threading.Event()
        self.stopped = threading.Event()
        self.tunnel: ImouReplayTunnel | LocalRtspTunnel | PlaybackStream | None = None
        self.playback_generation = 0

    def list_range(self, start: datetime, end: datetime) -> None:
        self.requests.put(("list", (start, end)))

    def open_recording(self, recording: ImouRecording | NativeRecording, offset: float = 0) -> None:
        self.playback_generation += 1
        self.requests.put(("open", (recording, offset, self.playback_generation)))

    def save_recording(self, recording: ImouRecording | NativeRecording, target: Path) -> bool:
        if self.saving.is_set() or self.stopped.is_set():
            return False
        self.saving.set()
        self.downloads.put((recording, target))
        return True

    def stop(self) -> None:
        self.stopped.set()

    def _connect(self) -> None:
        raise NotImplementedError

    def _disconnect(self) -> None:
        raise NotImplementedError

    def _recordings(self, start: datetime, end: datetime) -> list[ImouRecording | NativeRecording]:
        raise NotImplementedError

    def _open_at(self, recording: ImouRecording | NativeRecording, offset: float) -> ImouReplayTunnel | LocalRtspTunnel | PlaybackStream:
        raise NotImplementedError

    def _save_download(self, recording: ImouRecording | NativeRecording, target: Path) -> None:
        raise NotImplementedError

    def run(self) -> None:
        downloader = None
        try:
            self._connect()
            downloader = threading.Thread(target=self._download, daemon=True)
            downloader.start()
            while not self.stopped.is_set():
                try:
                    command, value = self.requests.get(timeout=0.25)
                except queue.Empty:
                    continue
                try:
                    if command == "list":
                        self.catalog_ready.emit(self._recordings(*value))
                    elif command == "open":
                        recording, offset, generation = value
                        if generation != self.playback_generation:
                            continue
                        if self.tunnel is not None:
                            self.tunnel.close()
                            self.tunnel = None
                        if self.stopped.is_set():
                            break
                        duration = (recording.end - recording.start).total_seconds()
                        offset = min(max(0, math.floor(offset)), max(0, duration - 1))
                        tunnel = self._open_at(recording, offset)
                        if self.stopped.is_set():
                            tunnel.close()
                            break
                        if generation != self.playback_generation:
                            tunnel.close()
                            continue
                        self.tunnel = tunnel
                        if not self.stopped.is_set():
                            self.playback_ready.emit(recording.key, self.tunnel.url, offset)
                except OSError as ex:
                    if not self.stopped.is_set():
                        self.failed.emit(str(ex))
        except OSError as ex:
            if not self.stopped.is_set():
                self.failed.emit(str(ex))
        finally:
            self.stopped.set()
            if self.tunnel is not None:
                self.tunnel.close()
                self.tunnel = None
            if downloader is not None:
                downloader.join()
            self._disconnect()

    def _download(self) -> None:
        while not self.stopped.is_set():
            try:
                request = self.downloads.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                self._save_download(*request)
            except OSError as ex:
                if not self.stopped.is_set():
                    self.failed.emit(str(ex))
            finally:
                self.saving.clear()


class ImouReplayWorker(CameraReplayWorker):
    def __init__(self, camera: RtspCamera) -> None:
        super().__init__(camera)
        self.client: ImouClient | None = None
        self.download_client: ImouClient | None = None

    def _connect(self) -> None:
        account = self.camera.imou_account
        if account is None or self.camera.imou_device is None:
            raise ImouError("The Imou playback account configuration is invalid.")
        self.client = ImouClient(account, stored_secret(IMOU_ACCOUNT_PROVIDER, account.app_id) or "")

    def _disconnect(self) -> None:
        self.client = None
        self.download_client = None

    def _recordings(self, start: datetime, end: datetime) -> list[ImouRecording]:
        return self.client.recordings(self.camera.imou_device, start, end)

    def _open_at(self, recording: ImouRecording, offset: float) -> ImouReplayTunnel | LocalRtspTunnel:
        return self._open_tunnel(replace(recording, start=recording.start + timedelta(seconds=offset)))

    def _save_download(self, recording: ImouRecording, target: Path) -> None:
        if self.download_client is None:
            account = self.camera.imou_account
            self.download_client = ImouClient(account, stored_secret(IMOU_ACCOUNT_PROVIDER, account.app_id) or "")
        self._save(recording, target, client=self.download_client)

    def _open_tunnel(self, recording: ImouRecording, client: ImouClient | None = None) -> ImouReplayTunnel | LocalRtspTunnel:
        if self.camera.imou_device.privacy:
            raise ImouError(IMOU_PRIVACY_MESSAGE)
        connection = self.camera.local_connection
        if connection is not None:
            if not stored_secret(IMOU_PROVIDER, self.camera.uid):
                raise CameraCredentialError("The Imou camera password is unavailable in the desktop keyring.")
            return LocalRtspTunnel(connection.recording(recording.start, recording.end), delivery_speed=LOCAL_REPLAY_MAX_SPEED)
        url = (client or self.client).replay_url(self.camera.imou_device, recording)
        return ImouReplayTunnel(url, recording.start, recording.end, self.camera.imou_device.channel_id)

    def _save(self, recording: ImouRecording, target: Path, client: ImouClient | None = None) -> None:
        if self.stopped.is_set():
            return
        tunnel = self._open_tunnel(recording, client)
        process = None
        temporary = None
        playlist_fd = None
        try:
            if self.stopped.is_set():
                return
            descriptor, filename = tempfile.mkstemp(prefix=CAMERA_DOWNLOAD_PREFIX, suffix=MATROSKA_SUFFIX,
                                                   dir=target.parent)
            os.close(descriptor)
            temporary = Path(filename)
            duration = math.ceil((recording.end - recording.start).total_seconds())
            if self.camera.local_connection is not None:
                playlist_fd = private_ffmpeg_playlist(authenticated_imou_url(
                    self.camera, tunnel.url, self.camera.local_connection.username,
                ), "tcp", low_latency=True)
                source = ["-f", "concat", "-safe", "0", "-protocol_whitelist", "file,pipe,rtsp,tcp,udp,rtp",
                          "-i", f"/proc/self/fd/{playlist_fd}", "-t", str(duration)]
            else:
                source = ["-analyzeduration", "1000000", "-probesize", "1048576", "-fpsprobesize", "0",
                          "-f", "dhav", "-i", tunnel.url]
            process = subprocess.Popen([
                "ffmpeg", "-nostats", "-loglevel", "error", *source,
                "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
                "-f", "matroska", "-y", str(temporary),
            ], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                pass_fds=(playlist_fd,) if playlist_fd is not None else ())
            deadline = time.monotonic() + duration + 60
            while process.poll() is None and not self.stopped.is_set():
                if time.monotonic() >= deadline or tunnel.error:
                    break
                self.stopped.wait(0.1)
            succeeded = (process.poll() == 0 and not tunnel.error and temporary.is_file()
                         and temporary.stat().st_size > 0)
            if succeeded and not self.stopped.is_set():
                temporary.replace(target)
                self.saved.emit(str(target))
            elif not self.stopped.is_set():
                raise ImouError("Unable to save the camera recording.")
        finally:
            if playlist_fd is not None:
                os.close(playlist_fd)
            if process is not None and process.poll() is None:
                RtspStreamWorker._finish(process)
            tunnel.close()
            if temporary is not None:
                temporary.unlink(missing_ok=True)


class Icam365ReplayWorker(CameraReplayWorker):
    def __init__(self, camera: RtspCamera) -> None:
        super().__init__(camera)
        self.replay: NativeReplay | None = None

    def _connect(self) -> None:
        self.replay = NativeReplay(self.camera.uid)

    def _disconnect(self) -> None:
        if self.replay is not None:
            self.replay.close()
            self.replay = None

    def _recordings(self, start: datetime, end: datetime) -> list[NativeRecording]:
        return self.replay.recordings(start, end)

    def _open_at(self, recording: NativeRecording, offset: float) -> PlaybackStream:
        return self.replay.play(recording.start + timedelta(seconds=offset))

    def _save_download(self, recording: NativeRecording, target: Path) -> None:
        if self.stopped.is_set():
            return
        replay = NativeReplay(self.camera.uid)
        stream = None
        temporary = None
        try:
            descriptor, filename = tempfile.mkstemp(prefix=CAMERA_DOWNLOAD_PREFIX, suffix=MATROSKA_SUFFIX,
                                                   dir=target.parent)
            os.close(descriptor)
            temporary = Path(filename)
            stream = replay.play(recording.start, temporary, recording.end, SAVE_SPEED)
            deadline = time.monotonic() + recording.duration + CAMERA_SAVE_MARGIN_SECONDS
            while not stream.done.wait(0.25):
                if self.stopped.is_set() or time.monotonic() >= deadline:
                    break
            succeeded = (stream.done.is_set() and stream.returncode == 0 and stream.error is None
                         and temporary.stat().st_size > 0)
            if succeeded and not self.stopped.is_set():
                temporary.replace(target)
                self.saved.emit(str(target))
            elif not self.stopped.is_set():
                raise OSError(stream.error or "Unable to save the camera recording.")
        finally:
            if stream is not None:
                stream.close()
            replay.close()
            if temporary is not None:
                temporary.unlink(missing_ok=True)


class ReplayIdleWatch(QObject):
    def __init__(self, root: QWidget, timeout_ms: int, expired: Callable[[], None],
                 busy: Callable[[], bool] = lambda: False) -> None:
        super().__init__(root)
        self.root = root
        self.expired = expired
        self.busy = busy
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(timeout_ms)
        self.timer.timeout.connect(self.expire)
        QApplication.instance().installEventFilter(self)
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()
        QApplication.instance().removeEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in REPLAY_ACTIVITY_EVENTS and isinstance(watched, QWidget) and self.covers(watched):
            self.timer.start()
        return False

    def covers(self, widget: QWidget | None) -> bool:
        while widget is not None:
            if widget is self.root:
                return True
            widget = widget.parentWidget()
        return False

    def expire(self) -> None:
        if self.busy():
            self.timer.start()
            return
        self.stop()
        self.expired()


class LocalReplayPane(QWidget):
    live_requested = pyqtSignal()
    fullscreen_requested = pyqtSignal()
    stopped = pyqtSignal()

    def __init__(
        self, camera: AccountDevice | RtspCamera, parent: QWidget,
        worker: StreamWorker | RtspStreamWorker | None = None,
        initial_detection: DetectionEvent | None = None,
        camera_recordings: bool = False,
        live_return_ms: int = 0,
    ) -> None:
        super().__init__(parent)
        self.camera = camera
        self.worker = worker
        self.camera_recordings = camera_recordings
        imou_recordings = camera_recordings and isinstance(camera, RtspCamera) and camera.provider == IMOU_ACCOUNT_PROVIDER
        self.local_camera_recordings = (camera_recordings and isinstance(camera, RtspCamera)
                                        and camera.local_connection is not None)
        self.native_camera_recordings = camera_recordings and not imou_recordings
        self.playback_speeds = tuple(PLAYBACK_SPEED_PARAMETERS) if self.native_camera_recordings else tuple(
            speed for speed in REPLAY_SPEEDS if not self.local_camera_recordings or speed <= LOCAL_REPLAY_MAX_SPEED
        )
        self.remote_worker: CameraReplayWorker | None = None
        self.paused_moment: datetime | None = None
        self.remote_recordings: dict[Path, ImouRecording] = {}
        self.remote_days: set[datetime] = set()
        self.closing = False
        self.player: subprocess.Popen[bytes] | None = None
        self.mpv_directory: tempfile.TemporaryDirectory[str] | None = None
        self.socket_path: Path | None = None
        self.recordings: list[Path] = []
        self.detected_events: dict[Path, DetectionEvent] = {}
        self.initial_detection = initial_detection
        self.earlier_day: datetime | None = None
        self.period_start = datetime.now() - PLAYBACK_PERIOD
        self.current_path: Path | None = None
        self.segment_durations: dict[Path, int] = {}
        self.pending_seek: float | None = None
        self.remote_offset = 0.0
        self.rewind_after_load = False
        self.zoom_level = 0
        self.video_pan = (0.0, 0.0)
        self.speed_index = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.video = VideoWidget()
        self.video.camera_uid = camera.uid
        self.video.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.video.setStyleSheet("background-color: #171717;")
        self.video.clicked.connect(self.toggle_overlay)
        self.video.double_clicked.connect(lambda x, y: self.fullscreen_requested.emit())
        self.video.wheel_zoomed.connect(self.change_zoom)
        self.video.drag_moved.connect(self.pan_zoomed_video)
        self.video.is_zoomed = lambda: self.zoom_level > 0
        self.frame = AspectVideoFrame(self.video)
        layout.addWidget(self.frame, 1)
        self.overlay = ControlsOverlay(self.video)
        self.overlay.setObjectName("cameraControls")
        self.overlay.setStyleSheet(CAMERA_CONTROLS_STYLE)
        controls_layout = QVBoxLayout(self.overlay)
        controls_layout.setContentsMargins(24, 10, 24, 10)
        self.controls = ReplayControls(self.overlay)
        self.timeline = self.controls.timeline
        controls_layout.addWidget(self.controls)
        controls_layout.addWidget(self.timeline)
        self.controls.live_button.clicked.connect(self.live_requested.emit)
        self.controls.previous_button.clicked.connect(lambda: self.jump_detection(-1))
        self.controls.play_button.clicked.connect(self.toggle_playing)
        self.controls.next_button.clicked.connect(lambda: self.jump_detection(1))
        self.controls.sound_button.clicked.connect(self.toggle_sound)
        self.controls.speed_button.clicked.connect(self.change_speed)
        self.controls.snapshot_button.clicked.connect(self.take_snapshot)
        self.controls.save_button.clicked.connect(self.save_clip)
        self.timeline.seek_requested.connect(self.seek_time)
        self.controls.save_button.setEnabled(False)
        self.video.set_controls_overlay(self.overlay)
        self.overlay.hide()
        self.overlay_timer = QTimer(self)
        self.overlay_timer.setSingleShot(True)
        self.overlay_timer.timeout.connect(lambda: self.overlay.hide_unless_in_use(self.overlay_timer))
        for button in self.controls.findChildren(QPushButton):
            button.clicked.connect(self.show_overlay)
        self.status_overlay = VideoStatusOverlay(self.video)
        self.progress_timer = QTimer(self)
        self.progress_timer.timeout.connect(self.update_progress)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh_recordings)
        self.refresh_timer.start(60_000)
        if camera_recordings:
            if imou_recordings:
                self.remote_worker = ImouReplayWorker(camera)
                self.controls.speed_button.setVisible(camera.imou_device.supports("LRRF"))
            elif isinstance(camera, RtspCamera) and vendor_connection_available(camera):
                self.remote_worker = Icam365ReplayWorker(camera)
                self.controls.speed_button.setVisible(False)
            else:
                raise OSError("Camera playback is unavailable through this connection.")
            self.remote_worker.catalog_ready.connect(self.on_remote_catalog)
            self.remote_worker.playback_ready.connect(self.on_remote_playback)
            self.remote_worker.saved.connect(lambda path: self.status_overlay.display(f"Recording saved: {Path(path).name}"))
            self.remote_worker.failed.connect(self.status_overlay.display)
            self.remote_worker.finished.connect(self.on_remote_finished)
            self.timeline.range_changed.connect(self.load_remote_range)
            self.remote_worker.start()
            self.refresh_timer.setInterval(300_000)
        self.idle_watch = ReplayIdleWatch(
            self, live_return_ms, self.live_requested.emit,
            lambda: self.remote_worker is not None and self.remote_worker.saving.is_set(),
        ) if live_return_ms > 0 else None
        QTimer.singleShot(0, self.refresh_recordings)

    def show_overlay(self) -> None:
        if not self.isVisible():
            return
        self.video.place_overlay()
        self.overlay.show()
        self.video.raise_interaction_layer()
        self.overlay_timer.start(OVERLAY_TIMEOUT_MS)

    def toggle_overlay(self) -> None:
        if self.overlay.isVisible():
            self.overlay_timer.stop()
            self.overlay.hide()
        else:
            self.show_overlay()

    def refresh_recordings(self) -> None:
        if self.closing:
            return
        if self.remote_worker is not None:
            self.remote_days.discard(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0))
            self.load_remote_range(datetime.now() - timedelta(days=1), datetime.now())
            return
        try:
            continuous = camera_recordings(self.camera, self.active_recordings())
            self.period_start = datetime.now() - PLAYBACK_PERIOD
            if continuous:
                self.period_start = min(self.period_start, segment_time(continuous[0]))
            events = load_events(self.camera.uid, since=self.period_start)
            if self.earlier_day is not None:
                events = load_events(self.camera.uid, self.earlier_day) + events
            self.detected_events = {event.clip: event for event in events if event.clip is not None}
            self.recordings = sorted(
                [*continuous, *self.detected_events], key=lambda path: self.recording_start(path) or datetime.min,
            )
        except OSError:
            self.status_overlay.display("Unable to read local recordings")
            return
        timeline_recordings = []
        for path in self.recordings:
            event = self.detected_events.get(path)
            if event is not None:
                timeline_recordings.append(CardRecording(
                    f"{event.first:%Y%m%d%H%M%S}_001.mp4", event.first,
                    max(1, math.ceil((event.last - event.first).total_seconds())), 0,
                ))
            elif (started := segment_time(path)) is not None:
                timeline_recordings.append(CardRecording(
                    path.name, started, self.segment_durations.get(path, CONTINUOUS_SEGMENT_SECONDS), 0,
                ))
        self.timeline.set_recordings(timeline_recordings)
        if self.initial_detection is not None:
            event = self.initial_detection
            self.initial_detection = None
            self.play_detection(event)
            return
        if not self.recordings:
            self.stop_player()
            self.status_overlay.display("No local recordings")
        elif self.current_path not in self.recordings:
            latest = continuous[-1] if continuous else self.recordings[-1]
            self.play_selected(self.recordings.index(latest), rewind=True)

    def recording_start(self, path: Path) -> datetime | None:
        if path in self.remote_recordings:
            return self.remote_recordings[path].start
        event = self.detected_events.get(path)
        return event.clip_start if event is not None else segment_time(path)

    def playback_offset(self) -> float:
        if self.remote_worker is not None and self.remote_worker.tunnel is not None:
            start = self.recording_start(self.current_path)
            media_start = getattr(self.remote_worker.tunnel, "media_start", None)
            if start is not None and media_start is not None:
                return (media_start - start).total_seconds()
        return self.remote_offset

    def recording_end(self, path: Path) -> datetime | None:
        started = self.recording_start(path)
        return started + timedelta(seconds=self.segment_durations.get(path, CONTINUOUS_SEGMENT_SECONDS)) if started is not None else None

    def recording_at(self, moment: datetime) -> Path | None:
        return next((path for path in self.recordings
                     if self.recording_start(path) is not None and self.recording_start(path) <= moment < self.recording_end(path)), None)

    def displayed_moment(self) -> datetime | None:
        position_ready, position = mpv_request(self.socket_path, ["get_property", "time-pos"])
        if not position_ready or not isinstance(position, (int, float)):
            return None
        if self.native_camera_recordings:
            tunnel = self.remote_worker.tunnel if self.remote_worker is not None else None
            return tunnel.moment(position) if isinstance(tunnel, PlaybackStream) else None
        started = self.recording_start(self.current_path) if self.current_path is not None else None
        return started + timedelta(seconds=position + self.playback_offset()) if started is not None else None

    def play_detection(self, event: DetectionEvent) -> None:
        day_end = event.first.replace(hour=23, minute=59, second=59)
        if event.clip not in self.recordings and self.earlier_day != day_end:
            self.earlier_day = day_end
            self.initial_detection = event
            self.refresh_recordings()
            return
        if event.clip not in self.recordings or event.clip_start is None:
            self.status_overlay.display("Detection excerpt unavailable")
            return
        self.play_selected(self.recordings.index(event.clip))

    def jump_detection(self, direction: int) -> None:
        events = sorted(
            [(recording.start, path) for path, recording in self.remote_recordings.items() if recording.detection]
            if self.remote_worker is not None else [
                (event.first, event.clip)
                for event in self.detected_events.values() if event.clip in self.recordings and event.clip_start is not None
            ], key=lambda event: event[0],
        )
        if not events:
            self.status_overlay.display("No detection in these recordings")
            return
        moment = self.displayed_moment() or self.timeline.center
        current = self.detected_events.get(self.current_path)
        if current is not None:
            moment = max(moment, current.first)
        candidates = (event for event in events if event[0] < moment - timedelta(seconds=1)) if direction < 0 else (
            event for event in events if event[0] > moment + timedelta(seconds=1)
        )
        selected = list(candidates)
        if selected:
            _, path = selected[-1] if direction < 0 else selected[0]
            self.play_selected(self.recordings.index(path))
        else:
            self.status_overlay.display("No earlier detection" if direction < 0 else "No later detection")

    def select_relative(self, step: int) -> None:
        if self.current_path not in self.recordings:
            return
        row = self.recordings.index(self.current_path) + step
        if 0 <= row < len(self.recordings):
            self.play_selected(row)

    def active_recordings(self) -> set[Path]:
        if not isinstance(self.worker, RtspStreamWorker):
            return set()
        process = self.worker.continuous
        if process is None or process.poll() is not None:
            return set()
        active = set()
        try:
            for descriptor in Path(f"/proc/{process.pid}/fd").iterdir():
                try:
                    path = Path(os.readlink(descriptor))
                except OSError:
                    continue
                if path.suffix == MATROSKA_SUFFIX:
                    active.add(path)
        except OSError:
            return set()
        return active

    def play_selected(self, row: int, offset: float = 0, rewind: bool = False) -> None:
        if not 0 <= row < len(self.recordings):
            return
        path = self.recordings[row]
        self.stop_player()
        self.current_path = path
        self.paused_moment = None
        self.pending_seek = offset
        self.rewind_after_load = rewind
        started = self.recording_start(path)
        if started is not None:
            self.timeline.set_center(started + timedelta(seconds=offset))
        self.status_overlay.display("Loading recording...")
        if self.remote_worker is not None:
            self.controls.save_button.setEnabled(False)
            duration = self.segment_durations[path]
            if rewind:
                offset = max(0.0, duration - REPLAY_DEFAULT_REWIND_SECONDS)
            self.remote_offset = min(max(0, math.floor(offset)), max(0, duration - 1))
            self.pending_seek = None
            self.rewind_after_load = False
            self.remote_worker.open_recording(self.remote_recordings[path], self.remote_offset)
            return
        self.start_replay_player(str(path))

    def load_remote_range(self, start: datetime, end: datetime) -> None:
        if self.remote_worker is None or self.closing:
            return
        end = min(end, datetime.now())
        day = end.replace(hour=0, minute=0, second=0, microsecond=0)
        first_day = start.replace(hour=0, minute=0, second=0, microsecond=0)
        while day >= first_day and len(self.remote_days) < MAX_REPLAY_DAYS:
            if day not in self.remote_days:
                self.remote_days.add(day)
                self.remote_worker.list_range(day, min(day + timedelta(days=1) - timedelta(seconds=1), end))
            day -= timedelta(days=1)

    def on_remote_catalog(self, recordings: list[ImouRecording]) -> None:
        if self.closing:
            return
        self.remote_recordings.update({Path(recording.key): recording for recording in recordings})
        self.recordings = sorted(self.remote_recordings, key=self.recording_start)
        self.segment_durations.update({
            path: math.ceil((recording.end - recording.start).total_seconds())
            for path, recording in self.remote_recordings.items()
        })
        self.timeline.set_recordings([
            CardRecording(path.name, recording.start, self.segment_durations[path], recording.size, recording.detection)
            for path, recording in self.remote_recordings.items()
        ])
        if not self.recordings:
            self.status_overlay.display("No camera recordings in this period")
        elif self.current_path is None:
            self.play_selected(len(self.recordings) - 1, rewind=True)

    def on_remote_playback(self, key: str, url: str, offset: float = 0) -> None:
        if not self.closing and self.current_path == Path(key) and offset == self.remote_offset:
            tunnel = self.remote_worker.tunnel if self.remote_worker is not None else None
            if isinstance(tunnel, PlaybackStream):
                self.controls.speed_button.setVisible(tunnel.speed_supported)
            self.start_replay_player(url)

    def start_replay_player(self, source: str) -> None:
        playlist_fd = None
        try:
            self.mpv_directory = tempfile.TemporaryDirectory(prefix="okam-linux-replay-")
            self.socket_path = Path(self.mpv_directory.name) / "control.sock"
            command = [
                "mpv", *MPV_COMMON_OPTIONS, "--keep-open=yes", MPV_FILL_OPTION,
                f"--input-ipc-server={self.socket_path}", f"--wid={int(self.video.winId())}",
            ]
            if isinstance(self.camera, RtspCamera):
                command.append(RTSP_DENOISE_FILTER)
            if self.remote_worker is not None:
                command += ["--mute=yes", "--demuxer-lavf-probesize=1048576", "--demuxer-lavf-analyzeduration=1",
                            "--demuxer-lavf-o-add=fpsprobesize=0"]
                if self.local_camera_recordings:
                    playlist_fd = private_stream_descriptor(authenticated_imou_url(
                        self.camera, source, self.camera.local_connection.username,
                    ) + "\n")
                    command += ["--cache-pause=no", "--rtsp-transport=tcp", "--cache=yes", "--demuxer-max-bytes=268435456"]
                    if self.current_path in self.segment_durations:
                        remaining = max(1, self.segment_durations[self.current_path] - self.remote_offset)
                        command += [f"--length={remaining}", f"--demuxer-readahead-secs={remaining}"]
                elif self.native_camera_recordings:
                    command += [*CAMERA_STREAM_CACHE_OPTIONS, "--demuxer-lavf-format=mpegts"]
                else:
                    command += ["--cache-pause=no", "--cache=no", "--vd-lavc-threads=1", "--demuxer-lavf-format=dhav"]
                self.controls.sound_button.setEnabled(False)
            self.player = subprocess.Popen(
                command + ([f"--playlist=/proc/self/fd/{playlist_fd}"] if playlist_fd is not None else [source]),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                pass_fds=(playlist_fd,) if playlist_fd is not None else (),
            )
        except OSError:
            self.status_overlay.display("Unable to open the recording")
            self.stop_player()
            return
        finally:
            if playlist_fd is not None:
                os.close(playlist_fd)
        self.zoom_level = 0
        self.video_pan = (0.0, 0.0)
        self.speed_index = 0
        self.controls.speed_button.setText(REPLAY_SPEED_LABEL.format(speed=self.playback_speeds[0]))
        set_button_icon(self.controls.play_button, "pause", "Pause")
        self.controls.save_button.setEnabled(True)
        self.progress_timer.start(500)

    def seek_time(self, moment: datetime) -> None:
        for event in self.detected_events.values():
            if event.first <= moment <= event.last:
                self.play_selected(
                    self.recordings.index(event.clip),
                    max(0.0, (moment - event.clip_start).total_seconds()),
                )
                return
        for row, path in enumerate(self.recordings):
            started = self.recording_start(path)
            if started is None:
                continue
            if moment < self.recording_end(path):
                offset = max(0.0, (moment - started).total_seconds())
                if self.remote_worker is None and path == self.current_path and mpv_request(self.socket_path, ["seek", offset, "absolute"])[0]:
                    self.timeline.set_center(started + timedelta(seconds=offset))
                else:
                    self.play_selected(row, offset)
                return
        self.status_overlay.display("No recording at this time")

    def update_progress(self) -> None:
        if self.remote_worker is not None and self.remote_worker.tunnel is not None and self.remote_worker.tunnel.error:
            self.status_overlay.display(self.remote_worker.tunnel.error)
            return
        if self.player is None or self.player.poll() is not None:
            self.progress_timer.stop()
            self.status_overlay.display("Playback stopped")
            return
        if self.native_camera_recordings:
            self.update_stream_progress()
            return
        position_ready, current = mpv_request(self.socket_path, ["get_property", "time-pos"])
        duration_ready, duration = mpv_request(self.socket_path, ["get_property", "duration"])
        if self.remote_worker is not None and self.current_path in self.segment_durations:
            duration_ready, duration = True, self.segment_durations[self.current_path]
        if not position_ready or not duration_ready or not isinstance(current, (int, float)) or not isinstance(duration, (int, float)):
            return
        current += self.playback_offset()
        if self.remote_worker is not None:
            self.update_sound_availability()
        if self.rewind_after_load:
            self.pending_seek = max(0.0, duration - REPLAY_DEFAULT_REWIND_SECONDS)
            self.rewind_after_load = False
        if self.pending_seek is not None:
            offset = min(self.pending_seek, max(0.0, duration))
            self.pending_seek = None
            if offset > 0:
                mpv_request(self.socket_path, ["seek", offset, "absolute"])
                return
        path = self.current_path
        if path is not None:
            rounded_duration = max(1, round(duration))
            if self.segment_durations.get(path) != rounded_duration:
                self.segment_durations[path] = rounded_duration
                if self.remote_worker is None:
                    self.refresh_recordings()
                if self.current_path != path:
                    return
            started = self.recording_start(path)
            if started is not None:
                self.timeline.set_center(started + timedelta(seconds=current))
        self.status_overlay.hide()
        self.continue_after_end(path)

    def update_stream_progress(self) -> None:
        if self.paused_moment is not None:
            return
        moment = self.displayed_moment()
        if moment is None:
            return
        self.update_sound_availability()
        self.current_path = self.recording_at(moment) or self.current_path
        self.timeline.set_center(moment)
        self.status_overlay.hide()
        self.continue_after_end(self.current_path)

    def update_sound_availability(self) -> None:
        audio_ready, audio = mpv_request(self.socket_path, ["get_property", "audio-params"])
        self.controls.sound_button.setEnabled(audio_ready and bool(audio))

    def continue_after_end(self, path: Path | None) -> None:
        ended, eof = mpv_request(self.socket_path, ["get_property", "eof-reached"])
        if ended and eof is True:
            if not self.earlier_detection(path):
                self.select_relative(1)
            if path == self.current_path:
                set_button_icon(self.controls.play_button, "play", "Play")

    def earlier_detection(self, path: Path | None) -> bool:
        event = self.detected_events.get(path)
        return event is not None and event.first < self.period_start

    def toggle_playing(self) -> None:
        if self.paused_moment is not None:
            self.seek_time(self.paused_moment)
            return
        if self.earlier_detection(self.current_path) and mpv_request(
                self.socket_path, ["get_property", "eof-reached"]) == (True, True):
            self.play_selected(self.recordings.index(self.current_path))
            return
        ready, paused = mpv_request(self.socket_path, ["get_property", "pause"])
        if ready and self.native_camera_recordings and not paused:
            self.pause_camera_stream()
        elif ready and mpv_request(self.socket_path, ["set_property", "pause", not paused])[0]:
            if self.remote_worker is not None and self.remote_worker.tunnel is not None and not self.local_camera_recordings:
                self.remote_worker.tunnel.set_paused(not paused)
            set_button_icon(self.controls.play_button, "play" if not paused else "pause", "Play" if not paused else "Pause")

    def pause_camera_stream(self) -> None:
        moment = self.displayed_moment()
        tunnel = self.remote_worker.tunnel if self.remote_worker is not None else None
        if moment is None or tunnel is None or not mpv_request(self.socket_path, ["set_property", "pause", True])[0]:
            return
        tunnel.set_paused(True)
        self.paused_moment = moment
        set_button_icon(self.controls.play_button, "play", "Play")

    def toggle_sound(self) -> None:
        ready, muted = mpv_request(self.socket_path, ["get_property", "mute"])
        if ready and mpv_request(self.socket_path, ["set_property", "mute", not muted])[0]:
            set_button_icon(self.controls.sound_button, "sound" if not muted else "sound_on",
                            "Listen to playback" if not muted else "Mute playback")

    def change_zoom(self, step: int, x: int, y: int) -> None:
        level = min(MAX_ZOOM_LEVEL, max(0, self.zoom_level + step))
        if level == self.zoom_level or not self._mpv_command(["set_property", "video-zoom", level / 2]):
            return
        self.video_pan = zoomed_video_pan(
            self.video_pan, self.zoom_level, level, x, y, self.video.width(), self.video.height()
        )
        self.zoom_level = level
        self.apply_video_pan()

    def pan_zoomed_video(self, dx: int, dy: int) -> None:
        if self.zoom_level == 0:
            return
        self.video_pan = dragged_video_pan(
            self.video_pan, self.zoom_level, dx, dy, self.video.width(), self.video.height()
        )
        self.apply_video_pan()

    def apply_video_pan(self) -> None:
        self.video_pan = apply_mpv_video_pan(self._mpv_command, self.video_pan, self.zoom_level)

    def _mpv_command(self, command: list[object]) -> bool:
        return mpv_request(self.socket_path, command)[0]

    def change_speed(self) -> None:
        index = (self.speed_index + 1) % len(self.playback_speeds)
        speed = self.playback_speeds[index]
        if mpv_request(self.socket_path, ["set_property", "speed", speed])[0]:
            if self.remote_worker is not None and self.remote_worker.tunnel is not None:
                if not self.local_camera_recordings:
                    self.remote_worker.tunnel.set_speed(speed)
                mpv_request(self.socket_path, ["set_property", "aid", "auto" if speed == 1 else "no"])
            self.speed_index = index
            self.controls.speed_button.setText(REPLAY_SPEED_LABEL.format(speed=speed))

    def take_snapshot(self) -> None:
        try:
            path = media_directory() / f"{safe_camera_name(self.camera.name)}_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
        except OSError:
            self.status_overlay.display("Unable to create the picture folder")
            return
        if not mpv_request(self.socket_path, ["screenshot-to-file", str(path), "video"])[0]:
            self.status_overlay.display("Unable to save a picture")

    def save_clip(self) -> None:
        if self.current_path is None:
            return
        try:
            if self.remote_worker is not None:
                recording = self.remote_recordings[self.current_path]
                target = media_directory() / f"{safe_camera_name(self.camera.name)}_{recording.start:%Y%m%d_%H%M%S}.mkv"
                self.remote_worker.save_recording(recording, target)
                self.status_overlay.display("Saving camera recording...")
                return
            target = media_directory() / self.current_path.name
            shutil.copyfile(self.current_path, target)
        except OSError:
            self.status_overlay.display("Unable to save the recording")
            return
        self.status_overlay.display(f"Recording saved: {target.name}")

    def stop_player(self) -> None:
        self.progress_timer.stop()
        stop_mpv_player(self.player)
        self.player = None
        if self.mpv_directory is not None:
            self.mpv_directory.cleanup()
            self.mpv_directory = None
            self.socket_path = None

    def stop(self) -> None:
        self.closing = True
        if self.idle_watch is not None:
            self.idle_watch.stop()
        self.overlay_timer.stop()
        self.refresh_timer.stop()
        self.overlay.hide()
        self.status_overlay.timer.stop()
        self.status_overlay.hide()
        self.stop_player()
        if self.remote_worker is not None:
            self.remote_worker.stop()
        else:
            self.stopped.emit()

    def on_remote_finished(self) -> None:
        worker = self.remote_worker
        self.remote_worker = None
        if worker is not None:
            worker.deleteLater()
        if self.closing:
            self.stopped.emit()


class AccountDialog(QDialog):
    credentials_submitted = pyqtSignal(str, str)

    def __init__(self, parent: QWidget, username: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add O-KAM account")
        self.setMinimumWidth(360)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.username = QLineEdit(username)
        self.username.setPlaceholderText("O-KAM account email")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Account", self.username)
        form.addRow("Password", self.password)
        layout.addLayout(form)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(FORM_ERROR_STYLE)
        layout.addWidget(self.error)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.submit)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def submit(self) -> None:
        if not self.username.text().strip() or not self.password.text():
            self.show_error(ACCOUNT_INPUT_MESSAGE)
            (self.username if not self.username.text().strip() else self.password).setFocus()
            return
        self.error.clear()
        self.set_loading(True)
        self.credentials_submitted.emit(self.username.text().strip(), self.password.text())

    def set_loading(self, loading: bool) -> None:
        self.username.setEnabled(not loading)
        self.password.setEnabled(not loading)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not loading)

    def show_error(self, message: str) -> None:
        self.set_loading(False)
        self.error.setText(message)
        self.raise_()
        self.activateWindow()
        self.password.setFocus()
        self.password.selectAll()


class ImouAccountDialog(QDialog):
    credentials_submitted = pyqtSignal(object, str)

    def __init__(self, parent: QWidget, account: ImouAccount | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Imou Life account")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        description = QLabel(
            "Use the AppId and AppSecret of your own Imou Life account.\n"
            "Cloud video uses your Imou traffic allowance."
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        portal = QPushButton("Open Imou account activation")
        portal.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(IMOU_ACCOUNT_URL)))
        layout.addWidget(portal)
        form = QFormLayout()
        self.email = QLineEdit(account.email if account else "")
        self.email.setPlaceholderText("Imou Life account email")
        self.app_id = QLineEdit(account.app_id if account else "")
        self.app_id.setPlaceholderText("AppId")
        self.secret = QLineEdit()
        self.secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.secret.setPlaceholderText("AppSecret" if account is None else "Leave empty to keep the saved key")
        self.region = QComboBox()
        self.region.addItems(IMOU_REGIONS)
        self.region.setCurrentText(account.region if account else "Europe")
        form.addRow("Account email", self.email)
        form.addRow("AppId", self.app_id)
        form.addRow("AppSecret", self.secret)
        form.addRow("Server region", self.region)
        layout.addLayout(form)
        self.original_account = account
        self.cloud_recording = QCheckBox("Allow continuous cloud recording (uses Imou traffic)")
        self.cloud_recording.setChecked(account.cloud_recording if account else False)
        layout.addWidget(self.cloud_recording)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(FORM_ERROR_STYLE)
        layout.addWidget(self.error)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.submit)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def submit(self) -> None:
        try:
            account = ImouAccount(self.email.text().strip(), self.app_id.text().strip(),
                                  self.region.currentText(), self.cloud_recording.isChecked())
        except ValueError as ex:
            self.show_error(str(ex))
            (self.email if not self.email.text().strip() else self.app_id).setFocus()
            return
        if not self.secret.text() and (self.original_account is None or account.app_id != self.original_account.app_id):
            self.show_error("Enter the AppSecret of your own Imou application.")
            self.secret.setFocus()
            return
        self.error.clear()
        self.set_loading(True)
        self.credentials_submitted.emit(account, self.secret.text())

    def set_loading(self, loading: bool) -> None:
        for field in (self.email, self.app_id, self.secret, self.region, self.cloud_recording):
            field.setEnabled(not loading)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not loading)

    def show_error(self, message: str) -> None:
        self.set_loading(False)
        self.error.setText(message)
        self.secret.setFocus()


class CameraProfileDialog(QDialog):
    def __init__(self, parent: QWidget, names: list[str]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Save camera profile")
        self.setMinimumWidth(360)
        self.names = {name.casefold() for name in names}
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(CAMERA_PROFILE_NAME_LIMIT)
        self.name.setPlaceholderText("Garden and entrance")
        form.addRow("Profile name", self.name)
        layout.addLayout(form)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.submit)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.name.textChanged.connect(self.update_message)

    def profile_name(self) -> str:
        return self.name.text().strip()

    def update_message(self) -> None:
        self.message.setStyleSheet("")
        self.message.setText(CAMERA_PROFILE_REPLACE_MESSAGE if self.profile_name().casefold() in self.names else "")

    def submit(self) -> None:
        if not self.profile_name():
            self.message.setStyleSheet(FORM_ERROR_STYLE)
            self.message.setText(CAMERA_PROFILE_NAME_MESSAGE)
            self.name.setFocus()
            return
        self.accept()


class HostPresence:
    def __init__(self) -> None:
        self.present = False
        self.misses = 0

    def observe(self, answered: bool) -> bool:
        self.misses = 0 if answered else self.misses + 1
        self.present = answered or self.present and self.misses < STANDBY_RELEASE_PROBES
        return self.present


class StandbyHostDialog(QDialog):
    def __init__(self, parent: QWidget, host: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Standby")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        description = QLabel(STANDBY_DESCRIPTION)
        description.setWordWrap(True)
        layout.addWidget(description)
        form = QFormLayout()
        self.address = QLineEdit(host)
        self.address.setPlaceholderText("192.168.1.20")
        form.addRow("Computer address", self.address)
        layout.addLayout(form)
        self.message = QLabel()
        self.message.setStyleSheet(FORM_ERROR_STYLE)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.submit)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def host(self) -> str:
        return self.address.text().strip()

    def submit(self) -> None:
        if self.host() and not valid_host(self.host()):
            self.message.setText(STANDBY_HOST_MESSAGE)
            self.address.setFocus()
            return
        self.accept()


class NightVisionDialog(QDialog):
    def __init__(self, parent: QWidget, name: str, schedule: tuple[QTime, QTime] | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Forced night vision · {name}")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        description = QLabel(NIGHT_VISION_DESCRIPTION)
        description.setWordWrap(True)
        layout.addWidget(description)
        self.enabled = QCheckBox("Force black-and-white night vision every day")
        self.enabled.setChecked(schedule is not None)
        layout.addWidget(self.enabled)
        start, end = schedule or (QTime.fromString(NIGHT_VISION_DEFAULT_START, NIGHT_VISION_TIME_FORMAT),
                                  QTime.fromString(NIGHT_VISION_DEFAULT_END, NIGHT_VISION_TIME_FORMAT))
        form = QFormLayout()
        self.start = QTimeEdit(start)
        self.end = QTimeEdit(end)
        for field, label in ((self.start, "From"), (self.end, "Until")):
            field.setDisplayFormat(NIGHT_VISION_TIME_FORMAT)
            form.addRow(label, field)
        layout.addLayout(form)
        self.message = QLabel()
        self.message.setStyleSheet(FORM_ERROR_STYLE)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.submit)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.enabled.toggled.connect(self.update_fields)
        self.update_fields()

    def update_fields(self) -> None:
        self.start.setEnabled(self.enabled.isChecked())
        self.end.setEnabled(self.enabled.isChecked())
        self.message.clear()

    def schedule(self) -> tuple[QTime, QTime] | None:
        return (self.start.time(), self.end.time()) if self.enabled.isChecked() else None

    def submit(self) -> None:
        if self.enabled.isChecked() and self.start.time() == self.end.time():
            self.message.setText(NIGHT_VISION_SAME_TIME_MESSAGE)
            self.end.setFocus()
            return
        self.accept()


class DesktopNotifier(QObject):
    def __init__(self, parent: QObject | None = None, bus: QDBusConnection | None = None) -> None:
        super().__init__(parent)
        self.bus = bus if bus is not None else QDBusConnection.sessionBus()
        self.actions: OrderedDict[int, Callable[[], None]] = OrderedDict()
        if self.bus.isConnected():
            self.bus.connect(NOTIFICATIONS_SERVICE, NOTIFICATIONS_PATH, NOTIFICATIONS_SERVICE, "ActionInvoked",
                             self.on_action_invoked)
            self.bus.connect(NOTIFICATIONS_SERVICE, NOTIFICATIONS_PATH, NOTIFICATIONS_SERVICE, "NotificationClosed",
                             self.on_closed)

    def notify(self, title: str, message: str, timeout_ms: int, activate: Callable[[], None],
               fallback: Callable[[], None]) -> None:
        if not self.bus.isConnected():
            fallback()
            return
        call = QDBusMessage.createMethodCall(NOTIFICATIONS_SERVICE, NOTIFICATIONS_PATH, NOTIFICATIONS_SERVICE, "Notify")
        call.setArguments([
            APPLICATION_NAME, QDBusArgument(0, QMetaType.Type.UInt.value),
            QUrl.fromLocalFile(str(ICON_DIRECTORY / "app.svg")).toString(), title, message,
            QDBusArgument([NOTIFICATION_DEFAULT_ACTION, NOTIFICATION_DEFAULT_LABEL], QMetaType.Type.QStringList.value),
            {"desktop-entry": DESKTOP_FILE_NAME}, timeout_ms,
        ])
        watcher = QDBusPendingCallWatcher(self.bus.asyncCall(call, NOTIFICATION_CALL_TIMEOUT_MS), self)
        watcher.finished.connect(lambda finished: self.on_sent(finished, activate, fallback))

    def on_sent(self, watcher: QDBusPendingCallWatcher, activate: Callable[[], None],
                fallback: Callable[[], None]) -> None:
        reply = QDBusPendingReply(watcher)
        watcher.deleteLater()
        identifier = None if reply.isError() else reply.argumentAt(0)
        if not isinstance(identifier, int):
            LOG.warning("Desktop notification failed: %s", reply.error().message() or "invalid reply")
            fallback()
            return
        self.actions[identifier] = activate
        while len(self.actions) > NOTIFICATION_HISTORY_LIMIT:
            self.actions.popitem(last=False)

    @pyqtSlot(QDBusMessage)
    def on_action_invoked(self, message: QDBusMessage) -> None:
        arguments = message.arguments()
        if len(arguments) == 2 and isinstance(arguments[0], int) and arguments[1] == NOTIFICATION_DEFAULT_ACTION:
            activate = self.actions.pop(arguments[0], None)
            if activate is not None:
                activate()

    @pyqtSlot(QDBusMessage)
    def on_closed(self, message: QDBusMessage) -> None:
        arguments = message.arguments()
        if arguments and isinstance(arguments[0], int):
            self.actions.pop(arguments[0], None)


class DialogPlacement(QObject):
    def __init__(self, parent: QWidget, dialog: QDialog, reposition: Callable[[], None]) -> None:
        super().__init__(dialog)
        self.dialog = dialog
        self.reposition = reposition
        self.exposed = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.update_position)
        dialog.winId()
        self.watched = (parent, dialog, dialog.windowHandle())
        for watched in self.watched:
            watched.installEventFilter(self)
        self.timer.start(0)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize) or (
            watched is self.watched[0] and event.type() == QEvent.Type.Move
        ):
            self.timer.start(0)
        elif event.type() == QEvent.Type.Expose and not self.exposed:
            self.exposed = True
            self.timer.start(0)
        return super().eventFilter(watched, event)

    def update_position(self) -> None:
        if self.dialog.isVisible():
            self.reposition()

    def stop(self) -> None:
        self.timer.stop()
        for watched in self.watched:
            watched.removeEventFilter(self)
        self.deleteLater()


class MainWindow(QMainWindow):
    local_detection_ready = pyqtSignal(object)
    local_detection_failed = pyqtSignal(str)
    mosaics_ready = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APPLICATION_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowIcon(QIcon(str(ICON_DIRECTORY / "app.svg")))
        self.resize(980, 590)
        self.quit_requested = False
        self.status_text = ""
        self.base_status = ""
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.timeout.connect(self.restore_status)
        self.aspect_fitted = False
        self.tray: QSystemTrayIcon | None = None
        self.window_hints: X11WindowHints | None = None
        self.restore_fullscreen = False
        self.normal_geometry: QRect | None = None
        self.dragged_alignment: str | None = None
        self.devices: list[AccountDevice | RtspCamera] = []
        self.device_accounts: dict[str, str] = {}
        self.previews: dict[str, CameraPreview] = {}
        self.local_replays: dict[str, LocalReplayPane] = {}
        self.retired_replays: list[LocalReplayPane] = []
        self.retired_previews: list[CameraPreview] = []
        self.preview_layout: str | None = None
        self.layout_refresh_timer = QTimer(self)
        self.layout_refresh_timer.setSingleShot(True)
        self.layout_refresh_timer.timeout.connect(self.sync_previews)
        self.camera_mask_timer = QTimer(self)
        self.camera_mask_timer.setSingleShot(True)
        self.camera_mask_timer.timeout.connect(self.update_camera_mask)
        self.dock_fit: QRect | None = None
        self.docked_logged = False
        self.dock_fit_timer = QTimer(self)
        self.dock_fit_timer.setSingleShot(True)
        self.dock_fit_timer.setInterval(DOCK_FIT_DELAY_MS)
        self.dock_fit_timer.timeout.connect(self.fit_docked_window)
        self.cursor_timer = QTimer(self)
        self.cursor_timer.setInterval(CURSOR_POLL_MS)
        self.cursor_timer.timeout.connect(self.check_cursor_activity)
        self.cursor_position = QPoint()
        self.cursor_idle_ms = 0
        self.pending_camera: tuple[str, str] | None = None
        self.pending_camera_replay: str | None = None
        self.pending_camera_replay_start: datetime | None = None
        self.pending_selection_start: tuple[str, bool] | None = None
        self.account_queue: list[tuple[str, str]] = []
        self.failed_accounts: list[str] = []
        self.account_worker: AccountWorker | None = None
        self.account_dialog: AccountDialog | None = None
        self.imou_worker: ImouAccountWorker | None = None
        self.imou_dialog: ImouAccountDialog | None = None
        self.imou_queue: list[ImouAccount] = []
        self.stream_worker: StreamWorker | RtspStreamWorker | None = None
        self.control_pending = False
        self.player: subprocess.Popen[bytes] | None = None
        self.mpv_directory: tempfile.TemporaryDirectory[str] | None = None
        self.mpv_socket: Path | None = None
        self.recording_path: Path | None = None
        self.light_on: bool | None = None
        self.setting_pending = False
        self.recording_started_at: float | None = None
        self.recording_timer = QTimer(self)
        self.recording_timer.timeout.connect(self.update_recording_badge)
        self.zoom_level = 0
        self.video_pan = (0.0, 0.0)
        self.close_pending = False
        self.stream_error = False
        self.stream_live = False
        self.sound_enabled = False
        self.rtsp_ptz_available = False
        self.retry_pending = False
        self.detection_worker: DetectionWorker | None = None
        self.replay: ReplayController | None = None
        self.replay_idle_watch: ReplayIdleWatch | None = None
        self.pending_replay: tuple[datetime | None] | None = None
        self.keep_player = False
        self.notifier = DesktopNotifier(self)
        self.tray_message_action: Callable[[], None] | None = None
        self.pending_local_detection: DetectionEvent | None = None
        self.local_detection_ready.connect(self.on_local_detection_ready)
        self.local_detection_failed.connect(self.on_local_detection_failed)
        self.detection_timer = QTimer(self)
        self.detection_timer.timeout.connect(self.check_detections)
        self.detection_timer.start(DETECTION_POLL_MS)
        self.reconnect_attempts = 0
        self.reconnect_timer = QTimer(self)
        self.reconnect_timer.setSingleShot(True)
        self.reconnect_timer.timeout.connect(self.reconnect)
        self.account_retry_attempts = 0
        self.account_retry_timer = QTimer(self)
        self.account_retry_timer.setSingleShot(True)
        self.account_retry_timer.timeout.connect(self.retry_failed_accounts)
        self.overlay_timer = QTimer(self)
        self.overlay_timer.setSingleShot(True)
        self.overlay_timer.timeout.connect(lambda: self.overlay.hide_unless_in_use(self.overlay_timer))
        self.settings = QSettings(STORAGE_NAME, STORAGE_NAME)
        self.standby = False
        self.hidden_pause = False
        self.hidden_pause_timer = QTimer(self)
        self.hidden_pause_timer.setSingleShot(True)
        self.hidden_pause_timer.timeout.connect(self.pause_hidden_window)
        self.presence = HostPresence()
        self.standby_probe = QProcess(self)
        self.standby_probe.setStandardOutputFile(QProcess.nullDevice())
        self.standby_probe.setStandardErrorFile(QProcess.nullDevice())
        self.standby_probe.finished.connect(self.on_standby_probe_finished)
        self.standby_probe.errorOccurred.connect(self.on_standby_probe_error)
        self.standby_timer = QTimer(self)
        self.standby_timer.timeout.connect(self.probe_standby_host)
        self.night_vision_workers: dict[str, NightVisionWorker] = {}
        self.night_vision_checks: dict[str, tuple[bool, float]] = {}
        self.night_vision_failures: dict[str, str] = {}
        self.night_vision_releases: set[str] = set()
        self.night_vision_timer = QTimer(self)
        self.night_vision_timer.timeout.connect(self.apply_night_vision)
        self.night_vision_timer.start(NIGHT_VISION_TIMER_MS)
        QTimer.singleShot(0, self.apply_night_vision)
        self.imou_clock_worker: ImouClockWorker | None = None
        self.imou_clock_timer = QTimer(self)
        self.imou_clock_timer.timeout.connect(self.sync_imou_clocks)
        self.imou_clock_timer.start(IMOU_CLOCK_CHECK_MS)
        QTimer.singleShot(0, self.sync_imou_clocks)
        self.detections_window: DetectionsWindow | None = None
        self.rtsp_cameras = load_rtsp_cameras(self.settings)
        self.imou_accounts = load_imou_accounts(self.settings)
        self.imou_cameras = load_imou_cameras(self.settings, self.imou_accounts)
        self.devices.extend(self.rtsp_cameras + self.imou_cameras)
        self.device_accounts.update({camera.uid: RTSP_ACCOUNT for camera in self.devices})
        self.account_username = self.settings.value("account/username", "", str)
        self.account_secret: str | None = None
        self.accounts = self.settings.value("accounts/okam", [], list)
        if self.account_username and self.account_username not in self.accounts:
            self.accounts.insert(0, self.account_username)
        body = QWidget()
        body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        body.setStyleSheet("background-color: #171717;")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        self.account_error = QLabel()
        self.account_error.setWordWrap(True)
        self.account_error.setStyleSheet(ACCOUNT_ERROR_STYLE)
        self.account_error.hide()
        layout.addWidget(self.account_error)
        self.video = VideoWidget()
        self.video.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.video.setStyleSheet("background-color: #171717;")
        self.video.clicked.connect(self.toggle_overlay)
        self.video.dragged.connect(self.move_by_drag)
        self.video.drag_moved.connect(self.pan_zoomed_video)
        self.video.is_zoomed = lambda: self.zoom_level > 0
        self.video.wheel_zoomed.connect(self.change_zoom)
        self.video.double_clicked.connect(lambda x, y: self.toggle_fullscreen())
        self.video.camera_dragged.connect(self.drag_camera)
        self.video.camera_drop_requested.connect(self.drop_camera)
        self.corner_overlay = CornerButtonOverlay(self.video)
        self.corner_overlay.button.clicked.connect(lambda: self.toggle_solo_camera(self.video.camera_uid))
        self.video.pointer_moved.connect(self.corner_overlay.reveal)
        self.solo_uid: str | None = None
        self.solo_fullscreen = False
        self.fullscreen_mosaic = False
        self.placed_order: tuple[str, ...] = ()
        self.mosaic_requests: set[tuple[int, float, bool]] = set()
        self.video_grid = QGridLayout()
        self.video_grid.setContentsMargins(0, 0, 0, 0)
        self.video_grid.setSpacing(0)
        self.primary_pane = QWidget()
        primary_layout = QVBoxLayout(self.primary_pane)
        primary_layout.setContentsMargins(0, 0, 0, 0)
        primary_layout.setSpacing(0)
        self.primary_frame = AspectVideoFrame(self.video)
        self.primary_video_stack = QStackedWidget()
        self.primary_video_stack.addWidget(self.primary_frame)
        primary_layout.addWidget(self.primary_video_stack, 1)
        self.video_grid.addWidget(self.primary_pane, 0, 0)
        self.empty_camera_label = QLabel(NO_VISIBLE_CAMERAS_MESSAGE, body)
        self.empty_camera_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_camera_label.hide()
        layout.addLayout(self.video_grid, 1)
        self.overlay = ControlsOverlay(self.video)
        self.overlay.setObjectName("cameraControls")
        self.overlay.setStyleSheet(CAMERA_CONTROLS_STYLE)
        overlay_layout = QVBoxLayout(self.overlay)
        overlay_layout.setContentsMargins(24, 10, 24, 10)
        controls = QHBoxLayout()
        controls.setSpacing(12)
        controls.addStretch(1)
        self.replay_button = QPushButton("Playback")
        self.replay_button.setEnabled(False)
        self.replay_button.clicked.connect(self.open_camera_replay)
        controls.addWidget(self.replay_button)
        self.snapshot_button = QPushButton("Photo")
        self.snapshot_button.setToolTip("Save a picture of the live video")
        self.snapshot_button.setEnabled(False)
        self.snapshot_button.clicked.connect(self.take_snapshot)
        controls.addWidget(self.snapshot_button)
        self.record_button = QPushButton("Record")
        self.record_button.setToolTip("Record the live video locally")
        self.record_button.setEnabled(False)
        self.record_button.clicked.connect(self.toggle_recording)
        controls.addWidget(self.record_button)
        self.sound_button = QPushButton("Sound")
        self.sound_button.setEnabled(False)
        self.sound_button.clicked.connect(self.toggle_sound)
        controls.addWidget(self.sound_button)
        self.light_button = QPushButton("Light")
        self.light_button.setEnabled(False)
        self.light_button.hide()
        self.light_button.clicked.connect(self.toggle_light)
        self.rtsp_light_mode: str | None = None
        controls.addWidget(self.light_button)
        self.zoom_out_button = QPushButton("−")
        self.zoom_out_button.setToolTip("Zoom out")
        self.zoom_out_button.setEnabled(False)
        self.zoom_out_button.clicked.connect(lambda: self.change_zoom(-1))
        controls.addWidget(self.zoom_out_button)
        self.zoom_in_button = QPushButton("+")
        self.zoom_in_button.setToolTip("Zoom in")
        self.zoom_in_button.setEnabled(False)
        self.zoom_in_button.clicked.connect(lambda: self.change_zoom(1))
        controls.addWidget(self.zoom_in_button)
        self.ptz_button = QPushButton("PTZ")
        self.ptz_button.clicked.connect(self.toggle_ptz_panel)
        controls.addWidget(self.ptz_button)
        controls.addStretch(1)
        for button, icon_name, label in (
            (self.replay_button, "replay", "Play back recordings"),
            (self.snapshot_button, "photo", "Save picture"),
            (self.record_button, "record", "Record video"),
            (self.sound_button, "sound", "Listen to camera"),
            (self.light_button, "light", "Turn white light on"),
            (self.zoom_out_button, "zoom_out", "Zoom out"),
            (self.zoom_in_button, "zoom_in", "Zoom in"),
            (self.ptz_button, "ptz", "Pan and tilt controls"),
        ):
            set_button_icon(button, icon_name, label)
        self.live_bar = QWidget(self.overlay)
        self.live_bar.setObjectName("liveBar")
        self.live_bar.setLayout(controls)
        overlay_layout.addWidget(self.live_bar)
        self.replay_controls = ReplayControls(self.overlay)
        self.replay_bar = self.replay_controls
        self.live_button = self.replay_controls.live_button
        self.replay_play_button = self.replay_controls.play_button
        self.replay_sound_button = self.replay_controls.sound_button
        self.replay_speed_button = self.replay_controls.speed_button
        self.previous_detection_button = self.replay_controls.previous_button
        self.next_detection_button = self.replay_controls.next_button
        self.replay_snapshot_button = self.replay_controls.snapshot_button
        self.replay_save_button = self.replay_controls.save_button
        self.timeline_zoom_out_button = self.replay_controls.zoom_out_button
        self.timeline_zoom_in_button = self.replay_controls.zoom_in_button
        self.timeline = self.replay_controls.timeline
        set_button_icon(self.previous_detection_button, "previous_detection", "Previous detection")
        set_button_icon(self.next_detection_button, "next_detection", "Next detection")
        self.replay_save_button.setEnabled(False)
        self.live_button.clicked.connect(lambda: self.exit_replay())
        self.replay_play_button.clicked.connect(lambda: self.replay is not None and self.replay.toggle_playing())
        self.replay_sound_button.clicked.connect(self.toggle_replay_sound)
        self.previous_detection_button.clicked.connect(lambda: self.replay is not None and self.replay.jump_to_detection(-1))
        self.next_detection_button.clicked.connect(lambda: self.replay is not None and self.replay.jump_to_detection(1))
        self.replay_speed_button.clicked.connect(self.change_replay_speed)
        self.replay_snapshot_button.clicked.connect(self.take_snapshot)
        self.replay_save_button.clicked.connect(self.save_replay_clip)
        overlay_layout.addWidget(self.replay_bar)
        overlay_layout.addWidget(self.timeline)
        self.replay_bar.hide()
        self.timeline.hide()
        self.ptz_panel = MovementControls(self.overlay)
        self.ptz_panel.command_requested.connect(lambda command: self.control_camera((command,)))
        self.ptz_panel.patrol_requested.connect(self.set_patrol)
        self.ptz_panel.guard_requested.connect(self.set_guard)
        self.camera_buttons = self.ptz_panel.buttons
        overlay_layout.addWidget(self.ptz_panel)
        self.ptz_panel.hide()
        self.recording_badge = ControlsOverlay(self.video)
        badge_layout = QHBoxLayout(self.recording_badge)
        badge_layout.setContentsMargins(16, 6, 16, 6)
        self.recording_label = QLabel()
        self.recording_label.setStyleSheet("color: white; background: transparent; font-weight: 600;")
        self.recording_label.setAccessibleName("Recording duration")
        badge_layout.addWidget(self.recording_label)
        self.video.set_recording_badge(self.recording_badge)
        self.video.set_controls_overlay(self.overlay)
        self.replay_status_overlay: VideoStatusOverlay | None = None
        for button in self.overlay.findChildren(QPushButton):
            button.clicked.connect(self.show_overlay)
        self.setCentralWidget(body)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.create_tray()
        if QApplication.platformName() == "xcb":
            self.window_hints = X11WindowHints(self, self.refresh_window_shape)
        self.set_status("Connecting to camera...")
        self.apply_standby_host()
        self.update_hidden_pause()
        self.mosaics_ready.connect(self.update_fullscreen_mosaic)
        screen_geometry = (self.screen() or QApplication.primaryScreen()).geometry()
        threading.Thread(target=self._precompute_mosaics,
                         args=(screen_geometry.width(), screen_geometry.height()), daemon=True).start()
        if self.accounts or self.rtsp_cameras or self.imou_accounts:
            QTimer.singleShot(0, self.find_cameras)
        else:
            QTimer.singleShot(0, self.setup_cameras)

    def _precompute_mosaics(self, width: int, height: int) -> None:
        precompute_mosaics(width, height)
        self.mosaics_ready.emit()

    def _compute_requested_mosaic(self, count: int, width: int, height: int, tolerant: bool) -> None:
        compute_mosaic(count, width, height, tolerant)
        self.mosaics_ready.emit()

    def request_mosaic(self, count: int, width: int, height: int, tolerant: bool) -> None:
        key = (*mosaic_key(count, width, height), tolerant)
        if key in self.mosaic_requests or mosaic_computed(count, width, height, tolerant):
            return
        self.mosaic_requests.add(key)
        threading.Thread(target=self._compute_requested_mosaic, args=(count, width, height, tolerant),
                         daemon=True).start()

    def window_frame(self) -> QRect:
        margins = self.window_hints.frame_margins() if self.window_hints is not None else None
        return self.frameGeometry() if margins is None else self.geometry().marginsAdded(margins)

    def available_area(self) -> QRect:
        frame = self.window_frame()
        areas = self.window_hints.work_areas() if self.window_hints is not None else []
        overlaps = [(overlap.width() * overlap.height(), area) for area in areas
                    if not (overlap := area.intersected(frame)).isEmpty()]
        if overlaps:
            return max(overlaps, key=lambda item: item[0])[1]
        return (self.screen() or QApplication.primaryScreen()).availableGeometry()

    def window_docked(self) -> bool:
        if self.isFullScreen() or self.isMinimized() or not self.isVisible():
            return False
        if self.isMaximized():
            return True
        available = self.available_area()
        frame = self.window_frame()
        if self.dock_fit is not None and rects_close(frame, self.dock_fit):
            return True
        return (docked_span(frame.left(), frame.width(), available.left(), available.width())
                and docked_span(frame.top(), frame.height(), available.top(), available.height()))

    def window_being_arranged(self) -> bool:
        return (QApplication.queryKeyboardModifiers() != Qt.KeyboardModifier.NoModifier
                or (self.window_hints is not None and self.window_hints.pointer_pressed()))

    def fit_docked_window(self) -> None:
        if not self.window_docked() or self.isMaximized() or not self.visible_devices():
            return
        if self.window_being_arranged():
            self.dock_fit_timer.start()
            return
        columns, rows = self.camera_grid_dimensions()
        area = self.centralWidget().size()
        if area.isEmpty() or self.current_mosaic() is not None or aspect_close(
                area.width() * rows / (area.height() * columns), VIDEO_ASPECT_WIDTH / VIDEO_ASPECT_HEIGHT):
            return
        client = self.geometry()
        frame = self.window_frame()
        available = self.available_area()
        chrome = frame.size() - area
        width = min(area.width(), available.width() // 2 - chrome.width())
        height = available.height() - chrome.height()
        scale = min(width / (columns * VIDEO_ASPECT_WIDTH), height / (rows * VIDEO_ASPECT_HEIGHT))
        size = QSize(client.width() - area.width() + round(columns * VIDEO_ASPECT_WIDTH * scale),
                     client.height() - area.height() + round(rows * VIDEO_ASPECT_HEIGHT * scale))
        margins = QMargins(client.left() - frame.left(), client.top() - frame.top(),
                           frame.right() - client.right(), frame.bottom() - client.bottom())
        fitted = QRect(frame.topLeft(), size.grownBy(margins))
        if abs(frame.left() - available.left()) > DOCK_TOLERANCE_PX:
            fitted.moveRight(frame.right())
        if abs(frame.top() - available.top()) > DOCK_TOLERANCE_PX:
            fitted.moveBottom(frame.bottom())
        self.dock_fit = fitted
        placed = fitted.marginsRemoved(margins)
        if self.window_hints is None:
            self.setGeometry(placed)
            return
        self.window_hints.set_aspect_ratio(placed.width(), placed.height())
        self.window_hints.place_untiled(placed)

    def mosaic_area(self) -> QSize | None:
        if self.isFullScreen():
            return (self.screen() or QApplication.primaryScreen()).geometry().size()
        if self.window_docked():
            return self.centralWidget().size()
        return None

    def apply_video_fill(self) -> None:
        docked = self.window_docked()
        if docked != self.docked_logged:
            self.docked_logged = docked
            LOG.info("Window %s: frame %s, work area %s.", "docked" if docked else "undocked",
                     self.window_frame().getRect(), self.available_area().getRect())
        for frame in self.findChildren(AspectVideoFrame):
            frame.set_fill(docked)

    def set_status(self, text: str) -> None:
        self.base_status = text
        if not self.notice_timer.isActive():
            self.display_status(text)

    def show_notice(self, text: str) -> None:
        self.display_status(text)
        self.notice_timer.start(NOTICE_MS)

    def restore_status(self) -> None:
        self.display_status(self.base_status)

    def display_status(self, text: str) -> None:
        self.status_text = text
        self.setWindowTitle(APPLICATION_NAME if text == "Live video" else f"{APPLICATION_NAME} \u00b7 {text}")
        if self.tray is not None:
            self.tray.setToolTip(f"{APPLICATION_NAME}\n{text}")

    def create_tray(self) -> None:
        QApplication.setQuitOnLastWindowClosed(False)
        menu = create_menu(self)
        self.window_action = menu.addAction("Hide window")
        self.window_action.triggered.connect(self.on_window_action_triggered)
        menu.addAction("Detections...").triggered.connect(self.show_detections)
        self.cameras_menu = menu.addMenu("Cameras")
        self.cameras_menu.aboutToShow.connect(self.update_cameras_menu)
        self.camera_layout_menu = menu.addMenu("Camera layout")
        self.camera_layout_menu.aboutToShow.connect(self.update_camera_layout_menu)
        layout_group = QActionGroup(self)
        self.camera_layout_actions: dict[str, QAction] = {}
        for value, label in CAMERA_LAYOUTS:
            action = self.camera_layout_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(value == self.camera_layout())
            action.triggered.connect(lambda checked=False, orientation=value: self.set_camera_layout(orientation))
            layout_group.addAction(action)
            self.camera_layout_actions[value] = action
        self.camera_profiles_menu = menu.addMenu("Camera profiles")
        self.camera_profiles_menu.aboutToShow.connect(self.update_camera_profiles_menu)
        self.secondary_stream_menu = menu.addMenu("Secondary stream cameras")
        self.secondary_stream_menu.aboutToShow.connect(self.update_secondary_stream_menu)
        self.night_vision_menu = menu.addMenu("Forced night vision")
        self.night_vision_menu.aboutToShow.connect(self.update_night_vision_menu)
        standby_action = menu.addAction("Standby while a computer is on...")
        standby_action.triggered.connect(self.configure_standby)
        add_camera_menu = menu.addMenu("Add camera")
        for index, (label, callback) in enumerate(zip(CAMERA_SOURCE_LABELS, self.camera_source_actions())):
            action = add_camera_menu.addAction(f"{label}...")
            action.triggered.connect(callback)
            if index == 0:
                self.add_account_action = action
        menu.addSeparator()
        self.continuous_action = menu.addAction("Continuous recording (24 h)")
        self.continuous_action.setCheckable(True)
        self.continuous_action.setChecked(self.continuous_recording_enabled())
        self.continuous_action.toggled.connect(self.set_continuous_recording)
        self.local_detection_action = menu.addAction("Detect people and animals locally")
        self.local_detection_action.setCheckable(True)
        self.local_detection_action.setChecked(self.local_detection_enabled())
        self.local_detection_action.toggled.connect(self.set_local_detection)
        self.local_detection_menu = menu.addMenu("Local detection cameras")
        self.local_detection_menu.setEnabled(self.local_detection_enabled())
        self.local_detection_menu.aboutToShow.connect(self.update_local_detection_menu)
        open_recordings = menu.addAction("Open recordings folder")
        open_recordings.triggered.connect(self.open_recordings_folder)
        menu.addSeparator()
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self.quit_application)
        menu.aboutToShow.connect(self.update_tray_menu)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip(f"{APPLICATION_NAME}\n{self.status_text}")
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.on_tray_activated)
        self.tray.messageClicked.connect(self.open_tray_message)
        self.tray.show()

    def update_tray_menu(self) -> None:
        self.window_action.setText("Hide window" if self.isVisible() else "Show window")
        self.camera_layout_menu.setEnabled(len(self.visible_devices()) > 1)
        self.add_account_action.setEnabled(self.account_worker is None)

    def show_detections(self) -> None:
        cameras: dict[str, frozenset[str]] = {}
        for camera in self.menu_devices():
            name = detection_camera_name(camera)
            cameras[name] = cameras.get(name, frozenset()) | {camera.uid}
        if self.detections_window is None:
            self.detections_window = DetectionsWindow(self.settings)
            self.detections_window.setWindowIcon(self.windowIcon())
            self.detections_window.detection_opened.connect(self.open_detection)
        self.detections_window.show_cameras(cameras)
        self.apply_keep_above()
        self.detections_window.raise_()

    def open_detection(self, event: DetectionEvent) -> None:
        if event.uid == getattr(getattr(self, "selected_device", None), "uid", None) or event.uid in self.previews:
            self.open_local_detection(event)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(event.clip)))

    def update_camera_layout_menu(self) -> None:
        for value, action in self.camera_layout_actions.items():
            action.setChecked(value == self.camera_layout())

    def update_camera_profiles_menu(self) -> None:
        self.camera_profiles_menu.clear()
        profiles = load_camera_profiles(self.settings)
        current = self.current_camera_view()
        for profile in profiles:
            action = self.camera_profiles_menu.addAction(profile.name)
            action.setCheckable(True)
            action.setChecked(self.camera_profile_view(profile) == current)
            action.triggered.connect(lambda checked=False, value=profile: self.apply_camera_profile(value))
        if not profiles:
            self.camera_profiles_menu.addAction("No saved profiles").setEnabled(False)
        self.camera_profiles_menu.addSeparator()
        self.camera_profiles_menu.addAction("Save current view...").triggered.connect(self.save_camera_profile)
        remove_menu = self.camera_profiles_menu.addMenu("Remove profile")
        remove_menu.setEnabled(bool(profiles))
        for profile in profiles:
            remove_menu.addAction(profile.name).triggered.connect(
                lambda checked=False, name=profile.name: self.remove_camera_profile(name)
            )

    def current_camera_view(self) -> tuple[tuple[str, ...], str]:
        return tuple(camera.uid for camera in self.visible_devices()), self.camera_layout()

    def camera_profile_view(self, profile: CameraProfile) -> tuple[tuple[str, ...], str]:
        known = {camera.uid for camera in self.devices}
        return tuple(uid for uid in profile.cameras if uid in known), profile.layout

    def save_camera_profile(self) -> None:
        profiles = load_camera_profiles(self.settings)
        dialog = CameraProfileDialog(self, [profile.name for profile in profiles])
        if self.exec_camera_dialog(dialog) == QDialog.DialogCode.Accepted:
            name = dialog.profile_name()
            cameras, layout = self.current_camera_view()
            save_camera_profiles(self.settings, [
                *(profile for profile in profiles if profile.name.casefold() != name.casefold()),
                CameraProfile(name, cameras, layout),
            ])
        dialog.deleteLater()

    def remove_camera_profile(self, name: str) -> None:
        save_camera_profiles(self.settings, [
            profile for profile in load_camera_profiles(self.settings) if profile.name != name
        ])

    def apply_camera_profile(self, profile: CameraProfile) -> None:
        cameras, layout = self.camera_profile_view(profile)
        order = [*cameras, *(camera.uid for camera in self.ordered_devices() if camera.uid not in cameras)]
        self.settings.setValue(self.camera_order_setting(), json.dumps(order))
        self.settings.setValue(MULTIVIEW_LAYOUT_SETTING, layout)
        self.apply_camera_visibility({camera.uid: camera.uid in cameras for camera in self.devices})

    def menu_devices(self) -> list[AccountDevice | RtspCamera]:
        return sorted(self.devices, key=camera_sort_key)

    def update_cameras_menu(self) -> None:
        self.cameras_menu.clear()
        for device in self.menu_devices():
            username = self.device_accounts[device.uid]
            if isinstance(device, RtspCamera):
                source = "Imou Life (local)" if device.provider == IMOU_PROVIDER else "RTSP (local)"
                if device.provider == V380_PROVIDER:
                    source = "V380"
                if device.provider == IMOU_ACCOUNT_PROVIDER:
                    source = f"Imou Life (local · {device.username})" if device.local_connection is not None else f"Imou Life ({device.username})"
                if device.provider == "rtsp":
                    try:
                        if load_icam365_config(device.uid) is not None:
                            source = "iCam365"
                    except OSError:
                        source = "iCam365 (configuration error)"
                label = f"{device.name} · {source}"
            else:
                label = f"{device.name} · O-KAM ({username})"
            action = self.cameras_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self.camera_visible(device.uid))
            action.triggered.connect(
                lambda checked, uid=device.uid: self.set_camera_visible(uid, checked)
            )
        if not self.devices:
            self.cameras_menu.addAction("No cameras available").setEnabled(False)
        self.cameras_menu.addSeparator()
        refresh = self.cameras_menu.addAction("Refresh camera list")
        refresh.setEnabled(self.account_worker is None and self.imou_worker is None
                           and bool(self.accounts or self.imou_accounts))
        refresh.triggered.connect(self.refresh_cameras)
        for account in self.imou_accounts:
            account_menu = self.cameras_menu.addMenu(f"Imou Life account · {account.email}")
            account_menu.setEnabled(self.imou_worker is None)
            local_menu = account_menu.addMenu("Local video access")
            for camera in self.imou_cameras:
                if camera.imou_account.app_id == account.app_id:
                    local_menu.addAction(f"{camera.name}...").triggered.connect(
                        lambda checked=False, value=camera: self.configure_imou_local(value)
                    )
            account_menu.addAction("Edit account...").triggered.connect(
                lambda checked=False, value=account: self.add_imou_account(value)
            )
            account_menu.addAction("Remove account").triggered.connect(
                lambda checked=False, value=account: self.remove_imou_account(value)
            )
        if (isinstance(getattr(self, "selected_device", None), RtspCamera)
                and self.selected_device.provider != IMOU_ACCOUNT_PROVIDER):
            if self.selected_device.provider == V380_PROVIDER:
                self.cameras_menu.addAction("Remove selected V380 camera").triggered.connect(self.remove_selected_v380_camera)
            else:
                source = "Imou Life" if self.selected_device.provider == IMOU_PROVIDER else "RTSP"
                self.cameras_menu.addAction(f"Remove selected {source} camera").triggered.connect(self.remove_selected_rtsp_camera)

    def detection_days(self) -> list[str]:
        now = datetime.now()
        days = [now.strftime(RECORD_DAY_FORMAT)]
        if now - timedelta(milliseconds=DETECTION_POLL_MS * 2) < now.replace(hour=0, minute=0, second=0, microsecond=0):
            days.insert(0, (now - timedelta(days=1)).strftime(RECORD_DAY_FORMAT))
        return days

    def check_detections(self) -> None:
        if (not self.devices or self.detection_worker is not None or self.close_pending or self.replay is not None
                or self.suspension_status() is not None):
            return
        selected = getattr(self, "selected_device", None)
        if selected is None or not self.camera_visible(selected.uid):
            return
        if isinstance(getattr(self, "selected_device", None), RtspCamera):
            return
        if self.stream_live and self.stream_worker is not None:
            self.stream_worker.request_detections(self.detection_days())
            return
        if self.stream_worker is not None or self.account_worker is not None:
            return
        self.detection_worker = DetectionWorker(
            self.selected_device,
            stored_camera_password(self.selected_device.uid) or "",
            self.detection_days(),
        )
        self.detection_worker.detections_listed.connect(self.on_detections_listed)
        self.detection_worker.failed.connect(self.on_detections_failed)
        self.detection_worker.finished.connect(self.on_detection_worker_finished)
        self.detection_worker.start()

    def on_detection_worker_finished(self) -> None:
        self.detection_worker = None
        if self.close_pending:
            self.close()
        elif self.pending_camera is not None and self.stream_worker is None:
            self.apply_pending_camera()

    def on_detections_listed(self, names: list[str]) -> None:
        if isinstance(getattr(self, "selected_device", None), RtspCamera):
            return
        setting = f"{DETECTION_SETTING}/{self.selected_device.uid}"
        last_seen = self.settings.value(setting, "", str)
        if not last_seen and not self.settings.contains(setting) and len(self.devices) == 1:
            last_seen = self.settings.value(DETECTION_SETTING, "", str)
        new_names = sorted(name for name in names if name > last_seen)
        if not new_names:
            return
        self.settings.setValue(setting, new_names[-1])
        self.settings.sync()
        if not last_seen:
            return
        latest = recording_time(new_names[-1])
        camera = self.selected_device
        message = f"{camera.name} \u00b7 {latest:%d/%m %H:%M:%S}"
        if len(new_names) > 1:
            message += f" ({len(new_names)} new detections)"
        self.notify_detection("Camera detection", message, lambda: self.open_card_detection(camera.uid, latest))
        self.show_notice(f"Detection at {latest:%d/%m %H:%M:%S}.")

    def on_detections_failed(self, message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    def on_local_detection_ready(self, event: DetectionEvent) -> None:
        if self.close_pending:
            return
        replay = self.local_replays.get(event.uid)
        if replay is not None:
            replay.refresh_recordings()
        if self.detections_window is not None:
            self.detections_window.add_detection(event)
        if not self.local_detection_enabled(event.uid):
            return
        description = ", ".join(event.classes)
        message = f"{event.camera} · {description} · {event.first:%d/%m %H:%M:%S}"
        self.notify_detection("Local camera detection", message, lambda: self.open_local_detection(event))
        self.show_notice(message)

    def on_local_detection_failed(self, message: str) -> None:
        if not self.close_pending:
            self.show_notice(message)

    def notify_detection(self, title: str, message: str, activate: Callable[[], None]) -> None:
        if not self.settings.value(DETECTION_NOTIFICATIONS_SETTING, False, bool):
            return
        self.notifier.notify(title, message, DETECTION_MESSAGE_MS, activate,
                             lambda: self.show_tray_message(title, message, activate))

    def show_tray_message(self, title: str, message: str, activate: Callable[[], None]) -> None:
        if self.tray is None:
            return
        self.tray_message_action = activate
        self.tray.showMessage(title, message, self.windowIcon(), DETECTION_MESSAGE_MS)

    def open_tray_message(self) -> None:
        if self.tray_message_action is not None:
            self.tray_message_action()

    def open_card_detection(self, uid: str, moment: datetime) -> None:
        camera = next((camera for camera in self.devices if camera.uid == uid), None)
        if camera is not None:
            self.open_camera_sd_replay(camera, moment)

    def open_local_detection(self, event: DetectionEvent) -> None:
        camera = next((camera for camera in self.devices if camera.uid == event.uid), None)
        if camera is None:
            return
        self.show_window()
        if camera.uid == getattr(getattr(self, "selected_device", None), "uid", None) or camera.uid in self.previews:
            self.open_local_replay(camera, event)
        else:
            self.pending_local_detection = event
            self.select_camera(self.device_accounts[camera.uid], camera.uid)

    def on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_window()

    def on_window_action_triggered(self) -> None:
        if self.isVisible():
            self.hide_to_tray()
            return
        self.show_window()

    def toggle_window(self) -> None:
        if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
            self.hide_to_tray()
            return
        self.show_window()

    def show_window(self) -> None:
        if self.isVisible():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        elif self.restore_fullscreen:
            self.showFullScreen()
        else:
            self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.stream_worker is not None:
            self.stream_worker.set_display(True)
        for preview in self.previews.values():
            preview.set_display(True)
        self.resume_live_if_idle()

    def resume_live_if_idle(self) -> None:
        if self.stream_worker is None and self.account_worker is None:
            self.reconnect()

    def hide_to_tray(self) -> None:
        self.close_replays()
        if self.stream_worker is not None:
            self.stream_worker.set_display(False)
        for preview in self.previews.values():
            preview.set_display(False)
        self.overlay_timer.stop()
        self.hide_overlay()
        self.restore_fullscreen = self.isFullScreen()
        self.hide()
        self.update_recording_badge()

    def continuous_recording_enabled(self) -> bool:
        return self.settings.value(CONTINUOUS_SETTING, True, bool)

    def camera_local_detection_enabled(self, uid: str) -> bool:
        return self.settings.value(f"{LOCAL_DETECTION_CAMERAS_SETTING}/{uid}", True, bool)

    def local_detection_enabled(self, uid: str | None = None) -> bool:
        return self.settings.value(LOCAL_DETECTION_SETTING, True, bool) and (
            uid is None or self.camera_local_detection_enabled(uid)
        )

    def camera_secondary_stream_enabled(self, uid: str) -> bool:
        return self.settings.value(f"{SECONDARY_STREAM_CAMERAS_SETTING}/{uid}", False, bool)

    def window_displayed(self) -> bool:
        return self.isVisible() and not self.isMinimized()

    def main_stream_enabled(self, uid: str) -> bool:
        return self.window_displayed() or not self.camera_secondary_stream_enabled(uid)

    def update_secondary_stream_menu(self) -> None:
        self.secondary_stream_menu.clear()
        cameras = [camera for camera in self.menu_devices() if vendor_connection_available(camera)]
        for camera in cameras:
            action = self.secondary_stream_menu.addAction(camera.name)
            action.setCheckable(True)
            action.setChecked(self.camera_secondary_stream_enabled(camera.uid))
            action.toggled.connect(lambda enabled, uid=camera.uid: self.set_camera_secondary_stream(uid, enabled))
        if not cameras:
            self.secondary_stream_menu.addAction("No cameras available").setEnabled(False)

    def apply_stream_quality(self) -> None:
        selected = getattr(self, "selected_device", None)
        if self.stream_worker is not None and selected is not None:
            self.stream_worker.set_main_stream(self.main_stream_enabled(selected.uid))
        for uid, preview in self.previews.items():
            preview.set_main_stream(self.main_stream_enabled(uid))

    def set_camera_secondary_stream(self, uid: str, enabled: bool) -> None:
        self.settings.setValue(f"{SECONDARY_STREAM_CAMERAS_SETTING}/{uid}", enabled)
        self.settings.sync()
        self.apply_stream_quality()

    def update_night_vision_menu(self) -> None:
        self.night_vision_menu.clear()
        cameras = [camera for camera in self.menu_devices() if night_vision_target(camera) is not None]
        for camera in cameras:
            schedule = night_vision_schedule(self.settings, camera.uid)
            label = camera.name if schedule is None else f"{camera.name} · {night_vision_label(schedule)}"
            self.night_vision_menu.addAction(f"{label}...").triggered.connect(
                lambda checked=False, value=camera: self.configure_night_vision(value)
            )
        if not cameras:
            self.night_vision_menu.addAction("No cameras with local video access").setEnabled(False)

    def configure_night_vision(self, camera: RtspCamera) -> None:
        dialog = NightVisionDialog(self, camera.name, night_vision_schedule(self.settings, camera.uid))
        if self.exec_camera_dialog(dialog) == QDialog.DialogCode.Accepted:
            schedule = dialog.schedule()
            setting = f"{NIGHT_VISION_SETTING}/{camera.uid}"
            if schedule is None:
                self.settings.remove(setting)
                self.night_vision_releases.add(camera.uid)
            else:
                self.settings.setValue(setting, NIGHT_VISION_SEPARATOR.join(
                    value.toString(NIGHT_VISION_TIME_FORMAT) for value in schedule
                ))
            self.settings.sync()
            self.night_vision_checks.pop(camera.uid, None)
            self.night_vision_failures.pop(camera.uid, None)
            self.apply_night_vision()
        dialog.deleteLater()

    def apply_night_vision(self) -> None:
        if self.close_pending or self.quit_requested:
            return
        now = QTime.currentTime()
        for camera in self.devices:
            target = night_vision_target(camera)
            schedule = night_vision_schedule(self.settings, camera.uid)
            if (target is None or camera.uid in self.night_vision_workers
                    or schedule is None and camera.uid not in self.night_vision_releases):
                continue
            forced = schedule is not None and night_vision_forced(schedule, now)
            check = self.night_vision_checks.get(camera.uid)
            if check is not None and time.monotonic() - check[1] < NIGHT_VISION_CHECK_SECONDS and (
                    check[0] == forced or camera.uid in self.night_vision_failures):
                continue
            worker = NightVisionWorker(camera.uid, target, forced)
            worker.completed.connect(self.on_night_vision_completed)
            worker.finished.connect(lambda uid=camera.uid: self.on_night_vision_finished(uid))
            self.night_vision_workers[camera.uid] = worker
            worker.start()

    def on_night_vision_completed(self, uid: str, forced: bool, changed: bool, error: str) -> None:
        self.night_vision_checks[uid] = forced, time.monotonic()
        name = next((camera.name for camera in self.devices if camera.uid == uid), uid)
        if error:
            if self.night_vision_failures.get(uid) != error:
                LOG.warning("%s forced night vision failed: %s", name, error)
                self.show_notice(f"{name}: {error}")
            self.night_vision_failures[uid] = error
            return
        self.night_vision_failures.pop(uid, None)
        if not forced:
            self.night_vision_releases.discard(uid)
        if changed:
            LOG.info("%s night vision %s.", name, "forced to black and white" if forced else "returned to automatic")

    def on_night_vision_finished(self, uid: str) -> None:
        worker = self.night_vision_workers.pop(uid, None)
        if worker is not None:
            worker.deleteLater()
        if self.close_pending:
            self.close()
        else:
            self.apply_night_vision()

    def sync_imou_clocks(self) -> None:
        if (self.close_pending or self.quit_requested or self.imou_clock_worker is not None
                or self.suspension_status() is not None or not self.settings.value(IMOU_CLOCK_SYNC_SETTING, True, bool)):
            return
        cameras = [(camera.uid, camera.name, target) for camera in self.visible_devices()
                   if (target := night_vision_target(camera)) is not None]
        if not cameras:
            return
        self.imou_clock_worker = ImouClockWorker(cameras)
        self.imou_clock_worker.finished.connect(self.on_imou_clocks_checked)
        self.imou_clock_worker.start()

    def on_imou_clocks_checked(self) -> None:
        self.imou_clock_worker.deleteLater()
        self.imou_clock_worker = None
        if self.close_pending:
            self.close()

    def standby_host(self) -> str:
        return self.settings.value(STANDBY_HOST_SETTING, "", str)

    def suspension_status(self) -> str | None:
        if self.standby:
            return STANDBY_STATUS.format(host=self.standby_host())
        return HIDDEN_PAUSE_STATUS if self.hidden_pause else None

    def configure_standby(self) -> None:
        dialog = StandbyHostDialog(self, self.standby_host())
        if self.exec_camera_dialog(dialog) == QDialog.DialogCode.Accepted and dialog.host() != self.standby_host():
            self.settings.setValue(STANDBY_HOST_SETTING, dialog.host())
            self.settings.sync()
            self.apply_standby_host()
        dialog.deleteLater()

    def apply_standby_host(self) -> None:
        self.stop_standby_probe()
        self.presence = HostPresence()
        if self.standby_host():
            self.set_standby(True)
            self.standby_timer.start(STANDBY_PROBE_MS)
            self.probe_standby_host()
        else:
            self.standby_timer.stop()
            self.set_standby(False)

    def probe_standby_host(self) -> None:
        if self.standby_probe.state() == QProcess.ProcessState.NotRunning:
            self.standby_probe.start(STANDBY_PROBE_COMMAND, [*STANDBY_PROBE_ARGUMENTS, self.standby_host()])

    def stop_standby_probe(self) -> None:
        self.standby_probe.blockSignals(True)
        self.standby_probe.kill()
        self.standby_probe.waitForFinished(STANDBY_PROBE_STOP_MS)
        self.standby_probe.blockSignals(False)

    def on_standby_probe_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self.set_standby(self.presence.observe(exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0))

    def on_standby_probe_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.set_standby(self.presence.observe(False))

    def set_standby(self, enabled: bool) -> None:
        if enabled == self.standby or self.close_pending or self.quit_requested:
            return
        self.standby = enabled
        LOG.info(STANDBY_STATUS.format(host=self.standby_host()) if enabled else "Standby ended.")
        self.apply_suspension()

    def update_hidden_pause(self) -> None:
        if self.window_displayed() or self.continuous_recording_enabled():
            self.hidden_pause_timer.stop()
            self.set_hidden_pause(False)
        elif not self.hidden_pause and not self.hidden_pause_timer.isActive():
            self.hidden_pause_timer.start(HIDDEN_PAUSE_DELAY_MS)

    def pause_hidden_window(self) -> None:
        if not self.window_displayed() and not self.continuous_recording_enabled():
            self.set_hidden_pause(True)

    def set_hidden_pause(self, enabled: bool) -> None:
        if enabled == self.hidden_pause or self.close_pending or self.quit_requested:
            return
        self.hidden_pause = enabled
        LOG.info(HIDDEN_PAUSE_STATUS if enabled else "Hidden window pause ended.")
        if enabled:
            self.close_replays()
        self.apply_suspension()

    def apply_suspension(self) -> None:
        status = self.suspension_status()
        for preview in self.previews.values():
            preview.set_suspended(status)
        if status is not None:
            if self.replay is None:
                self.stop_stream()
                self.set_status(status)
        elif self.stream_worker is not None:
            self.retry_pending = True
        elif self.replay is None:
            self.resume_live_if_idle()

    def update_local_detection_menu(self) -> None:
        self.local_detection_menu.clear()
        for camera in self.menu_devices():
            action = self.local_detection_menu.addAction(camera.name)
            action.setCheckable(True)
            action.setChecked(self.camera_local_detection_enabled(camera.uid))
            action.toggled.connect(lambda enabled, uid=camera.uid: self.set_camera_local_detection(uid, enabled))
        if not self.devices:
            self.local_detection_menu.addAction("No cameras available").setEnabled(False)

    def apply_local_detection_settings(self) -> None:
        selected = getattr(self, "selected_device", None)
        if self.stream_worker is not None and selected is not None:
            self.stream_worker.local_detection_enabled = self.local_detection_enabled(selected.uid)
        for uid, preview in self.previews.items():
            preview.set_local_detection(self.local_detection_enabled(uid))

    def set_camera_local_detection(self, uid: str, enabled: bool) -> None:
        self.settings.setValue(f"{LOCAL_DETECTION_CAMERAS_SETTING}/{uid}", enabled)
        self.settings.sync()
        self.apply_local_detection_settings()

    def set_local_detection(self, enabled: bool) -> None:
        self.settings.setValue(LOCAL_DETECTION_SETTING, enabled)
        self.settings.sync()
        self.apply_local_detection_settings()
        if hasattr(self, "local_detection_menu"):
            self.local_detection_menu.setEnabled(enabled)
        self.show_notice("Local detection on." if enabled else "Local detection off.")

    def set_continuous_recording(self, enabled: bool) -> None:
        self.settings.setValue(CONTINUOUS_SETTING, enabled)
        self.settings.sync()
        self.update_hidden_pause()
        if self.stream_worker is not None:
            self.stream_worker.set_continuous(enabled)
        for preview in self.previews.values():
            preview.set_continuous(enabled)
        self.show_notice("Continuous recording on." if enabled else "Continuous recording off.")

    def open_camera_replay(self) -> None:
        camera = getattr(self, "selected_device", None)
        if camera is not None and vendor_connection_available(camera):
            self.open_camera_sd_replay(camera)
        elif camera is not None:
            self.open_local_replay(camera)

    def open_local_replay(self, camera: AccountDevice | RtspCamera, event: DetectionEvent | None = None,
                          camera_recordings: bool = False) -> None:
        existing = self.local_replays.get(camera.uid)
        if existing is not None and existing.camera_recordings != camera_recordings:
            self.close_local_replay(camera.uid)
        if camera.uid in self.local_replays:
            if event is not None:
                self.local_replays[camera.uid].play_detection(event)
            self.local_replays[camera.uid].show_overlay()
            return
        selected = camera.uid == getattr(getattr(self, "selected_device", None), "uid", None)
        preview = self.previews.get(camera.uid)
        if not selected and preview is None:
            return
        stack = self.primary_video_stack if selected else preview.video_stack
        worker = self.stream_worker if selected else preview.worker
        try:
            replay = LocalReplayPane(camera, self.primary_pane if selected else preview, worker, event, camera_recordings,
                                     self.replay_live_return_ms())
        except OSError:
            self.show_notice("Unable to open camera recordings." if camera_recordings else "Unable to open local recordings.")
            return
        replay.live_requested.connect(lambda uid=camera.uid: self.close_local_replay(uid))
        replay.fullscreen_requested.connect(self.toggle_fullscreen)
        replay.video.reorder_enabled = len(self.visible_devices()) > 1
        replay.video.camera_dragged.connect(self.drag_camera)
        replay.video.camera_drop_requested.connect(self.drop_camera)
        self.local_replays[camera.uid] = replay
        if selected:
            self.hide_overlay()
        else:
            preview.hide_overlay()
        stack.addWidget(replay)
        stack.setCurrentWidget(replay)
        self.apply_video_fill()
        if isinstance(worker, (StreamWorker, RtspStreamWorker)):
            worker.set_display(False)
        replay.show()

    def close_local_replay(self, uid: str) -> None:
        replay = self.local_replays.pop(uid, None)
        if replay is None:
            return
        stack = self.primary_video_stack if uid == getattr(getattr(self, "selected_device", None), "uid", None) else (
            self.previews[uid].video_stack if uid in self.previews else None
        )
        replay.setParent(self)
        replay.hide()
        self.retired_replays.append(replay)
        replay.stopped.connect(lambda current=replay: self._local_replay_stopped(current))
        replay.stop()
        if stack is not None:
            stack.setCurrentIndex(0)
            stack.removeWidget(replay)
        if isinstance(replay.worker, (StreamWorker, RtspStreamWorker)):
            replay.worker.set_display(True)

    def close_local_replays(self) -> None:
        for uid in list(self.local_replays):
            self.close_local_replay(uid)

    def close_replays(self) -> None:
        self.exit_replay()
        self.close_local_replays()

    def _local_replay_stopped(self, replay: LocalReplayPane) -> None:
        self.retired_replays.remove(replay)
        replay.deleteLater()
        if self.close_pending:
            QTimer.singleShot(0, self.close)

    def open_camera_sd_replay(self, camera: AccountDevice | RtspCamera, start: datetime | None = None) -> None:
        if isinstance(camera, RtspCamera):
            self.open_local_replay(camera, camera_recordings=True)
            return
        username = self.device_accounts.get(camera.uid)
        if username is None:
            return
        if camera.uid == getattr(getattr(self, "selected_device", None), "uid", None):
            self.enter_replay(start)
            return
        self.pending_camera_replay = camera.uid
        self.pending_camera_replay_start = start
        self.select_camera(username, camera.uid)

    def open_recordings_folder(self) -> None:
        try:
            directory = continuous_directory()
        except OSError:
            self.show_notice("Unable to open the recordings folder.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def quit_application(self) -> None:
        self.quit_requested = True
        self.exit_replay(False)
        self.close()

    def save_rtsp_cameras(self) -> None:
        records = [
            {"uid": camera.uid, "name": camera.name, "url": camera.url, "transport": camera.transport,
             "provider": camera.provider, "username": camera.username,
             "device_uid": camera.device_uid, "lens": camera.lens}
            for camera in self.rtsp_cameras
        ]
        self.settings.setValue(RTSP_CAMERAS_SETTING, json.dumps(records))
        self.settings.sync()

    def camera_visible(self, uid: str) -> bool:
        selected = getattr(self, "selected_device", None)
        saved_uid = self.settings.value("camera/selected_uid", getattr(selected, "uid", ""), str)
        default = self.settings.value(MULTIVIEW_SETTING, True, bool) or uid == saved_uid
        return self.settings.value(f"{CAMERA_VISIBLE_SETTING}/{uid}", default, bool)

    def visible_devices(self) -> list[AccountDevice | RtspCamera]:
        return [camera for camera in self.ordered_devices() if self.camera_visible(camera.uid)]

    def displayed_devices(self) -> list[AccountDevice | RtspCamera]:
        visible = self.visible_devices()
        return [camera for camera in visible if camera.uid == self.solo_uid] or visible

    def toggle_solo_camera(self, uid: str) -> None:
        if self.solo_uid == uid:
            self.leave_solo_camera()
            return
        visible = self.visible_devices()
        if len(visible) < 2 or uid not in {camera.uid for camera in visible}:
            return
        if self.solo_uid is None:
            self.solo_fullscreen = not self.isFullScreen()
            if self.solo_fullscreen:
                self.toggle_fullscreen()
        self.solo_uid = uid
        self.sync_previews()

    def leave_solo_camera(self) -> None:
        if self.solo_fullscreen and self.isFullScreen():
            self.toggle_fullscreen()
        self.end_solo_camera()

    def end_solo_camera(self) -> None:
        if self.solo_uid is None:
            return
        self.solo_uid = None
        self.solo_fullscreen = False
        self.sync_previews()

    def save_camera_visibility(self, visibility: dict[str, bool]) -> None:
        for camera in self.devices:
            setting = f"{CAMERA_VISIBLE_SETTING}/{camera.uid}"
            if not self.settings.contains(setting):
                self.settings.setValue(setting, self.camera_visible(camera.uid))
        for uid, enabled in visibility.items():
            self.settings.setValue(f"{CAMERA_VISIBLE_SETTING}/{uid}", enabled)
        self.settings.remove(MULTIVIEW_SETTING)
        self.settings.sync()

    def set_camera_visible(self, uid: str, enabled: bool) -> None:
        if uid in self.device_accounts:
            self.apply_camera_visibility({uid: enabled})

    def apply_camera_visibility(self, visibility: dict[str, bool]) -> None:
        selected = getattr(self, "selected_device", None)
        selected_was_visible = selected is not None and self.camera_visible(selected.uid)
        self.save_camera_visibility(visibility)
        if self.pending_camera is not None and not visibility.get(self.pending_camera[1], True):
            self.pending_camera = None
        if not selected_was_visible or not self.camera_visible(selected.uid):
            remaining = self.visible_devices()
            if remaining:
                camera = remaining[0]
                self.select_camera(self.device_accounts[camera.uid], camera.uid)
            else:
                self.pending_camera = None
                self.pending_camera_replay = None
                self.pending_camera_replay_start = None
                self.pending_selection_start = None
                self.pending_replay = None
                self.exit_replay(False)
                if selected is not None:
                    self.close_local_replay(selected.uid)
                self.stop_stream()
                self.disable_live_controls()
                self.set_status(NO_VISIBLE_CAMERAS_MESSAGE)
        self.sync_previews()

    def camera_layout(self) -> str:
        value = self.settings.value(MULTIVIEW_LAYOUT_SETTING, "horizontal", str)
        return value if value in CAMERA_LAYOUT_VALUES else "horizontal"

    def effective_camera_layout(self) -> str:
        preferred = self.camera_layout()
        if preferred == "grid" or not self.isVisible() or len(self.visible_devices()) < 2:
            return preferred
        available = self.available_area()
        if self.width() >= available.width() * 0.85 and self.width() > self.height() * 1.5:
            return "horizontal"
        if self.height() >= available.height() * 0.85 and self.height() > self.width() * 0.8:
            return "vertical"
        return preferred

    def set_camera_layout(self, value: str) -> None:
        if value not in CAMERA_LAYOUT_VALUES:
            return
        self.settings.setValue(MULTIVIEW_LAYOUT_SETTING, value)
        self.settings.sync()
        self.sync_previews()

    def current_mosaic(self) -> tuple[int, list[tuple[int, int, int, int]]] | None:
        if (not self.fullscreen_mosaic or self.solo_uid is not None or self.isMinimized()
                or self.effective_camera_layout() != "grid"):
            return None
        displayed = self.displayed_devices()
        area = self.mosaic_area()
        if len(displayed) != len(self.visible_devices()) or area is None:
            return None
        return mosaic_grid(len(displayed), area.width(), area.height(), not self.isFullScreen())

    def camera_grid_dimensions(self) -> tuple[int, int]:
        count = len(self.visible_devices())
        layout = self.effective_camera_layout()
        if not count or len(self.displayed_devices()) < count:
            return 1, 1
        mosaic = self.current_mosaic()
        if mosaic is not None:
            return mosaic[0], mosaic[0]
        if layout == "grid":
            return CAMERA_GRID_COLUMNS, max(CAMERA_GRID_MIN_ROWS, math.ceil(count / CAMERA_GRID_COLUMNS))
        columns = 1 if layout == "vertical" or count == 1 else CAMERA_GRID_COLUMNS
        return columns, math.ceil(count / columns)

    def update_camera_mask(self) -> None:
        self.video_grid.activate()
        self.align_fullscreen_videos()
        self.place_video_overlays()
        count = len(self.visible_devices())
        if self.isFullScreen() or self.effective_camera_layout() != "grid" or not count:
            self.clearMask()
            return
        columns, rows = self.camera_grid_dimensions()
        if count == columns * rows:
            self.clearMask()
            return
        offset = self.centralWidget().mapTo(self, QPoint())
        region = QRegion(self.rect()).subtracted(QRegion(self.video_grid.geometry().translated(offset)))
        for index in range(count):
            row, column = divmod(index, columns)
            cell = self.video_grid.cellRect(row, column)
            region = region.united(QRegion(cell.translated(offset)))
            if column:
                region = region.united(QRegion(cell.united(self.video_grid.cellRect(row, column - 1)).translated(offset)))
            if row:
                region = region.united(QRegion(cell.united(self.video_grid.cellRect(row - 1, column)).translated(offset)))
        if region != self.mask():
            self.setMask(region)

    def camera_order_setting(self) -> str:
        if self.isFullScreen():
            return CAMERA_FULLSCREEN_ORDER_SETTING
        return CAMERA_DOCKED_ORDER_SETTING if self.window_docked() else CAMERA_ORDER_SETTING

    def ordered_devices(self) -> list[AccountDevice | RtspCamera]:
        candidates = {
            CAMERA_FULLSCREEN_ORDER_SETTING: (CAMERA_FULLSCREEN_ORDER_SETTING,),
            CAMERA_DOCKED_ORDER_SETTING: (CAMERA_DOCKED_ORDER_SETTING, CAMERA_FULLSCREEN_ORDER_SETTING),
            CAMERA_ORDER_SETTING: (),
        }[self.camera_order_setting()]
        key = next((key for key in candidates if self.settings.contains(key)), CAMERA_ORDER_SETTING)
        try:
            saved = json.loads(self.settings.value(key, "[]", str))
        except (ValueError, TypeError):
            saved = []
        order = {uid: index for index, uid in enumerate(saved) if isinstance(uid, str)} if isinstance(saved, list) else {}
        return sorted(self.devices, key=lambda camera: order.get(camera.uid, len(order)))

    def swap_cameras(self, source_uid: str, target_uid: str) -> None:
        order = [camera.uid for camera in self.ordered_devices()]
        if source_uid not in order or target_uid not in order or source_uid == target_uid:
            return
        source_index = order.index(source_uid)
        target_index = order.index(target_uid)
        order[source_index], order[target_index] = order[target_index], order[source_index]
        self.settings.setValue(self.camera_order_setting(), json.dumps(order))
        self.settings.sync()
        self.sync_previews()

    def drag_camera(self, source_uid: str, offset: QPoint) -> None:
        slack = self.fullscreen_video_slack()
        if not slack or source_uid not in {camera.uid for camera in self.visible_devices()}:
            return
        top = fullscreen_alignment_top(self.fullscreen_alignment(), slack) + offset.y()
        alignment = nearest_fullscreen_alignment(slack, top)
        if alignment != self.dragged_alignment:
            self.dragged_alignment = alignment
            self.update_camera_mask()

    def drop_camera(self, source_uid: str, position: QPoint) -> None:
        alignment, self.dragged_alignment = self.dragged_alignment, None
        visible = self.visible_devices()
        if self.isVisible() and len(visible) > 1 and source_uid in {camera.uid for camera in visible}:
            selected_uid = getattr(getattr(self, "selected_device", None), "uid", None)
            for camera in visible:
                pane = self.primary_pane if camera.uid == selected_uid else self.previews.get(camera.uid)
                if (camera.uid != source_uid and pane is not None and pane.isVisible()
                        and QRect(pane.mapToGlobal(QPoint()), pane.size()).contains(position)):
                    self.swap_cameras(source_uid, camera.uid)
                    return
            if alignment is not None:
                cameras, layout = self.current_camera_view()
                save_fullscreen_alignment(self.settings, layout, cameras, alignment)
        if alignment is not None:
            self.update_camera_mask()

    def fullscreen_alignment(self) -> str:
        cameras, layout = self.current_camera_view()
        return load_fullscreen_alignment(self.settings, layout, cameras)

    def fullscreen_video_slack(self) -> int:
        self.video_grid.activate()
        if not self.isFullScreen() or not self.visible_devices():
            return 0
        area = self.video_grid.geometry()
        columns, rows = self.camera_grid_dimensions()
        height = rows * round(area.width() / columns * VIDEO_ASPECT_HEIGHT / VIDEO_ASPECT_WIDTH)
        return max(0, area.height() - height)

    def align_fullscreen_videos(self) -> None:
        slack = self.fullscreen_video_slack()
        top = fullscreen_alignment_top(self.dragged_alignment or self.fullscreen_alignment(), slack)
        margins = QMargins(0, top, 0, slack - top)
        if self.video_grid.contentsMargins() != margins:
            self.video_grid.setContentsMargins(margins)
            self.video_grid.activate()
            self.layout().activate()

    def _retire_preview(self, preview: CameraPreview) -> None:
        self.close_local_replay(preview.camera.uid)
        self.video_grid.removeWidget(preview)
        preview.hide()
        self.retired_previews.append(preview)
        preview.stopped.connect(lambda current=preview: self._preview_stopped(current))
        preview.stop()

    def _preview_stopped(self, preview: CameraPreview) -> None:
        self.retired_previews.remove(preview)
        preview.deleteLater()
        if self.pending_selection_start is not None and self.pending_selection_start[0] == preview.camera.uid:
            QTimer.singleShot(0, self._finish_selected_camera)
        elif not self.close_pending and self.camera_visible(preview.camera.uid):
            QTimer.singleShot(0, self.sync_previews)
        if self.close_pending and self.stream_worker is None and self.account_worker is None:
            QTimer.singleShot(0, self.close)

    def _finish_selected_camera(self) -> None:
        pending = self.pending_selection_start
        self.pending_selection_start = None
        start = self.pending_camera_replay_start
        self.pending_camera_replay_start = None
        if (pending is None or self.close_pending
                or getattr(getattr(self, "selected_device", None), "uid", None) != pending[0]
                or not self.camera_visible(pending[0])):
            return
        if pending[1]:
            self.enter_replay(start)
        else:
            self.watch_live()

    def sync_previews(self) -> None:
        if self.quit_requested or self.close_pending:
            return
        selected = getattr(self, "selected_device", None)
        visible = self.visible_devices()
        if len(visible) < 2 or self.solo_uid not in {camera.uid for camera in visible}:
            self.solo_uid = None
            self.solo_fullscreen = False
        displayed = {camera.uid for camera in self.displayed_devices()}
        self.video.camera_uid = selected.uid if selected is not None else ""
        self.video.reorder_enabled = len(displayed) > 1
        self.corner_overlay.set_view(len(visible) > 1, selected is not None and selected.uid == self.solo_uid)
        for replay in self.local_replays.values():
            replay.video.reorder_enabled = self.video.reorder_enabled
        self.placed_order = tuple(camera.uid for camera in visible)
        cameras = [camera for camera in visible if selected is None or camera.uid != selected.uid]
        layout = self.effective_camera_layout()
        changed = len(cameras) != len(self.previews) or layout != self.preview_layout
        desired = {camera.uid for camera in cameras}
        for uid, preview in list(self.previews.items()):
            if uid not in desired:
                del self.previews[uid]
                self._retire_preview(preview)
        self.video_grid.removeWidget(self.primary_pane)
        self.primary_pane.setVisible(selected is not None and selected.uid in displayed)
        self.video_grid.removeWidget(self.empty_camera_label)
        self.empty_camera_label.setVisible(not visible)
        if not visible:
            self.video_grid.addWidget(self.empty_camera_label, 0, 0)
        columns, rows = self.camera_grid_dimensions()
        for column in range(max(columns, self.video_grid.columnCount())):
            self.video_grid.setColumnStretch(column, 1 if column < columns else 0)
        for row in range(max(rows, self.video_grid.rowCount())):
            self.video_grid.setRowStretch(row, 1 if row < rows else 0)
        mosaic = self.current_mosaic()
        if mosaic is not None:
            cells = iter(mosaic[1])
        else:
            cells = iter((row, column, 1, 1) for row, column in (divmod(index, columns) for index in range(len(displayed))))
        for camera in visible:
            shown = camera.uid in displayed
            row, column, rowspan, colspan = next(cells) if shown else (0, 0, 1, 1)
            if selected is not None and camera.uid == selected.uid:
                if shown:
                    self.video_grid.addWidget(self.primary_pane, row, column, rowspan, colspan)
                continue
            preview = self.previews.get(camera.uid)
            if preview is None:
                if any(retired.camera.uid == camera.uid for retired in self.retired_previews):
                    continue
                preview = CameraPreview(
                    camera, self.continuous_recording_enabled(), self.settings,
                    self.local_detection_enabled(camera.uid), self.local_detection_ready.emit,
                    self.local_detection_failed.emit,
                )
                preview.video.camera_dragged.connect(self.drag_camera)
                preview.video.camera_drop_requested.connect(self.drop_camera)
                preview.replay_requested.connect(self.open_local_replay)
                preview.camera_replay_requested.connect(self.open_camera_sd_replay)
                preview.fullscreen_requested.connect(self.toggle_fullscreen)
                preview.solo_requested.connect(lambda uid=camera.uid: self.toggle_solo_camera(uid))
                self.previews[camera.uid] = preview
                if shown:
                    self.video_grid.addWidget(preview, row, column, rowspan, colspan)
                preview.setVisible(shown)
                preview.set_main_stream(self.main_stream_enabled(camera.uid))
                preview.set_suspended(self.suspension_status())
            elif shown:
                self.video_grid.addWidget(preview, row, column, rowspan, colspan)
                preview.show()
            else:
                self.video_grid.removeWidget(preview)
                preview.hide()
            preview.video.reorder_enabled = self.video.reorder_enabled
            preview.corner_overlay.set_view(len(visible) > 1, camera.uid == self.solo_uid)
        self.preview_layout = layout
        self.apply_video_fill()
        self.camera_mask_timer.start(0)
        if len(cameras) == 1 and layout == "horizontal" and self.width() < 1120:
            self.resize(1120, self.height())
        if changed:
            self.aspect_fitted = False
            if self.isVisible():
                QTimer.singleShot(0, self.fit_video_aspect)

    def add_rtsp_camera(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Add RTSP camera")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        name = QLineEdit()
        name.setPlaceholderText("Entrance")
        url = QLineEdit()
        url.setPlaceholderText("rtsp://camera-host:554/stream")
        transport = QComboBox()
        transport.addItems(["TCP", "UDP"])
        form.addRow("Name", name)
        form.addRow("RTSP URL", url)
        form.addRow("Transport", transport)
        layout.addLayout(form)
        error = QLabel()
        error.setStyleSheet("color: #bd4242;")
        layout.addWidget(error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)

        def accept_camera() -> None:
            if not name.text().strip():
                error.setText("Enter a camera name.")
                name.setFocus()
            elif not valid_rtsp_url(url.text().strip()):
                error.setText("Enter an RTSP URL without embedded credentials.")
                url.setFocus()
            else:
                dialog.accept()

        buttons.accepted.connect(accept_camera)
        if self.exec_camera_dialog(dialog) != QDialog.DialogCode.Accepted:
            return
        camera = RtspCamera(
            f"rtsp:{uuid.uuid4().hex}", name.text().strip(), url.text().strip(),
            transport.currentText().lower(),
        )
        self.register_rtsp_camera(camera)

    def add_imou_camera(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Imou Life camera (local)")
        layout = QVBoxLayout(dialog)
        form = ImouCameraForm()
        name, address, port, channel, username, password = (
            form.name, form.address, form.port, form.channel, form.username, form.password,
        )
        layout.addLayout(form)
        error = QLabel()
        error.setStyleSheet("color: #bd4242;")
        layout.addWidget(error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)
        uid = f"rtsp:{uuid.uuid4().hex}"

        def accept_camera() -> None:
            if not name.text().strip():
                error.setText("Enter a camera name.")
                name.setFocus()
                return
            try:
                imou_rtsp_url(address.text().strip(), port.value(), channel.value())
            except ValueError:
                error.setText("Enter a valid local camera IP address.")
                address.setFocus()
                return
            if not username.text().strip() or not password.text():
                error.setText("Enter the camera username and device password.")
                (username if not username.text().strip() else password).setFocus()
                return
            if not save_device_secret(IMOU_PROVIDER, uid, password.text(), "Imou camera device password"):
                error.setText("Unable to save the device password in the desktop keyring.")
                return
            dialog.accept()

        buttons.accepted.connect(accept_camera)
        if self.exec_camera_dialog(dialog) != QDialog.DialogCode.Accepted:
            return
        camera = RtspCamera(
            uid, name.text().strip(), imou_rtsp_url(address.text().strip(), port.value(), channel.value()),
            "tcp", IMOU_PROVIDER, username.text().strip(),
        )
        self.register_rtsp_camera(camera)

    def configure_imou_local(self, camera: RtspCamera) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Local video access · {camera.name}")
        layout = QVBoxLayout(dialog)
        enabled = QCheckBox("Use local video instead of Imou cloud video")
        enabled.setChecked(True)
        layout.addWidget(enabled)
        form = ImouCameraForm(camera)
        form.name.setReadOnly(True)
        layout.addLayout(form)
        encrypted = QCheckBox("TLS encryption is enabled on the camera")
        encrypted.setChecked(camera.local_connection is None or bool(camera.local_connection.certificate_sha256))
        layout.addWidget(encrypted)
        error = QLabel()
        error.setWordWrap(True)
        error.setStyleSheet("color: #bd4242;")
        layout.addWidget(error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)

        def accept_connection() -> None:
            try:
                records = json.loads(self.settings.value(IMOU_LOCAL_CONNECTIONS_SETTING, "{}", str))
                if not isinstance(records, dict):
                    raise ValueError("The saved local camera configuration is invalid.")
                if enabled.isChecked():
                    url = form.local_url()
                    if not form.username.text().strip() or not form.password.text():
                        error.setText("Enter the camera username and device password.")
                        (form.username if not form.username.text().strip() else form.password).setFocus()
                        return
                    certificate = rtsp_certificate_sha256(url) if encrypted.isChecked() else ""
                    connection = LocalRtspConnection(url, form.username.text().strip(), certificate)
                    if not save_device_secret(IMOU_PROVIDER, camera.uid, form.password.text(), "Imou camera device password"):
                        raise OSError("Unable to save the camera password in the desktop keyring.")
                    records[camera.uid] = asdict(connection)
                else:
                    records.pop(camera.uid, None)
                self.settings.setValue(IMOU_LOCAL_CONNECTIONS_SETTING, json.dumps(records))
                self.settings.sync()
                dialog.accept()
            except (OSError, TypeError, ValueError) as ex:
                error.setText(str(ex))
                form.address.setFocus()

        buttons.accepted.connect(accept_connection)
        if self.exec_camera_dialog(dialog) != QDialog.DialogCode.Accepted:
            return
        account = camera.imou_account
        cameras = [imou_account_camera(account, value.imou_device, self.settings)
                   for value in self.imou_cameras if value.imou_account.app_id == account.app_id]
        self.replace_imou_cameras(account, cameras)
        self.save_imou_accounts()
        self.sync_previews()
        self.resume_live_if_idle()

    def register_rtsp_camera(self, camera: RtspCamera) -> None:
        self.rtsp_cameras.append(camera)
        self.devices.append(camera)
        self.device_accounts[camera.uid] = RTSP_ACCOUNT
        self.save_rtsp_cameras()
        self.select_camera(RTSP_ACCOUNT, camera.uid)

    def remove_selected_rtsp_camera(self) -> None:
        camera = getattr(self, "selected_device", None)
        if not isinstance(camera, RtspCamera):
            return
        if (camera.provider == IMOU_PROVIDER and stored_secret(IMOU_PROVIDER, camera.uid) is not None
                and not clear_device_secret(IMOU_PROVIDER, camera.uid)):
            self.show_notice("Unable to remove the Imou password from the desktop keyring.")
            return
        self.rtsp_cameras.remove(camera)
        self.devices.remove(camera)
        self.device_accounts.pop(camera.uid, None)
        self.save_rtsp_cameras()
        self.settings.remove(f"{RTSP_SOUND_SETTING}/{camera.uid}")
        self.settings.remove(f"{CAMERA_VISIBLE_SETTING}/{camera.uid}")
        self.settings.remove(f"{LOCAL_DETECTION_CAMERAS_SETTING}/{camera.uid}")
        self.settings.remove(f"{LOCAL_MOTION_AREA_SETTING}/{camera.uid}")
        self.settings.remove("camera/selected_uid")
        self.settings.remove("camera/selected_account")
        self.settings.sync()
        remaining = self.visible_devices()
        if remaining:
            replacement = remaining[0]
            self.select_camera(self.device_accounts[replacement.uid], replacement.uid)
        else:
            self.stop_stream()
            if self.devices:
                self.selected_device = self.devices[0]
            else:
                del self.selected_device
            self.sync_previews()
            self.set_status(NO_VISIBLE_CAMERAS_MESSAGE if self.devices else "No cameras available.")

    def remove_selected_v380_camera(self) -> None:
        camera = getattr(self, "selected_device", None)
        if not isinstance(camera, RtspCamera) or camera.provider != V380_PROVIDER:
            return
        device_uid = camera.device_uid
        if stored_secret(V380_PROVIDER, device_uid) is not None and not clear_device_secret(V380_PROVIDER, device_uid):
            self.show_notice("Unable to remove the V380 password from the desktop keyring.")
            return
        lenses = [value for value in self.rtsp_cameras if value.device_uid == device_uid]
        for value in lenses:
            self.rtsp_cameras.remove(value)
            self.devices.remove(value)
            self.device_accounts.pop(value.uid, None)
            self.settings.remove(f"{RTSP_SOUND_SETTING}/{value.uid}")
            self.settings.remove(f"{CAMERA_VISIBLE_SETTING}/{value.uid}")
            self.settings.remove(f"{LOCAL_DETECTION_CAMERAS_SETTING}/{value.uid}")
            self.settings.remove(f"{LOCAL_MOTION_AREA_SETTING}/{value.uid}")
        try:
            v380.remove_config(device_uid)
        except OSError:
            pass
        self.save_rtsp_cameras()
        self.settings.remove("camera/selected_uid")
        self.settings.remove("camera/selected_account")
        self.settings.sync()
        remaining = self.visible_devices()
        if remaining:
            replacement = remaining[0]
            self.select_camera(self.device_accounts[replacement.uid], replacement.uid)
        else:
            self.stop_stream()
            if self.devices:
                self.selected_device = self.devices[0]
            else:
                del self.selected_device
            self.sync_previews()
            self.set_status(NO_VISIBLE_CAMERAS_MESSAGE if self.devices else "No cameras available.")

    def camera_source_actions(self) -> tuple[Callable[[], None], ...]:
        return (self.change_account, self.add_rtsp_camera, self.add_imou_camera,
                self.add_imou_account, self.add_v380_camera)

    def add_v380_camera(self) -> None:
        self.show_window_without_stream()
        dialog = QDialog(self)
        dialog.setWindowTitle("Add V380 camera")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        name = QLineEdit()
        name.setPlaceholderText("Maison")
        cameras = QComboBox()
        found = v380.discover()
        for camera in found:
            cameras.addItem(f"{camera.did} · {camera.address}", camera)
        cameras.setEditable(False)
        username = QLineEdit("admin")
        password = QLineEdit()
        password.setEchoMode(QLineEdit.EchoMode.Password)
        password.setPlaceholderText("Device password")
        form.addRow("Name", name)
        form.addRow("Camera", cameras if found else QLabel("No V380 camera found on the network."))
        form.addRow("Camera username", username)
        form.addRow("Device password", password)
        layout.addLayout(form)
        error = QLabel()
        error.setWordWrap(True)
        error.setStyleSheet("color: #bd4242;")
        layout.addWidget(error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)

        def accept_camera() -> None:
            if not name.text().strip():
                error.setText("Enter a camera name.")
                name.setFocus()
                return
            if not found:
                error.setText("No V380 camera was found on the network.")
                return
            if not username.text().strip() or not password.text():
                error.setText("Enter the camera username and device password.")
                return
            dialog.accept()

        buttons.accepted.connect(accept_camera)
        if self.exec_camera_dialog(dialog) != QDialog.DialogCode.Accepted:
            dialog.deleteLater()
            return
        discovered = cameras.currentData()
        device_uid = v380_device_uid(discovered.did)
        try:
            if not v380_credentials_valid(discovered, username.text().strip(), password.text()):
                self.show_notice("The V380 camera rejected these credentials.")
                dialog.deleteLater()
                return
            v380.store_config(device_uid, v380.V380Config(
                did=discovered.did, address=discovered.address, username=username.text().strip()))
            if not save_device_secret(V380_PROVIDER, device_uid, password.text(), V380_SECRET_LABEL):
                raise OSError("Unable to save the device password in the desktop keyring.")
        except OSError as ex:
            self.show_notice(str(ex))
            dialog.deleteLater()
            return
        dialog.deleteLater()
        lenses = v380_cameras(discovered.did, name.text().strip(), username.text().strip())
        for camera in lenses:
            self.rtsp_cameras.append(camera)
            self.devices.append(camera)
            self.device_accounts[camera.uid] = RTSP_ACCOUNT
        self.save_rtsp_cameras()
        self.select_camera(RTSP_ACCOUNT, lenses[0].uid)

    def save_imou_accounts(self) -> None:
        self.settings.setValue(IMOU_ACCOUNTS_SETTING, json.dumps([asdict(account) for account in self.imou_accounts]))
        self.settings.setValue(IMOU_CAMERAS_SETTING, json.dumps([
            {"app_id": camera.imou_account.app_id, "device": asdict(camera.imou_device)}
            for camera in self.imou_cameras
        ]))
        self.settings.sync()

    def add_imou_account(self, account: ImouAccount | bool | None = None) -> None:
        if self.imou_dialog is not None:
            self.imou_dialog.raise_()
            self.imou_dialog.activateWindow()
            return
        if self.imou_worker is not None:
            self.show_notice(IMOU_LOADING_MESSAGE)
            return
        self.show_window_without_stream()
        dialog = ImouAccountDialog(self, account if isinstance(account, ImouAccount) else None)
        self.imou_dialog = dialog
        dialog.credentials_submitted.connect(self.start_imou_lookup)
        try:
            self.exec_camera_dialog(dialog)
        finally:
            self.imou_dialog = None
            dialog.secret.clear()
            dialog.deleteLater()

    def start_imou_lookup(self, account: ImouAccount, secret: str = "") -> None:
        if self.imou_worker is not None:
            if self.imou_dialog is not None:
                self.imou_dialog.show_error(IMOU_LOADING_MESSAGE)
            return
        self.imou_worker = ImouAccountWorker(account, secret or None)
        self.imou_worker.devices_found.connect(self.on_imou_devices_found)
        self.imou_worker.failed.connect(self.on_imou_failed)
        self.imou_worker.finished.connect(self.on_imou_finished)
        self.imou_worker.start()

    def on_imou_devices_found(self, devices: list[ImouDevice]) -> None:
        if self.close_pending or self.quit_requested:
            return
        account = self.imou_worker.account
        self.imou_accounts = [value for value in self.imou_accounts if value.app_id != account.app_id] + [account]
        try:
            cameras = [imou_account_camera(account, device, self.settings) for device in devices]
        except ValueError as ex:
            self.on_imou_failed(str(ex))
            return
        self.replace_imou_cameras(account, cameras)
        self.save_imou_accounts()
        if self.imou_dialog is not None:
            self.imou_dialog.accept()
        self.show_notice(f"Found {len(cameras)} Imou camera(s).")

    def replace_imou_cameras(self, account: ImouAccount, cameras: list[RtspCamera]) -> None:
        previous = {camera.uid: camera for camera in self.imou_cameras if camera.imou_account.app_id == account.app_id}
        current = {camera.uid: camera for camera in cameras}
        changed = {uid for uid, camera in previous.items() if current.get(uid) != camera}
        for uid in changed:
            self.close_local_replay(uid)
            if uid in self.previews:
                self._retire_preview(self.previews.pop(uid))
        self.imou_cameras = [camera for camera in self.imou_cameras if camera.uid not in previous] + cameras
        self.devices = [camera for camera in self.devices if camera.uid not in previous] + cameras
        for uid in previous:
            self.device_accounts.pop(uid, None)
        self.device_accounts.update({camera.uid: RTSP_ACCOUNT for camera in cameras})
        selected = getattr(self, "selected_device", None)
        if selected is not None and selected.uid in changed:
            replacement = current.get(selected.uid) or next(iter(self.visible_devices()), None)
            if replacement is not None:
                self.pending_camera = (self.device_accounts[replacement.uid], replacement.uid)
            self.stop_stream()
            if self.stream_worker is None:
                if self.pending_camera is not None:
                    self.apply_pending_camera()
                elif not self.devices:
                    del self.selected_device
        elif selected is not None and selected.uid in current:
            self.selected_device = current[selected.uid]

    def on_imou_failed(self, message: str) -> None:
        if self.close_pending or self.quit_requested:
            return
        if self.imou_dialog is not None:
            self.imou_dialog.show_error(message)
        else:
            self.show_notice(message)

    def on_imou_finished(self) -> None:
        worker = self.imou_worker
        self.imou_worker = None
        if worker is not None:
            worker.deleteLater()
        if self.close_pending:
            self.close()
        elif self.imou_queue:
            self.start_imou_lookup(self.imou_queue.pop(0))
        elif self.account_worker is None:
            if self.devices:
                selected = getattr(self, "selected_device", None)
                if selected is None or selected.uid not in self.device_accounts:
                    self.on_account_finished()
                else:
                    self.sync_previews()
                    if self.stream_worker is None:
                        self.watch_live()
            else:
                self.set_status("No cameras available.")

    def refresh_imou_accounts(self) -> None:
        if self.imou_worker is None and self.imou_accounts:
            self.imou_queue = list(self.imou_accounts)
            self.start_imou_lookup(self.imou_queue.pop(0))

    def remove_imou_account(self, account: ImouAccount) -> None:
        if self.imou_worker is not None:
            self.show_notice(IMOU_LOADING_MESSAGE)
            return
        removed = [camera for camera in self.imou_cameras if camera.imou_account.app_id == account.app_id]
        try:
            records = json.loads(self.settings.value(IMOU_LOCAL_CONNECTIONS_SETTING, "{}", str))
            if not isinstance(records, dict):
                raise ValueError()
        except (TypeError, ValueError):
            self.show_notice("The saved local camera configuration is invalid.")
            return
        identifiers = [(IMOU_ACCOUNT_PROVIDER, account.app_id)] + [(IMOU_PROVIDER, camera.uid) for camera in removed]
        cleared = []
        for category, identifier in identifiers:
            secret = stored_secret(category, identifier)
            if secret is None:
                continue
            if not clear_device_secret(category, identifier):
                restored = all([save_device_secret(provider, uid, value, "Imou camera credential")
                                for provider, uid, value in cleared])
                self.show_notice("Unable to remove the Imou credentials from the desktop keyring." if restored
                                 else "Unable to restore the Imou credentials. Configure the account and local access again.")
                return
            cleared.append((category, identifier, secret))
        for camera in removed:
            records.pop(camera.uid, None)
        self.settings.setValue(IMOU_LOCAL_CONNECTIONS_SETTING, json.dumps(records))
        self.replace_imou_cameras(account, [])
        self.imou_accounts = [value for value in self.imou_accounts if value.app_id != account.app_id]
        for camera in removed:
            self.settings.remove(f"{RTSP_SOUND_SETTING}/{camera.uid}")
            self.settings.remove(f"{CAMERA_VISIBLE_SETTING}/{camera.uid}")
            self.settings.remove(f"{LOCAL_DETECTION_CAMERAS_SETTING}/{camera.uid}")
            self.settings.remove(f"{LOCAL_MOTION_AREA_SETTING}/{camera.uid}")
        self.save_imou_accounts()
        self.sync_previews()

    def center_camera_dialog(self, dialog: QDialog) -> None:
        parent_frame = self.frameGeometry()
        screen = QApplication.screenAt(parent_frame.center()) or self.screen()
        dialog.setScreen(screen)
        dialog.adjustSize()
        frame = dialog.frameGeometry()
        frame.moveCenter(parent_frame.center())
        available = screen.availableGeometry()
        frame.moveLeft(max(available.left(), min(frame.left(), available.right() - frame.width() + 1)))
        frame.moveTop(max(available.top(), min(frame.top(), available.bottom() - frame.height() + 1)))
        dialog.move(frame.topLeft())

    def exec_camera_dialog(self, dialog: QDialog) -> int:
        self.center_camera_dialog(dialog)
        placement = DialogPlacement(self, dialog, lambda: self.center_camera_dialog(dialog))
        try:
            return dialog.exec()
        finally:
            placement.stop()

    def setup_cameras(self) -> None:
        self.show_window_without_stream()
        dialog = QDialog(self)
        dialog.setWindowTitle("Add camera")
        layout = QVBoxLayout(dialog)
        sources = QComboBox()
        sources.addItems(CAMERA_SOURCE_LABELS)
        form = QFormLayout()
        form.addRow("Camera source", sources)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if self.exec_camera_dialog(dialog) == QDialog.DialogCode.Accepted:
            self.camera_source_actions()[sources.currentIndex()]()
        dialog.deleteLater()

    def change_account(self) -> None:
        if self.account_dialog is not None:
            self.account_dialog.raise_()
            self.account_dialog.activateWindow()
            return
        if self.account_worker is not None:
            self.show_notice(ACCOUNT_LOADING_MESSAGE)
            return
        self.show_window_without_stream()
        dialog = AccountDialog(self, self.account_username)
        self.account_dialog = dialog
        dialog.credentials_submitted.connect(self.start_account_lookup)
        try:
            self.exec_camera_dialog(dialog)
        finally:
            self.account_dialog = None
            dialog.deleteLater()

    def find_cameras(self) -> None:
        if self.account_worker is not None:
            return
        self.devices = list(self.rtsp_cameras + self.imou_cameras)
        self.device_accounts = {camera.uid: RTSP_ACCOUNT for camera in self.devices}
        self.refresh_cameras()

    def refresh_cameras(self) -> None:
        if self.account_worker is not None:
            return
        for preview in self.previews.values():
            if (isinstance(preview.camera, RtspCamera) and preview.camera.provider == IMOU_ACCOUNT_PROVIDER
                    and preview.worker is None and not preview.retry_enabled):
                preview.start()
        self.refresh_imou_accounts()
        self.account_queue = [
            (username, password)
            for username in self.accounts
            if (password := stored_account_password(username))
        ]
        if not self.account_queue:
            if self.devices:
                self.on_account_finished()
            elif self.imou_worker is not None:
                self.set_status("Finding Imou cameras...")
            elif self.accounts:
                self.change_account()
            else:
                self.setup_cameras()
            return
        self.reconnect_timer.stop()
        self.account_retry_timer.stop()
        self.retry_pending = False
        self.set_status("Finding cameras...")
        self.start_next_account_lookup()

    def start_next_account_lookup(self) -> None:
        username, password = self.account_queue.pop(0)
        self.start_account_lookup(username, password)

    def retry_failed_accounts(self) -> None:
        if self.account_worker is not None or self.close_pending:
            return
        self.account_queue = [
            (username, password)
            for username in self.failed_accounts
            if (password := stored_account_password(username))
        ]
        self.failed_accounts = [username for username, _ in self.account_queue]
        if self.account_queue:
            self.start_next_account_lookup()

    def schedule_account_retry(self) -> None:
        delay = reconnect_delay(self.account_retry_attempts)
        self.account_retry_attempts += 1
        self.account_retry_timer.start(delay * 1000)
        if not self.devices:
            self.set_status(f"{self.account_error.text()} Reconnecting in {delay}s.")

    def start_account_lookup(self, username: str, password: str) -> None:
        if self.account_worker is not None:
            if self.account_dialog is not None:
                self.account_dialog.show_error(ACCOUNT_LOADING_MESSAGE)
            return
        self.account_username = username
        self.account_secret = password
        self.set_status("Finding cameras...")
        self.account_worker = AccountWorker(self.account_username, self.account_secret)
        self.account_worker.devices_found.connect(self.on_devices_found)
        self.account_worker.failed.connect(self.on_account_failed)
        self.account_worker.finished.connect(self.on_account_finished)
        self.account_worker.start()

    def on_devices_found(self, devices: list[AccountDevice]) -> None:
        if self.account_dialog is not None:
            self.account_dialog.accept()
        if self.account_username in self.failed_accounts:
            self.failed_accounts.remove(self.account_username)
        if not self.failed_accounts:
            self.account_retry_attempts = 0
            self.account_error.hide()
        if not save_account_password(self.account_username, self.account_secret):
            self.set_status("The keyring could not save the account.")
        else:
            if self.account_username not in self.accounts:
                self.accounts.append(self.account_username)
            self.settings.setValue("accounts/okam", self.accounts)
            if not self.settings.value("account/username", "", str):
                self.settings.setValue("account/username", self.account_username)
            self.settings.sync()
        for device in devices:
            if device.uid not in self.device_accounts:
                self.devices.append(device)
                self.device_accounts[device.uid] = self.account_username
        if devices:
            self.retry_pending = False
            saved_uid = self.settings.value("camera/selected_uid", "", str)
            if not hasattr(self, "selected_device") or self.selected_device.uid not in self.device_accounts:
                self.selected_device = next(
                    (device for device in self.devices if device.uid == saved_uid), self.devices[0]
                )
            if not self.status_text.startswith("The keyring could not"):
                self.set_status(f"Found {len(self.devices)} camera(s).")
        else:
            if not self.devices:
                self.set_status("No cameras are visible to this account.")

    def select_camera(self, username: str, uid: str) -> None:
        if self.device_accounts.get(uid) != username:
            return
        if not self.camera_visible(uid):
            self.save_camera_visibility({uid: True})
        if uid != self.pending_camera_replay:
            self.pending_camera_replay = None
            self.pending_camera_replay_start = None
        if getattr(self, "selected_device", None) is not None and self.selected_device.uid == uid:
            self.sync_previews()
            self.resume_live_if_idle()
            return
        self.close_local_replays()
        self.pending_camera = (username, uid)
        self.reconnect_timer.stop()
        self.retry_pending = False
        self.exit_replay(False)
        if self.stream_worker is not None:
            self.stop_stream()
        elif self.detection_worker is None:
            self.apply_pending_camera()

    def apply_pending_camera(self) -> None:
        if self.pending_camera is None:
            return
        username, uid = self.pending_camera
        self.pending_camera = None
        if uid not in self.device_accounts or not self.camera_visible(uid):
            return
        self.selected_device = next(device for device in self.devices if device.uid == uid)
        self.settings.setValue("camera/selected_uid", uid)
        self.settings.setValue("camera/selected_account", username)
        self.settings.sync()
        self.rtsp_ptz_available = False
        self.on_capabilities_found([], None)
        self.rtsp_light_mode = None
        self.replay_button.setEnabled(True)
        if vendor_connection_available(self.selected_device):
            set_replay_menu(self.replay_button, lambda: self.open_camera_sd_replay(self.selected_device),
                            lambda: self.open_local_replay(self.selected_device))
        else:
            self.replay_button.setMenu(None)
        self.ptz_button.setEnabled(not isinstance(self.selected_device, RtspCamera))
        self.ptz_button.setVisible(not isinstance(self.selected_device, RtspCamera))
        self.sound_button.setVisible(not isinstance(self.selected_device, RtspCamera))
        self.ptz_panel.set_position_tools_available(not isinstance(self.selected_device, RtspCamera))
        self.ptz_panel.set_patrol(patrol_enabled(self.settings, uid))
        self.ptz_panel.set_guard(False, None)
        self.ptz_panel.hide()
        self.stop_player()
        switching_preview = uid in self.previews or any(preview.camera.uid == uid for preview in self.retired_previews)
        replay_requested = self.pending_camera_replay == uid
        self.pending_camera_replay = None
        self.pending_selection_start = (uid, replay_requested) if switching_preview else None
        self.sync_previews()
        if not switching_preview:
            self.pending_selection_start = (uid, replay_requested)
            self._finish_selected_camera()

    def on_account_failed(self, message: str) -> None:
        LOG.warning("O-KAM account lookup failed: %s", message)
        if (message != ACCOUNT_REJECTED_MESSAGE and self.account_dialog is None
                and self.account_username not in self.failed_accounts):
            self.failed_accounts.append(self.account_username)
        self.set_status(message)
        self.account_error.setText(message)
        self.account_error.show()
        if self.account_dialog is not None:
            self.account_dialog.show_error(message)

    def enter_replay(self, start: datetime | None) -> None:
        if not self.devices or self.close_pending or isinstance(getattr(self, "selected_device", None), RtspCamera):
            return
        if not self.camera_visible(self.selected_device.uid):
            return
        self.show_window_without_stream()
        if self.replay is not None:
            if start is not None:
                self.replay.seek(start)
            return
        if self.stream_worker is not None:
            self.pending_replay = (start,)
            self.keep_player = True
            self.stop_stream()
            return
        self.reconnect_timer.stop()
        self.retry_pending = False
        if not self.start_player():
            return
        assert self.player is not None and self.player.stdin is not None
        self.replay = ReplayController(
            self.selected_device, stored_camera_password(self.selected_device.uid) or "", self.timeline
        )
        if self.replay_status_overlay is None:
            self.replay_status_overlay = VideoStatusOverlay(self.video)
        self.replay.status_changed.connect(self.replay_status_overlay.display)
        self.replay.playing_changed.connect(self.on_replay_playing_changed)
        self.replay.clip_available.connect(self.replay_save_button.setEnabled)
        self.live_bar.hide()
        self.ptz_panel.hide()
        self.replay_bar.show()
        self.timeline.show()
        self.replay_save_button.setEnabled(False)
        self.set_status("Playback")
        live_return_ms = self.replay_live_return_ms()
        if live_return_ms > 0:
            self.replay_idle_watch = ReplayIdleWatch(self.video, live_return_ms, self.exit_replay)
        self.replay.start(self.player.stdin, start)

    def exit_replay(self, resume: bool = True) -> None:
        if self.replay is None:
            return
        replay = self.replay
        self.replay = None
        if self.replay_idle_watch is not None:
            self.replay_idle_watch.stop()
            self.replay_idle_watch.deleteLater()
            self.replay_idle_watch = None
        replay.stop()
        if self.replay_status_overlay is not None:
            self.replay_status_overlay.hide()
        self.replay_bar.hide()
        self.timeline.hide()
        self.live_bar.show()
        if resume and self.stream_worker is None and self.account_worker is None:
            self.reconnect()

    def replay_live_return_ms(self) -> int:
        return max(0, self.settings.value(REPLAY_LIVE_RETURN_SETTING, REPLAY_LIVE_RETURN_SECONDS, int)) * 1000

    def show_window_without_stream(self) -> None:
        if not self.isVisible() or self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def on_replay_playing_changed(self, playing: bool) -> None:
        set_button_icon(self.replay_play_button, "pause" if playing else "play", "Pause" if playing else "Play")

    def toggle_replay_sound(self) -> None:
        if self.replay is None:
            return
        sound = self.replay.toggle_sound()
        set_button_icon(self.replay_sound_button, "sound_on" if sound else "sound", "Mute playback" if sound else "Listen")

    def change_replay_speed(self) -> None:
        if self.replay is not None:
            self.replay_speed_button.setText(REPLAY_SPEED_LABEL.format(speed=self.replay.change_speed()))

    def save_replay_clip(self) -> None:
        if self.replay is None:
            return
        try:
            path = self.replay.save_clip()
        except OSError:
            self.show_notice("Unable to save the recording.")
            return
        if path is not None:
            self.show_notice(f"Recording saved: {path}")

    def on_account_finished(self) -> None:
        self.account_worker = None
        self.account_secret = None
        if self.close_pending:
            self.close()
        elif self.account_queue:
            self.start_next_account_lookup()
        elif self.devices:
            saved_uid = self.settings.value("camera/selected_uid", "", str)
            self.selected_device = next(
                (device for device in self.devices if device.uid == saved_uid),
                next((device for device in self.devices if device.name == "Jardin"), self.devices[0]),
            )
            if not self.camera_visible(self.selected_device.uid) and self.visible_devices():
                self.selected_device = self.visible_devices()[0]
            self.rtsp_ptz_available = False
            self.replay_button.setEnabled(True)
            self.ptz_button.setEnabled(not isinstance(self.selected_device, RtspCamera))
            self.ptz_button.setVisible(not isinstance(self.selected_device, RtspCamera))
            self.sound_button.setVisible(not isinstance(self.selected_device, RtspCamera))
            if isinstance(self.selected_device, RtspCamera):
                self.ptz_panel.hide()
            if saved_uid != self.selected_device.uid:
                self.settings.setValue("camera/selected_uid", self.selected_device.uid)
                self.settings.setValue("camera/selected_account", self.device_accounts[self.selected_device.uid])
                if not saved_uid:
                    legacy_detection = self.settings.value(DETECTION_SETTING, "", str)
                    if legacy_detection:
                        self.settings.setValue(f"{DETECTION_SETTING}/{self.selected_device.uid}", legacy_detection)
                self.settings.sync()
            self.sync_previews()
            if self.stream_worker is None:
                self.watch_live()
        if (self.failed_accounts and self.account_worker is None and not self.close_pending
                and not self.account_retry_timer.isActive()):
            self.schedule_account_retry()

    def schedule_reconnect(self, reason: str) -> None:
        delay = reconnect_delay(self.reconnect_attempts)
        self.reconnect_attempts += 1
        self.reconnect_timer.start(delay * 1000)
        self.set_status(f"{reason} Reconnecting in {delay}s.")

    def reconnect(self) -> None:
        if self.devices and hasattr(self, "selected_device"):
            if self.camera_visible(self.selected_device.uid):
                self.watch_live()
        else:
            self.find_cameras()

    def watch_live(self) -> None:
        if not self.devices or self.stream_worker is not None:
            return
        if self.suspension_status() is not None:
            self.set_status(self.suspension_status())
            return
        if vendor_connection_available(self.selected_device):
            set_replay_menu(self.replay_button, lambda: self.open_camera_sd_replay(self.selected_device),
                            lambda: self.open_local_replay(self.selected_device))
        if not self.camera_visible(self.selected_device.uid):
            self.set_status(NO_VISIBLE_CAMERAS_MESSAGE)
            return
        if (isinstance(self.selected_device, RtspCamera) and self.selected_device.imou_device is not None
                and self.selected_device.imou_device.privacy):
            self.set_status(IMOU_PRIVACY_MESSAGE)
            return
        self.reconnect_timer.stop()
        self.retry_pending = False
        rtsp_camera = self.selected_device if isinstance(self.selected_device, RtspCamera) else None
        self.sound_enabled = rtsp_sound_enabled(self.settings, rtsp_camera) if rtsp_camera is not None else False
        if not (self.start_player(rtsp_camera) if rtsp_camera else self.start_player()):
            return
        if rtsp_camera is None:
            assert self.player.stdin is not None
        self.stream_error = False
        self.stream_live = False
        self.control_pending = False
        self.rtsp_ptz_available = False
        if rtsp_camera is not None:
            self.ptz_button.hide()
            self.ptz_panel.hide()
        self.reset_recording_state()
        self.zoom_level = 0
        self.video_pan = (0.0, 0.0)
        set_button_icon(
            self.sound_button, "sound_on" if self.sound_enabled else "sound",
            "Mute camera" if self.sound_enabled else "Listen to camera",
        )
        if rtsp_camera is not None:
            assert self.mpv_socket is not None
            self.stream_worker = RtspStreamWorker(rtsp_camera, self.player, self.mpv_socket,
                                                  "HD" if self.main_stream_enabled(rtsp_camera.uid) else "SD")
        else:
            try:
                continuous = ContinuousRecorder(continuous_directory(), safe_camera_name(self.selected_device.name))
            except OSError:
                continuous = None
                self.show_notice("Unable to create the continuous recording folder.")
            self.stream_worker = StreamWorker(
                self.selected_device,
                stored_camera_password(self.selected_device.uid) or "",
                self.player.stdin,
                continuous,
            )
            self.stream_worker.set_main_stream(self.main_stream_enabled(self.selected_device.uid))
            self.stream_worker.set_patrol(self.ptz_panel.patrol_active)
            link_patrol_night_vision(self.settings, self.selected_device.uid, self.stream_worker)
            link_camera_clock(self.settings, self.stream_worker)
        self.stream_worker.set_continuous(self.continuous_recording_enabled())
        self.stream_worker.local_detection_enabled = self.local_detection_enabled(self.selected_device.uid)
        self.stream_worker.local_motion_area = local_motion_area(self.settings, self.selected_device.uid)
        self.stream_worker.local_event_callback = self.local_detection_ready.emit
        self.stream_worker.local_error_callback = self.local_detection_failed.emit
        self.stream_worker.set_display(self.isVisible() and not self.isMinimized())
        self.stream_worker.status_changed.connect(self.on_stream_status)
        self.stream_worker.failed.connect(self.on_stream_error)
        if isinstance(self.stream_worker, StreamWorker):
            self.stream_worker.control_completed.connect(self.on_control_completed)
            self.stream_worker.control_failed.connect(self.on_control_failed)
            self.stream_worker.sound_changed.connect(self.on_sound_changed)
            self.stream_worker.sound_failed.connect(self.on_sound_failed)
            self.stream_worker.guard_found.connect(self.ptz_panel.set_guard)
        self.stream_worker.recording_started.connect(self.on_recording_started)
        self.stream_worker.recording_saved.connect(self.on_recording_saved)
        self.stream_worker.recording_failed.connect(self.on_recording_failed)
        if isinstance(self.stream_worker, RtspStreamWorker):
            self.stream_worker.audio_available.connect(self.on_rtsp_audio_available)
            self.stream_worker.continuous_failed.connect(self.on_continuous_failed)
            self.stream_worker.light_available.connect(self.on_rtsp_light_available)
            self.stream_worker.light_changed.connect(self.on_rtsp_light_changed)
            self.stream_worker.light_failed.connect(self.on_rtsp_light_failed)
            self.stream_worker.ptz_available.connect(self.on_rtsp_ptz_available)
            self.stream_worker.control_completed.connect(self.on_control_completed)
            self.stream_worker.control_failed.connect(self.on_control_failed)
        if isinstance(self.stream_worker, StreamWorker):
            self.stream_worker.detections_listed.connect(self.on_detections_listed)
            self.stream_worker.detections_failed.connect(self.on_detections_failed)
        self.stream_worker.capabilities_found.connect(self.on_capabilities_found)
        self.stream_worker.setting_completed.connect(self.on_setting_completed)
        self.stream_worker.setting_failed.connect(self.on_setting_failed)
        self.stream_worker.finished.connect(self.on_stream_finished)
        self.stream_worker.start()
        QTimer.singleShot(500, self.video.raise_interaction_layer)

    def start_player(self, rtsp_camera: RtspCamera | None = None) -> bool:
        if rtsp_camera is None and self.player is not None and self.player.poll() is None:
            self._mpv_command(["set_property", "video-zoom", 0])
            self.zoom_level = 0
            self.video_pan = (0.0, 0.0)
            self.apply_video_pan()
            return True
        self.stop_player(preserve_frame=True)
        self.mpv_directory = tempfile.TemporaryDirectory(prefix="okam-linux-mpv-")
        self.mpv_socket = Path(self.mpv_directory.name) / "control.sock"
        playlist_fd = None
        try:
            if rtsp_camera is not None and rtsp_camera.provider == IMOU_PROVIDER:
                playlist_fd = imou_mpv_playlist(rtsp_camera)
            if rtsp_camera is not None and rtsp_camera.provider == V380_PROVIDER:
                v380_bridge(rtsp_camera, self.main_stream_enabled(rtsp_camera.uid))
                self.primary_v380_bridge_held = True
                self.primary_v380_device_uid = rtsp_camera.device_uid
            self.player = subprocess.Popen(
                mpv_rtsp_command(self.mpv_socket, int(self.video.winId()), True, rtsp_camera, self.sound_enabled, playlist_fd)
                if rtsp_camera else mpv_stream_command(self.mpv_socket, int(self.video.winId()), True),
                stdin=subprocess.DEVNULL if rtsp_camera else subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                bufsize=0,
                pass_fds=(playlist_fd,) if playlist_fd is not None else (),
            )
        except OSError as ex:
            if rtsp_camera is not None:
                close_bridge(rtsp_camera.uid)
            self._release_primary_v380_bridge()
            self.mpv_socket = None
            self.mpv_directory.cleanup()
            self.mpv_directory = None
            self.set_status(str(ex) if isinstance(ex, CameraCredentialError) else "The mpv video player is unavailable.")
            return False
        finally:
            if playlist_fd is not None:
                os.close(playlist_fd)
        return True

    def _release_primary_v380_bridge(self) -> None:
        if getattr(self, "primary_v380_bridge_held", False):
            self.primary_v380_bridge_held = False
            device_uid = getattr(self, "primary_v380_device_uid", "")
            if device_uid:
                v380.release_bridge(device_uid)

    def stop_player(self, preserve_frame: bool = False) -> None:
        if not preserve_frame:
            self.video.clear_retained_frame()
        stop_mpv_player(self.player)
        self.player = None
        self._release_primary_v380_bridge()
        if self.mpv_directory is not None:
            self.mpv_directory.cleanup()
            self.mpv_directory = None
            self.mpv_socket = None

    def on_stream_status(self, message: str) -> None:
        self.set_status(message)
        if message == "Live video":
            self.video.await_reconnected_frame(self.mpv_socket)
            self.stream_live = True
            self.reconnect_attempts = 0
            if self.pending_local_detection is not None and self.pending_local_detection.uid == self.selected_device.uid:
                event = self.pending_local_detection
                self.pending_local_detection = None
                QTimer.singleShot(0, lambda: self.open_local_replay(self.selected_device, event))
            rtsp = isinstance(self.selected_device, RtspCamera)
            self.set_controls_enabled(not self.control_pending)
            self.sound_button.setEnabled(not rtsp)
            self.snapshot_button.setEnabled(True)
            self.record_button.setEnabled(True)
            self.zoom_out_button.setEnabled(False)
            self.zoom_in_button.setEnabled(True)
            self.light_button.setEnabled(not rtsp)

    def disable_live_controls(self) -> None:
        self.set_controls_enabled(False)
        self.sound_button.setEnabled(False)
        set_button_icon(self.sound_button, "sound", "Listen to camera")
        self.snapshot_button.setEnabled(False)
        self.record_button.setEnabled(False)
        self.zoom_out_button.setEnabled(False)
        self.zoom_in_button.setEnabled(False)
        self.light_button.setEnabled(False)
        self.setting_pending = False

    def set_controls_enabled(self, enabled: bool) -> None:
        rtsp = isinstance(getattr(self, "selected_device", None), RtspCamera)
        options = self.stream_worker.movement_options() if rtsp and isinstance(self.stream_worker, RtspStreamWorker) else (not rtsp, {} if rtsp else None)
        self.ptz_panel.set_capabilities(*options)
        for button in self.camera_buttons:
            button.setEnabled(enabled and (not rtsp or self.rtsp_ptz_available) and not button.isHidden())
        self.ptz_panel.correction_button.setEnabled(enabled and not rtsp)
        self.ptz_button.setEnabled(enabled and (not rtsp or self.rtsp_ptz_available))

    def on_rtsp_ptz_available(self) -> None:
        if self.stream_live and isinstance(self.stream_worker, RtspStreamWorker):
            self.rtsp_ptz_available = True
            self.ptz_button.show()
            set_button_icon(self.ptz_button, "ptz", "Pan and tilt controls" if self.stream_worker.movement_options()[0] else "Tilt controls")
            self.set_controls_enabled(not self.control_pending)
            self.video.place_overlay()

    def show_overlay(self) -> None:
        if not self.isVisible() or self.isMinimized():
            return
        self.video.place_overlay()
        self.overlay.show()
        self.video.raise_interaction_layer()
        self.overlay_timer.start(OVERLAY_TIMEOUT_MS)

    def hide_overlay(self) -> None:
        self.overlay.hide()

    def toggle_overlay(self) -> None:
        if self.overlay.isVisible():
            self.overlay_timer.stop()
            self.hide_overlay()
        else:
            self.show_overlay()

    def toggle_ptz_panel(self) -> None:
        self.ptz_panel.setVisible(not self.ptz_panel.isVisible())
        self.ptz_button.setToolTip(
            "Hide movement controls" if self.ptz_panel.isVisible() else "Movement controls"
        )
        self.video.place_overlay()
        self.show_overlay()

    def _mpv_command(self, command: list[object]) -> bool:
        return mpv_request(self.mpv_socket, command)[0]

    def take_snapshot(self) -> None:
        if not self.stream_live and self.replay is None:
            return
        try:
            path = media_directory() / f"{safe_camera_name(self.selected_device.name)}_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
        except OSError:
            self.show_notice("Unable to create the picture folder.")
            return
        if self._mpv_command(["screenshot-to-file", str(path), "video"]):
            self.show_notice(f"Picture saved: {path}")
        else:
            self.show_notice("Unable to save a picture.")

    def toggle_recording(self) -> None:
        if not self.stream_live or self.stream_worker is None:
            return
        if self.recording_path is None:
            try:
                path = media_directory() / f"{safe_camera_name(self.selected_device.name)}_{datetime.now():%Y%m%d_%H%M%S_%f}.mkv"
            except OSError:
                self.show_notice("Unable to create the recording folder.")
                return
            self.stream_worker.set_recording(path)
            self.recording_path = path
            set_button_icon(self.record_button, "recording", "Stop recording")
            self.show_notice("Waiting for a key frame to start recording...")
        else:
            self.stream_worker.set_recording(None)
            self.reset_recording_state()
            self.show_notice("Saving recording...")

    def reset_recording_state(self) -> None:
        self.recording_path = None
        self.recording_started_at = None
        self.recording_timer.stop()
        self.recording_badge.hide()
        set_button_icon(self.record_button, "record", "Record video")

    def on_recording_started(self) -> None:
        if self.recording_path is None:
            return
        self.recording_started_at = time.monotonic()
        self.recording_timer.start(RECORDING_TICK_MS)
        self.set_status("Recording video...")
        self.update_recording_badge()

    def update_recording_badge(self) -> None:
        if self.recording_started_at is None or not self.isVisible() or self.isMinimized():
            self.recording_badge.hide()
            return
        elapsed = int(time.monotonic() - self.recording_started_at)
        hours, remainder = divmod(elapsed, 3600)
        self.recording_label.setText(
            f'<span style="color: {RECORDING_DOT_COLOR};">\u25cf</span>'
            f" {hours:02d}:{remainder // 60:02d}:{remainder % 60:02d}"
        )
        self.video.place_overlay()
        self.recording_badge.show()
        self.video.raise_interaction_layer()

    def on_recording_saved(self, path: str) -> None:
        self.show_notice(f"Recording saved: {path}")

    def on_recording_failed(self, message: str) -> None:
        if self.recording_path is not None:
            self.reset_recording_state()
        self.show_notice(message)

    def on_continuous_failed(self, message: str) -> None:
        self.show_notice(message)

    def change_zoom(self, step: int, x: int | None = None, y: int | None = None) -> None:
        if not self.stream_live and self.replay is None:
            return
        level = min(MAX_ZOOM_LEVEL, max(0, self.zoom_level + step))
        if level == self.zoom_level:
            return
        if not self._mpv_command(["set_property", "video-zoom", level / 2]):
            self.show_notice("Unable to change zoom.")
            return
        if x is not None and y is not None:
            self.video_pan = zoomed_video_pan(
                self.video_pan, self.zoom_level, level, x, y, self.video.width(), self.video.height()
            )
        self.zoom_level = level
        self.apply_video_pan()
        self.zoom_out_button.setEnabled(level > 0)
        self.zoom_in_button.setEnabled(level < MAX_ZOOM_LEVEL)
        self.show_notice(f"Zoom {2 ** (level / 2):.1f}×.")

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            if self.normal_geometry is not None:
                self.setGeometry(self.normal_geometry)
        else:
            self.normal_geometry = self.geometry()
            self.showFullScreen()
        self.apply_keep_above()

    def update_cursor_autohide(self) -> None:
        self.cursor_position = QCursor.pos()
        self.cursor_idle_ms = 0
        self.show_cursor()
        if self.isFullScreen():
            self.cursor_timer.start()
        else:
            self.cursor_timer.stop()

    def check_cursor_activity(self) -> None:
        position = QCursor.pos()
        if position != self.cursor_position:
            self.cursor_position = position
            self.cursor_idle_ms = 0
            self.show_cursor()
        elif self.cursor_idle_ms < CURSOR_HIDE_DELAY_MS:
            self.cursor_idle_ms += CURSOR_POLL_MS
            if self.cursor_idle_ms >= CURSOR_HIDE_DELAY_MS:
                self.setCursor(Qt.CursorShape.BlankCursor)

    def show_cursor(self) -> None:
        if self.cursor().shape() == Qt.CursorShape.BlankCursor:
            self.unsetCursor()

    def fit_video_aspect(self) -> None:
        if self.isFullScreen() or self.window_docked():
            return
        count = len(self.visible_devices())
        if not count:
            return
        columns, rows = self.camera_grid_dimensions()
        available_height = QApplication.primaryScreen().availableGeometry().height() - 80
        width = self.width()
        height = rows * round(width / columns * VIDEO_ASPECT_HEIGHT / VIDEO_ASPECT_WIDTH)
        height += (rows - 1) * self.video_grid.spacing()
        if height > available_height:
            width = round(available_height / rows * VIDEO_ASPECT_WIDTH / VIDEO_ASPECT_HEIGHT * columns)
            height = available_height
        if self.window_hints is not None:
            self.window_hints.set_aspect_ratio(width, height)
        self.resize(width, height)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.refresh_window_shape()
        if getattr(self, "camera_mask_timer", None) is not None:
            self.camera_mask_timer.start(0)

    def refresh_window_shape(self) -> None:
        if getattr(self, "dock_fit_timer", None) is not None:
            self.dock_fit_timer.start()
        if getattr(self, "previews", None) is not None:
            self.update_fullscreen_mosaic()
        if getattr(self, "previews", None) and self.effective_camera_layout() != self.preview_layout:
            self.layout_refresh_timer.start(0)

    def update_fullscreen_mosaic(self) -> None:
        area = self.mosaic_area()
        count = len(self.visible_devices())
        tolerant = not self.isFullScreen()
        if area is not None:
            self.request_mosaic(count, area.width(), area.height(), tolerant)
        desired = (area is not None and not self.isMinimized() and self.solo_uid is None
                   and self.effective_camera_layout() == "grid"
                   and len(self.displayed_devices()) == count
                   and mosaic_grid(count, area.width(), area.height(), tolerant) is not None)
        order = tuple(camera.uid for camera in self.visible_devices())
        if desired != self.fullscreen_mosaic or order != self.placed_order:
            self.fullscreen_mosaic = desired
            self.sync_previews()
        self.apply_video_fill()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.apply_stream_quality()
        self.update_hidden_pause()
        if not self.aspect_fitted:
            self.aspect_fitted = True
            QTimer.singleShot(0, self.fit_video_aspect)
        QTimer.singleShot(0, self.update_recording_badge)
        QTimer.singleShot(0, self.apply_keep_above)

    def apply_keep_above(self) -> None:
        if self.window_hints is not None and self.isVisible():
            self.window_hints.set_keep_above(self.isFullScreen())
        if self.window_hints is not None and self.detections_window is not None and self.detections_window.isVisible():
            self.window_hints.set_keep_above(
                self.isFullScreen() and self.isVisible() and not self.isMinimized(), self.detections_window,
            )

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.apply_stream_quality()
        self.update_hidden_pause()
        self.apply_keep_above()

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        self.place_video_overlays()
        self.refresh_window_shape()

    def place_video_overlays(self) -> None:
        self.video.place_overlay()
        for preview in self.previews.values():
            preview.video.place_overlay()
        for replay in self.local_replays.values():
            replay.video.place_overlay()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self.centralWidget().setStyleSheet("background-color: black;" if self.isFullScreen()
                                              else "background-color: #171717;")
            self.dragged_alignment = None
            self.align_fullscreen_videos()
            self.apply_stream_quality()
            self.update_hidden_pause()
            self.update_cursor_autohide()
            self.apply_keep_above()
            if not self.isFullScreen():
                self.end_solo_camera()
            self.camera_mask_timer.start(0)
            if self.isMinimized():
                self.overlay_timer.stop()
                self.hide_overlay()
            self.update_recording_badge()

    def on_capabilities_found(self, _qualities: list[str], light_on: bool | None) -> None:
        self.light_on = light_on
        self.light_button.setVisible(light_on is not None)
        self.update_light_button()
        self.video.place_overlay()

    def update_light_button(self) -> None:
        set_button_icon(
            self.light_button,
            "light_on" if self.light_on else "light",
            "Turn white light off" if self.light_on else "Turn white light on",
        )

    def on_rtsp_light_available(self) -> None:
        if self.sender() is not self.stream_worker or not self.stream_live:
            return
        set_icam365_light_icon(self.light_button, self.rtsp_light_mode)
        self.light_button.setEnabled(True)
        self.light_button.show()
        self.video.place_overlay()

    def set_rtsp_light(self, mode: str) -> None:
        if not self.stream_live or not isinstance(self.stream_worker, RtspStreamWorker):
            return
        self.light_button.setEnabled(False)
        self.stream_worker.set_light(mode)

    def on_rtsp_light_changed(self, mode: str) -> None:
        if self.sender() is not self.stream_worker:
            return
        self.rtsp_light_mode = mode
        set_icam365_light_icon(self.light_button, mode)
        self.light_button.setEnabled(self.stream_live)
        self.show_notice("White light on." if mode == ICAM365_LIGHT_ON else "Automatic white light.")

    def on_rtsp_light_failed(self) -> None:
        if self.sender() is not self.stream_worker:
            return
        self.light_button.setEnabled(self.stream_live)
        self.show_notice("Unable to change white light mode.")

    def queue_setting(self, name: str, value: object, message: str) -> bool:
        if not self.stream_live or self.stream_worker is None or self.setting_pending:
            return False
        if not self.stream_worker.queue_setting(name, value):
            return False
        self.setting_pending = True
        self.light_button.setEnabled(False)
        self.show_notice(message)
        return True

    def toggle_light(self) -> None:
        if isinstance(self.stream_worker, RtspStreamWorker):
            self.set_rtsp_light(ICAM365_LIGHT_AUTO if self.rtsp_light_mode == ICAM365_LIGHT_ON else ICAM365_LIGHT_ON)
            return
        if self.light_on is None:
            return
        self.queue_setting(
            SETTING_LIGHT,
            not self.light_on,
            "Turning white light off..." if self.light_on else "Turning white light on...",
        )

    def on_setting_completed(self, name: str, value: object) -> None:
        self.setting_pending = False
        self.light_button.setEnabled(self.stream_live)
        if name == SETTING_LIGHT:
            self.light_on = bool(value)
            self.update_light_button()
            self.show_notice("White light on." if self.light_on else "White light off.")
        elif name == SETTING_GUARD:
            self.ptz_panel.set_guard(True, value)
            self.show_notice(f"Guard position set to {value.lower()}." if value else "Guard position disabled.")

    def on_setting_failed(self, _name: str, message: str) -> None:
        self.setting_pending = False
        self.light_button.setEnabled(self.stream_live)
        self.show_notice(message)

    def toggle_sound(self) -> None:
        if isinstance(self.stream_worker, RtspStreamWorker):
            if set_mpv_sound(self._mpv_command, not self.sound_enabled):
                self.on_sound_changed(not self.sound_enabled)
            else:
                self.on_sound_failed("Unable to change camera sound.")
            return
        if not isinstance(self.stream_worker, StreamWorker):
            return
        self.sound_button.setEnabled(False)
        self.show_notice("Changing camera sound...")
        self.stream_worker.set_sound(not self.sound_enabled)

    def on_rtsp_audio_available(self) -> None:
        if self.sender() is self.stream_worker and self.stream_live:
            self.sound_button.setEnabled(True)
            self.sound_button.show()
            self.video.place_overlay()

    def on_sound_changed(self, enabled: bool) -> None:
        self.sound_enabled = enabled
        if isinstance(self.selected_device, RtspCamera):
            self.settings.setValue(f"{RTSP_SOUND_SETTING}/{self.selected_device.uid}", enabled)
            self.settings.sync()
        set_button_icon(
            self.sound_button,
            "sound_on" if enabled else "sound",
            "Mute camera" if enabled else "Listen to camera",
        )
        self.sound_button.setEnabled(self.stream_live)
        self.show_notice("Camera sound on." if enabled else "Camera sound off.")

    def on_sound_failed(self, message: str) -> None:
        self.sound_button.setEnabled(self.stream_live)
        self.show_notice(message)

    def pan_zoomed_video(self, dx: int, dy: int) -> None:
        if self.zoom_level == 0 or (not self.stream_live and self.replay is None):
            return
        self.video_pan = dragged_video_pan(
            self.video_pan, self.zoom_level, dx, dy, self.video.width(), self.video.height()
        )
        self.apply_video_pan()

    def apply_video_pan(self) -> None:
        self.video_pan = apply_mpv_video_pan(self._mpv_command, self.video_pan, self.zoom_level)

    def move_by_drag(self, dx: int, dy: int) -> None:
        if self.zoom_level > 0 or self.replay is not None:
            return
        if isinstance(getattr(self, "selected_device", None), RtspCamera):
            if isinstance(self.stream_worker, RtspStreamWorker) and self.stream_worker.movement_options()[0] and abs(dx) >= max(abs(dy), DRAG_PIXELS_PER_STEP // 2):
                self.control_camera(("Left" if dx > 0 else "Right",))
            elif abs(dy) >= max(abs(dx), DRAG_PIXELS_PER_STEP // 2):
                self.control_camera(("Up" if dy > 0 else "Down",))
            return
        if abs(dx) < DRAG_PIXELS_PER_STEP // 2 and abs(dy) < DRAG_PIXELS_PER_STEP // 2:
            return
        if abs(dx) >= abs(dy):
            direction, distance = ("Left" if dx > 0 else "Right"), abs(dx)
        else:
            direction, distance = ("Up" if dy > 0 else "Down"), abs(dy)
        count = min(MAX_DRAG_STEPS, max(1, round(distance / DRAG_PIXELS_PER_STEP)))
        self.control_camera((direction,) * count)

    def set_guard(self, command: str | None) -> None:
        self.queue_setting(
            SETTING_GUARD, command,
            f"Setting guard position to {command.lower()}..." if command else "Disabling guard position...",
        )

    def set_patrol(self, enabled: bool) -> None:
        device = getattr(self, "selected_device", None)
        if device is not None:
            apply_patrol(self.settings, device.uid, self.ptz_panel, self.stream_worker, enabled)

    def control_camera(self, commands: tuple[str, ...]) -> None:
        if not self.stream_live or self.control_pending or self.stream_worker is None:
            return
        if isinstance(self.stream_worker, RtspStreamWorker):
            queued = self.rtsp_ptz_available and len(commands) == 1 and self.stream_worker.set_ptz(commands[0])
        else:
            queued = self.stream_worker.queue_control(commands)
        if not queued:
            return
        self.control_pending = True
        self.set_controls_enabled(False)
        command = commands[0]
        if command == POSITION_CORRECTION:
            self.show_notice("Correcting the camera position...")
        elif command.startswith("Preset "):
            self.show_notice(f"Moving camera to {command.lower()}...")
        else:
            self.show_notice(f"Moving camera {command.lower()}...")

    def on_control_completed(self, command: str) -> None:
        self.control_pending = False
        self.set_controls_enabled(self.stream_live)
        if command == "Drag":
            self.show_notice("Camera moved with mouse.")
        elif command == POSITION_CORRECTION:
            self.show_notice("Camera position corrected.")
        elif command.startswith("Preset "):
            self.show_notice(f"Camera moved to {command.lower()}.")
        else:
            self.show_notice(f"Camera moved {command.lower()}.")

    def on_control_failed(self, message: str) -> None:
        self.control_pending = False
        self.set_controls_enabled(self.stream_live)
        self.show_notice(message)

    def on_stream_error(self, message: str) -> None:
        self.stream_error = True
        self.retry_pending = message not in (
            "The camera rejected the available credentials.", IMOU_PRIVACY_MESSAGE,
            IMOU_SECRET_MISSING_MESSAGE, IMOU_TRAFFIC_MESSAGE,
        )
        if self.retry_pending and self.stream_live and not self.close_pending:
            self.video.retain_player_frame(self.mpv_socket)
        elif not self.retry_pending:
            self.video.clear_retained_frame()
        if not self.retry_pending:
            self.reconnect_timer.stop()
        self.stream_live = False
        self.control_pending = False
        self.rtsp_ptz_available = False
        self.sound_enabled = False
        self.disable_live_controls()
        if isinstance(getattr(self, "selected_device", None), RtspCamera):
            self.ptz_button.hide()
            self.ptz_panel.hide()
        self.set_status(message)

    def stop_stream(self) -> None:
        self.reconnect_timer.stop()
        self.retry_pending = False
        if self.stream_worker is not None:
            self.set_status("Stopping camera...")
            self.stream_worker.stop()
        else:
            self.stop_player()
            self.set_status("Camera stopped.")

    def on_stream_finished(self) -> None:
        self.stream_worker = None
        self.stream_live = False
        self.control_pending = False
        self.rtsp_ptz_available = False
        self.sound_enabled = False
        selected = getattr(self, "selected_device", None)
        if selected is not None and not self.camera_visible(selected.uid):
            self.retry_pending = False
        if not (self.retry_pending or self.keep_player) or self.close_pending:
            self.stop_player()
        self.keep_player = False
        self.reset_recording_state()
        self.zoom_level = 0
        self.disable_live_controls()
        if isinstance(getattr(self, "selected_device", None), RtspCamera):
            self.ptz_button.hide()
            self.ptz_panel.hide()
        if self.retry_pending and not self.close_pending:
            self.schedule_reconnect("Camera disconnected.")
        elif not self.stream_error:
            self.set_status("Camera stopped.")
        if self.suspension_status() is not None:
            self.set_status(self.suspension_status())
        if self.close_pending:
            self.close()
        elif self.pending_camera is not None:
            if self.detection_worker is None:
                self.apply_pending_camera()
        elif self.pending_replay is not None:
            start = self.pending_replay[0]
            self.pending_replay = None
            self.enter_replay(start)
        elif not self.visible_devices():
            self.set_status(NO_VISIBLE_CAMERAS_MESSAGE)

    def closeEvent(self, event: object) -> None:
        if self.tray is not None and not self.quit_requested:
            event.ignore()
            self.hide_to_tray()
            return
        if self.detections_window is not None:
            self.detections_window.close()
        self.standby_timer.stop()
        self.stop_standby_probe()
        self.night_vision_timer.stop()
        self.imou_clock_timer.stop()
        if self.imou_clock_worker is not None:
            self.imou_clock_worker.requestInterruption()
        self.reconnect_timer.stop()
        self.account_retry_timer.stop()
        self.layout_refresh_timer.stop()
        self.camera_mask_timer.stop()
        self.retry_pending = False
        self.imou_queue.clear()
        if self.imou_worker is not None:
            self.imou_worker.requestInterruption()
        self.close_local_replays()
        for uid, preview in list(self.previews.items()):
            del self.previews[uid]
            self._retire_preview(preview)
        if (
            self.account_worker is not None
            or self.imou_worker is not None
            or self.stream_worker is not None
            or self.detection_worker is not None
            or self.night_vision_workers
            or self.imou_clock_worker is not None
            or self.retired_previews
            or self.retired_replays
        ):
            self.close_pending = True
            self.stop_stream()
            event.ignore()
            return
        event.accept()
        if _LOCAL_DETECTION_ENGINE is not None:
            _LOCAL_DETECTION_ENGINE.close()
        if self.window_hints is not None:
            self.window_hints.close()
        if self.tray is not None:
            self.tray.hide()
            QApplication.quit()


def main() -> int:
    if len(sys.argv) == 2 and sys.argv[1] == "--forget-account":
        settings = QSettings(STORAGE_NAME, STORAGE_NAME)
        accounts = settings.value("accounts/okam", [], list)
        username = settings.value("account/username", "", str)
        if username and username not in accounts:
            accounts.append(username)
        if any(not clear_account_password(account) for account in accounts):
            return 1
        settings.remove("account/username")
        settings.remove("accounts/okam")
        settings.sync()
        return 0 if settings.status() == QSettings.Status.NoError else 1
    if sys.argv[1:] == [CAMERA_PASSWORD_ARGUMENT]:
        return print_camera_passwords()
    start_in_tray = sys.argv[1:] == [TRAY_ARGUMENT]
    if len(sys.argv) != 1 and not start_in_tray:
        return 2
    app = QApplication(sys.argv)
    app.setApplicationName(DESKTOP_FILE_NAME)
    app.setApplicationDisplayName(APPLICATION_NAME)
    app.setDesktopFileName(DESKTOP_FILE_NAME)
    configure_logging()
    server_name = f"{INSTANCE_SERVER_PREFIX}-{os.getuid()}"
    running_instance = QLocalSocket()
    running_instance.connectToServer(server_name)
    if running_instance.waitForConnected(INSTANCE_CONNECT_TIMEOUT_MS):
        if not start_in_tray:
            running_instance.write(SHOW_WINDOW_REQUEST)
            running_instance.waitForBytesWritten(INSTANCE_CONNECT_TIMEOUT_MS)
        running_instance.disconnectFromServer()
        return 0
    QLocalServer.removeServer(server_name)
    instance_server = QLocalServer()
    if not instance_server.listen(server_name):
        return 1
    try:
        organize_events({camera.uid: detection_camera_name(camera)
                         for camera in load_rtsp_cameras(QSettings(STORAGE_NAME, STORAGE_NAME))})
    except OSError as ex:
        LOG.warning("Could not organize local detections: %s", ex)
    threading.Thread(target=add_missing_covers, daemon=True).start()
    try:
        directory = continuous_directory()
    except OSError:
        directory = None
    if directory is not None:
        raw_paths = tuple(directory.glob(f"*{MATROSKA_SUFFIX}{RAW_RECORDING_SUFFIX}"))
        threading.Thread(
            target=lambda: (
                recover_continuous_recordings(directory, raw_paths),
                prune_continuous_recordings(directory, CONTINUOUS_RETENTION),
            ),
            daemon=True,
        ).start()
    window = MainWindow()
    signal.signal(signal.SIGTERM, lambda number, frame: QTimer.singleShot(0, window.quit_application))
    signal_timer = QTimer()
    signal_timer.timeout.connect(lambda: None)
    signal_timer.start(SIGNAL_POLL_MS)
    instance_server.newConnection.connect(lambda: accept_instance_request(instance_server, window))
    if not start_in_tray or window.tray is None:
        window.show()
    return app.exec()


def print_camera_passwords() -> int:
    settings = QSettings(STORAGE_NAME, STORAGE_NAME)
    accounts = settings.value("accounts/okam", [], list)
    username = settings.value("account/username", "", str)
    if username and username not in accounts:
        accounts.append(username)
    available = [(account, stored_account_password(account)) for account in accounts]
    if not any(password for account, password in available):
        print("No saved O-KAM account. Start Camera Viewer and sign in first.", file=sys.stderr)
        return 1
    for account, password in available:
        if not password:
            continue
        try:
            devices = Eye4AccountClient(opener=account_request).enumerate(account, password)
        except AccountError as ex:
            print(f"{account}: {ex}", file=sys.stderr)
            return 1
        for device in devices:
            credential = stored_camera_password(device.uid) or device.device_password
            print(f"{account}: {device.name} ({device.uid}): {credential or 'not provided by O-KAM; the camera uses its initial password'}")
    return 0


def accept_instance_request(server: QLocalServer, window: MainWindow) -> None:
    show_requested = False
    connection = server.nextPendingConnection()
    while connection is not None:
        if connection.bytesAvailable() or connection.waitForReadyRead(INSTANCE_CONNECT_TIMEOUT_MS):
            show_requested = show_requested or bytes(connection.readAll()) == SHOW_WINDOW_REQUEST
        connection.abort()
        connection.deleteLater()
        connection = server.nextPendingConnection()
    if show_requested:
        window.show_window()


if __name__ == "__main__":
    raise SystemExit(main())
