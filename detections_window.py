from __future__ import annotations

import logging
from collections import OrderedDict
from datetime import date, datetime, timedelta
from pathlib import Path

from PyQt6.QtCore import (
    QAbstractListModel, QByteArray, QDate, QLocale, QModelIndex, QRect, QSettings, QSize, Qt, QThreadPool, pyqtSignal,
)
from PyQt6.QtGui import QColor, QHideEvent, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QLabel, QListView, QPushButton, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QVBoxLayout, QWidget,
)

from local_detection import DetectionEvent, detection_days, load_day_events, read_cover


LOG = logging.getLogger("okam-linux.detections_window")
WINDOW_TITLE = "Detections"
WINDOW_SIZE = QSize(1180, 780)
WINDOW_MINIMUM_SIZE = QSize(420, 320)
WINDOW_GEOMETRY_SETTING = "detections/window_geometry"
ALL_CAMERAS_LABEL = "All cameras"
NO_DETECTIONS_MESSAGE = "No detections"
NO_IMAGE_MESSAGE = "No image"
TODAY_LABEL = "Today"
YESTERDAY_LABEL = "Yesterday"
DAY_LABEL_FORMAT = "dddd d MMMM yyyy"
ROW_ROLE = Qt.ItemDataRole.UserRole
IMAGE_SIZE = QSize(480, 270)
IMAGE_CACHE_LIMIT = 120
IMAGE_THREADS = 2
TILE_MINIMUM_WIDTH = 340
TILE_MARGIN = 6
TILE_PADDING = 6
TILE_TEXT_HEIGHT = 30
HEADER_HEIGHT = 46
BACKGROUND_COLOR = QColor("#171717")
TILE_COLOR = QColor("#242424")
TILE_HOVER_COLOR = QColor("#333333")
TILE_SELECTED_COLOR = QColor("#355c88")
IMAGE_EMPTY_COLOR = QColor("#0f0f0f")
TEXT_COLOR = QColor("#f5f5f5")
SECONDARY_TEXT_COLOR = QColor("#c4c4c4")
FOCUS_COLOR = QColor("#8ab8ea")
WINDOW_STYLE = (
    "#detectionsWindow { background-color: #171717; }"
    "QListView { background-color: #171717; border: none; outline: none; activate-on-singleclick: 1; }"
    "QLabel { color: #c4c4c4; font-size: 15px; }"
    "QPushButton { color: #f5f5f5; background-color: #242424; border: 1px solid #666666; border-radius: 6px;"
    " padding: 6px 14px; }"
    "QPushButton:hover { background-color: #333333; }"
    "QPushButton:focus { border-color: #8ab8ea; }"
    "QPushButton:checked { color: white; background-color: #355c88; border-color: #8ab8ea; }"
    "QScrollBar:vertical { background-color: #171717; width: 14px; margin: 0; }"
    "QScrollBar::handle:vertical { background-color: #555555; border-radius: 5px; margin: 2px; min-height: 40px; }"
    "QScrollBar::handle:vertical:hover { background-color: #777777; }"
    "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
    "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }"
)


def day_label(day: date, today: date) -> str:
    if day == today:
        return TODAY_LABEL
    if day == today - timedelta(days=1):
        return YESTERDAY_LABEL
    return QLocale(QLocale.Language.English).toString(QDate(day.year, day.month, day.day), DAY_LABEL_FORMAT)


def detection_label(event: DetectionEvent) -> str:
    return f"{event.first:%H:%M:%S} · {event.camera} · {', '.join(event.classes)}"


def detection_image(clip: Path) -> QImage:
    try:
        cover = read_cover(clip)
    except OSError as ex:
        LOG.warning("Could not read the detection image of %s: %s", clip.name, ex)
        return QImage()
    image = QImage.fromData(cover) if cover else QImage()
    return image if image.isNull() else image.scaled(
        IMAGE_SIZE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
    )


class DetectionModel(QAbstractListModel):
    image_loaded = pyqtSignal(object, QImage)
    images_changed = pyqtSignal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.rows: list[date | DetectionEvent] = []
        self.days: list[date] = []
        self.uids: frozenset[str] | None = None
        self.images: OrderedDict[Path, QPixmap] = OrderedDict()
        self.loading: set[Path] = set()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(IMAGE_THREADS)
        self.image_loaded.connect(self.store_image)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if index.isValid() and isinstance(self.rows[index.row()], DetectionEvent):
            return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        return Qt.ItemFlag.NoItemFlags

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        if role == ROW_ROLE:
            return row
        if role == Qt.ItemDataRole.DisplayRole:
            return detection_label(row) if isinstance(row, DetectionEvent) else self.day_text(index.row())
        return None

    def day_text(self, position: int) -> str:
        following = next((row for row in range(position + 1, len(self.rows)) if isinstance(self.rows[row], date)),
                         len(self.rows))
        return f"{day_label(self.rows[position], datetime.now().date())} · {following - position - 1}"

    def show_cameras(self, uids: frozenset[str] | None) -> None:
        self.beginResetModel()
        self.uids = uids
        self.rows = []
        self.days = detection_days()
        self.rows = self.next_day()
        self.endResetModel()

    def next_day(self) -> list[date | DetectionEvent]:
        while self.days:
            day = self.days.pop(0)
            events = [event for event in load_day_events(day) if self.accepts(event)]
            if events:
                return [day, *events]
        return []

    def accepts(self, event: DetectionEvent) -> bool:
        return self.uids is None or event.uid in self.uids

    def canFetchMore(self, parent: QModelIndex) -> bool:
        return not parent.isValid() and bool(self.days)

    def fetchMore(self, parent: QModelIndex) -> None:
        rows = [] if parent.isValid() else self.next_day()
        if rows:
            self.insert_rows(len(self.rows), rows)

    def insert_rows(self, position: int, rows: list[date | DetectionEvent]) -> None:
        self.beginInsertRows(QModelIndex(), position, position + len(rows) - 1)
        self.rows[position:position] = rows
        self.endInsertRows()

    def add(self, event: DetectionEvent) -> None:
        if not self.accepts(event) or any(
                isinstance(row, DetectionEvent) and row.clip == event.clip for row in self.rows):
            return
        day = event.first.date()
        if day in self.rows:
            position = self.rows.index(day) + 1
            while (position < len(self.rows) and isinstance(self.rows[position], DetectionEvent)
                   and self.rows[position].first > event.first):
                position += 1
            self.insert_rows(position, [event])
        elif not self.rows or day > self.rows[0]:
            self.insert_rows(0, [day, event])

    def image(self, clip: Path) -> QPixmap | None:
        if clip in self.images:
            self.images.move_to_end(clip)
            return self.images[clip]
        if clip not in self.loading:
            self.loading.add(clip)
            self.pool.start(lambda: self.image_loaded.emit(clip, detection_image(clip)))
        return None

    def store_image(self, clip: Path, image: QImage) -> None:
        self.loading.discard(clip)
        self.images[clip] = QPixmap.fromImage(image)
        while len(self.images) > IMAGE_CACHE_LIMIT:
            self.images.popitem(last=False)
        self.images_changed.emit()

    def stop_loading(self) -> None:
        self.pool.clear()
        self.pool.waitForDone()
        self.loading.clear()

    def clear(self) -> None:
        self.stop_loading()
        self.beginResetModel()
        self.rows = []
        self.days = []
        self.images.clear()
        self.endResetModel()


class DetectionDelegate(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        width = self.parent().viewport().width()
        if isinstance(index.data(ROW_ROLE), date):
            return QSize(width, HEADER_HEIGHT)
        tile = (width - 1) // max(1, width // TILE_MINIMUM_WIDTH)
        image = tile - 2 * (TILE_MARGIN + TILE_PADDING)
        return QSize(tile, image * IMAGE_SIZE.height() // IMAGE_SIZE.width() + TILE_TEXT_HEIGHT
                     + 2 * (TILE_MARGIN + TILE_PADDING))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        row = index.data(ROW_ROLE)
        if isinstance(row, date):
            self.paint_day(painter, option.rect, index.data())
        else:
            self.paint_detection(painter, option, index, row)
        painter.restore()

    def paint_day(self, painter: QPainter, area: QRect, text: str) -> None:
        font = painter.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.2)
        painter.setFont(font)
        painter.setPen(TEXT_COLOR)
        painter.drawText(area.adjusted(TILE_MARGIN, 0, -TILE_MARGIN, -TILE_MARGIN),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, text)

    def paint_detection(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex, event: DetectionEvent,
    ) -> None:
        tile = option.rect.adjusted(TILE_MARGIN, TILE_MARGIN, -TILE_MARGIN, -TILE_MARGIN)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)
        painter.setPen(QPen(FOCUS_COLOR, 2) if focused else Qt.PenStyle.NoPen)
        painter.setBrush(TILE_SELECTED_COLOR if selected else TILE_HOVER_COLOR if hovered else TILE_COLOR)
        painter.drawRoundedRect(tile, 6, 6)
        content = tile.adjusted(TILE_PADDING, TILE_PADDING, -TILE_PADDING, -TILE_PADDING)
        image_area = content.adjusted(0, 0, 0, -TILE_TEXT_HEIGHT)
        painter.fillRect(image_area, IMAGE_EMPTY_COLOR)
        image = index.model().image(event.clip)
        if image is not None and image.isNull():
            painter.setPen(SECONDARY_TEXT_COLOR)
            painter.drawText(image_area, Qt.AlignmentFlag.AlignCenter, NO_IMAGE_MESSAGE)
        elif image is not None:
            size = image.size().scaled(image_area.size(), Qt.AspectRatioMode.KeepAspectRatio)
            placed = QRect(image_area.topLeft(), size)
            placed.moveCenter(image_area.center())
            painter.drawPixmap(placed, image)
        text_area = QRect(content.left(), image_area.bottom() + 1, content.width(), TILE_TEXT_HEIGHT)
        painter.setPen(TEXT_COLOR)
        painter.drawText(text_area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(index.data(), Qt.TextElideMode.ElideRight, text_area.width()))


class DetectionsWindow(QWidget):
    detection_opened = pyqtSignal(object)

    def __init__(self, settings: QSettings) -> None:
        super().__init__()
        self.settings = settings
        self.cameras: dict[str, frozenset[str]] = {}
        self.selected: set[str] = set()
        self.setObjectName("detectionsWindow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(WINDOW_TITLE)
        self.setStyleSheet(WINDOW_STYLE)
        self.setMinimumSize(WINDOW_MINIMUM_SIZE)
        geometry = settings.value(WINDOW_GEOMETRY_SETTING)
        if not isinstance(geometry, QByteArray) or not self.restoreGeometry(geometry):
            self.resize(WINDOW_SIZE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 0, 0)
        self.filters = QHBoxLayout()
        self.filters.setSpacing(8)
        layout.addLayout(self.filters)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(False)
        self.filter_group.buttonClicked.connect(self.toggle_camera)
        self.empty = QLabel(NO_DETECTIONS_MESSAGE)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty, 1)
        self.view = QListView()
        self.view.setFlow(QListView.Flow.LeftToRight)
        self.view.setWrapping(True)
        self.view.setResizeMode(QListView.ResizeMode.Adjust)
        self.view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setMouseTracking(True)
        self.model = DetectionModel(self)
        self.view.setModel(self.model)
        self.view.setItemDelegate(DetectionDelegate(self.view))
        self.model.images_changed.connect(self.view.viewport().update)
        self.model.rowsInserted.connect(self.update_empty)
        self.view.activated.connect(self.open_index)
        layout.addWidget(self.view, 1)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Cancel), self, self.close)

    def show_cameras(self, cameras: dict[str, frozenset[str]]) -> None:
        self.set_cameras(cameras)
        self.show_detections()
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
        self.view.setFocus()

    def set_cameras(self, cameras: dict[str, frozenset[str]]) -> None:
        if cameras == self.cameras and self.filter_group.buttons():
            return
        self.cameras = cameras
        self.selected &= cameras.keys()
        while (item := self.filters.takeAt(0)) is not None:
            if item.widget() is not None:
                self.filter_group.removeButton(item.widget())
                item.widget().deleteLater()
        for name in (ALL_CAMERAS_LABEL, *cameras):
            button = QPushButton(name.replace("&", "&&"))
            button.setCheckable(True)
            button.setProperty("camera", name)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.filter_group.addButton(button)
            self.filters.addWidget(button)
        self.filters.addStretch(1)

    def toggle_camera(self, button: QPushButton) -> None:
        name = button.property("camera")
        self.selected = set() if name == ALL_CAMERAS_LABEL else self.selected ^ {name}
        self.show_detections()

    def show_detections(self) -> None:
        for button in self.filter_group.buttons():
            button.setChecked(button.property("camera") in (self.selected or {ALL_CAMERAS_LABEL}))
        self.model.show_cameras(
            frozenset().union(*(self.cameras[name] for name in self.selected)) if self.selected else None,
        )
        self.view.scrollToTop()
        self.update_empty()

    def update_empty(self) -> None:
        self.empty.setVisible(not self.model.rows)
        self.view.setVisible(bool(self.model.rows))

    def add_detection(self, event: DetectionEvent) -> None:
        if self.isVisible():
            self.model.add(event)

    def open_index(self, index: QModelIndex) -> None:
        event = index.data(ROW_ROLE)
        if isinstance(event, DetectionEvent):
            self.detection_opened.emit(event)

    def hideEvent(self, event: QHideEvent) -> None:
        if not event.spontaneous():
            self.settings.setValue(WINDOW_GEOMETRY_SETTING, self.saveGeometry())
            self.model.clear()
        super().hideEvent(event)
