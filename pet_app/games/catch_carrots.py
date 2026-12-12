"""Click falling carrots before time runs out."""

import math
import random

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from pet_app.games.base import MiniGameDialog
from pet_app.sprites import SpriteLibrary


class CatchCarrotsBoard(QWidget):
    score_changed = Signal(int)
    TARGET_SCORE = 5

    def __init__(self, parent=None, sprites: SpriteLibrary | None = None):
        super().__init__(parent)
        self.setMinimumSize(360, 340)
        self.sprites = sprites
        self._carrots: list[dict[str, float]] = []
        self._score = 0
        self._tick = QTimer(self)
        self._tick.setInterval(33)
        self._tick.timeout.connect(self._advance)
        self._spawn = QTimer(self)
        self._spawn.setInterval(700)
        self._spawn.timeout.connect(self._add_carrot)
        self._tick.start()
        self._spawn.start()
        QTimer.singleShot(80, self._add_carrot)

    def _add_carrot(self) -> None:
        self._carrots.append(
            {
                "x": random.uniform(24.0, max(25.0, self.width() - 24.0)),
                "y": -26.0,
                "speed": random.uniform(85.0, 155.0),
            }
        )

    def _advance(self) -> None:
        dt = self._tick.interval() / 1000.0
        for carrot in self._carrots:
            carrot["y"] += carrot["speed"] * dt
        self._carrots = [
            carrot for carrot in self._carrots
            if carrot["y"] < self.height() + 30
        ]
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            for index in range(len(self._carrots) - 1, -1, -1):
                carrot = self._carrots[index]
                if math.hypot(point.x() - carrot["x"], point.y() - carrot["y"]) <= 27.0:
                    self._carrots.pop(index)
                    self._score += 1
                    self.score_changed.emit(self._score)
                    self.update()
                    event.accept()
                    return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#eaf6ff"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#cbeab2"))
        painter.drawRoundedRect(
            QRectF(0, self.height() - 35, self.width(), 45),
            12,
            12,
        )
        carrot_frame = (
            self.sprites.frame(
                "prop_carrot",
                logical_size=QSize(24, 36),
                device_pixel_ratio=self.devicePixelRatioF(),
            )
            if self.sprites is not None
            else None
        )
        for carrot in self._carrots:
            if carrot_frame is None:
                _draw_carrot(painter, carrot["x"], carrot["y"])
            else:
                painter.drawPixmap(
                    QPointF(carrot["x"] - 12.0, carrot["y"] - 18.0),
                    carrot_frame.pixmap,
                )


class CatchCarrotsGame(MiniGameDialog):
    MENU_TITLE = "Catch the Carrots"

    def __init__(self, sprites: SpriteLibrary | None = None):
        super().__init__(
            "Catch the Carrots",
            "Click five falling carrots before the 30-second timer runs out.",
            sprites=sprites,
        )
        self.setFixedSize(400, 460)
        self.board = CatchCarrotsBoard(self, sprites)
        self.board.score_changed.connect(self._score_changed)
        self.add_board(self.board)
        self.set_status("Caught: 0/5")
        self.start_clock()

    def _score_changed(self, score: int) -> None:
        self.set_status(f"Caught: {score}/{self.board.TARGET_SCORE}")
        self.sound_requested.emit("catch")
        if score >= self.board.TARGET_SCORE:
            self.finish_game(True)


def _draw_carrot(painter: QPainter, x: float, y: float) -> None:
    painter.save()
    painter.translate(x, y)
    leaves = QPen(QColor("#4b9d55"), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(leaves)
    painter.drawLine(QPointF(0, -5), QPointF(-7, -13))
    painter.drawLine(QPointF(0, -5), QPointF(0, -16))
    painter.drawLine(QPointF(0, -5), QPointF(7, -13))
    body = QPainterPath()
    body.moveTo(-10, -5)
    body.lineTo(10, -5)
    body.lineTo(0, 20)
    body.closeSubpath()
    painter.setPen(QPen(QColor("#d66d27"), 1.0))
    painter.setBrush(QColor("#f28a36"))
    painter.drawPath(body)
    painter.setPen(QPen(QColor("#ffd28c"), 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(-4, 2), QPointF(-2, 4))
    painter.drawLine(QPointF(3, 8), QPointF(4, 10))
    painter.restore()
