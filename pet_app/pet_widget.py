"""Transparent top-level window and animated placeholder bunny sprite."""

import enum
import logging
import math
import random
import time

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QBitmap,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRegion,
    QTransform,
)
from PySide6.QtWidgets import QApplication, QWidget

from pet_app.platforms.common import WindowSurface
from pet_app.sprites import ANIMATION_CONFIG, Animation, SpriteLibrary, resource_path
from pet_app.window_surfaces import (
    EmptyWindowSurfaceProvider,
    WindowSurfaceProvider,
    create_window_surface_provider,
)

logger = logging.getLogger(__name__)

# Jump values use Qt's device-independent screen coordinates.
JUMP_MARGIN = 12.0
MAX_JUMP_REACH = 220.0
WALK_SPEED_MULTIPLIER = 1.25
# Dwell and cooldown values apply to each window-top visit.
WINDOW_STAY_MIN_SECONDS = 3.0
WINDOW_STAY_MAX_SECONDS = 7.0
WINDOW_REVISIT_COOLDOWN_SECONDS = 8.0
# Probability of falling on each exposed window-edge encounter.
EDGE_FALL_CHANCE = 0.08
HOP_TAKEOFF_DISTANCE = 60.0
LANDING_RECOVER_SECONDS = 0.5
DRAG_MAX_ANGLE_DEGREES = 35.0
DRAG_SPRING_STIFFNESS = 100.0
DRAG_SPRING_DAMPING = 18.0
DRAG_SWING_GAIN = 0.07
DRAG_CURSOR_SPEED_FILTER = 0.45
DRAG_CURSOR_SPEED_DECAY = 8.0
DRAG_MAX_CURSOR_SPEED = 1600.0
DRAG_RELEASE_VELOCITY_FRACTION = 0.25
DRAG_MAX_RELEASE_SPEED = 500.0
DRAG_RELEASE_SETTLE_ANGLE = 1.0
DRAG_RELEASE_SETTLE_SPEED = 12.0
DRAG_RELEASE_MAX_SECONDS = 0.7
DRAG_RELEASE_HORIZONTAL_DAMPING = 4.0
DRAG_PADDING_MAX_SCALE = 1.1
DRAG_PADDING_GUTTER = 3
LANDING_SQUASH_MIN_AMOUNT = 0.04
LANDING_SQUASH_MAX_AMOUNT = 0.25
LANDING_SQUASH_MIN_IMPACT_SPEED = 160.0
LANDING_SQUASH_MAX_IMPACT_SPEED = 900.0
LANDING_SQUASH_X_RATIO = 0.8
LANDING_SQUASH_DURATION_SECONDS = 0.38
LANDING_SQUASH_SPRING_DAMPING = 5.5
LANDING_SQUASH_SPRING_FREQUENCY_HZ = 3.0
FALL_STRETCH_START_SPEED = 250.0
FALL_STRETCH_MAX_SPEED = 900.0
FALL_STRETCH_MAX_AMOUNT = 0.10
LANDING_CANVAS_MAX_SCALE_X = 1.30
LANDING_CANVAS_MAX_SCALE_Y = 1.18
LANDING_CANVAS_GUTTER = 2


class PetState(enum.Enum):
    WALKING = "walking"
    SITTING = "sitting"
    SLEEPING = "sleeping"
    HOPPING = "hopping"
    SEEKING_CURSOR = "seeking_cursor"
    STEALING_CURSOR = "stealing_cursor"
    PLEASED = "pleased"
    ATTENTION_SEEKING = "attention_seeking"
    HAPPY = "happy"
    CHASING_TOY = "chasing_toy"
    FETCHING_TOY = "fetching_toy"


STATE_ANIMATION_MAP = {
    PetState.WALKING: "side_walk",
    PetState.SITTING: "side_sit",
    PetState.SLEEPING: "side_sleep",
    PetState.HOPPING: "side_hop",
    PetState.SEEKING_CURSOR: "side_walk",
    PetState.STEALING_CURSOR: "side_grab",
    PetState.PLEASED: "side_happy",
    PetState.ATTENTION_SEEKING: "front_wave",
    PetState.HAPPY: "front_happy",
    PetState.CHASING_TOY: "side_happy",
    PetState.FETCHING_TOY: "side_happy",
}


class PetWidget(QWidget):
    """The pet window is shaped to the sprite so blank areas pass clicks through."""

    cursor_reached = Signal()
    cursor_cancel_requested = Signal()
    petted = Signal()
    context_menu_requested = Signal(QPoint)
    toy_returned = Signal()

    def __init__(
        self,
        size: int = 100,
        window_provider: WindowSurfaceProvider | None = None,
        sprites: SpriteLibrary | None = None,
        landing_squash_enabled: bool = True,
    ):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self.height_px = size
        self.width_px = int(size * 0.92)
        self.resize(self.width_px, self.height_px)
        screen = QApplication.primaryScreen()
        pixel_ratio = screen.devicePixelRatio() if screen is not None else 1.0
        self.sprite_library = sprites or SpriteLibrary(size, pixel_ratio)
        self._sprite = self._load_sprite()

        self.state = PetState.SITTING
        self.state_elapsed = 0.0
        self.state_duration = self._duration_for(self.state)
        self.transition_elapsed = 0.0
        self._transition_start_scale = 1.0
        self._transition_target_scale = 0.97
        self._visual_scale = 1.0
        self.direction = -1
        self.position_x = 0.0
        self.position_y = 0.0
        self.velocity_y = 0.0
        self.velocity_x = 0.0
        self.dragging = False
        self._drag_pending = False
        self.drag_offset = QPoint()
        self._drag_canvas_active = False
        self._drag_padding = (0, 0, 0, 0)
        self.landing_squash_enabled = bool(landing_squash_enabled)
        self._landing_effect_elapsed: float | None = None
        self._landing_squash_amount = 0.0
        self._impact_canvas_active = False
        self._impact_padding = (0, 0, 0, 0)
        self._drag_angle = 0.0
        self._drag_angular_velocity = 0.0
        self._drag_velocity_x = 0.0
        self._drag_velocity_y = 0.0
        self._drag_last_point: QPoint | None = None
        self._drag_last_time = 0.0
        self._release_unwind = False
        self._release_elapsed = 0.0
        self._release_velocity_x = 0.0
        self._release_velocity_y = 0.0
        self._falling = False
        self._active_screen = QApplication.primaryScreen()
        try:
            self._window_provider = window_provider or create_window_surface_provider()
        except OSError:
            logger.exception("Could not initialize window detection")
            self._window_provider = EmptyWindowSurfaceProvider()
        self._window_surfaces: list[WindowSurface] = []
        self._active_surface_id: int | str | None = None
        self._active_surface: WindowSurface | None = None
        self._target_surface_id: int | str | None = None
        self._target_surface: WindowSurface | None = None
        self._planned_surface_id: int | str | None = None
        self._planned_floor_drop = False
        self._last_surface_id: int | str | None = None
        self._last_surface_block = 0.0
        self._surface_hop_wait = 0.0
        self._surface_stay_remaining = 0.0
        self._landing_animation_remaining = 0.0
        self._hop_start = (0.0, 0.0)
        self._hop_target: tuple[float, float] | None = None
        self._hop_to_floor = False
        self._hop_duration = 0.8
        self._hop_arc = 65.0
        self._cursor_chasing = False
        self._cursor_stealing = False
        self._cursor_target = QPoint()
        self._attention_seeking = False
        self._sparkles_until = 0.0
        self._happy_animation = "front_happy"
        self._animation_key: tuple[str, bool] | None = None
        self._animation: Animation | None = None
        self._heart_animation: Animation | None = None
        self._heart_art_available = False
        self._toy = None
        self._toy_home = QPoint()
        self._toy_carrying = False
        self._sync_animation()

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        self._surface_timer = QTimer(self)
        self._surface_timer.setInterval(300)
        self._surface_timer.timeout.connect(self._refresh_window_surfaces)

    def _load_sprite(self) -> QPixmap | None:
        asset = resource_path("assets/bunny.png")
        if not asset.exists():
            return None
        sprite = QPixmap(str(asset))
        if sprite.isNull():
            logger.warning("Could not load bunny artwork from %s; using placeholder", asset)
            return None
        return sprite

    def _animation_for_state(self) -> str:
        if self.dragging:
            return "side_dragged"
        if self._falling:
            return "side_fall"
        if self.state is PetState.HAPPY:
            return self._happy_animation
        if (
            self.state is PetState.WALKING
            and self._landing_animation_remaining > 0.0
        ):
            return "side_hop"
        return STATE_ANIMATION_MAP[self.state]

    def _sync_animation(self) -> None:
        name = self._animation_for_state()
        mirrored = name.startswith("side_") and self.direction < 0
        key = (name, mirrored)
        if key == self._animation_key:
            return
        self._animation_key = key
        frames = self.sprite_library.frames(name, mirrored=mirrored)
        fps, loop = ANIMATION_CONFIG[name]
        if name == "side_walk" and self.state is PetState.WALKING:
            fps *= WALK_SPEED_MULTIPLIER
        self._animation = Animation(frames, fps, loop)
        self._update_mask()

    def _current_sprite_frame(self):
        return self._animation.current_frame if self._animation is not None else None

    def _advance_animations(self, dt: float) -> None:
        pixel_ratio = self.devicePixelRatioF()
        if abs(pixel_ratio - self.sprite_library.device_pixel_ratio) > 0.01:
            self.sprite_library.set_size(self.height_px, pixel_ratio)
            self._animation_key = None
            if self._heart_animation is not None:
                self._start_heart_animation()
        self._sync_animation()
        frame_changed = (
            self._animation.advance(dt)
            if self._animation is not None
            else False
        )
        if frame_changed or self._attention_seeking or self.transition_elapsed < 1.0:
            self._update_mask()
        if self._heart_animation is not None:
            self._heart_animation.advance(dt)

    def _start_heart_animation(self) -> None:
        frames = self.sprite_library.frames("prop_heart")
        if frames:
            self._heart_art_available = True
            self._heart_animation = Animation(
                frames,
                ANIMATION_CONFIG["prop_heart"][0],
                loop=False,
                on_finished=self._clear_heart_animation,
            )
        else:
            self._heart_art_available = False
            self._heart_animation = None

    def _clear_heart_animation(self) -> None:
        self._heart_animation = None

    def set_landing_squash_enabled(self, enabled: bool) -> None:
        self.landing_squash_enabled = bool(enabled)
        if not self.landing_squash_enabled:
            self._landing_effect_elapsed = None
            self._landing_squash_amount = 0.0
        self._sync_impact_canvas()
        self._update_mask()
        self.update()

    def _start_landing_squash(self, impact_speed: float) -> None:
        if not self.landing_squash_enabled:
            return
        speed_range = LANDING_SQUASH_MAX_IMPACT_SPEED - LANDING_SQUASH_MIN_IMPACT_SPEED
        impact = max(
            0.0,
            min(
                1.0,
                (impact_speed - LANDING_SQUASH_MIN_IMPACT_SPEED) / speed_range,
            ),
        )
        self._landing_squash_amount = (
            LANDING_SQUASH_MIN_AMOUNT
            + (LANDING_SQUASH_MAX_AMOUNT - LANDING_SQUASH_MIN_AMOUNT) * impact
        )
        self._landing_effect_elapsed = 0.0
        self._sync_impact_canvas()
        self._update_mask()
        self.update()

    def _canvas_padding(self) -> tuple[int, int, int, int]:
        if self._drag_canvas_active:
            return self._drag_padding
        if self._impact_canvas_active:
            return self._impact_padding
        return (0, 0, 0, 0)

    def _sprite_scale_factors(self) -> tuple[float, float]:
        scale_x = 1.0
        scale_y = 1.0
        if self.landing_squash_enabled and not self._drag_canvas_active:
            if self._landing_effect_elapsed is not None:
                wave = math.exp(
                    -LANDING_SQUASH_SPRING_DAMPING
                    * self._landing_effect_elapsed
                ) * math.cos(
                    2.0
                    * math.pi
                    * LANDING_SQUASH_SPRING_FREQUENCY_HZ
                    * self._landing_effect_elapsed
                )
                scale_y -= self._landing_squash_amount * wave
                scale_x += (
                    self._landing_squash_amount
                    * LANDING_SQUASH_X_RATIO
                    * wave
                )
            elif self._falling:
                stretch = max(
                    0.0,
                    min(
                        1.0,
                        (self.velocity_y - FALL_STRETCH_START_SPEED)
                        / (FALL_STRETCH_MAX_SPEED - FALL_STRETCH_START_SPEED),
                    ),
                ) * FALL_STRETCH_MAX_AMOUNT
                scale_y += stretch
                scale_x -= stretch * LANDING_SQUASH_X_RATIO
        scale_x *= self._visual_scale
        scale_y *= self._visual_scale
        if self._impact_canvas_active and not self._drag_canvas_active:
            bounds = self._screen_geometry()
            horizontal_space = max(
                0.0,
                min(
                    self.position_x + self.width_px / 2.0 - bounds.left(),
                    bounds.right() + 1
                    - (self.position_x + self.width_px / 2.0),
                ),
            )
            vertical_space = max(
                0.0,
                self.position_y + self.height_px - bounds.top(),
            )
            scale_x = min(scale_x, 2.0 * horizontal_space / self.width_px)
            scale_y = min(scale_y, vertical_space / self.height_px)
        return max(0.5, scale_x), max(0.5, scale_y)

    def _normal_sprite_transform(self) -> QTransform:
        pad_left, pad_top, _, _ = self._canvas_padding()
        pivot_x = pad_left + self.width_px / 2.0
        pivot_y = pad_top + float(self.height_px)
        scale_x, scale_y = self._sprite_scale_factors()
        transform = QTransform()
        transform.translate(pivot_x, pivot_y)
        transform.scale(scale_x, scale_y)
        transform.translate(-self.width_px / 2.0, -float(self.height_px))
        if self._attention_seeking:
            bounce = abs(math.sin(self.state_elapsed * 3.2)) * self.height_px * 0.06
            transform.translate(0.0, -bounce)
        return transform

    def _impact_canvas_padding(self) -> tuple[int, int, int, int]:
        horizontal = math.ceil(
            (LANDING_CANVAS_MAX_SCALE_X - 1.0) * self.width_px / 2.0
        ) + LANDING_CANVAS_GUTTER
        top = math.ceil(
            (LANDING_CANVAS_MAX_SCALE_Y - 1.0) * self.height_px
        ) + LANDING_CANVAS_GUTTER
        return horizontal, top, horizontal, 0

    def _end_impact_canvas(self) -> None:
        if not self._impact_canvas_active:
            return
        self._impact_canvas_active = False
        self._impact_padding = (0, 0, 0, 0)
        self.resize(self.width_px, self.height_px)
        self._move_to_pet_position()
        self._update_mask()

    def _sync_impact_canvas(self) -> None:
        should_pad = (
            self.landing_squash_enabled
            and not self._drag_canvas_active
            and (self._falling or self._landing_effect_elapsed is not None)
        )
        if should_pad and not self._impact_canvas_active:
            self._impact_padding = self._impact_canvas_padding()
            self._impact_canvas_active = True
            pad_left, pad_top, pad_right, pad_bottom = self._impact_padding
            self.resize(
                self.width_px + pad_left + pad_right,
                self.height_px + pad_top + pad_bottom,
            )
            self._move_to_pet_position()
            self._update_mask()
        elif not should_pad:
            self._end_impact_canvas()

    def _update_mask(self) -> None:
        frame = self._current_sprite_frame()
        if frame is not None:
            mask = QRegion(frame.mask)
            if self._toy_carrying:
                ball_size = max(10, round(self.height_px * 0.16))
                ball = self.sprite_library.frame(
                    "prop_ball",
                    logical_size=QSize(ball_size, ball_size),
                    device_pixel_ratio=self.devicePixelRatioF(),
                )
                if ball is not None:
                    ball_x = round(
                        self.width_px * (0.69 if self.direction > 0 else 0.15)
                    )
                    ball_y = round(self.height_px * 0.66)
                    mask |= ball.mask.translated(ball_x, ball_y)
            if self._drag_canvas_active:
                self._set_drag_mask(mask)
                return
            transform = self._normal_sprite_transform()
            self.setMask(transform.map(mask).intersected(QRegion(self.rect())))
            return
        if self._sprite is not None:
            image = self._sprite.scaled(
                QSize(self.width_px, self.height_px),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ).toImage()
            bitmap = image.createAlphaMask()
            mask = QRegion(QBitmap.fromImage(bitmap))
            if self._drag_canvas_active:
                self._set_drag_mask(mask)
            else:
                self.setMask(
                    self._normal_sprite_transform().map(mask).intersected(
                        QRegion(self.rect())
                    )
                )
            return
        w, h = self.width_px, self.height_px
        mask = QRegion(
            QRect(int(w * 0.25), 0, int(w * 0.17), int(h * 0.50)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.59), 0, int(w * 0.17), int(h * 0.50)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.15), int(h * 0.23), int(w * 0.70), int(h * 0.14)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.26), int(h * 0.11), int(w * 0.48), int(h * 0.18)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.14), int(h * 0.31), int(w * 0.72), int(h * 0.54)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.25), int(h * 0.68), int(w * 0.50), int(h * 0.34)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.12), int(h * 0.57), int(w * 0.20), int(h * 0.17)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.68), int(h * 0.57), int(w * 0.20), int(h * 0.17)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.15), int(h * 0.86), int(w * 0.27), int(h * 0.12)),
            QRegion.RegionType.Ellipse,
        )
        mask |= QRegion(
            QRect(int(w * 0.58), int(h * 0.86), int(w * 0.27), int(h * 0.12)),
            QRegion.RegionType.Ellipse,
        )
        if self._drag_canvas_active:
            self._set_drag_mask(mask)
        else:
            self.setMask(
                self._normal_sprite_transform().map(mask).intersected(
                    QRegion(self.rect())
                )
            )

    def _set_drag_mask(self, mask: QRegion) -> None:
        self.setMask(
            self._drag_sprite_transform().map(mask).intersected(
                QRegion(self.rect())
            )
        )

    def _map_drag_point(
        self,
        x: float,
        y: float,
        angle_degrees: float,
        scale: float,
        padding: tuple[int, int, int, int],
        anchor: QPoint | None = None,
    ) -> QPointF:
        anchor = anchor if anchor is not None else self.drag_offset
        pad_left, pad_top, _, _ = padding
        anchor_x = float(anchor.x())
        anchor_y = float(anchor.y())

        # Scale and rotate around the held point so it stays fixed under the cursor.
        base_x = anchor_x + (x - anchor_x) * scale
        base_y = anchor_y + (y - anchor_y) * scale
        pivot_x = pad_left + anchor_x
        pivot_y = pad_top + anchor_y
        delta_x = base_x - anchor_x
        delta_y = base_y - anchor_y
        angle = math.radians(angle_degrees)
        cosine = math.cos(angle)
        sine = math.sin(angle)
        return QPointF(
            pivot_x + cosine * delta_x - sine * delta_y,
            pivot_y + sine * delta_x + cosine * delta_y,
        )

    def _drag_padding_for_anchor(
        self,
        anchor: QPoint,
    ) -> tuple[int, int, int, int]:
        corners = (
            (0.0, 0.0),
            (float(self.width_px), 0.0),
            (0.0, float(self.height_px)),
            (float(self.width_px), float(self.height_px)),
        )
        angle_steps = max(1, math.ceil(DRAG_MAX_ANGLE_DEGREES * 2.0))
        angles = [
            -DRAG_MAX_ANGLE_DEGREES
            + 2.0 * DRAG_MAX_ANGLE_DEGREES * index / angle_steps
            for index in range(angle_steps + 1)
        ]
        points = [
            self._map_drag_point(
                x,
                y,
                angle,
                DRAG_PADDING_MAX_SCALE,
                (0, 0, 0, 0),
                anchor,
            )
            for angle in angles
            for x, y in corners
        ]
        left = math.ceil(max(0.0, -min(point.x() for point in points)))
        top = math.ceil(max(0.0, -min(point.y() for point in points)))
        right = math.ceil(
            max(0.0, max(point.x() for point in points) - self.width_px)
        )
        bottom = math.ceil(
            max(0.0, max(point.y() for point in points) - self.height_px)
        )
        gutter = DRAG_PADDING_GUTTER
        return left + gutter, top + gutter, right + gutter, bottom + gutter

    def _drag_sprite_transform(self) -> QTransform:
        padding = self._drag_padding
        origin = self._map_drag_point(
            0.0, 0.0, self._drag_angle, self._visual_scale, padding
        )
        x_axis = self._map_drag_point(
            1.0, 0.0, self._drag_angle, self._visual_scale, padding
        )
        y_axis = self._map_drag_point(
            0.0, 1.0, self._drag_angle, self._visual_scale, padding
        )
        return QTransform(
            x_axis.x() - origin.x(),
            x_axis.y() - origin.y(),
            y_axis.x() - origin.x(),
            y_axis.y() - origin.y(),
            origin.x(),
            origin.y(),
        )

    def _move_to_pet_position(self) -> None:
        # Position values track the sprite; padding only expands the render window.
        pad_left, pad_top, _, _ = self._canvas_padding()
        self.move(
            round(self.position_x - pad_left),
            round(self.position_y - pad_top),
        )

    def _begin_drag_canvas(self) -> None:
        self._drag_padding = self._drag_padding_for_anchor(self.drag_offset)
        self._drag_canvas_active = True
        pad_left, pad_top, pad_right, pad_bottom = self._drag_padding
        self.resize(
            self.width_px + pad_left + pad_right,
            self.height_px + pad_top + pad_bottom,
        )
        self._move_to_pet_position()
        self._update_mask()

    def _end_drag_canvas(self) -> None:
        self._drag_canvas_active = False
        self._drag_padding = (0, 0, 0, 0)
        self.resize(self.width_px, self.height_px)
        self._move_to_pet_position()
        self._update_mask()

    def _record_drag_pointer(self, point: QPoint) -> None:
        now = time.monotonic()
        if self._drag_last_point is not None:
            elapsed = max(1.0 / 240.0, now - self._drag_last_time)
            instant_x = (point.x() - self._drag_last_point.x()) / elapsed
            instant_y = (point.y() - self._drag_last_point.y()) / elapsed
            instant_x = max(
                -DRAG_MAX_CURSOR_SPEED,
                min(DRAG_MAX_CURSOR_SPEED, instant_x),
            )
            instant_y = max(
                -DRAG_MAX_CURSOR_SPEED,
                min(DRAG_MAX_CURSOR_SPEED, instant_y),
            )
            self._drag_velocity_x += (
                instant_x - self._drag_velocity_x
            ) * DRAG_CURSOR_SPEED_FILTER
            self._drag_velocity_y += (
                instant_y - self._drag_velocity_y
            ) * DRAG_CURSOR_SPEED_FILTER
        self._drag_last_point = QPoint(point)
        self._drag_last_time = now

    @staticmethod
    def _capped_release_velocity(
        velocity_x: float,
        velocity_y: float,
    ) -> tuple[float, float]:
        velocity_x *= DRAG_RELEASE_VELOCITY_FRACTION
        velocity_y *= DRAG_RELEASE_VELOCITY_FRACTION
        speed = math.hypot(velocity_x, velocity_y)
        if speed > DRAG_MAX_RELEASE_SPEED:
            scale = DRAG_MAX_RELEASE_SPEED / speed
            velocity_x *= scale
            velocity_y *= scale
        return velocity_x, velocity_y

    def _advance_drag_swing(self, dt: float) -> bool:
        target_angle = 0.0
        if self.dragging:
            target_angle = max(
                -DRAG_MAX_ANGLE_DEGREES,
                min(
                    DRAG_MAX_ANGLE_DEGREES,
                    self._drag_velocity_x * DRAG_SWING_GAIN,
                ),
            )
            decay = math.exp(-DRAG_CURSOR_SPEED_DECAY * dt)
            self._drag_velocity_x *= decay
            self._drag_velocity_y *= decay
        elif self._release_unwind:
            self._release_elapsed += dt

        acceleration = (
            (target_angle - self._drag_angle) * DRAG_SPRING_STIFFNESS
            - self._drag_angular_velocity * DRAG_SPRING_DAMPING
        )
        self._drag_angular_velocity += acceleration * dt
        self._drag_angle += self._drag_angular_velocity * dt
        if abs(self._drag_angle) > DRAG_MAX_ANGLE_DEGREES:
            self._drag_angle = math.copysign(
                DRAG_MAX_ANGLE_DEGREES,
                self._drag_angle,
            )
            if self._drag_angular_velocity * self._drag_angle > 0.0:
                self._drag_angular_velocity = 0.0

        if self._release_unwind and (
            self._release_elapsed >= DRAG_RELEASE_MAX_SECONDS
            or (
                abs(self._drag_angle) <= DRAG_RELEASE_SETTLE_ANGLE
                and abs(self._drag_angular_velocity) <= DRAG_RELEASE_SETTLE_SPEED
            )
        ):
            self._drag_angle = 0.0
            self._drag_angular_velocity = 0.0
            return True
        return False

    def _finish_drag_release(self) -> None:
        self._release_unwind = False
        self._end_drag_canvas()
        self.velocity_x = self._release_velocity_x
        self.velocity_y = self._release_velocity_y
        self._release_velocity_x = 0.0
        self._release_velocity_y = 0.0
        self._clamp_to_screen()

    def apply_size(self, size: int) -> None:
        if self._impact_canvas_active:
            self._end_impact_canvas()
        self.height_px = size
        self.width_px = int(size * 0.92)
        self.resize(self.width_px, self.height_px)
        self.sprite_library.set_size(size, self.devicePixelRatioF())
        self._animation_key = None
        self._sync_animation()
        if self._heart_animation is not None:
            self._start_heart_animation()
        self._update_mask()
        if self._active_surface is not None:
            self.position_y = float(
                self._active_surface.bounds.top() - self.height_px
            )
            self._move_to_pet_position()
        else:
            self._put_on_floor()
        self._sync_impact_canvas()
        self._clamp_to_screen()

    def place_initially(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        self._active_screen = screen
        geometry = screen.availableGeometry()
        self.position_x = float(geometry.right() + 1 - self.width_px)
        self._put_on_floor()
        self.show()
        self._surface_timer.start()
        self._refresh_window_surfaces()

    def _screen_geometry(self):
        screens = QApplication.screens()
        screen = self._active_screen or self.screen()
        if screen not in screens:
            center = QPoint(
                round(self.position_x + self.width_px / 2.0),
                round(self.position_y + self.height_px / 2.0),
            )
            screen = QApplication.screenAt(center) or QApplication.primaryScreen()
            self._active_screen = screen
        if screen is None:
            screen = self.screen() or QApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else QRect(0, 0, 800, 600)

    def _clamp_position_to_bounds(self, x: float, y: float, bounds: QRect):
        left = float(bounds.left())
        top = float(bounds.top())
        right = max(left, float(bounds.right() + 1 - self.width()))
        bottom = max(top, float(bounds.bottom() + 1 - self.height()))
        return min(max(x, left), right), min(max(y, top), bottom)

    def _clamp_impact_position_to_bounds(
        self,
        x: float,
        y: float,
        bounds: QRect,
    ) -> tuple[float, float]:
        scale_x, scale_y = self._sprite_scale_factors()
        half_width = self.width_px * scale_x / 2.0
        left = bounds.left() + half_width - self.width_px / 2.0
        right = bounds.right() + 1 - half_width - self.width_px / 2.0
        top = bounds.top() + self.height_px * scale_y - self.height_px
        bottom = bounds.bottom() + 1 - self.height_px
        return min(max(x, left), right), min(max(y, top), bottom)

    def _clamp_to_screen(self) -> None:
        screens = QApplication.screens()
        pad_left, pad_top, _, _ = self._canvas_padding()
        if not screens:
            bounds = self._screen_geometry()
            if self._impact_canvas_active and not self._drag_canvas_active:
                x, y = self._clamp_impact_position_to_bounds(
                    self.position_x,
                    self.position_y,
                    bounds,
                )
            else:
                x, y = self._clamp_position_to_bounds(
                    self.position_x - pad_left,
                    self.position_y - pad_top,
                    bounds,
                )
                x += pad_left
                y += pad_top
            self._active_screen = None
        elif self._impact_canvas_active and not self._drag_canvas_active:
            screen = self._active_screen if self._active_screen in screens else None
            if screen is None:
                screen = QApplication.screenAt(
                    QPoint(
                        round(self.position_x + self.width_px / 2.0),
                        round(self.position_y + self.height_px / 2.0),
                    )
                ) or QApplication.primaryScreen()
            x, y = self._clamp_impact_position_to_bounds(
                self.position_x,
                self.position_y,
                screen.availableGeometry(),
            )
            self._active_screen = screen
        elif self._drag_canvas_active:
            screen = self._active_screen if self._active_screen in screens else None
            if screen is None:
                screen = QApplication.screenAt(
                    QPoint(
                        round(self.position_x + self.width_px / 2.0),
                        round(self.position_y + self.height_px / 2.0),
                    )
                ) or QApplication.primaryScreen()
            bounds = screen.availableGeometry()
            x, y = self._clamp_position_to_bounds(
                self.position_x - pad_left,
                self.position_y - pad_top,
                bounds,
            )
            x += pad_left
            y += pad_top
            self._active_screen = screen
        elif self.dragging or self._drag_pending:
            screen = self._active_screen if self._active_screen in screens else None
            if screen is None:
                screen = QApplication.screenAt(
                    QPoint(
                        round(self.position_x + self.width_px / 2.0),
                        round(self.position_y + self.height_px / 2.0),
                    )
                ) or QApplication.primaryScreen()
            bounds = screen.availableGeometry()
            x, y = self._clamp_position_to_bounds(
                self.position_x,
                self.position_y,
                bounds,
            )
            self._active_screen = screen
        else:
            # The union keeps movement smooth across adjacent usable monitors.
            usable_region = QRegion()
            nearest = None
            nearest_distance = float("inf")
            for screen in screens:
                bounds = screen.availableGeometry()
                usable_region |= QRegion(bounds)
                x_candidate, y_candidate = self._clamp_position_to_bounds(
                    self.position_x,
                    self.position_y,
                    bounds,
                )
                distance = (
                    (x_candidate - self.position_x) ** 2
                    + (y_candidate - self.position_y) ** 2
                )
                if distance < nearest_distance:
                    nearest = (screen, x_candidate, y_candidate)
                    nearest_distance = distance

            current_rect = QRect(
                round(self.position_x),
                round(self.position_y),
                self.width(),
                self.height(),
            )
            if QRegion(current_rect).subtracted(usable_region).isEmpty():
                center = QPoint(
                    round(self.position_x + self.width() / 2.0),
                    round(self.position_y + self.height() / 2.0),
                )
                self._active_screen = (
                    QApplication.screenAt(center)
                    or self._active_screen
                    or QApplication.primaryScreen()
                )
                x, y = self.position_x, self.position_y
            elif nearest is not None:
                self._active_screen, x, y = nearest
            else:
                bounds = self._screen_geometry()
                x, y = self._clamp_position_to_bounds(
                    self.position_x,
                    self.position_y,
                    bounds,
                )

        if x != self.position_x or y != self.position_y:
            self.position_x = x
            self.position_y = y
            self._move_to_pet_position()
            self.update()

    @property
    def window_provider(self) -> WindowSurfaceProvider:
        return self._window_provider

    @property
    def play_active(self) -> bool:
        return self._toy is not None

    def set_attention_seeking(self, active: bool) -> None:
        self._attention_seeking = active
        busy = self._cursor_chasing or self._cursor_stealing or self._toy is not None
        if (
            active
            and not busy
            and self.state is not PetState.HAPPY
            and not self.dragging
            and not self._drag_pending
        ):
            if self.state is not PetState.ATTENTION_SEEKING:
                self._set_state(PetState.ATTENTION_SEEKING)
        elif not active and self.state is PetState.ATTENTION_SEEKING:
            self._set_state(PetState.SITTING)
        self.update()

    def react_happily(
        self,
        animation: str = "front_happy",
        show_heart: bool = True,
    ) -> None:
        self._toy = None
        self._toy_carrying = False
        self._happy_animation = animation
        self._sparkles_until = time.monotonic() + 1.5 if show_heart else 0.0
        self._heart_animation = None
        if show_heart:
            self._start_heart_animation()
        else:
            self._heart_art_available = False
        self._set_state(PetState.HAPPY)
        self.update()

    def begin_toy_chase(self, toy) -> None:
        self._toy = toy
        screen_bounds = self._screen_geometry()
        self._toy_home = QPoint(
            round(self.position_x),
            screen_bounds.bottom() + 1 - self.height_px,
        )
        self._toy_carrying = False
        self._active_surface_id = None
        self._active_surface = None
        self._falling = False
        self._set_state(PetState.CHASING_TOY)

    def _tick_toy_play(self, dt: float) -> None:
        if self._toy is None:
            return
        if self.state is PetState.CHASING_TOY:
            if not self._toy.isVisible():
                self._toy = None
                self._set_state(PetState.SITTING)
                return
            toy_center = self._toy.geometry().center()
            pet_center = QPoint(
                round(self.position_x + self.width_px / 2.0),
                round(self.position_y + self.height_px / 2.0),
            )
            dx = toy_center.x() - pet_center.x()
            dy = toy_center.y() - pet_center.y()
            distance = math.hypot(dx, dy)
            if self._toy.is_settled and distance <= 54.0:
                self._toy.hide()
                self._toy_carrying = True
                self._set_state(PetState.FETCHING_TOY)
                return
            self._move_toward(toy_center, dt, 430.0)
            return

        if self.state is PetState.FETCHING_TOY:
            home_center = QPoint(
                self._toy_home.x() + self.width_px // 2,
                self._toy_home.y() + self.height_px // 2,
            )
            if self._move_toward(home_center, dt, 430.0):
                self._toy = None
                self._toy_carrying = False
                self.react_happily(animation="side_happy", show_heart=False)
                self.toy_returned.emit()

    def _move_toward(self, target: QPoint, dt: float, speed: float) -> bool:
        center_x = self.position_x + self.width_px / 2.0
        center_y = self.position_y + self.height_px / 2.0
        dx = target.x() - center_x
        dy = target.y() - center_y
        distance = math.hypot(dx, dy)
        if distance <= speed * dt or distance < 8.0:
            self.position_x = float(target.x() - self.width_px / 2.0)
            self.position_y = float(target.y() - self.height_px / 2.0)
            self._move_to_pet_position()
            return True
        self.position_x += dx / distance * speed * dt
        self.position_y += dy / distance * speed * dt
        self._move_to_pet_position()
        return False

    def _put_on_floor(self) -> None:
        floor = self._screen_geometry().bottom() + 1 - self.height_px
        self.position_y = float(floor)
        self._move_to_pet_position()
        self._clamp_to_screen()

    def _refresh_window_surfaces(self) -> None:
        try:
            surfaces = self._window_provider.list_surfaces(exclude_handle=int(self.winId()))
        except OSError:
            logger.exception("Could not enumerate application windows")
            surfaces = []
        surfaces = [
            surface for surface in surfaces
            if surface.bounds.width() >= self.width_px
            and surface.bounds.height() >= 40
        ]

        if self._active_surface_id is not None:
            current = next(
                (surface for surface in surfaces if surface.identifier == self._active_surface_id),
                None,
            )
            previous = self._active_surface
            moved_x = (
                current.bounds.left() - previous.bounds.left()
                if current is not None and previous is not None
                else 0
            )
            next_x = self.position_x + moved_x
            is_supported = (
                current is not None
                and next_x >= current.bounds.left()
                and next_x + self.width_px <= current.bounds.right() + 1
            )
            if not is_supported:
                self._last_surface_id = self._active_surface_id
                self._last_surface_block = WINDOW_REVISIT_COOLDOWN_SECONDS
                self._active_surface_id = None
                self._active_surface = None
                self._falling = True
                self.velocity_x = 0.0
                self.velocity_y = 0.0
                self._surface_stay_remaining = 0.0
                self._planned_surface_id = None
                self._planned_floor_drop = False
            else:
                self._active_surface = current
                if previous is None or current.bounds != previous.bounds:
                    # Preserve her window-relative position while the window moves.
                    self.position_x = next_x
                    self.position_y = float(
                        current.bounds.top() - self.height_px
                    )
                    self._active_screen = QApplication.screenAt(
                        QPoint(
                            round(self.position_x + self.width_px / 2.0),
                            current.bounds.top(),
                        )
                    ) or self._active_screen
                    self._move_to_pet_position()
                    self._clamp_to_screen()
                    if (
                        self.position_x < current.bounds.left()
                        or self.position_x + self.width_px > current.bounds.right() + 1
                        or self.position_y != current.bounds.top() - self.height_px
                    ):
                        self._last_surface_id = self._active_surface_id
                        self._last_surface_block = WINDOW_REVISIT_COOLDOWN_SECONDS
                        self._active_surface_id = None
                        self._active_surface = None
                        self._falling = True
                        self.velocity_x = 0.0
                        self.velocity_y = 0.0
                        self._surface_stay_remaining = 0.0
                        self._planned_surface_id = None
                        self._planned_floor_drop = False

        if self._target_surface_id is not None:
            target = next(
                (surface for surface in surfaces if surface.identifier == self._target_surface_id),
                None,
            )
            if target is None or (
                self._target_surface is not None
                and target.bounds != self._target_surface.bounds
            ):
                self._hop_target = None
                self._target_surface_id = None
                self._target_surface = None
                self._falling = True
                self.velocity_x = 0.0
                self.velocity_y = 0.0
            else:
                self._target_surface = target

        if self._planned_surface_id is not None and not any(
            surface.identifier == self._planned_surface_id for surface in surfaces
        ):
            self._planned_surface_id = None
        self._window_surfaces = surfaces

    def _choose_surface_target(self) -> None:
        screen_bounds = self._screen_geometry()
        floor_y = float(screen_bounds.bottom() + 1 - self.height_px)
        candidates: list[tuple[WindowSurface | None, float]] = []
        if self._active_surface is not None:
            source_left = max(
                self._active_surface.bounds.left(),
                screen_bounds.left(),
            )
            source_right = min(
                self._active_surface.bounds.right() + 1 - self.width_px,
                screen_bounds.right() + 1 - self.width_px,
            )
        else:
            source_left = screen_bounds.left()
            source_right = screen_bounds.right() + 1 - self.width_px

        for surface in self._window_surfaces:
            bounds = surface.bounds
            if surface.identifier == self._active_surface_id:
                continue
            if (
                self._last_surface_block > 0.0
                and surface.identifier == self._last_surface_id
            ):
                continue
            if not bounds.intersects(screen_bounds):
                continue

            left = max(bounds.left(), screen_bounds.left())
            right = min(
                bounds.right() + 1 - self.width_px,
                screen_bounds.right() + 1 - self.width_px,
            )
            target_y = float(bounds.top() - self.height_px)
            vertical_gap = self.position_y - target_y
            if (
                left > right
                or target_y < screen_bounds.top()
                or target_y > floor_y
                or abs(vertical_gap) > MAX_JUMP_REACH
            ):
                continue

            target_x = min(max(self.position_x, left), right)
            if self._active_surface is not None:
                if target_x < source_left:
                    takeoff_x = source_left
                elif target_x > source_right:
                    takeoff_x = source_right
                else:
                    takeoff_x = min(
                        max(self.position_x, source_left),
                        source_right,
                    )
                if math.hypot(target_x - takeoff_x, vertical_gap) > MAX_JUMP_REACH:
                    continue

            distance = math.hypot(target_x - self.position_x, vertical_gap)
            # Nearby surfaces are favored but remain possible random choices.
            candidates.append((surface, math.exp(-distance / MAX_JUMP_REACH)))

        if self._active_surface is not None and floor_y > self.position_y:
            distance_to_floor = floor_y - self.position_y
            candidates.append(
                (None, math.exp(-distance_to_floor / MAX_JUMP_REACH))
            )
        if not candidates:
            self._planned_surface_id = None
            self._planned_floor_drop = False
            return

        chosen = random.choices(
            candidates,
            weights=[candidate[1] for candidate in candidates],
            k=1,
        )[0][0]
        if chosen is None:
            self._planned_surface_id = None
            self._planned_floor_drop = True
            if self._active_surface is not None:
                left = max(
                    self._active_surface.bounds.left(),
                    screen_bounds.left(),
                )
                right = min(
                    self._active_surface.bounds.right() + 1 - self.width_px,
                    screen_bounds.right() + 1 - self.width_px,
                )
                self.direction = (
                    -1
                    if self.position_x - left <= right - self.position_x
                    else 1
                )
            return

        self._planned_surface_id = chosen.identifier
        self._planned_floor_drop = False

    def _start_window_hop(self, surface: WindowSurface, target_x: float) -> bool:
        screen_bounds = self._screen_geometry()
        target_y = float(surface.bounds.top() - self.height_px)
        rise = self.position_y - target_y
        if (
            target_y < screen_bounds.top()
            or target_y > screen_bounds.bottom() + 1 - self.height_px
            or abs(rise) > MAX_JUMP_REACH
            or math.hypot(target_x - self.position_x, rise) > MAX_JUMP_REACH
        ):
            return False

        midpoint_y = (self.position_y + target_y) / 2.0
        available_arc = midpoint_y - screen_bounds.top()
        minimum_arc = abs(rise) / 2.0
        if available_arc < minimum_arc or available_arc <= 0.0:
            return False

        target_x, _ = self._clamp_position_to_bounds(
            target_x,
            self.position_y,
            screen_bounds,
        )
        if self._active_surface_id is not None:
            self._last_surface_id = self._active_surface_id
            self._last_surface_block = WINDOW_REVISIT_COOLDOWN_SECONDS
        self._active_surface_id = None
        self._active_surface = None
        self._surface_stay_remaining = 0.0
        self._hop_to_floor = False
        self._hop_start = (self.position_x, self.position_y)
        self._hop_target = (target_x, target_y)
        self._target_surface_id = surface.identifier
        self._target_surface = surface
        self._planned_surface_id = None
        self._planned_floor_drop = False
        self._hop_duration = _hop_duration(
            target_x - self.position_x,
            target_y - self.position_y,
        )
        # Clear half the vertical rise plus a margin, unless the screen top is closer.
        self._hop_arc = min(minimum_arc + JUMP_MARGIN, available_arc)
        self._set_state(PetState.HOPPING)
        return True

    def _start_floor_hop(self) -> bool:
        screen_bounds = self._screen_geometry()
        target_y = float(screen_bounds.bottom() + 1 - self.height_px)
        rise = self.position_y - target_y
        if abs(rise) > MAX_JUMP_REACH:
            return False

        midpoint_y = (self.position_y + target_y) / 2.0
        available_arc = midpoint_y - screen_bounds.top()
        minimum_arc = abs(rise) / 2.0
        if available_arc < minimum_arc or available_arc <= 0.0:
            return False

        if self._active_surface_id is not None:
            self._last_surface_id = self._active_surface_id
            self._last_surface_block = WINDOW_REVISIT_COOLDOWN_SECONDS
        self._active_surface_id = None
        self._active_surface = None
        self._surface_stay_remaining = 0.0
        self._hop_to_floor = True
        self._hop_start = (self.position_x, self.position_y)
        self._hop_target = (self.position_x, target_y)
        self._target_surface_id = None
        self._target_surface = None
        self._planned_surface_id = None
        self._planned_floor_drop = False
        self._hop_duration = _hop_duration(0.0, target_y - self.position_y)
        self._hop_arc = min(minimum_arc + JUMP_MARGIN, available_arc)
        self._set_state(PetState.HOPPING)
        return True

    def _start_fall(self) -> None:
        if self._active_surface_id is not None:
            self._last_surface_id = self._active_surface_id
            self._last_surface_block = WINDOW_REVISIT_COOLDOWN_SECONDS
        self._active_surface_id = None
        self._active_surface = None
        self._surface_stay_remaining = 0.0
        self._hop_target = None
        self._target_surface_id = None
        self._target_surface = None
        self._hop_to_floor = False
        self._planned_surface_id = None
        self._planned_floor_drop = False
        self._falling = True
        self.velocity_x = 0.0
        self.velocity_y = 0.0

    def _try_start_window_hop(self) -> bool:
        if self._surface_hop_wait > 0.0:
            return False
        if self._active_surface is not None and self._surface_stay_remaining > 0.0:
            return False
        if self._planned_surface_id is None and not self._planned_floor_drop:
            self._choose_surface_target()
        if self._planned_floor_drop:
            if self._active_surface is not None:
                bounds = self._active_surface.bounds
                left = max(bounds.left(), self._screen_geometry().left())
                right = min(
                    bounds.right() + 1 - self.width_px,
                    self._screen_geometry().right() + 1 - self.width_px,
                )
                self.direction = (
                    -1
                    if self.position_x - left <= right - self.position_x
                    else 1
                )
            else:
                self._planned_floor_drop = False
            return False

        surface = next(
            (
                candidate
                for candidate in self._window_surfaces
                if candidate.identifier == self._planned_surface_id
            ),
            None,
        )
        if surface is None:
            self._planned_surface_id = None
            return False

        screen_bounds = self._screen_geometry()
        bounds = surface.bounds
        left = max(bounds.left(), screen_bounds.left())
        right = min(
            bounds.right() + 1 - self.width_px,
            screen_bounds.right() + 1 - self.width_px,
        )
        target_x = min(max(self.position_x, left), right)
        target_y = float(bounds.top() - self.height_px)
        rise = self.position_y - target_y
        if (
            left > right
            or target_y < screen_bounds.top()
            or target_y > screen_bounds.bottom() + 1 - self.height_px
            or abs(rise) > MAX_JUMP_REACH
        ):
            self._planned_surface_id = None
            return False

        if self._active_surface is None:
            horizontal_reach = math.sqrt(
                max(0.0, MAX_JUMP_REACH ** 2 - rise ** 2)
            )
            approach_distance = min(HOP_TAKEOFF_DISTANCE, horizontal_reach)
            if abs(target_x - self.position_x) > approach_distance:
                self.direction = 1 if target_x > self.position_x else -1
                return False
        else:
            source = self._active_surface.bounds
            source_left = max(source.left(), screen_bounds.left())
            source_right = min(
                source.right() + 1 - self.width_px,
                screen_bounds.right() + 1 - self.width_px,
            )
            if target_x < source_left:
                self.direction = -1
                if self.position_x > source_left:
                    return False
            elif target_x > source_right:
                self.direction = 1
                if self.position_x < source_right:
                    return False
            elif abs(target_x - self.position_x) > HOP_TAKEOFF_DISTANCE:
                self.direction = 1 if target_x > self.position_x else -1
                return False

        if self._start_window_hop(surface, target_x):
            return True
        self._planned_surface_id = None
        return False

    def begin_cursor_chase(self, target: QPoint) -> None:
        self._toy = None
        self._toy_carrying = False
        self._active_surface_id = None
        self._active_surface = None
        self._falling = False
        self._cursor_chasing = True
        self._cursor_stealing = False
        self._cursor_target = QPoint(target)
        self.direction = 1 if target.x() >= self.position_x else -1
        self._active_screen = QApplication.screenAt(target) or self._active_screen
        self._set_state(PetState.SEEKING_CURSOR)

    def update_cursor_target(self, target: QPoint) -> None:
        self._cursor_target = QPoint(target)
        self._active_screen = QApplication.screenAt(target) or self._active_screen
        self.direction = 1 if target.x() >= self.position_x else -1

    def begin_cursor_stealing(self) -> None:
        self._cursor_chasing = False
        self._cursor_stealing = True
        self._set_state(PetState.STEALING_CURSOR)

    def end_cursor_interaction(self, pleased: bool) -> None:
        self._cursor_chasing = False
        self._cursor_stealing = False
        self._falling = False
        self._set_state(PetState.PLEASED if pleased else PetState.SITTING)

    def _tick_cursor_chase(self, dt: float) -> None:
        target_x = self._cursor_target.x() - self.width_px / 2.0
        target_y = self._cursor_target.y() - self.height_px / 2.0
        dx = target_x - self.position_x
        dy = target_y - self.position_y
        distance = math.hypot(dx, dy)
        speed = max(420.0, self.height_px * 5.0)
        if distance <= speed * dt or distance < 8.0:
            self.position_x = target_x
            self.position_y = target_y
            self._move_to_pet_position()
            self._cursor_chasing = False
            self.begin_cursor_stealing()
            self.cursor_reached.emit()
            return
        self.position_x += dx / distance * speed * dt
        self.position_y += dy / distance * speed * dt
        self._move_to_pet_position()

    def _tick(self) -> None:
        try:
            self._tick_frame()
        finally:
            self._clamp_to_screen()

    def _tick_frame(self) -> None:
        dt = self._timer.interval() / 1000.0
        if self._landing_effect_elapsed is not None:
            self._landing_effect_elapsed += dt
            if self._landing_effect_elapsed >= LANDING_SQUASH_DURATION_SECONDS:
                self._landing_effect_elapsed = None
                self._landing_squash_amount = 0.0
        self._sync_impact_canvas()
        self.state_elapsed += dt
        self._surface_hop_wait = max(0.0, self._surface_hop_wait - dt)
        self._last_surface_block = max(0.0, self._last_surface_block - dt)
        self._surface_stay_remaining = max(0.0, self._surface_stay_remaining - dt)
        if self._landing_animation_remaining > 0.0:
            self._landing_animation_remaining = max(
                0.0,
                self._landing_animation_remaining - dt,
            )
            if (
                self._landing_animation_remaining == 0.0
                and self.state is PetState.WALKING
            ):
                self._animation_key = None
        self.transition_elapsed = min(1.0, self.transition_elapsed + dt * 3.0)
        progress = self.transition_elapsed
        eased = 1.0 - (1.0 - progress) ** 3
        self._visual_scale = self._transition_start_scale + (
            self._transition_target_scale - self._transition_start_scale
        ) * eased
        if self._impact_canvas_active:
            self._update_mask()
        self._advance_animations(dt)

        if self._drag_canvas_active:
            release_settled = self._advance_drag_swing(dt)
            self._update_mask()
            if self._release_unwind:
                if release_settled:
                    self._finish_drag_release()
                else:
                    self.update()
                    return
            elif self.dragging:
                self.update()
                return

        if self._cursor_chasing:
            self._tick_cursor_chase(dt)
            self.update()
            return
        if self._cursor_stealing:
            self.update()
            return
        if self.dragging or self._drag_pending:
            self.update()
            return
        if self._falling:
            self._tick_fall(dt)
            return
        if self.state in (PetState.CHASING_TOY, PetState.FETCHING_TOY):
            self._tick_toy_play(dt)
            self.update()
            return

        if self.state is PetState.HOPPING and self._hop_target is not None:
            self._tick_hop()
            self.update()
            return
        self._advance_state_if_needed()
        if self.state is PetState.WALKING:
            self._tick_walk(dt)
        elif self.state is PetState.HOPPING:
            self._tick_hop()
        self.update()

    def _advance_state_if_needed(self) -> None:
        if self.state in (PetState.SEEKING_CURSOR, PetState.STEALING_CURSOR):
            return
        if self.state is PetState.ATTENTION_SEEKING:
            if self._attention_seeking:
                return
            self._set_state(PetState.SITTING)
            return
        if self.state is PetState.PLEASED:
            if self.state_elapsed >= self.state_duration:
                self._set_state(
                    PetState.ATTENTION_SEEKING
                    if self._attention_seeking
                    else PetState.SITTING
                )
            return
        if self.state is PetState.HAPPY:
            if self.state_elapsed >= self.state_duration:
                self._set_state(
                    PetState.ATTENTION_SEEKING
                    if self._attention_seeking
                    else PetState.SITTING
                )
            return
        if self.state in (PetState.CHASING_TOY, PetState.FETCHING_TOY):
            return
        if self.state_elapsed < self.state_duration:
            return
        options = [
            PetState.WALKING,
            PetState.SITTING,
            PetState.SLEEPING,
        ]
        options = [state for state in options if state is not self.state]
        self._set_state(random.choice(options))

    @staticmethod
    def _duration_for(state: PetState) -> float:
        durations = {
            PetState.WALKING: (4.0, 8.0),
            PetState.SITTING: (2.5, 5.0),
            PetState.SLEEPING: (3.0, 7.0),
            PetState.HOPPING: (0.8, 1.2),
            PetState.SEEKING_CURSOR: (12.0, 12.0),
            PetState.STEALING_CURSOR: (2.6, 2.6),
            PetState.PLEASED: (1.8, 1.8),
            PetState.ATTENTION_SEEKING: (4.0, 4.0),
            PetState.HAPPY: (1.5, 1.5),
            PetState.CHASING_TOY: (30.0, 30.0),
            PetState.FETCHING_TOY: (30.0, 30.0),
        }
        return random.uniform(*durations[state])

    def _set_state(self, state: PetState) -> None:
        self._transition_start_scale = self._visual_scale
        self._transition_target_scale = {
            PetState.WALKING: 1.0,
            PetState.SITTING: 0.98,
            PetState.SLEEPING: 0.95,
            PetState.HOPPING: 1.02,
            PetState.SEEKING_CURSOR: 1.02,
            PetState.STEALING_CURSOR: 1.04,
            PetState.PLEASED: 1.02,
            PetState.ATTENTION_SEEKING: 1.04,
            PetState.HAPPY: 1.06,
            PetState.CHASING_TOY: 1.02,
            PetState.FETCHING_TOY: 1.02,
        }[state]
        self.state = state
        self.state_elapsed = 0.0
        self.state_duration = self._duration_for(state)
        self.transition_elapsed = 0.0
        self._animation_key = None
        self._sync_animation()

    def _tick_walk(self, dt: float) -> None:
        if self._try_start_window_hop():
            return
        screen_bounds = self._screen_geometry()
        if self._active_surface is not None:
            bounds = self._active_surface.bounds
            surface_left = bounds.left()
            surface_right = bounds.right() + 1 - self.width_px
            left = max(surface_left, screen_bounds.left())
            right = min(
                surface_right,
                screen_bounds.right() + 1 - self.width_px,
            )
            if left > right:
                left = screen_bounds.left()
                right = screen_bounds.right() + 1 - self.width_px
            self.position_y = float(bounds.top() - self.height_px)
        else:
            left = screen_bounds.left()
            right = screen_bounds.right() + 1 - self.width_px
            self.position_y = float(screen_bounds.bottom() + 1 - self.height_px)

        speed = max(22.0, self.height_px * 0.48) * WALK_SPEED_MULTIPLIER
        self.position_x += self.direction * speed * dt
        if self.position_x <= left:
            self.position_x = float(left)
            if self._active_surface is not None:
                if self._planned_floor_drop:
                    if not self._start_floor_hop():
                        self._start_fall()
                    return
                if self._planned_surface_id is None:
                    if random.random() < EDGE_FALL_CHANCE:
                        self._start_fall()
                        return
                    self.direction = 1
                elif surface_left < screen_bounds.left():
                    self.direction = 1
            else:
                self.direction = 1
        elif self.position_x >= right:
            self.position_x = float(right)
            if self._active_surface is not None:
                if self._planned_floor_drop:
                    if not self._start_floor_hop():
                        self._start_fall()
                    return
                if self._planned_surface_id is None:
                    if random.random() < EDGE_FALL_CHANCE:
                        self._start_fall()
                        return
                    self.direction = -1
                elif surface_right > screen_bounds.right() + 1 - self.width_px:
                    self.direction = -1
            else:
                self.direction = -1
        self._move_to_pet_position()

    def _tick_hop(self) -> None:
        if self._hop_target is not None:
            progress = min(1.0, self.state_elapsed / self._hop_duration)
            eased = progress * progress * (3.0 - 2.0 * progress)
            target_x, target_y = self._hop_target
            self.position_x = self._hop_start[0] + (target_x - self._hop_start[0]) * eased
            self.position_y = (
                self._hop_start[1]
                + (target_y - self._hop_start[1]) * eased
                - math.sin(progress * math.pi) * self._hop_arc
            )
            self._move_to_pet_position()
            if progress >= 1.0:
                impact_speed = math.pi * self._hop_arc / self._hop_duration
                self.position_x, self.position_y = target_x, target_y
                if self._hop_to_floor:
                    self._active_surface_id = None
                    self._active_surface = None
                    self._active_screen = QApplication.screenAt(
                        QPoint(
                            round(self.position_x + self.width_px / 2.0),
                            round(self.position_y + self.height_px / 2.0),
                        )
                    ) or self._active_screen
                    self._hop_to_floor = False
                else:
                    self._active_surface_id = self._target_surface_id
                    self._active_surface = self._target_surface
                    if self._active_surface is not None:
                        self._active_screen = QApplication.screenAt(
                            QPoint(
                                self._active_surface.bounds.center().x(),
                                self._active_surface.bounds.top(),
                            )
                        ) or self._active_screen
                    else:
                        self._active_screen = QApplication.screenAt(
                            QPoint(round(self.position_x), round(self.position_y))
                        ) or self._active_screen
                self._target_surface_id = None
                self._target_surface = None
                self._hop_target = None
                self._surface_hop_wait = 1.2
                self._surface_stay_remaining = (
                    random.uniform(
                        WINDOW_STAY_MIN_SECONDS,
                        WINDOW_STAY_MAX_SECONDS,
                    )
                    if self._active_surface is not None
                    else 0.0
                )
                self._set_state(PetState.WALKING)
                self._start_landing_squash(impact_speed)
            return

        self._set_state(PetState.WALKING)

    def _tick_fall(self, dt: float) -> None:
        bounds = self._screen_geometry()
        floor = bounds.bottom() + 1 - self.height_px
        previous_bottom = self.position_y + self.height_px
        self.position_x += self.velocity_x * dt
        self.velocity_x *= math.exp(-DRAG_RELEASE_HORIZONTAL_DAMPING * dt)
        if abs(self.velocity_x) < 1.0:
            self.velocity_x = 0.0
        self.velocity_y += 1500.0 * dt
        self.position_y += self.velocity_y * dt
        if self.position_y < bounds.top():
            self.position_y = float(bounds.top())
            if self.velocity_y < 0.0:
                self.velocity_y = 0.0
        next_bottom = self.position_y + self.height_px
        landing = None
        for surface in self._window_surfaces:
            if not surface.bounds.intersects(bounds):
                continue
            landing_y = surface.bounds.top() - self.height_px
            if landing_y < bounds.top() or landing_y > floor:
                continue
            if surface.bounds.top() < previous_bottom - 1:
                continue
            if (
                surface.bounds.top() > next_bottom
                or surface.bounds.top() > floor + self.height_px
            ):
                continue
            if (
                self.position_x < surface.bounds.left()
                or self.position_x + self.width_px > surface.bounds.right() + 1
            ):
                continue
            if landing is None or surface.bounds.top() < landing.bounds.top():
                landing = surface

        if landing is not None:
            impact_speed = max(0.0, self.velocity_y)
            self.position_y = float(landing.bounds.top() - self.height_px)
            self._active_surface_id = landing.identifier
            self._active_surface = landing
            self._active_screen = QApplication.screenAt(
                QPoint(landing.bounds.center().x(), landing.bounds.top())
            ) or self._active_screen
            self._falling = False
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            self._surface_hop_wait = 1.2
            self._surface_stay_remaining = random.uniform(
                WINDOW_STAY_MIN_SECONDS,
                WINDOW_STAY_MAX_SECONDS,
            )
            self._landing_animation_remaining = LANDING_RECOVER_SECONDS
            self._set_state(PetState.WALKING)
            self._start_landing_squash(impact_speed)
        elif self.position_y >= floor:
            impact_speed = max(0.0, self.velocity_y)
            self.position_y = float(floor)
            self._falling = False
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            self._active_surface_id = None
            self._active_surface = None
            self._surface_stay_remaining = 0.0
            self._landing_animation_remaining = LANDING_RECOVER_SECONDS
            self._set_state(PetState.WALKING)
            self._start_landing_squash(impact_speed)
        self._move_to_pet_position()
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._cursor_chasing or self._cursor_stealing:
                self.cursor_cancel_requested.emit()
                event.accept()
                return
            self._drag_pending = True
            point = event.globalPosition().toPoint()
            pad_left, pad_top, _, _ = self._canvas_padding()
            sprite_origin = self.frameGeometry().topLeft() + QPoint(
                pad_left,
                pad_top,
            )
            self.drag_offset = point - sprite_origin
            self._drag_last_point = QPoint(point)
            self._drag_last_time = time.monotonic()
            self._drag_velocity_x = 0.0
            self._drag_velocity_y = 0.0
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if not self.dragging and not self._drag_pending:
            super().mouseMoveEvent(event)
            return
        point = event.globalPosition().toPoint()
        self._record_drag_pointer(point)
        if self._drag_pending:
            origin = QPoint(
                round(self.position_x),
                round(self.position_y),
            ) + self.drag_offset
            if (point - origin).manhattanLength() < QApplication.startDragDistance():
                event.accept()
                return
            self._drag_pending = False
            if self._impact_canvas_active:
                self._landing_effect_elapsed = None
                self._landing_squash_amount = 0.0
                self._end_impact_canvas()
            self.dragging = True
            self._falling = False
            self._hop_target = None
            self._target_surface_id = None
            self._target_surface = None
            self._toy = None
            self._toy_carrying = False
            if self._active_surface_id is not None:
                self._last_surface_id = self._active_surface_id
                self._last_surface_block = WINDOW_REVISIT_COOLDOWN_SECONDS
                self._active_surface_id = None
                self._active_surface = None
            self._set_state(PetState.SITTING)
            self._begin_drag_canvas()
        self._active_screen = QApplication.screenAt(point) or self._active_screen
        self.position_x = float(point.x() - self.drag_offset.x())
        self.position_y = float(point.y() - self.drag_offset.y())
        self._move_to_pet_position()
        self._clamp_to_screen()
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            was_dragging = self.dragging
            was_click = self._drag_pending and not was_dragging
            if was_dragging:
                point = event.globalPosition().toPoint()
                self._record_drag_pointer(point)
                self.dragging = False
                self.position_x = float(point.x() - self.drag_offset.x())
                self.position_y = float(point.y() - self.drag_offset.y())
                self._move_to_pet_position()
                self._falling = True
                self._release_unwind = True
                self._release_elapsed = 0.0
                self._release_velocity_x, self._release_velocity_y = (
                    self._capped_release_velocity(
                        self._drag_velocity_x,
                        self._drag_velocity_y,
                    )
                )
                self.velocity_x = 0.0
                self.velocity_y = 0.0
                self._active_screen = QApplication.screenAt(point) or self._active_screen
            self._drag_last_point = None
            self._drag_pending = False
            self._clamp_to_screen()
            if was_click:
                self.petted.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.context_menu_requested.emit(event.globalPos())
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._sync_animation()
        frame = self._current_sprite_frame()
        if self._drag_canvas_active:
            painter.save()
            painter.setWorldTransform(self._drag_sprite_transform(), True)
            self._paint_sprite_content(painter, frame)
            painter.restore()
        else:
            painter.save()
            painter.setWorldTransform(self._normal_sprite_transform(), True)
            self._paint_sprite_content(painter, frame)
            painter.restore()
        self._paint_play_effects(painter)

    def _paint_sprite_content(self, painter: QPainter, frame) -> None:
        if frame is not None:
            painter.drawPixmap(QPointF(0.0, 0.0), frame.pixmap)
            if self._toy_carrying:
                ball_size = max(10, round(self.height_px * 0.16))
                ball = self.sprite_library.frame(
                    "prop_ball",
                    logical_size=QSize(ball_size, ball_size),
                    device_pixel_ratio=self.devicePixelRatioF(),
                )
                if ball is not None:
                    ball_x = round(
                        self.width_px * (0.69 if self.direction > 0 else 0.15)
                    )
                    ball_y = round(self.height_px * 0.66)
                    painter.drawPixmap(QPointF(ball_x, ball_y), ball.pixmap)
        elif self._sprite is not None:
            painter.drawPixmap(
                QRect(0, 0, self.width_px, self.height_px),
                self._sprite,
            )
        else:
            self._paint_placeholder(painter)

    def _paint_placeholder(self, painter: QPainter) -> None:
        painter.save()
        painter.scale(self.width_px / 92.0, self.height_px / 100.0)
        painter.translate(46.0, 50.0)
        if self.direction > 0 and not self.dragging:
            painter.scale(-1.0, 1.0)
        if self.dragging and not self._drag_canvas_active:
            painter.rotate(-8.0 + math.sin(self.state_elapsed * 7.0) * 5.0)

        ink = QColor("#51413f")
        white = QColor("#fffdf8")
        pink = QColor("#f5a9b5")
        orange = QColor("#f28a36")
        stride = math.sin(self.state_elapsed * 12.0) * 2.0 if self.state is PetState.WALKING else 0.0
        painter.setPen(QPen(QColor("#d9cfc5"), 1.2))

        # Ears sit behind the hat; their pink centers remain visible above it.
        painter.setBrush(white)
        painter.drawEllipse(QRectF(-23, -47, 15, 47))
        painter.drawEllipse(QRectF(8, -49, 15, 49))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pink)
        painter.drawEllipse(QRectF(-19, -42, 7, 34))
        painter.drawEllipse(QRectF(12, -44, 7, 35))

        # Seated body, paws, and round head form a clean layered silhouette.
        painter.setBrush(white)
        painter.drawEllipse(QRectF(-23, 18, 46, 34))
        painter.drawEllipse(QRectF(-32, 36 + stride, 24, 11))
        painter.drawEllipse(QRectF(8, 36 - stride, 24, 11))
        painter.drawEllipse(QRectF(-35, 7, 18, 16))
        painter.drawEllipse(QRectF(17, 7, 18, 16))

        painter.setBrush(orange)
        painter.drawRoundedRect(QRectF(-31, -27, 62, 13), 5, 5)
        painter.drawRoundedRect(QRectF(-24, -39, 48, 17), 10, 10)
        painter.setBrush(QColor("#ffb05f"))
        painter.drawEllipse(QRectF(-11, -34, 8, 5))

        painter.setBrush(white)
        painter.drawEllipse(QRectF(-33, -19, 66, 53))
        painter.setPen(QPen(ink, 1.0))
        painter.setBrush(ink)
        painter.drawEllipse(QRectF(-17, 0, 3.6, 5.3))
        painter.drawEllipse(QRectF(13, 0, 3.6, 5.3))
        painter.setPen(QPen(QColor("#bd737a"), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self.state is PetState.PLEASED:
            painter.drawArc(QRectF(-3, 5, 6, 5), 200 * 16, 140 * 16)
        else:
            painter.drawLine(QPointF(-1, 7), QPointF(1, 7))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(245, 160, 170, 170))
        painter.drawEllipse(QRectF(-25, 8, 10, 5))
        painter.drawEllipse(QRectF(15, 8, 10, 5))

        if self.state is PetState.SLEEPING and not self.dragging:
            painter.setPen(QPen(ink, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(-19, 2), QPointF(-14, 2))
            painter.drawLine(QPointF(11, 2), QPointF(16, 2))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#9a8ac6"))
            painter.drawEllipse(QRectF(22, -32, 4, 4))

        if self._attention_seeking and not self.dragging:
            painter.save()
            painter.translate(23.0, 1.0)
            painter.rotate(math.sin(self.state_elapsed * 8.0) * 28.0)
            painter.setPen(QPen(QColor("#d9cfc5"), 1.0))
            painter.setBrush(white)
            painter.drawEllipse(QRectF(0, -5, 12, 10))
            painter.restore()
            painter.setPen(QPen(QColor("#f5a9b5"), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(32, -14), QPointF(36, -18))
            painter.drawLine(QPointF(36, -8), QPointF(41, -9))

        if self._toy_carrying:
            painter.setPen(QPen(QColor("#c46e36"), 0.8))
            painter.setBrush(QColor("#f28a36"))
            painter.drawEllipse(QRectF(18, 12, 10, 10))

        painter.restore()

    def _paint_play_effects(self, painter: QPainter) -> None:
        pad_left, pad_top, _, _ = self._canvas_padding()
        pet_width = self.width_px
        pet_height = self.height_px
        if self._heart_animation is not None:
            frame = self._heart_animation.current_frame
            if frame is not None:
                pixmap = frame.pixmap
                ratio = pixmap.devicePixelRatio()
                width = pixmap.width() / ratio
                rise = self._heart_animation.progress * min(8.0, pet_height * 0.08)
                painter.save()
                painter.setOpacity(1.0 - self._heart_animation.progress * 0.65)
                painter.drawPixmap(
                    QPointF(pad_left + (pet_width - width) / 2.0, pad_top - rise),
                    pixmap,
                )
                painter.restore()
                return
        if self._heart_art_available:
            return
        remaining = self._sparkles_until - time.monotonic()
        if remaining <= 0.0:
            return
        alpha = round(220 * min(1.0, remaining / 0.25, 1.0))
        painter.setPen(QPen(QColor(241, 150, 177, alpha), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(QColor(247, 172, 193, alpha))
        _draw_heart(
            painter,
            pad_left + pet_width * 0.23,
            pad_top + pet_height * 0.20,
            5.0,
        )
        _draw_heart(
            painter,
            pad_left + pet_width * 0.78,
            pad_top + pet_height * 0.30,
            4.0,
        )
        painter.setPen(QPen(QColor(255, 202, 90, alpha), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for x, y, radius in (
            (pad_left + pet_width * 0.16, pad_top + pet_height * 0.46, 3.0),
            (pad_left + pet_width * 0.84, pad_top + pet_height * 0.56, 2.5),
        ):
            painter.drawLine(QPointF(x - radius, y), QPointF(x + radius, y))
            painter.drawLine(QPointF(x, y - radius), QPointF(x, y + radius))


def _hop_duration(horizontal_delta: float, vertical_delta: float) -> float:
    distance = math.hypot(horizontal_delta, vertical_delta)
    return min(2.4, max(0.65, 0.65 + distance / 750.0))


def _draw_heart(painter: QPainter, x: float, y: float, size: float) -> None:
    heart = QPainterPath()
    heart.moveTo(x, y + size)
    heart.cubicTo(x - size * 1.6, y, x - size, y - size, x, y - size * 0.3)
    heart.cubicTo(x + size, y - size, x + size * 1.6, y, x, y + size)
    painter.drawPath(heart)
