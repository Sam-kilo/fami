"""Opt-in, cancellable cursor play with a short duration and long cooldown."""

import math
import time

from PySide6.QtCore import QObject, QPoint, QTimer, Signal

from pet_app.cursor_control import CursorController, create_cursor_controller


class CursorStealer(QObject):
    """Orchestrates a short cursor chase/drag without generating mouse clicks."""

    unavailable = Signal(str)
    finished = Signal(bool)

    DURATION_SECONDS = 2.6
    COOLDOWN_SECONDS = 300.0
    MAX_CHASE_SECONDS = 12.0
    USER_MOVE_THRESHOLD = 100.0

    def __init__(self, controller: CursorController | None = None, parent=None):
        super().__init__(parent)
        self._controller = controller
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)
        self._pet = None
        self._phase = "idle"
        self._phase_started = 0.0
        self._cooldown_until = 0.0
        self._last_cursor = QPoint()
        self._start_cursor = QPoint()

    @property
    def active(self) -> bool:
        return self._phase != "idle"

    def can_start(self) -> bool:
        return not self.active and time.monotonic() >= self._cooldown_until

    def start(self, pet) -> bool:
        if not self.can_start() or pet.dragging or pet._falling:
            return False
        try:
            if self._controller is None:
                self._controller = create_cursor_controller()
            self._controller.check_permission()
            position = self._controller.get_position()
        except OSError as error:
            self._cooldown_until = time.monotonic() + self.COOLDOWN_SECONDS
            self.unavailable.emit(str(error))
            return False

        self._pet = pet
        self._last_cursor = position
        self._phase = "chasing"
        self._phase_started = time.monotonic()
        self._cooldown_until = self._phase_started + self.COOLDOWN_SECONDS
        pet.begin_cursor_chase(position)
        self._timer.start()
        return True

    def begin_stealing(self) -> None:
        if self._phase != "chasing":
            return
        try:
            self._start_cursor = self._controller.get_position()
        except OSError as error:
            self._finish(False, str(error))
            return
        self._last_cursor = self._start_cursor
        self._phase = "stealing"
        self._phase_started = time.monotonic()
        self._pet.begin_cursor_stealing()

    def cancel(self) -> None:
        if self.active:
            self._finish(False)

    def _tick(self) -> None:
        if self._phase == "idle":
            return
        try:
            current = self._controller.get_position()
            if _distance(current, self._last_cursor) > self.USER_MOVE_THRESHOLD:
                self._finish(False)
                return

            if self._phase == "chasing":
                self._last_cursor = current
                self._pet.update_cursor_target(current)
                if time.monotonic() - self._phase_started > self.MAX_CHASE_SECONDS:
                    self._finish(False)
                return

            elapsed = time.monotonic() - self._phase_started
            if elapsed >= self.DURATION_SECONDS:
                self._finish(True)
                return

            progress = elapsed / self.DURATION_SECONDS
            offset_x = round(progress * 110)
            offset_y = round(math.sin(progress * math.pi) * 28)
            destination = QPoint(
                self._start_cursor.x() + offset_x,
                self._start_cursor.y() + offset_y,
            )
            self._controller.set_position(destination)
            self._last_cursor = destination
        except OSError as error:
            self._finish(False, str(error))

    def _finish(self, pleased: bool, error: str | None = None) -> None:
        self._timer.stop()
        self._phase = "idle"
        if self._pet is not None:
            self._pet.end_cursor_interaction(pleased)
            self._pet = None
        if error:
            self.unavailable.emit(str(error))
        self.finished.emit(pleased)


def _distance(first: QPoint, second: QPoint) -> float:
    return math.hypot(first.x() - second.x(), first.y() - second.y())
