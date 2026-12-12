"""Reveal the bunny hidden beneath one of nine leafy spots."""

import random

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from pet_app.games.base import MiniGameDialog
from pet_app.sprites import SpriteLibrary


class FindBunnyBoard(QWidget):
    rounds_found = 0
    TARGET_ROUNDS = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 360)
        self.rounds_found = 0
        self._target = random.randrange(9)
        self._revealed = -1
        self._enabled = True

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._enabled:
            super().mousePressEvent(event)
            return

        index = self._cell_at(event.position())
        if index is None:
            return
        if index != self._target:
            self.parent().set_status("Not there - try another leafy spot!")
            return

        self._revealed = index
        self._enabled = False
        self.rounds_found += 1
        game = self.parent()
        game.sound_requested.emit("catch")
        game.set_status(f"Found her! {self.rounds_found}/{self.TARGET_ROUNDS}")
        self.update()
        if self.rounds_found >= self.TARGET_ROUNDS:
            game.finish_game(True)
            return

        QTimer.singleShot(550, self._next_round)

    def _next_round(self) -> None:
        previous = self._target
        self._target = random.choice([index for index in range(9) if index != previous])
        self._revealed = -1
        self._enabled = True
        self.update()

    def _cell_at(self, point: QPointF) -> int | None:
        cell_width = self.width() / 3.0
        cell_height = self.height() / 3.0
        column = int(point.x() / cell_width)
        row = int(point.y() / cell_height)
        if not (0 <= column < 3 and 0 <= row < 3):
            return None
        return row * 3 + column

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f2f8e9"))
        cell_width = self.width() / 3.0
        cell_height = self.height() / 3.0
        for index in range(9):
            row, column = divmod(index, 3)
            rect = QRectF(
                column * cell_width + 5,
                row * cell_height + 5,
                cell_width - 10,
                cell_height - 10,
            )
            painter.setPen(QPen(QColor("#d3dfc5"), 1.0))
            painter.setBrush(QColor("#fffdf8"))
            painter.drawRoundedRect(rect, 12, 12)
            if index == self._revealed:
                _draw_bunny(painter, rect.center().x(), rect.center().y())
            else:
                _draw_bush(painter, rect.center().x(), rect.center().y() + 5)


class FindBunnyGame(MiniGameDialog):
    MENU_TITLE = "Find the Bunny"

    def __init__(self, sprites: SpriteLibrary | None = None):
        super().__init__(
            "Find the Bunny",
            "She is hiding under a leafy spot. Find her three times within 30 seconds.",
            sprites=sprites,
        )
        self.setFixedSize(400, 460)
        self.board = FindBunnyBoard(self)
        self.add_board(self.board)
        self.set_status("Found: 0/3")
        self.start_clock()


def _draw_bush(painter: QPainter, x: float, y: float) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#79b96b"))
    for dx, dy, size in ((-17, 4, 27), (0, -5, 33), (17, 4, 27)):
        painter.drawEllipse(QRectF(x + dx - size / 2, y + dy - size / 2, size, size))
    painter.setBrush(QColor("#598f54"))
    painter.drawRoundedRect(QRectF(x - 24, y + 10, 48, 10), 5, 5)


def _draw_bunny(painter: QPainter, x: float, y: float) -> None:
    painter.setPen(QPen(QColor("#e5dcd1"), 1.0))
    painter.setBrush(QColor("#fffdf8"))
    painter.drawEllipse(QRectF(x - 14, y - 10, 28, 24))
    painter.drawEllipse(QRectF(x - 12, y - 28, 7, 23))
    painter.drawEllipse(QRectF(x + 5, y - 28, 7, 23))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#f28a36"))
    painter.drawRoundedRect(QRectF(x - 14, y - 17, 28, 7), 4, 4)
    painter.drawRoundedRect(QRectF(x - 10, y - 24, 20, 9), 4, 4)
    painter.setBrush(QColor("#51413f"))
    painter.drawEllipse(QRectF(x - 7, y - 3, 2, 3))
    painter.drawEllipse(QRectF(x + 5, y - 3, 2, 3))
