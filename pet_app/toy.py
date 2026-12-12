"""Small draggable ball with gravity, window/floor bounces, and fling velocity."""

import logging
import math
import time
from collections import deque

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from pet_app.platforms.common import WindowSurface
from pet_app.sprites import SpriteLibrary
from pet_app.window_surfaces import WindowSurfaceProvider

logger = logging.getLogger(__name__)


class ToyWidget(QWidget):
    """A top-level toy so it can be flicked independently of the bunny."""

    thrown = Signal(QPoint)

    def __init__(
        self,
        window_provider: WindowSurfaceProvider,
        size: int = 38,
        sprites: SpriteLibrary | None = None,
    ):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(size, size)
        screen = QApplication.primaryScreen()
        pixel_ratio = screen.devicePixelRatio() if screen is not None else 1.0
        self.sprite_library = sprites or SpriteLibrary(size, pixel_ratio)
        self._ball_frame_index = 0
        self._ball_mask_ratio = 0.0
        self._squash_until = 0.0
        self._update_ball_mask()

        self._window_provider = window_provider
        self._window_surfaces: list[WindowSurface] = []
        self._support_id: int | str | None = None
        self._support_bounds: QRect | None = None
        self._active_screen = QApplication.primaryScreen()
        self._x = 0.0
        self._y = 0.0
        self._velocity_x = 0.0
        self._velocity_y = 0.0
        self._settled = True
        self._drag_pending = False
        self._dragging = False
        self._drag_offset = QPoint()
        self._samples: deque[tuple[float, QPoint]] = deque()

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

        self._surface_timer = QTimer(self)
        self._surface_timer.setInterval(350)
        self._surface_timer.timeout.connect(self._refresh_surfaces)
        self.hide()

    @property
    def is_settled(self) -> bool:
        return self._settled and not self._dragging

    def place_at(self, center: QPoint) -> None:
        self._active_screen = QApplication.screenAt(center) or self._active_screen
        bounds = self._screen_geometry()
        self._x = float(
            min(
                max(center.x() - self.width() / 2.0, bounds.left()),
                bounds.right() + 1 - self.width(),
            )
        )
        self._y = float(
            min(
                max(center.y() - self.height() / 2.0, bounds.top()),
                bounds.bottom() + 1 - self.height(),
            )
        )
        self._velocity_x = 0.0
        self._velocity_y = 0.0
        self._settled = True
        self._support_id = None
        self._support_bounds = None
        self.move(round(self._x), round(self._y))
        self._refresh_surfaces()
        self._timer.start()
        self._surface_timer.start()
        self.show()
        self.raise_()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        self._surface_timer.stop()
        super().hideEvent(event)

    def _screen_geometry(self):
        screen = self._active_screen or self.screen() or QApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else QRect(0, 0, 800, 600)

    def _refresh_surfaces(self) -> None:
        try:
            surfaces = self._window_provider.list_surfaces(exclude_handle=int(self.winId()))
        except OSError:
            logger.exception("Could not enumerate windows for toy collisions")
            surfaces = []
        self._window_surfaces = [
            surface for surface in surfaces
            if surface.bounds.width() >= self.width()
        ]
        if self._support_id is not None:
            support = next(
                (surface for surface in self._window_surfaces if surface.identifier == self._support_id),
                None,
            )
            if support is None or (
                self._support_bounds is not None
                and support.bounds != self._support_bounds
            ):
                self._support_id = None
                self._support_bounds = None
                self._settled = False
                self._velocity_y = 0.0
            else:
                self._support_bounds = support.bounds

    def _tick(self) -> None:
        if not self.isVisible() or self._dragging:
            return
        if self._settled:
            if self._ball_frame_index == 1 and time.monotonic() >= self._squash_until:
                self._ball_frame_index = 0
                self._update_ball_mask()
                self.update()
            return

        dt = self._timer.interval() / 1000.0
        bounds = self._screen_geometry()
        previous_bottom = self._y + self.height()
        self._velocity_x *= 0.995
        self._velocity_y += 1050.0 * dt
        next_x = self._x + self._velocity_x * dt
        next_y = self._y + self._velocity_y * dt
        next_bottom = next_y + self.height()
        floor_y = float(bounds.bottom() + 1 - self.height())

        hit_surface = None
        if self._velocity_y > 0.0:
            for surface in self._window_surfaces:
                if not surface.bounds.intersects(bounds):
                    continue
                if not previous_bottom <= surface.bounds.top() <= next_bottom:
                    continue
                if next_x + self.width() <= surface.bounds.left():
                    continue
                if next_x >= surface.bounds.right():
                    continue
                if hit_surface is None or surface.bounds.top() < hit_surface.bounds.top():
                    hit_surface = surface

        resting = False
        if hit_surface is not None:
            next_y = float(hit_surface.bounds.top() - self.height())
            self._support_id = hit_surface.identifier
            self._support_bounds = hit_surface.bounds
            self._velocity_y = -self._velocity_y * 0.52
            self._squash_until = time.monotonic() + 0.12
            resting = abs(self._velocity_y) < 70.0
        elif next_y >= floor_y:
            next_y = floor_y
            self._support_id = None
            self._support_bounds = None
            self._velocity_y = -self._velocity_y * 0.52
            self._squash_until = time.monotonic() + 0.12
            resting = abs(self._velocity_y) < 70.0

        left, right = bounds.left(), bounds.right() + 1 - self.width()
        if next_x <= left:
            next_x = float(left)
            self._velocity_x = abs(self._velocity_x) * 0.55
            self._squash_until = time.monotonic() + 0.12
        elif next_x >= right:
            next_x = float(right)
            self._velocity_x = -abs(self._velocity_x) * 0.55
            self._squash_until = time.monotonic() + 0.12

        self._x, self._y = next_x, next_y
        if resting:
            self._velocity_x *= 0.65
            self._velocity_y = 0.0
            if abs(self._velocity_x) < 30.0:
                self._velocity_x = 0.0
                self._settled = True
        self.move(round(self._x), round(self._y))
        self.update()

    def _current_ball_frame(self):
        if time.monotonic() < self._squash_until:
            index = 1
        elif math.hypot(self._velocity_x, self._velocity_y) >= 350.0:
            index = 2
        else:
            index = 0
        pixel_ratio = self.devicePixelRatioF()
        if (
            index != self._ball_frame_index
            or abs(pixel_ratio - self._ball_mask_ratio) > 0.01
        ):
            self._ball_frame_index = index
            self._update_ball_mask()
        return self.sprite_library.frame(
            "prop_ball",
            index,
            QSize(self.width(), self.height()),
            self.devicePixelRatioF(),
        )

    def _update_ball_mask(self) -> None:
        self._ball_mask_ratio = self.devicePixelRatioF()
        frame = self.sprite_library.frame(
            "prop_ball",
            self._ball_frame_index,
            QSize(self.width(), self.height()),
            self.devicePixelRatioF(),
        )
        if frame is not None:
            self.setMask(frame.mask)
        else:
            self.setMask(QRegion(self.rect(), QRegion.RegionType.Ellipse))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pending = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._samples.clear()
            self._samples.append((time.monotonic(), event.globalPosition().toPoint()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if not self._drag_pending and not self._dragging:
            super().mouseMoveEvent(event)
            return
        point = event.globalPosition().toPoint()
        if self._drag_pending:
            origin = self.frameGeometry().topLeft() + self._drag_offset
            if (point - origin).manhattanLength() < QApplication.startDragDistance():
                event.accept()
                return
            self._drag_pending = False
            self._dragging = True
            self._settled = False
            self._support_id = None
            self._support_bounds = None

        self._x = float(point.x() - self._drag_offset.x())
        self._y = float(point.y() - self._drag_offset.y())
        self.move(round(self._x), round(self._y))
        now = time.monotonic()
        self._samples.append((now, point))
        while len(self._samples) > 2 and now - self._samples[0][0] > 0.18:
            self._samples.popleft()
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                self._dragging = False
                point = event.globalPosition().toPoint()
                self._samples.append((time.monotonic(), point))
                self._apply_fling_velocity()
                self._active_screen = QApplication.screenAt(point) or self._active_screen
                bounds = self._screen_geometry()
                self._x = min(
                    max(self._x, float(bounds.left())),
                    float(bounds.right() + 1 - self.width()),
                )
                self._y = min(
                    max(self._y, float(bounds.top())),
                    float(bounds.bottom() + 1 - self.height()),
                )
                self.move(round(self._x), round(self._y))
                self._settled = False
                self.thrown.emit(self.geometry().center())
            self._drag_pending = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _apply_fling_velocity(self) -> None:
        if len(self._samples) < 2:
            self._velocity_x = 0.0
            self._velocity_y = 0.0
            return
        first_time, first_point = self._samples[0]
        last_time, last_point = self._samples[-1]
        elapsed = max(0.025, last_time - first_time)
        self._velocity_x = _clamp_velocity((last_point.x() - first_point.x()) / elapsed)
        self._velocity_y = _clamp_velocity((last_point.y() - first_point.y()) / elapsed)

    def paintEvent(self, event) -> None:
        frame = self._current_ball_frame()
        if frame is not None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(QPointF(0.0, 0.0), frame.pixmap)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        gradient = QRadialGradient(QPointF(self.width() * 0.34, self.height() * 0.30), self.width())
        gradient.setColorAt(0.0, QColor("#fff4d9"))
        gradient.setColorAt(0.52, QColor("#f28a36"))
        gradient.setColorAt(1.0, QColor("#bd5e25"))
        painter.setBrush(gradient)
        painter.setPen(QPen(QColor("#a95328"), 1.2))
        painter.drawEllipse(self.rect().adjusted(2, 2, -2, -2))
        painter.setPen(QPen(QColor(255, 255, 255, 190), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(
            QPointF(self.width() * 0.30, self.height() * 0.30),
            QPointF(self.width() * 0.43, self.height() * 0.20),
        )


def _clamp_velocity(value: float) -> float:
    return max(-1500.0, min(1500.0, value))
