"""Shared result, timer, and status behavior for short mini-games."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from pet_app.sprites import SpriteLibrary


class MiniGameDialog(QDialog):
    """Common game contract: emit one win/loss result and finish within 30 seconds."""

    completed = Signal(bool)
    sound_requested = Signal(str)
    DURATION_SECONDS = 30

    def __init__(
        self,
        title: str,
        instructions: str,
        sprites: SpriteLibrary | None = None,
    ):
        super().__init__()
        self.setWindowTitle(title)
        self.setModal(True)
        self.sprites = sprites
        self._finished = False
        self._seconds_left = self.DURATION_SECONDS

        self._layout = QVBoxLayout(self)
        self.instructions = QLabel(instructions)
        self.instructions.setWordWrap(True)
        self._layout.addWidget(self.instructions)

        self.time_label = QLabel()
        self._layout.addWidget(self.time_label)
        self.status_label = QLabel()
        self._layout.addWidget(self.status_label)
        self._clock = QTimer(self)
        self._clock.setInterval(1_000)
        self._clock.timeout.connect(self._tick_clock)
        self._update_clock_label()

    def add_board(self, board) -> None:
        self._layout.insertWidget(1, board)

    def start_clock(self) -> None:
        self._clock.start()

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def finish_game(self, won: bool) -> None:
        if self._finished:
            return
        self._finished = True
        self._clock.stop()
        self.completed.emit(won)
        self.done(QDialog.DialogCode.Accepted if won else QDialog.DialogCode.Rejected)

    def reject(self) -> None:
        self.finish_game(False)

    def _tick_clock(self) -> None:
        self._seconds_left -= 1
        self._update_clock_label()
        if self._seconds_left <= 0:
            self.finish_game(False)

    def _update_clock_label(self) -> None:
        self.time_label.setText(f"Time left: {self._seconds_left}s")

    def closeEvent(self, event) -> None:
        if not self._finished:
            self._finished = True
            self._clock.stop()
            self.completed.emit(False)
        super().closeEvent(event)
