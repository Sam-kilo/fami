"""Shared window-surface record used by the platform adapters."""

from dataclasses import dataclass

from PySide6.QtCore import QRect


@dataclass(frozen=True)
class WindowSurface:
    identifier: int | str
    bounds: QRect
    title: str
