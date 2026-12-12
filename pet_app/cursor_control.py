"""Common interface for platform-specific cursor movement."""

import sys
from typing import Protocol

from PySide6.QtCore import QPoint


class CursorController(Protocol):
    def check_permission(self) -> None:
        ...

    def get_position(self) -> QPoint:
        ...

    def set_position(self, point: QPoint) -> None:
        ...


def supported() -> bool:
    return sys.platform in ("win32", "darwin")


def create_cursor_controller() -> CursorController:
    if sys.platform == "win32":
        from pet_app.platforms.windows import WindowsCursorController

        return WindowsCursorController()
    if sys.platform == "darwin":
        from pet_app.platforms.macos import MacOSCursorController

        return MacOSCursorController()
    raise OSError("Cursor play is supported on Windows and macOS only.")
